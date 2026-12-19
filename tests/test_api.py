import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.limits import UsageLimiter
from app.llm import ModelUnavailable, QuotaUsedUp
from app.main import app, get_limiter, get_model, get_settings
from tests.conftest import ScriptedModel, calls, says


@pytest.fixture
def client(database):
    settings = Settings(
        _env_file=None, llm_provider="groq", groq_api_key="", database_path=database
    )
    limiter = UsageLimiter(per_visitor_hour=2, per_day=10)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_limiter] = lambda: limiter
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_ask_returns_answer_and_sources(client):
    app.dependency_overrides[get_model] = lambda: ScriptedModel(
        calls(("check_inventory", {"sku": "LAN-400", "warehouse": "EAST"})),
        says("LAN-400 has 125 units available in EAST."),
    )
    response = client.post("/ask", json={"question": "How many lanterns are in EAST?"})
    assert response.status_code == 200
    assert response.json()["outcome"] == "answered"
    assert response.json()["sources"][0]["available"] == 125


@pytest.mark.parametrize("question", ["", "   ", "x" * 501])
def test_question_length_is_checked(client, question):
    app.dependency_overrides[get_model] = lambda: ScriptedModel()
    assert client.post("/ask", json={"question": question}).status_code == 422


def test_missing_credentials_are_explained(client):
    response = client.post("/ask", json={"question": "Any delayed orders?"})
    assert response.status_code == 503
    assert "GROQ_API_KEY" in response.json()["detail"]
    assert client.get("/health").json() == {"database_ready": True, "model_configured": False}


def test_provider_errors_become_502_without_details(client):
    class BrokenModel:
        def chat(self, messages, tools):
            raise ModelUnavailable("secret detail")

    app.dependency_overrides[get_model] = BrokenModel
    response = client.post("/ask", json={"question": "Any delayed orders?"})
    assert response.status_code == 502
    assert "secret" not in response.text


def test_visitors_are_limited_but_invalid_questions_do_not_count(client):
    app.dependency_overrides[get_model] = lambda: ScriptedModel(says("Hi"))
    statuses = [client.post("/ask", json={"question": q}).status_code for q in ["", "abc", "abc"]]
    assert statuses == [422, 200, 200]

    blocked = client.post("/ask", json={"question": "abc"})
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0


def test_home_page_and_its_files_are_served(client):
    page = client.get("/")
    assert page.status_code == 200
    for path in ("/static/style.css", "/static/app.js"):
        assert path in page.text
        assert client.get(path).status_code == 200


def test_used_up_quota_is_explained(client):
    class NoQuota:
        def chat(self, messages, tools):
            raise QuotaUsedUp

    app.dependency_overrides[get_model] = NoQuota
    response = client.post("/ask", json={"question": "Any delayed orders?"})
    assert response.status_code == 503
    assert "quota" in response.json()["detail"]
