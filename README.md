[around_rivendell.webm](https://github.com/user-attachments/assets/ef04f295-dcee-4efe-a0b9-b92e1c84e584)
# Istari MUD Client

A modern, Python-based MUD client inspired by CMUD, featuring a fast scripting engine, SQLite-backed automapper, `rustworkx` pathfinding, MXP support, and customizable themes.
---
## Help Menu

![Istari Client Screenshot](assets/screenshots/help_menu.png)

## Paths 

![Istari Client Screenshot](assets/screenshots/paths.png)

## Map Updates and Client GUI

![Istari Client Screenshot](assets/screenshots/map_updates_12_17_26.png)

## Installation & Usage

### Prerequisites
* **Python 3.10+**
* **PySide6** (Qt 6 GUI framework)
* **rustworkx** (optional, recommended for fast Dijkstra pathfinding; falls back to `heapq` if omitted)

### Setup
1. **Clone the repository and create a virtual environment:**
   ```bash
   git clone https://github.com/dflan83/istari.git
   cd istari
   python3 -m venv .venv
   ```

2. **Activate the virtual environment:**
   * **Linux / macOS:**
     ```bash
     source .venv/bin/activate
     ```
   * **Windows (Git Bash / MINGW64):**
     ```bash
     source .venv/Scripts/activate
     ```

3. **Install dependencies:**
   ```bash
   python -m pip install PySide6 rustworkx
   ```

### Running Istari
* **Launch directly into a saved MUD profile (`muds/<mud_name>/mud.cfg`):**
  ```bash
  python3 src/main.py t2t
  ```
* **Connect directly to a host and port:**
  ```bash
  python3 src/main.py t2tmud.org 9999
  ```
* **Open disconnected and connect from the command line (`#con {mud_name}`):**
  ```bash
  python3 src/main.py
  ```


## Project Structure

```text
istari/
├── src/
│   ├── main.py              # Application entry point, main window, terminal, and clickable help rendering
│   └── classes/
│       ├── alias.py         # Alias manager and aliases.istar persistence
│       ├── ansi.py          # ANSI color parser and theme-aware SGR formatting
│       ├── app_icon.py      # Application window/taskbar icon helper
│       ├── automap.py       # AutoMapPanel controller, MXP room sync, #find, and room/zone script bindings
│       ├── classes.py       # ClassManager, nested class hierarchy, and active class scoping
│       ├── cleanup.py       # Maintenance utilities and empty class/folder pruning
│       ├── cmdparser.py     # Command parser, #read loader, control flow (#if/#switch/#loop/#forall/#while), and depth context
│       ├── expr.py          # Safe cached AST expression evaluator, type-safe value keys, and built-in functions
│       ├── help_registry.py # Self-documenting command/variable registry and clickable #help formatter
│       ├── history.py       # Command input history manager
│       ├── map_canvas.py    # QGraphicsScene/View map canvas, vertical +/- badges, one-way arrows, and highlights
│       ├── map_commands.py  # Map CLI commands (#teleport, #link, #roomid, #roomcolor, #roomscript, #zonescript, etc.)
│       ├── map_constants.py # Canonical directions, reverse mappings, step deltas, and map constants
│       ├── map_movement.py  # Optimistic client-driven movement, #ok/#nodir/#nomap rollback, and speedwalk engine
│       ├── map_widgets.py   # MapOptionsDialog, ModeToggle, and RoomEditPane inspector
│       ├── mapdb.py         # SQLite (.dbi) map schema, RoomNameTbl, script class bindings, and queries
│       ├── mxp.py           # MXP tag parser and clickable links/submenus
│       ├── pathfinding.py   # Cached rustworkx DiGraph Dijkstra pathfinder (with heapq fallback)
│       ├── paths.py         # TinTin++-style active path recorder, speedwalk zip/unzip, and runner (#path)
│       ├── telnet.py        # Asynchronous Telnet state machine and socket client
│       ├── theme.py         # Light/Dark Theme definitions and high-contrast echo styling
│       ├── timers.py        # Monotonic QTimer scheduler and timers.istar persistence
│       ├── trigger.py       # Trigger pattern matching (#trigger, #oneshot, #temp) and triggers.istar persistence
│       └── variables.py     # Typed variable store (@var) and variables.istar persistence
├── utilities/
│   └── cmud_conversion/     # Offline map migration tools (import_cmud_dbm.py and zone compactor)
├── muds/
│   └── <mud_name>/          # Per-MUD isolated profile directory
│       ├── mud.cfg          # Connection settings, theme choice, and optional auto-login character
│       ├── classes.istar    # Persisted class tree and enabled states
│       ├── scripts/         # External script files imported via #read
│       ├── aliases/         # Class-scoped aliases.istar files
│       ├── triggers/        # Class-scoped triggers.istar files
│       ├── variables/       # Class-scoped variables.istar files
│       ├── timers/          # Class-scoped timers.istar files
│       └── map/             # SQLite (.dbi) automapper database
├── tests/                   # Pytest unit and integration test suites
└── README.md
```

---
## Features

### Terminal, Help & Output
* **Clickable In-Terminal Help (`help_registry.py`):** Two-tier `#help` and `#help {topic}` command documentation (also accessible via `☰ -> Command Help`) with clickable command and `Related:` links that work even when MXP links are disabled.
* **Terminal Controls & Themes:** `#clear` to wipe the scrollback buffer, `#exit` for clean session shutdown, local `#echo`, and Light/Dark themes (`theme.py`) with high-contrast `echo` styling.
* **Command History:** Up/down arrow recall (`history.py`) supporting up to 100 recent commands while skipping password prompts.
* **MXP Support & Clickable Links:** Parses MXP tags (`mxp.py`) for interactive links and context submenus (e.g., `go <target>`, `look <target>`), with a toggle in `Options...`.

### Profiles & Connections
* **Per-MUD Profiles:** Profiles stored under `muds/<mud_name>/mud.cfg` isolating map databases, scripts (`scripts/`, `aliases/`, `triggers/`, `variables/`, `timers/`), and settings.
* **Connection Commands:** Quick switching via `#con {mud_name}`, `#con {host} {port}`, `#con`, and `#dis` (`telnet.py`) without leaking background socket threads.
* **Session-Only Auto-Login:** Optional character auto-login configured in `mud.cfg` that prompts for passwords at connect time and holds them strictly in volatile memory.

### Scripting Engine
Istari features a CMUD-style command parser (`cmdparser.py`) with quiet nested execution—interactive top-level commands confirm changes, while `#read` imports, scripts, triggers, timers, and loops execute silently unless `#echo` is called.

* **External Script Import (`cmdparser.py`):**
  * `#read {filename}` — One-time brace-aware script file loader supporting multi-line braced blocks and `//` or `#nop` comments, resolving relative paths against `muds/<mud_name>/scripts/`, the profile directory, or the current working directory.
* **Classes & Map Bindings (`classes.py`, `map_commands.py`, `cleanup.py`):**
  * `#class {path} [1|0|enable|disable|remove]`, `#t+`, `#t-`, `#unclass`, `#delclass` — Group, toggle, and prune nested script classes (`/` or `|` separators).
  * `#roomscript {class_path | clear}` & `#zonescript {class_path | clear}` — Bind script classes directly to rooms or zones so they auto-enable on entry and auto-disable on exit.
* **Aliases, Triggers & Timers (`alias.py`, `trigger.py`, `timers.py`):**
  * `#alias` / `#unalias` — Braced argument matching (`%1`..`%9`, `%0`) and one-shot aliases persisted to `aliases.istar`.
  * `#trigger` / `#oneshot` / `#temp` / `#untrigger` — Wildcard (`*`, `?`, `%d`, `%n`, `%w`, `%a`, `%s`, `%x`) and regex pattern triggers with `case`, `verbatim`, `regex`, `prompt`, `notrig`, `disable`, and `oneshot` options. `#oneshot` creates persisted class-scoped one-shot triggers in `triggers.istar`, while `#temp` creates ephemeral global one-shot triggers.
  * `#timer` / `#untimer` / `#tickon` / `#tickoff` — Monotonic multi-timer scheduler (0.1s minimum interval, up to 200 timers) accepting either `{cmd} {seconds}` or `{seconds} {cmd}` order, `pause`, `resume`, `reset`, one-shot mode, and `timers.istar` persistence.
* **Typed Variables & Collections (`variables.py`):**
  * `#var {name} {value} [class]` / `#unvar {name}` — Native Python `str`, `int`, `float`, `bool`, `list`, and `dict` values persisted in `variables.istar` with `@var` expansion and indexing (`@list[0]`, `@dict[key]`).
  * `#add {var} {amount}` / `#math {var} {expr}` — Numeric and expression-based updates (including subscript targets like `@dict[key]`).
  * `#additem {list} {val}` / `#delitem {list} {val}` — List manipulation helpers.
  * Read-only `%` system, path, and map variables (`%roomnum`, `%roomid`, `%roomname`, `%roomzone`, `%roomscript`, `%zonescript`, `%roomexits`, `%roomcoords`, `%roomcost`, `%roomnote`, `%roomtype`, `%roomalign`, `%pathpos`, `%pathsize`, `%walking`, `%host`, `%port`, `%profile`) and map functions (`%roomfind()`, `%pathlen()`).
* **Branching & Loops (`expr.py`, `cmdparser.py`):**
  * `#if {condition} {true_cmds} [{false_cmds}]` — Cached safe AST-evaluated conditional branching.
  * `#switch {expr} {#case {val} {cmds}; ... [#default {cmds}]}` — Multi-branch routing with cached O(1) type-safe literal lookup (`bool` isolated from `int`) and dynamic expression fallback.
  * `#loop {start} {end} {cmds}` — Inclusive indexed iteration (`%i`).
  * `#forall {list_or_dict} {cmds}` — Collection iteration (`%i`).
  * `#while {condition} {cmds}` — Conditional loops with iteration and recursion safety guards.

### Automapper & Navigation
* **SQLite Map Storage (`mapdb.py`):** Portable `.dbi` per-MUD map databases with `ObjectTbl.RoomID`, `RoomNameTbl` alternate room names, room/zone script class bindings, room/exit traversal costs, flags (`noenter`, `stub`), and per-room fill/border color overrides (`#roomcolor`, `#roomborder`).
* **Interactive Map Canvas & Room Editor (`map_canvas.py`, `map_widgets.py`):** Follow/Create modes, grid snap, Z-level tracking, vertical exit badges (`+` for `up`, `-` for `down`), one-way directional exit arrows, click-to-edit room inspector, and path highlighting.
* **Optimistic Client-Driven Movement (`map_movement.py`):** CMUD-style instant position prediction and fast canvas marker updates on movement commands, with automatic rollback (`#nodir`, `#nomap`), manual confirmation (`#ok`), server-forced movement sync (`#move`), unique room sync (`#find`), and MXP verification.
* **Recorded Paths & Speedwalks (`paths.py`):** TinTin++-style `#path` recorder and runner (`create`, `stop`, `show`, `insert`, `delete`, `save`, `load`, `run`, `walk`, `zip`, `unzip`, `clear`) backed by JSON list variables and `%pathpos` / `%pathsize` cursor tracking.
* **Map & Link Commands (`map_commands.py`):** `#teleport` (default `tel` alias), `#find`, `#link` (including floating stubs, `{both}`, and virtual cardinal mappings like `{n:enter}`), `#unlink`, `#delroom`, `#roomid` / `#unroomid`, `#roomcolor` / `#unroomcolor`, `#roomborder` / `#unroomborder`, `#roomscript`, `#zonescript`, `#roomzone`, `#roomname`, `#roomflag`, `#roomcost`, `#roomnote`, `#roomtype`, `#roomalign`, and `#exitcost`.
* **`rustworkx` Pathfinding & Paced Walking (`pathfinding.py`, `map_movement.py`):** Revision-cached `rustworkx.PyDiGraph` Dijkstra routing (with automatic `heapq` fallback), supporting `#walk`, `#safewalk`, paced `#slowwalk`, and `#stop`.
* **CMUD Conversion Utilities (`utilities/cmud_conversion/`):** Offline tools to convert CMUD `.dbm` databases to Istari `.dbi` maps and compact zone coordinates.

---
## Quick Command Reference

| Command | Description |
| :--- | :--- |
| `#con [mud_name \| host port]` | Connect via profile, host/port, or reconnect active session |
| `#dis` | Disconnect from the active MUD |
| `#help [topic]` | Show clickable command/variable index or detailed topic help |
| `#read {filename}` | Load and execute Istari script commands from a file |
| `#echo {text}` | Print local feedback to the terminal |
| `#clear` | Clear the terminal output buffer |
| `#exit` | Disconnect and close Istari |
| `#class {path} [action]` | Manage nested script classes (`1`, `0`, `enable`, `disable`, `remove`) |
| `#t+ {class}` / `#t- {class}` | Enable or disable a script class |
| `#roomscript [class \| clear]` | Bind a script class to auto-toggle when entering/leaving the current room |
| `#zonescript [class \| clear]` | Bind a script class to auto-toggle when entering/leaving the current zone |
| `#alias {name} {cmds}` | Create or update an alias |
| `#trigger {pat} {cmds}` | Create or update a trigger (`#oneshot` persisted, `#temp` ephemeral) |
| `#timer {name} {cmds} {sec}` | Schedule a repeating/one-shot timer (`pause`, `resume`, `reset`) |
| `#tickoff` / `#tickon` | Globally pause or resume all timers |
| `#var {name} {val}` | Set a typed variable (`@name`) |
| `#math {var} {expr}` | Evaluate an expression and store in `@var` (supports `dict[key]` / `list[i]`) |
| `#if {cond} {cmds}` | Execute commands conditionally |
| `#switch {expr} {#case ...}` | Branch execution by matching an expression against `#case` / `#default` |
| `#loop {start} {end} {cmds}` | Repeat commands over an integer range (`%i`) |
| `#forall {items} {cmds}` | Iterate over a list, dict, or string (`%i`) |
| `#while {cond} {cmds}` | Loop while a condition evaluates true |
| `#walk` / `#safewalk` / `#slowwalk` | Pathfind and burst or paced speedwalk to a room ID, tag, or name |
| `#stop` | Cancel an active speedwalk or queued walk |
| `#ok` / `#nodir` / `#nomap` / `#move` | Confirm pending moves, roll back failed steps, or sync forced moves |
| `#find` | Refresh MXP room name and snap to a unique matching room in the map |
| `#path {subcommand}` | Record, edit, save/load (`@var`), zip/unzip, step, or run paths |
| `#teleport {target}` | Sync active map position without sending MUD commands |
| `#link {dir[:cmd]} {id}` | Link an exit (supports `[both]` and virtual cardinal commands) |
| `#roomcolor` / `#roomborder` | Customize current room fill or border color (`#unroomcolor` / `#unroomborder` to clear) |

---

## Roadmap

* [x] Core Telnet/ANSI terminal with `#clear`, `#exit`, and theme-aware styling
* [x] Per-MUD configuration profiles (`mud.cfg`) and volatile-memory auto-login
* [x] Class-scoped aliases, triggers (`#oneshot` & `#temp`), typed variables (`variables.istar`), and timers (`timers.istar`)
* [x] Safe AST expression evaluator (`#math`, `#if`, `#switch`/`#case`, `#loop`, `#forall`, `#while`) and `#read` script file importer
* [x] Clickable MXP links/submenus and clickable `#help` command registry
* [x] Modular automapper with `RoomNameTbl`, `ObjectTbl.RoomID`, `#roomscript`/`#zonescript`, `#find`, `#link`, `#teleport`, per-room colors, vertical `+`/`-` indicators, one-way exit arrows, and `rustworkx` cached pathfinding
* [x] Optimistic client-driven movement with `#ok`/`#nodir`/`#nomap` rollback and `#walk`/`#safewalk`/`#slowwalk` (`#stop`)
* [x] TinTin++-style `#path` recorder/runner with `@var` persistence and `%pathpos` / `%pathsize` / `%walking` variables
* [x] Offline CMUD `.dbm` map importer and zone compactor (`utilities/cmud_conversion/`)
* [ ] `#link` `{new}` / `{new:Zone Name}` fog-of-war stub spawning and Offline Automapper Stub Mode
* [ ] `#prioritize` / `#deprioritize`, expandable multi-line script box, and raw ANSI `#savebuffer` export
* [ ] **Spellbook** — Split-pane viewer/editor for classes, aliases, triggers, timers, and variables
* [ ] **Atlas** — Lazy-loaded Zone/Room tree browser
* [ ] Lower-right status & armour durability paperdoll HUD

