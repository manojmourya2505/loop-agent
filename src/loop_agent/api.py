"""HTTP API for the app. Run:  LOOP_TOKEN=... uv run uvicorn loop_agent.api:app
It listens on this Mac only; the Android emulator reaches it at 10.0.2.2."""

import hmac
import os
from functools import lru_cache

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from . import config
from .graph import LoopAgent


@lru_cache
def get_agent() -> LoopAgent:
    return config.agent()


def check_token(x_loop_token: str | None = Header(default=None)) -> None:
    """Refuses everything if no token is set."""
    token = os.getenv("LOOP_TOKEN", "")
    if not token or not x_loop_token or not hmac.compare_digest(x_loop_token.encode(), token.encode()):
        raise HTTPException(401, "Wrong or missing token")


class Chat(BaseModel):
    session: str = Field(min_length=8, max_length=64)
    message: str = Field(min_length=1, max_length=500)


class Decision(BaseModel):
    session: str = Field(min_length=8, max_length=64)
    approval_id: str = Field(min_length=1, max_length=100)
    approved: bool


app = FastAPI(title="Loop agent", version="0.1.0")


@app.get("/health")
def health() -> dict:
    return {"ok": True, "model": config.MODEL}


@app.post("/chat", dependencies=[Depends(check_token)])
def chat(body: Chat, agent: LoopAgent = Depends(get_agent)) -> dict:
    return {"items": agent.send(body.session, body.message)}


@app.post("/decide", dependencies=[Depends(check_token)])
def decide(body: Decision, agent: LoopAgent = Depends(get_agent)) -> dict:
    try:
        return {"items": agent.decide(body.session, body.approval_id, body.approved)}
    except KeyError as error:
        raise HTTPException(409, error.args[0]) from error
