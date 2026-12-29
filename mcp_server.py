"""
FastAPI-based MCP-style tool server.

Exposes two conventions borrowed from the Model Context Protocol:
  - GET  /tools            -> discover available tools + their JSON-schema args
  - POST /tools/{name}/call -> invoke a tool by name with arguments

This keeps the transport simple (plain HTTP/JSON) while mirroring MCP's
"discover, then call" tool pattern, so the agent never hardcodes tool logic -
it only knows how to talk to this server. Swap this for the official `mcp`
SDK's stdio/SSE server if you need strict protocol compliance.
"""
import traceback
from typing import Any, Callable

from fastapi import Depends, FastAPI
from pydantic import BaseModel

import security
from tools import weather, browser, calendar_tool, email_tool

app = FastAPI(title="Personal Task Automation - MCP Tool Server")
security.restrict_hosts(app)


class ToolCallRequest(BaseModel):
    arguments: dict[str, Any] = {}


# --- Tool registry ---------------------------------------------------------
# Each entry: name -> callable, description, JSON schema for arguments.
# "read_only": True marks tools the agent may safely retry. Leave it out for
# anything with side effects, so a slow call is never repeated.
# "needs_confirmation": whether the agent must get the user's approval before
# each call. Defaults to True for every tool that isn't read-only.
TOOL_REGISTRY: dict[str, dict[str, Any]] = {
    "get_weather": {
        "fn": weather.get_weather,
        "read_only": True,
        "description": "Get the current weather and a 7-day forecast, starting today, for a location.",
        "parameters": {
            "type": "object",
            "properties": {
                "location": {
                    "type": "string",
                    "description": (
                        "City name, optionally followed by the full state or country name, "
                        "e.g. 'Long Beach, California' or 'Paris, France'."
                    ),
                }
            },
            "required": ["location"],
        },
    },
    "browse_page": {
        "fn": browser.browse_page,
        "read_only": True,
        "description": "Open a URL in a real browser and return its title and visible text.",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"],
        },
    },
    "search_web": {
        "fn": browser.search_web,
        "read_only": True,
        "description": "Search the web and return a list of result titles + URLs.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "num_results": {"type": "integer", "default": 5},
            },
            "required": ["query"],
        },
    },
    "list_upcoming_events": {
        "fn": calendar_tool.list_upcoming_events,
        "read_only": True,
        "description": "List the user's upcoming Google Calendar events.",
        "parameters": {
            "type": "object",
            "properties": {"max_results": {"type": "integer", "default": 10}},
            "required": [],
        },
    },
    "create_event": {
        "fn": calendar_tool.create_event,
        "needs_confirmation": False,
        "description": "Create a new Google Calendar event.",
        "parameters": {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "start_iso": {
                    "type": "string",
                    "description": (
                        "ISO 8601 date and time in the user's local time, without a UTC offset, e.g. "
                        "2026-07-21T15:00:00. Add an offset only if the user names another time zone."
                    ),
                },
                "end_iso": {"type": "string", "description": "Same format as start_iso."},
                "description": {"type": "string", "default": ""},
                "attendees": {"type": "array", "items": {"type": "string"}, "default": []},
            },
            "required": ["summary", "start_iso", "end_iso"],
        },
    },
    "list_recent_emails": {
        "fn": email_tool.list_recent_emails,
        "read_only": True,
        "description": "List recent Gmail messages, defaults to unread.",
        "parameters": {
            "type": "object",
            "properties": {
                "max_results": {"type": "integer", "default": 10},
                "query": {"type": "string", "default": "is:unread"},
            },
            "required": [],
        },
    },
    "send_email": {
        "fn": email_tool.send_email,
        "needs_confirmation": True,
        "description": "Send an email via Gmail.",
        "parameters": {
            "type": "object",
            "properties": {
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["to", "subject", "body"],
        },
    },
}


@app.get("/tools")
def list_tools():
    return {
        "tools": [
            {
                "name": name,
                "description": t["description"],
                "parameters": t["parameters"],
                "read_only": t.get("read_only", False),
                "needs_confirmation": t.get("needs_confirmation", not t.get("read_only", False)),
            }
            for name, t in TOOL_REGISTRY.items()
        ]
    }


@app.post("/tools/{name}/call", dependencies=[Depends(security.require_json)])
def call_tool(name: str, req: ToolCallRequest):
    if name not in TOOL_REGISTRY:
        return {"error": f"Unknown tool '{name}'."}

    fn: Callable = TOOL_REGISTRY[name]["fn"]
    try:
        result = fn(**req.arguments)
        if isinstance(result, dict) and "error" in result:
            return result
        return {"result": result}
    except TypeError as e:
        return {"error": f"Bad arguments for '{name}': {e}"}
    except Exception as e:
        return {"error": f"Tool '{name}' failed: {e}", "trace": traceback.format_exc(limit=2)}


@app.get("/health")
def health():
    return {"status": "ok"}
