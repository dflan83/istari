# Istari MUD Client

A modern, CMUD-inspired MUD client built in Python with **PySide6**, featuring a custom dark-slate terminal UI, ANSI/MXP support, a SQLite-backed automapper with Dijkstra pathfinding, and a hierarchical scripting engine.

---

## Features

### Terminal & Connection Management
* **Custom Frameless UI**: Built-in themes (`Dark Slate` and more), configurable scrollback buffer, command history (`Up`/`Down`), and Telnet password masking (`IAC WILL ECHO`).
* **Profile & Raw Connections**:
  * `#con {mud_name}` — Loads `muds/<mud_name>/mud.cfg`, scopes scripts and map paths to that MUD profile, and connects.
  * `#con {host} {port}` — Connects directly to any host and port.
  * `#con` — Reconnects to the last active session.
  * `#dis` — Cleanly disconnects the active socket thread and restores local echo.
* **Volatile Auto-Login**: Optional `[login]` section in `mud.cfg` stores only your character name and prompt hooks on disk while prompting for your password into volatile RAM at connect time (never written to disk).

### Automapper & Speedwalk (`AutoMapPanel`)
* **SQLite Map Storage (`.dbi`)**: Stores zones, rooms, coordinates (`X, Y, Z`), flags (`NoEnter`, `IsStub`), and directional exits (`ZoneTbl`, `ObjectTbl`, `ExitTbl`).
* **Interactive Map Canvas**:
  * **Follow & Create Modes**: Automatically tracks MXP room updates (`<z>` tags) or maps new rooms and two-way exits as you explore.
  * **Room Editing**: Toggle **Room Edit** to inspect/edit room names, zones, coordinates, flags, and exits, or drag-and-drop rooms with optional grid snapping.
  * **Context Menu**: Right-click any room and select **Set as Location** to sync your current map position.
* **Shortest-Path Routing**:
  * `#walk {room_id | room_name}` (or double-click a room) — Instant CMUD-style speedwalk that jumps your map location to the destination, highlights the route, and dispatches all movement commands.
  * `#safewalk {room_id | room_name}` — MXP-synchronized walk that advances your marker step-by-step as room updates arrive from the server and aborts on movement failure.

### Hierarchical Scripting Engine
All scripts are organized into CMUD-style nested classes (`/` or `|` separators) persisted per MUD profile under `muds/<profile>/`:
* **Classes (`classes.istar`)**:
  * `#class` — List all classes and their active/startup states.
  * `#class {path} [1|0|enable|disable|remove]` — Create, toggle, or set startup behavior for nested classes.
  * `#t+ {class}` / `#t- {class}` — Enable or disable a class tree (parent classes gate child classes).
  * `#unclass {path}` — Remove a class and move its items to `always`.
  * `#delclass {path}` — Delete a class and all items inside it.
  * Built-in keyword protection prevents reserved command names (`alias`, `trigger`, `var`, `class`, etc.) from being created as classes.
* **Aliases (`aliases.istar`)**:
  * `#alias` / `#alias {name}` — List all aliases or inspect a single alias.
  * `#alias {name} {commands} [class] [oneshot]` — Define multi-command aliases separated by `;` with `%0`–`%9` argument substitution, nested alias calls, and runtime `#` command execution.
  * `#unalias {name}` — Remove an alias.
* **Triggers (`triggers.istar`)**:
  * `#trigger` (or `#trig` / `#tr`) — List all triggers.
  * `#trigger {pattern} {commands} [class] [options]` — Match incoming MUD text with CMUD wildcards (`*`, `?`, `%d`, `%n`, `%w`, `%a`, `%s`, `%x`, `~` escape) or regex (`regex`, `case`, `verbatim`, `prompt`, `notrig`, `disable`), capturing `%0`–`%9`.
  * `#temp {pattern} {commands}` — Create a one-shot temporary trigger.
  * `#untrigger {pattern}` — Remove a trigger.
* **Typed Variables (`variables.istar`)**:
  * `#var` / `#var {name}` — List all variables or inspect the active value.
  * `#var {name} {value} [class]` — Store native `int`, `float`, `bool`, `list`, `dict`, or `str` values with deeper-class override precedence.
  * `#unvar {name} [class]` — Delete a variable.
  * `#add {name} {number}` & `#math {name} {expression}` — Numeric increments and safe AST math evaluation.
  * `#additem {list_var} {item}` & `#delitem {list_var} {item}` — List manipulation.
  * **Inline Expansion**: Reference `@var`, `@list[index]`, `@dict[key]`, and read-only system variables (`%room`, `%roomzone`, `%roomid`, `%host`, `%port`, `%profile`) in commands, aliases, and triggers.

---

## Project Structure

```text
istari/
├── src/
│   ├── main.py                  # Main window, terminal UI, connection & profile lifecycle
│   └── classes/
│       ├── alias.py             # AliasManager, brace-aware `;` splitter, aliases.istar
│       ├── ansi.py              # ANSI escape sequence parser & theme color mapping
│       ├── automap.py           # AutoMapPanel, MapCanvas, RoomEditPane, walk/safewalk
│       ├── classes.py           # ClassManager, nested class trees, reserved name validation
│       ├── cleanup.py           # Automatic empty class folder pruning
│       ├── cmdparser.py         # Command dispatcher, `;` batching, variable/alias expansion
│       ├── history.py           # Command input widget with history navigation
│       ├── mapdb.py             # SQLite .dbi map schema & queries
│       ├── mxp.py               # MXP tag & room/exit parser
│       ├── pathfinding.py       # Dijkstra shortest-path router
│       ├── telnet.py            # Background socket thread & Telnet negotiation
│       ├── theme.py             # UI color themes
│       ├── trigger.py           # TriggerManager, wildcard/regex compiler, triggers.istar
│       └── variables.py         # VariableManager, typed JSON persistence, AST math
└── muds/
    └── <profile>/
        ├── mud.cfg              # Host, port, and optional [login] configuration
        ├── classes.istar        # Persisted class states & startup flags
        ├── aliases/             # Per-class aliases.istar files
        ├── triggers/            # Per-class triggers.istar files
        ├── variables/           # Per-class variables.istar files
        └── map/                 # SQLite .dbi map files
```

---

## Getting Started

### 1. Install Dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install PySide6
```

### 2. Configure a MUD Profile
Create `muds/t2t/mud.cfg`:
```ini
[connection]
host = t2tmud.org
port = 9999

[login]
character = YourCharacterName
name_prompt = What is your name:
password_prompt = Password:
```

### 3. Run Istari
```bash
# Launch disconnected (use #con t2t or #con host port inside the client)
python3 src/main.py

# Or connect directly to a profile on startup
python3 src/main.py t2t
```
