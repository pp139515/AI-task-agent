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
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

import security
from agent import Agent

app = FastAPI(title="Personal Task Agent - Web UI")
security.restrict_hosts(app)
agent = Agent()  # discovers tools from the MCP server once, at startup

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
    return _response(*agent.run(req.message, req.history or None))


@app.post("/chat/confirm", dependencies=[Depends(security.require_json)])
def confirm(req: ConfirmRequest):
    """Continues a chat that stopped to ask the user to approve a tool call."""
    try:
        return _response(*agent.resume(req.history, req.tool_call_id, req.approved))
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


def _response(reply, history, tool_calls_used, pending):
    return {"reply": reply, "history": history, "tool_calls_used": tool_calls_used, "pending": pending}


@app.get("/health")
def health():
    return {"status": "ok", "tools": [t["function"]["name"] for t in agent.tools_schema]}
