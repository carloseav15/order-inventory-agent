import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm import ModelUnavailable
from app.main import app, get_model, get_settings
from tests.conftest import ScriptedModel, calls, says


@pytest.fixture
def client(database):
    settings = Settings(
        _env_file=None, watsonx_api_key="", watsonx_project_id="", database_path=database
    )
    app.dependency_overrides[get_settings] = lambda: settings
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
    assert "WATSONX_API_KEY" in response.json()["detail"]
    assert client.get("/health").json() == {"database_ready": True, "watsonx_configured": False}


def test_provider_errors_become_502_without_details(client):
    class BrokenModel:
        def chat(self, messages, tools):
            raise ModelUnavailable("secret detail")

    app.dependency_overrides[get_model] = BrokenModel
    response = client.post("/ask", json={"question": "Any delayed orders?"})
    assert response.status_code == 502
    assert "secret" not in response.text
