import os
from pathlib import Path

from langchain_openai import ChatOpenAI

from .graph import LoopAgent
from .store import FirestoreStore, MemoryStore, Store


def _load_env(path: Path = Path(__file__).parents[2] / ".env") -> None:
    """Reads the project's .env. Variables already set take priority."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        name, separator, value = line.partition("=")
        if separator and not name.strip().startswith("#"):
            os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


_load_env()

MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")


def chat_model() -> ChatOpenAI:
    return ChatOpenAI(model=MODEL, temperature=0, max_tokens=200, timeout=20, max_retries=1)

def store() -> Store:
    """Demo data in memory unless LOOP_DATA=firestore."""
    if os.getenv("LOOP_DATA") == "firestore":
        return FirestoreStore(os.environ["LOOP_FIREBASE_PROJECT"])
    from .seed import SEED

    return MemoryStore(SEED)


def agent() -> LoopAgent:
    return LoopAgent(chat_model(), store())
