"""Shared fixtures. Everything is real except the model and the tools' side effects,
so these tests never use your OpenAI key, open a sign-in window or send an email."""
import json
import os
from types import SimpleNamespace
from urllib.parse import urlsplit

# Set before config is imported, so values in .env are not used.
os.environ["OPENAI_API_KEY"] = "test-key"
os.environ["ALLOWED_HOSTS"] = "localhost"

import pytest
from fastapi.testclient import TestClient
from openai.types.chat import ChatCompletionMessage

import agent as agent_module
import google_auth
import mcp_server

EMAIL = {"to": "friend@example.com", "subject": "Lunch", "body": "Noon?"}


class FakeModel:
    """Stands in for the OpenAI client and gives scripted replies in order."""

    def __init__(self):
        self.replies = []
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self._next_id = 0

    def will_call(self, *calls):
        """Queues a reply that calls tools. Each call is (name, arguments), with
        arguments as a dict, or as a string to send exactly as written."""
        tool_calls = []
        for name, arguments in calls:
            self._next_id += 1
            text = arguments if isinstance(arguments, str) else json.dumps(arguments)
            tool_calls.append(
                {"id": f"call_{self._next_id}", "type": "function", "function": {"name": name, "arguments": text}}
            )
        self.replies.append(ChatCompletionMessage(role="assistant", tool_calls=tool_calls))

    def will_say(self, text):
        self.replies.append(ChatCompletionMessage(role="assistant", content=text))

    def will_fail(self, error):
        self.replies.append(error)

    def last_tool_result(self):
        """What the model was last told about a tool call."""
        return json.loads([m for m in self.requests[-1] if m["role"] == "tool"][-1]["content"])

    def _create(self, model, messages, tools):
        self._check_history(messages)
        self.requests.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(choices=[SimpleNamespace(message=reply)])

    @staticmethod
    def _check_history(messages):
        """OpenAI rejects a history in which a tool call has no result right after it."""
        waiting = set()
        for message in messages:
            if message["role"] == "tool":
                waiting.remove(message["tool_call_id"])
                continue
            assert not waiting, f"tool calls without a result: {waiting}"
            waiting = {call["id"] for call in message.get("tool_calls") or []}
        assert not waiting, f"tool calls without a result: {waiting}"


@pytest.fixture(autouse=True)
def sent(monkeypatch):
    """The emails that would have been sent."""
    emails = []

    def send_email(to, subject, body):
        emails.append({"to": to, "subject": subject, "body": body})
        return {"id": "1", "status": "sent"}

    def no_google(*args):
        raise AssertionError("A test tried to use Google.")

    monkeypatch.setitem(mcp_server.TOOL_REGISTRY["send_email"], "fn", send_email)
    monkeypatch.setattr(google_auth, "get_service", no_google)
    return emails


@pytest.fixture
def tool_server():
    return TestClient(mcp_server.app, base_url="http://localhost")


@pytest.fixture
def model():
    return FakeModel()


@pytest.fixture
def agent(monkeypatch, tool_server, model):
    """A real agent, connected to the real tool server without using the network."""
    monkeypatch.setattr(
        agent_module.requests, "get", lambda url, timeout: tool_server.get(urlsplit(url).path)
    )
    monkeypatch.setattr(
        agent_module.requests, "post", lambda url, json, timeout: tool_server.post(urlsplit(url).path, json=json)
    )
    agent = agent_module.Agent()
    agent.client = model
    return agent
