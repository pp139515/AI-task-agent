"""
Agent core.

On startup, discovers available tools from the MCP tool server (GET /tools)
and translates them into OpenAI function-calling schemas. On each user
message, runs a loop: ask the model -> execute any requested tool calls
(via the MCP server, with retries) -> feed results back -> repeat until the
model produces a final text answer or a step limit is hit. This is what lets
it complete multi-step tasks (e.g. "check the weather, then email me a
summary") automatically.
"""
import json

import requests
from openai import OpenAI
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
            "Ask for clarification only when a request is genuinely ambiguous (e.g. missing a date)."
        )

    def _discover_tools(self) -> list[dict]:
        resp = requests.get(f"{self.mcp_url}/tools", timeout=10)
        resp.raise_for_status()
        tools = resp.json()["tools"]
        self.read_only_tools = {t["name"] for t in tools if t.get("read_only")}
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

    def run(self, user_message: str, history: list[dict] | None = None) -> tuple[str, list[dict], list[dict]]:
        """Runs the agent loop for one user turn.

        Returns (final_text, updated_history, tool_calls_used), where
        tool_calls_used is a list of {"name": ..., "ok": bool} describing
        every tool invocation made while producing this reply, in order.
        """
        messages = history[:] if history else [{"role": "system", "content": self.system_prompt}]
        messages.append({"role": "user", "content": user_message})
        tool_calls_used: list[dict] = []

        for _ in range(MAX_STEPS):
            completion = self.client.chat.completions.create(
                model=config.OPENAI_MODEL,
                messages=messages,
                tools=self.tools_schema,
            )
            choice = completion.choices[0]
            messages.append(choice.message.model_dump(exclude_none=True))

            if not choice.message.tool_calls:
                return choice.message.content or "", messages, tool_calls_used

            for tool_call in choice.message.tool_calls:
                name = tool_call.function.name
                try:
                    arguments = json.loads(tool_call.function.arguments or "{}")
                except json.JSONDecodeError:
                    arguments = {}

                try:
                    result = self._call_tool(name, arguments)
                except ToolCallError as e:
                    result = {"error": str(e)}

                tool_calls_used.append({"name": name, "ok": "error" not in result})

                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result),
                })

        return (
            "I stopped after several steps without finishing - could you narrow down the request?",
            messages,
            tool_calls_used,
        )
