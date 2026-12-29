"""CLI chat loop for the personal task automation agent.

Run the MCP tool server first (uvicorn mcp_server:app --reload), then run this.
"""
from agent import Agent


def visible(value) -> str:
    """Escapes control characters, so text can't hide or rewrite itself in the terminal."""
    text = "".join(c if c.isprintable() or c == "\n" else c.encode("unicode_escape").decode() for c in str(value))
    return text.replace("\n", "\n      ")


def ask_approval(pending: dict) -> bool:
    print(f"\nThe agent wants to use {visible(pending['name'])}:")
    for key, value in pending["arguments"].items():
        print(f"  {visible(key)}: {visible(value)}")
    return input("Approve? [y/N] ").strip().lower() in {"y", "yes"}


def print_tools_used(tool_calls_used: list[dict]) -> None:
    if tool_calls_used:
        print(f"[tools used: {', '.join(t['name'] for t in tool_calls_used)}]")


def main():
    print("Connecting to tool server and starting agent...")
    agent = Agent()
    print(f"Ready. Discovered tools: {[t['function']['name'] for t in agent.tools_schema]}")
    print("Type a task in natural language, or 'exit' to quit.\n")

    history = None
    while True:
        user_input = input("you> ").strip()
        if user_input.lower() in {"exit", "quit"}:
            break
        if not user_input:
            continue

        reply, history, tool_calls_used, pending = agent.run(user_input, history)
        print_tools_used(tool_calls_used)
        while pending:
            approved = ask_approval(pending)
            reply, history, tool_calls_used, pending = agent.resume(history, pending["id"], approved)
            print_tools_used(tool_calls_used)
        print(f"agent> {reply}\n")


if __name__ == "__main__":
    main()
