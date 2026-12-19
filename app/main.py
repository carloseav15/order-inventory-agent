"""The HTTP API. Start it with: uv run uvicorn app.main:app"""

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from app.agent import Agent, AgentAnswer
from app.config import Settings
from app.limits import LimitReached, UsageLimiter
from app.llm import ChatModel, ModelUnavailable, QuotaUsedUp, connect
from app.tools import Toolbox

STATIC = Path(__file__).parent / "static"

app = FastAPI(
    title="Order and Inventory Agent",
    description="Ask about the orders and stock of a fictional wholesaler. All data is invented.",
)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class Question(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)
    ] = Field(examples=["Which orders are delayed because we are waiting for stock?"])


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def _connected_model() -> ChatModel:
    return connect(get_settings())


def get_model(settings: Annotated[Settings, Depends(get_settings)]) -> ChatModel:
    if missing := settings.missing_credentials:
        raise HTTPException(503, f"Set {' and '.join(missing)} in .env first.")
    try:
        return _connected_model()
    except ModelUnavailable as error:
        raise HTTPException(502, "Could not connect to the model. See the server log.") from error


def get_toolbox(settings: Annotated[Settings, Depends(get_settings)]) -> Toolbox:
    if not settings.database_path.is_file():
        raise HTTPException(503, "Create the demo database first: uv run python -m app.seed")
    return Toolbox(settings.database_path)


@lru_cache
def get_limiter() -> UsageLimiter:
    settings = get_settings()
    return UsageLimiter(settings.questions_per_visitor_hour, settings.questions_per_day)


def get_visitor(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if settings.trust_forwarded_for and forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, bool]:
    """Report whether the server has what it needs. Does not call the model."""
    return {
        "database_ready": settings.database_path.is_file(),
        "model_configured": not settings.missing_credentials,
    }


@app.post("/ask")
def ask(
    body: Question,
    toolbox: Annotated[Toolbox, Depends(get_toolbox)],
    model: Annotated[ChatModel, Depends(get_model)],
    limiter: Annotated[UsageLimiter, Depends(get_limiter)],
    visitor: Annotated[str, Depends(get_visitor)],
) -> AgentAnswer:
    """Answer a question, with the records behind the answer and the tools that were used."""
    try:
        limiter.count(visitor)
    except LimitReached as limit:
        raise HTTPException(
            429, str(limit), headers={"Retry-After": str(limit.retry_after)}
        ) from limit
    try:
        return Agent(model, toolbox).ask(body.question)
    except QuotaUsedUp as error:
        raise HTTPException(
            503, "The demo has used its free AI quota for now. Please try again later."
        ) from error
    except ModelUnavailable as error:
        raise HTTPException(502, "The model request failed. See the server log.") from error
