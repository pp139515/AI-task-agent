"""CLI chat loop for the personal task automation agent.

Run the MCP tool server first (uvicorn mcp_server:app --reload), then run this.
"""
from agent import Agent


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

        reply, history, tool_calls_used = agent.run(user_input, history)
        if tool_calls_used:
            used = ", ".join(t["name"] for t in tool_calls_used)
            print(f"[tools used: {used}]")
        print(f"agent> {reply}\n")


if __name__ == "__main__":
    main()
