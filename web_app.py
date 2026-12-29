"""
Web UI server.

Serves the browser chat interface and a /chat endpoint that runs the Agent.
This is a separate process from mcp_server.py - it talks to the tool server
over HTTP the same way main.py's CLI does, it just adds a browser front end
on top.

Run:
    uvicorn mcp_server:app --reload            # terminal 1 - tool server
    uvicorn web_app:app --reload --port 8001   # terminal 2 - web UI
Then open http://localhost:8001
"""
import threading
from pathlib import Path

import requests
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from openai import OpenAIError
from pydantic import BaseModel

import config
import security
from agent import Agent

app = FastAPI(title="Personal Task Agent - Web UI")
security.restrict_hosts(app)

_agent: Agent | None = None
_agent_lock = threading.Lock()


def get_agent() -> Agent:
    """Creates the agent on first use, so this server can start before the tool server."""
    global _agent
    with _agent_lock:
        if _agent is None:
            try:
                _agent = Agent()
            except OpenAIError:
                raise HTTPException(status_code=503, detail="OpenAI isn't set up. Check OPENAI_API_KEY in .env.")
            except requests.RequestException:
                raise HTTPException(status_code=503, detail=f"Can't reach the tool server at {config.MCP_SERVER_URL}.")
        return _agent


STATIC_DIR = Path(__file__).parent / "static"


class ChatRequest(BaseModel):
    message: str
    history: list[dict] = []


class ConfirmRequest(BaseModel):
    history: list[dict]
    tool_call_id: str
    approved: bool


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC_DIR / "chat.html").read_text()


@app.post("/chat", dependencies=[Depends(security.require_json)])
def chat(req: ChatRequest):
    return _response(*get_agent().run(req.message, req.history or None))


@app.post("/chat/confirm", dependencies=[Depends(security.require_json)])
def confirm(req: ConfirmRequest):
    """Continues a chat that stopped to ask the user to approve a tool call."""
    try:
        return _response(*get_agent().resume(req.history, req.tool_call_id, req.approved))
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


def _response(reply, history, tool_calls_used, pending):
    return {"reply": reply, "history": history, "tool_calls_used": tool_calls_used, "pending": pending}


@app.get("/health")
def health():
    return {"status": "ok", "tools": [t["function"]["name"] for t in get_agent().tools_schema]}
