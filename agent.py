"""
Agent core.

On startup, discovers available tools from the MCP tool server (GET /tools)
and translates them into OpenAI function-calling schemas. On each user
message, runs a loop: ask the model -> execute any requested tool calls
(via the MCP server, with retries) -> feed results back -> repeat until the
model produces a final text answer or a step limit is hit. This is what lets
it complete multi-step tasks (e.g. "check the weather, then email me a
summary") automatically.

Tools that need the user's approval, like send_email, pause the loop until the
user answers. See run() and resume().
"""
import datetime
import json

import requests
from openai import OpenAI, OpenAIError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

import config

MAX_STEPS = 8


class ToolCallError(Exception):
    pass


class Agent:
    def __init__(self):
        self.client = OpenAI(api_key=config.OPENAI_API_KEY)
        self.mcp_url = config.MCP_SERVER_URL
        self.tools_schema = self._discover_tools()
        self.system_prompt = (
            "You are a personal task automation assistant. You can check the weather, "
            "browse and search the web, manage the user's Google Calendar, and read/send "
            "their Gmail. Break multi-step requests into individual tool calls, and use the "
            "results of one tool call to inform the next. If a tool call fails, read the "
            "error and either retry with corrected arguments or explain the problem to the user. "
            "Ask for clarification only when a request is genuinely ambiguous (e.g. missing a date). "
            "Some tools, such as send_email, show the user the exact arguments and ask for approval "
            "before they run, so call them directly instead of asking for permission first. If the "
            "user declines, do not call the tool again unless they ask you to."
        )

    def _discover_tools(self) -> list[dict]:
        resp = requests.get(f"{self.mcp_url}/tools", timeout=10)
        resp.raise_for_status()
        tools = resp.json()["tools"]
        self.read_only_tools = {t["name"] for t in tools if t.get("read_only")}
        # Anything not listed here needs approval, including tools the model makes up.
        self.no_confirmation_tools = {
            t["name"] for t in tools if not t.get("needs_confirmation", not t.get("read_only", False))
        }
        return [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["parameters"],
                },
            }
            for t in tools
        ]

    def _call_tool(self, name: str, arguments: dict) -> dict:
        if name in self.read_only_tools:
            return self._call_with_retries(name, arguments)
        # Tools with side effects run once: a call that timed out may still have
        # sent the email or created the event, so repeating it could duplicate it.
        try:
            return self._call_once(name, arguments)
        except ToolCallError as e:
            raise ToolCallError(
                f"{e}. The action may already have completed. Do not call this tool again "
                "for it; tell the user to check whether it went through."
            )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        retry=retry_if_exception_type(ToolCallError),
        reraise=True,
    )
    def _call_with_retries(self, name: str, arguments: dict) -> dict:
        return self._call_once(name, arguments)

    def _call_once(self, name: str, arguments: dict) -> dict:
        try:
            resp = requests.post(f"{self.mcp_url}/tools/{name}/call", json={"arguments": arguments}, timeout=30)
            resp.raise_for_status()
            payload = resp.json()
        except requests.RequestException as e:
            raise ToolCallError(f"Network error calling '{name}': {e}")

        if "error" in payload:
            # Transient-looking failures are raised so read-only tools get retried; anything
            # else is returned to the model as-is so it can decide how to react.
            if "Network error" in payload["error"] or "timed out" in payload["error"].lower():
                raise ToolCallError(payload["error"])
            return payload
        return payload

    def run(self, user_message: str, history: list[dict] | None = None) -> tuple[str, list[dict], list[dict], dict | None]:
        """Runs the agent loop for one user turn.

        Returns (final_text, updated_history, tool_calls_used, pending), where
        tool_calls_used is a list of {"name": ..., "ok": bool} describing
        every tool invocation made while producing this reply, in order.

        If the model wants to use a tool that needs the user's approval, the
        loop stops before running it and pending is {"id", "name", "arguments"}.
        Show it to the user and pass their answer to resume(). Calling run()
        again instead leaves the tool unused.
        """
        messages = history[:] if history else []
        for call in self._unanswered_calls(messages):
            messages.append(self._tool_message(
                call["id"], {"error": "Not run: the user sent a new message instead of approving this."}
            ))
        messages.append({"role": "user", "content": user_message})
        return self._loop(messages)

    def resume(self, history: list[dict], tool_call_id: str, approved: bool) -> tuple[str, list[dict], list[dict], dict | None]:
        """Continues after run() or resume() returned a pending tool call.

        The answer covers only the call with this id. Returns the same as run().
        """
        if tool_call_id not in {call["id"] for call in self._unanswered_calls(history)}:
            raise ValueError("That request is not waiting for approval.")
        return self._loop(history[:], decision=(tool_call_id, approved))

    def _system_message(self) -> dict:
        """Built for every request, because the web app can stay running for days."""
        now = datetime.datetime.now().astimezone()
        return {
            "role": "system",
            "content": (
                f"{self.system_prompt}\n\nThe user's local date and time is "
                f"{now:%A, %Y-%m-%d %H:%M} (UTC offset {now:%z}). Work out dates like 'tomorrow' from this."
            ),
        }

    @staticmethod
    def _unanswered_calls(messages: list[dict]) -> list[dict]:
        """Tool calls in the latest assistant message that have no result yet."""
        answered = set()
        for message in reversed(messages):
            if message["role"] != "tool":
                return [c for c in message.get("tool_calls") or [] if c["id"] not in answered]
            answered.add(message["tool_call_id"])
        return []

    @staticmethod
    def _tool_message(tool_call_id: str, result: dict) -> dict:
        return {"role": "tool", "tool_call_id": tool_call_id, "content": json.dumps(result)}

    def _loop(self, messages: list[dict], decision: tuple[str, bool] | None = None) -> tuple[str, list[dict], list[dict], dict | None]:
        tool_calls_used: list[dict] = []

        for _ in range(MAX_STEPS):
            for call in self._unanswered_calls(messages):
                name = call["function"]["name"]
                try:
                    arguments = json.loads(call["function"]["arguments"] or "{}")
                    if not isinstance(arguments, dict):
                        raise ValueError
                except ValueError:
                    messages.append(self._tool_message(call["id"], {"error": "Arguments must be a JSON object."}))
                    tool_calls_used.append({"name": name, "ok": False})
                    continue

                # Enforced here rather than left to the model, which can be misled by
                # instructions hidden in a web page or email it has read.
                if name not in self.no_confirmation_tools:
                    if decision is None or decision[0] != call["id"]:
                        return "", messages, tool_calls_used, {"id": call["id"], "name": name, "arguments": arguments}
                    if not decision[1]:
                        messages.append(self._tool_message(call["id"], {"error": "Not run: the user declined this."}))
                        continue

                try:
                    result = self._call_tool(name, arguments)
                except ToolCallError as e:
                    result = {"error": str(e)}

                tool_calls_used.append({"name": name, "ok": "error" not in result})
                messages.append(self._tool_message(call["id"], result))

            try:
                completion = self.client.chat.completions.create(
                    model=config.OPENAI_MODEL,
                    messages=[self._system_message(), *messages],
                    tools=self.tools_schema,
                )
            except OpenAIError as e:
                # Return the history rather than raising, so a tool that already ran
                # (such as an email that was sent) isn't forgotten.
                return f"The AI model request failed: {e}", messages, tool_calls_used, None

            message = completion.choices[0].message
            messages.append(message.model_dump(exclude_none=True))
            if not message.tool_calls:
                return message.content or "", messages, tool_calls_used, None

        # Leave no call without a result: the model API rejects such a history.
        for call in self._unanswered_calls(messages):
            messages.append(self._tool_message(call["id"], {"error": "Not run: step limit reached."}))
        return (
            "I stopped after several steps without finishing - could you narrow down the request?",
            messages,
            tool_calls_used,
            None,
        )
