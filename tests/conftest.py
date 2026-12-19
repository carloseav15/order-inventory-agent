import json
from pathlib import Path

import pytest

from app.seed import create_database
from app.tools import Toolbox


class ScriptedModel:
    """Stands in for the real model: returns prepared messages and records what it was sent."""

    def __init__(self, *replies: dict) -> None:
        self._replies = list(replies)
        self.requests: list[list[dict]] = []

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        self.requests.append(list(messages))
        return self._replies.pop(0)


def calls(*requests: tuple[str, dict]) -> dict:
    return {
        "role": "assistant",
        "tool_calls": [
            {
                "id": f"call-{number}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
            for number, (name, arguments) in enumerate(requests)
        ],
    }


def says(text: str) -> dict:
    return {"role": "assistant", "content": text}


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "test.db"
    create_database(path)
    return path


@pytest.fixture
def toolbox(database: Path) -> Toolbox:
    return Toolbox(database)
