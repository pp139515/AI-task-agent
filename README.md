# AI Agent for Personal Task Automation

An AI agent that automates daily tasks - managing email, scheduling calendar
events, checking weather, and browsing websites - through natural language
commands. Built with Python, FastAPI, an MCP-style tool server, OpenAI
function calling, and Playwright for browser automation.

## Architecture

```
you type a request
        |
        v
   main.py (CLI)
        |
        v
    agent.py  <-- OpenAI function-calling loop, retries, multi-step planning
        |
        | HTTP (discover tools, call tools)
        v
  mcp_server.py  <-- FastAPI server: GET /tools, POST /tools/{name}/call
        |
        v
   tools/*.py  <-- weather, browser, calendar_tool, email_tool
```

The agent never hardcodes what tools exist - on startup it calls `GET /tools`
on the MCP server to discover them, converts the schemas into OpenAI's
function-calling format, and dispatches every tool call back through
`POST /tools/{name}/call`. This means adding a new capability is just adding
one entry to `TOOL_REGISTRY` in `mcp_server.py`, no changes to the agent
itself.

Errors from a tool (bad arguments, network failure, expired auth) are
returned as structured JSON so the model can see what went wrong and either
retry with corrected arguments or explain the problem to you. Network-level
failures are additionally retried automatically with exponential backoff
(see `tenacity` usage in `agent.py`), but only for tools marked `read_only`.
Tools that change something, like `send_email`, are never retried
automatically, because a call that timed out may still have gone through.

## Setup

You need Python 3.12 or 3.13. The pinned packages don't install on newer versions.

1. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   playwright install chromium
   ```
   If your main Python is newer, install 3.13 next to it and give this project
   its own environment. On Windows:
   ```powershell
   winget install Python.Python.3.13
   # open a new PowerShell window in the project folder, then:
   py -3.13 -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   .venv\Scripts\python -m playwright install chromium
   ```
   Below, use `.venv\Scripts\python` instead of `python`, and
   `.venv\Scripts\python -m uvicorn` instead of `uvicorn`.

2. **Configure environment**
   ```bash
   cp .env.example .env
   # then edit .env and add your OPENAI_API_KEY
   ```
   OpenAI charges for each request. To use the agent for free, see
   [Running it for free](#running-it-for-free).

3. **Google OAuth (for calendar + email tools)**
   - Go to the [Google Cloud Console](https://console.cloud.google.com/), create a project.
   - Enable the **Google Calendar API** and **Gmail API**.
   - Create OAuth 2.0 credentials (type: Desktop app), download as `credentials.json`,
     place it in the project root.
   - The first time you use a calendar/email tool, a browser window will open
     for you to grant consent; after that a `token.json` is cached locally.
     If that sign-in later expires or is revoked, the window opens again. Finish
     signing in, then repeat your request if the agent stopped waiting.
   - Skip this step if you only want the weather/browser tools - just don't
     call the calendar/email tools.

## Running it for free

[Ollama](https://ollama.com/download) runs the model on your own computer, so
there is no API key and no charge. Install it, then download a model that
supports tools (about 4.7 GB; 16 GB of memory recommended):

```bash
ollama pull qwen2.5:7b
```

Put this in `.env` in place of the other `OPENAI_` lines. The key can be any
text, but it can't be empty:

```
OPENAI_BASE_URL=http://localhost:11434/v1
OPENAI_API_KEY=ollama
OPENAI_MODEL=qwen2.5:7b
```

Set Ollama's context length to at least 16k, in its settings or with
`OLLAMA_CONTEXT_LENGTH=16384`. A smaller one can make the model forget parts of
long requests and web pages.

Small models make more mistakes than `gpt-4o`, so read each email before you
approve it and check the events it creates. Without a graphics card, a request
can take a minute or more.

## Running it

Start the tool server (terminal 1):
```bash
uvicorn mcp_server:app
```

While developing, you can add `--reload` to restart it when the code changes. Don't
do that on Windows: it stops the web browsing and search tools from working.

Then, in a second terminal, either interface works against it:

**CLI:**
```bash
python main.py
```

**Web UI:**
```bash
uvicorn web_app:app --port 8001
```
Open http://localhost:8001 - a chat page where each agent reply shows which
tools it called (e.g. `get_weather`, `send_email`) as small chips above the
response, so you can see what the agent actually did, not just what it says.

Either way, try things like:
```
what's the weather in Long Beach today?
check my calendar for tomorrow and email me a summary at me@example.com
look up the top news story about AI agents and summarize it
```

Dates and times use the clock and time zone of the computer running the
servers. If that isn't yours (in a container, for example), set the `TZ`
environment variable for both, e.g. `TZ=America/Los_Angeles`.

Conversation history in the web UI lives in the browser tab's memory - it
resets on page refresh. If you want it to persist across reloads, the
simplest addition is to keep `history` in a server-side dict keyed by a
session id instead of round-tripping it from the client on every request.

## Extending

- **New tool**: write a function in `tools/`, register it in
  `TOOL_REGISTRY` in `mcp_server.py` with a JSON-schema description of its
  arguments. The agent picks it up automatically on next startup. Add
  `"read_only": True` only if calling it twice is harmless. Every other tool
  asks for your approval before each call unless you set
  `"needs_confirmation": False`.
- **Strict MCP protocol**: this project uses a lightweight HTTP
  "discover + call" convention inspired by MCP for simplicity. If you need
  full protocol compliance (stdio/SSE transport, resources, prompts), swap
  `mcp_server.py` for the official [`mcp` Python SDK](https://github.com/modelcontextprotocol/python-sdk)
  and adjust `agent.py`'s `_discover_tools`/`_call_tool` to use an MCP client
  instead of raw HTTP.
- **Different LLM**: `agent.py` only touches OpenAI's chat completions API
  in `_discover_tools`'s caller and `run()` - swap in another provider's
  function-calling API there.

## Tests

The tests check that no email is sent without your approval, and that weather
and search report problems correctly. They use a fake model and fake services,
so they need no accounts and send nothing.

```bash
pip install -r requirements-dev.txt
pytest
```

GitHub also runs them on every pull request and on every push to `main`
(see `.github/workflows/tests.yml`). They don't cover the approval card's
JavaScript in `static/chat.html`.

## Security notes

- Both servers only accept JSON requests addressed to a host name in
  `ALLOWED_HOSTS`, so websites open in your browser can't call them. There is
  no login, so don't expose either port to a network.
- `token.json` and `credentials.json` grant access to your real calendar and
  email - keep them out of version control (already covered by the
  `.gitignore` below) and never commit them.
- `send_email` sends real email, so the agent shows you the exact recipient,
  subject and body and waits for your approval each time. This is enforced in
  `agent.py`, not left to the model. Creating calendar events is not covered;
  remove `"needs_confirmation": False` from `create_event` in `mcp_server.py`
  to be asked about those too.
- The approval step is part of the agent. Another program on your computer
  that calls the tool server directly is not asked.
