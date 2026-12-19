"""The HTTP API. Start it with: uv run uvicorn app.main:app"""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from app.agent import Agent, AgentAnswer
from app.config import Settings
from app.llm import ChatModel, ModelUnavailable, connect
from app.tools import Toolbox

app = FastAPI(
    title="Order and Inventory Agent",
    description="Ask about the orders and stock of a fictional wholesaler. All data is invented.",
)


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
) -> AgentAnswer:
    """Answer a question, with the records behind the answer and the tools that were used."""
    try:
        return Agent(model, toolbox).ask(body.question)
    except ModelUnavailable as error:
        raise HTTPException(502, "The model request failed. See the server log.") from error
