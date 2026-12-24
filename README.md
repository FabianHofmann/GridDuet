# PyPSA GUI

Edit and optimize a [PyPSA](https://pypsa.org) network together with an AI agent. You use the GUI, the agent uses MCP tools, and both work on the same network at the same time.

This is a prototype. It uses the `v2` branch of PyPSA, pinned to one commit.

![The GUI with schematic, map and results](docs/screenshot.png)

## Start

You need Python 3.12 or later, [uv](https://docs.astral.sh/uv/), Node.js 22 or later, and Linux. macOS should work too, but is not tested. The terminal needs [Claude Code](https://code.claude.com/docs).

```bash
uv sync
npm --prefix frontend ci
npm --prefix frontend run build
uv run pypsa-gui --workspace ~/my-networks
```

The browser opens with an example network of six German cities. The GUI can open and save `.nc` files inside the workspace folder only.

| Option | Meaning |
| --- | --- |
| `file` | Network to open, relative to the workspace |
| `--workspace` | Folder for network files, by default the current one |
| `--port` | Port, by default 8765; 0 picks a free one |
| `--terminal` | Command that the terminal runs |
| `--no-browser` | Do not open the browser |
| `--stop-with-stdin` | Stop when the standard input closes; the desktop app uses it |

## Desktop app

The app is one installer with its own Python, so its users need neither Python nor Node.js. It opens and saves networks in `Documents/PyPSA`, or in `~/PyPSA` if there is no documents folder. To use another folder, pass it when you start the app: `pypsa-gui <folder>`. If the terminal should run Claude Code, install that separately.

Build it on the system you want it for. You also need [Rust and the Tauri system packages](https://v2.tauri.app/start/prerequisites/).

```bash
npm --prefix desktop ci
npm --prefix desktop run build
```

The installer is in `desktop/src-tauri/target/release/bundle`. It is about 450 MB, and 1.4 GB once installed.

| System | State |
| --- | --- |
| Linux | Works, as a `.deb` package |
| macOS | Planned. The build is set up for a `.dmg`, but nobody has built, tested or signed it yet |
| Windows | Does not work, because the terminal needs a Unix system |

## Work with the agent

Open the **Terminal** tab. It starts Claude Code, connected to your network. For example:

> Add a 500 MW wind farm in Bremen, connect it to Hamburg and Hannover, and optimize.

Every change appears in the GUI at once. The log shows who did what and when.

To use an agent outside the GUI, copy the `claude --mcp-config …` command that `pypsa-gui` prints at its start. The file it names is valid until you stop `pypsa-gui`.

## Security

The server listens on `127.0.0.1` only. It checks the host name, the `Origin` header and a token for every request, and for both WebSockets. You and the agent have different tokens. The agent's token cannot grant confirmations.

> [!WARNING]
> **The terminal can do more than the GUI.** Claude Code runs there with the rights of your user account. It can run commands and change files outside the workspace. The confirmations in the GUI cover the MCP tools only. A shell command such as `rm network.nc` does not pass through them.

Claude Code asks before it runs commands, unless your own settings allow them. The PyPSA tools run without a question, because the GUI already asks before it deletes or overwrites.

**To leave the agent only the PyPSA tools**, start with:

```bash
uv run pypsa-gui --terminal 'claude --mcp-config {mcp} --strict-mcp-config --tools "" --allowedTools mcp__pypsa'
```

- `--tools ""` removes the built-in tools, such as the shell and file access.
- `--strict-mcp-config` ignores your other MCP servers.

**To let it read files but not change them**, use `--tools "Read"` instead.

**To be asked before each PyPSA change**, leave out `--allowedTools mcp__pypsa`.

The desktop app has no `--terminal` option yet. It always starts Claude Code with the default permissions.

These options restrict Claude Code, not the terminal: hooks in your Claude Code settings still run. For a hard limit, run `pypsa-gui` in a container or as a separate user.

## How it works

```
GUI ── POST /api/actions/{name} ──┐
                                  ├── registry ── session (network, selection, undo, log)
Agent ── /mcp ────────────────────┘                  │
GUI ◄──────────── /ws/events: every change ──────────┘
```

Each function exists once, in `actions.py`. The HTTP route and the MCP tool both come from it. To add one, write an action:

```python
@action(summary=lambda s, factor: f"Scale loads by {factor}", edits_network=True)
def scale_loads(s: Session, factor: float) -> Json:
    """Multiply all constant loads by a factor."""
    s.network.loads.p_set *= factor
    return {"factor": factor}
```

The agent can use it at once, with undo and a log entry. A button in the GUI calls `act("scale_loads", { factor: 1.1 })`.

| File in `src/pypsa_gui` | Content |
| --- | --- |
| `actions.py` | All actions |
| `registry.py` | Checks, confirms, runs and logs an action |
| `session.py` | The shared state and the optimization process |
| `grid.py` | Reads and changes the PyPSA network |
| `mcp.py`, `server.py` | The two ways in |
| `security.py`, `terminal.py`, `cli.py` | Access checks, terminal, start |

The desktop app in `desktop` adds no functions. It starts the Python server on a free port, shows its page in a window, and stops it at the end. The page gets no access to Tauri commands.

## Develop

```bash
uv run playwright install chromium
uv run pytest
uv run ruff check . && uv run mypy
```

The browser tests need the built frontend. `uv run pytest -m "not e2e"` skips them. Set `CHROMIUM_PATH` to use a Chromium you already have.

For a frontend that reloads as you edit:

```bash
uv run pypsa-gui --no-browser --dev-origin http://127.0.0.1:5173
npm --prefix frontend run dev
```

Then open the printed address with port 5173 instead of 8765.

Use the browser for daily work. To check the desktop window without building an installer, run `npm --prefix desktop run dev` with a built frontend. It uses the Python of this repository.

## Limits

- Buses, lines, generators, loads and stores can be edited. Other components of a network are kept and optimized, but not shown.
- Networks with scenarios or investment periods cannot be opened.
- Undo goes back 50 steps. There is no redo.
- A running optimization cannot be cancelled.
- The log ends when the server stops.
- Reloading the page ends the terminal session.
- The map background comes from [OpenFreeMap](https://openfreemap.org) and needs internet. Without it, the background is plain.
