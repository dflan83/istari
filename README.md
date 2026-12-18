# Istari MUD Client

A modern, Python-based MUD client inspired by CMUD, featuring a fast scripting engine, SQLite-backed automapper, MXP support, and customizable themes.

---
## Map Updates and Client GUI

![Istari Client Screenshot](assets/screenshots/map_updates_12_17_26.png)
## Help Menu
![Istari Client Screenshot](assets/screenshots/timers_update.png)

## Project Structure

```text
istari/
├── src/
│   ├── main.py              # Application entry point, main window, terminal, status & paperdoll HUD
│   └── classes/
│       ├── alias.py         # Alias manager and aliases.istar persistence
│       ├── ansi.py          # ANSI color parser and raw scrollback buffer handling
│       ├── automap.py       # AutoMapPanel, MapCanvas graphics rendering, and movement queue
│       ├── classes.py       # ClassManager, nested class hierarchy, and active class scoping
│       ├── cleanup.py       # Maintenance utilities and empty class/folder pruning
│       ├── cmdparser.py     # Command parser, control flow (#if/#loop/#forall/#while), and depth context
│       ├── expr.py          # Safe cached AST expression evaluator and built-in functions
│       ├── history.py       # Command input history manager
│       ├── mapdb.py         # SQLite (.dbi) map schema, room/zone queries, and custom styling
│       ├── mxp.py           # MXP tag parser, dynamic gauges, and clickable links/submenus
│       ├── pathfinding.py   # Weighted graph pathfinding and speedwalk engine
│       ├── telnet.py        # Asynchronous Telnet state machine and socket client
│       ├── theme.py         # Light/Dark Theme definitions and high-contrast echo styling
│       ├── trigger.py       # Trigger pattern matching and triggers.istar persistence
│       └── variables.py     # Typed variable store (@var) and variables.istar persistence
├── muds/
│   └── <mud_name>/          # Per-MUD isolated profile directory
│       ├── mud.cfg          # Connection settings, theme choice, and optional auto-login character
│       ├── classes.istar    # Persisted class tree and enabled states
│       ├── aliases.istar    # Class-scoped aliases
│       ├── triggers.istar   # Class-scoped triggers
│       ├── variables.istar  # Class-scoped typed variables
│       ├── timers.istar     # Class-scoped timers (planned)
│       └── <mud_name>.dbi   # SQLite automapper database
├── tests/                   # Pytest unit and integration test suites
└── README.md
```

---

## Features

### Terminal & Output
* **Raw ANSI Ring Buffer:** Scrollback backed by `collections.deque` (`ansi.py`) with full export support via `File -> Save Buffer` or `#savebuffer` (`.ans`, `.txt`, and `.html`).
* **Smart Command Echo & Themes:** Configurable command echo toggle and local `#echo` command that respects password prompts. Includes Light and Dark themes (`theme.py`) with distinct high-contrast `echo` styling.
* **Expandable Multi-Line Script Box:** Single-line input bar with an expandable multi-line editor (double-click toggle button, `Ctrl+Enter` to run, `Esc` to collapse) that shares `#prioritize` class tinting.
* **Command History:** Up/down arrow recall (`history.py`) supporting up to 100 recent commands.
* **MXP Support & Clickable Links:** Parses MXP tags (`mxp.py`) for interactive links and context submenus (e.g., `go <target>`, `look <target>`), with a toggle in Settings to disable link processing when not needed.
* **Status & Paperdoll Panel:** Lower-right HUD pairing dynamic MXP/variable gauges (such as HP and EP) with a translucent armour durability paperdoll.

### Profiles & Connections
* **Per-MUD Profiles:** Profiles stored under `muds/<mud_name>/mud.cfg` isolating map databases, scripts, and settings.
* **Connection Commands:** Quick switching via `#con {mud_name}`, `#con {host} {port}`, `#con`, and `#dis` (`telnet.py`) without leaking background socket threads.
* **Session-Only Auto-Login:** Optional character auto-login configured in `mud.cfg` that prompts for passwords at connect time and holds them strictly in volatile memory.

### Scripting Engine
Istari features a CMUD-style command parser (`cmdparser.py`) with quiet nested execution—interactive top-level commands confirm changes, while scripts, triggers, and loops execute silently unless `#echo` is called.

* **Classes & Targeting (`classes.py`, `cleanup.py`):**
  * `#class {name} {open|close|enable|disable}`, `#t+`, `#t-`, `#unclass`, `#delclass` — Group, toggle, and prune nested script classes (`/` or `|` separators).
  * `#prioritize {class_name}` / `#deprioritize` — Lock newly created script items to a specific class with visual input-bar tinting.
* **Aliases & Triggers (`alias.py`, `trigger.py`):**
  * Braced argument matching (`%1`, `%2`, `%-1`, `%0`) and regex/wildcard trigger patterns persisted to `aliases.istar` and `triggers.istar`.
* **Typed Variables & Collections (`variables.py`):**
  * `#var {name} {value} [class]` / `#unvar {name}` — Native Python `str`, `int`, `float`, `bool`, `list`, and `dict` values persisted in `variables.istar` with `@var` expansion and indexing (`@list[0]`, `@dict[key]`).
  * `#add {var} {amount}` / `#math {var} {expr}` — Numeric and expression-based updates.
  * `#additem {list} {val}` / `#delitem {list} {val}` — List manipulation helpers.
  * Read-only `%` system variables and built-in utility functions (`%random`, string, list, dict, and math helpers).
* **Branching & Loops (`expr.py`, `cmdparser.py`):**
  * `#if {condition} {true_cmds} [{false_cmds}]` — Cached safe AST-evaluated conditional branching.
  * `#loop {start,end} {cmds}` / `#loop {count} {cmds}` — Indexed iteration.
  * `#forall {list_or_dict} {cmds}` — Collection iteration.
  * `#while {condition} {cmds}` — Conditional loops with iteration and recursion safety guards.

### Automapper & Navigation
* **SQLite Map Storage (`mapdb.py`):** Portable `.dbi` per-MUD map databases supporting per-room custom fills, borders, styles, and centered room icons.
* **Hybrid Exit Rendering (`automap.py`):** Standard two-way lines, unlinked exit stubs, and tinted directional arrows for one-way exits.
* **Special Exits:** Map custom commands (`enter`, `climb`, `portal`, etc.) to virtual cardinal directions per room for seamless movement and rendering.
* **Speedwalking (`pathfinding.py`):** Weighted graph pathfinding and fast traversal across mapped zones.

---

## Quick Command Reference

| Command | Description |
| :--- | :--- |
| `#con {mud_name}` | Connect using `muds/<mud_name>/mud.cfg` |
| `#con {host} {port}` | Connect directly to a host and port |
| `#dis` | Disconnect from the active MUD |
| `#echo {text}` | Print local feedback to the terminal |
| `#savebuffer {file}` | Export scrollback buffer (`.ans`, `.txt`, `.html`) |
| `#class {name} {action}` | Manage script classes (`open`, `close`, `enable`, `disable`) |
| `#prioritize {class}` | Route new aliases/triggers/vars to `{class}` |
| `#deprioritize` | Reset new script creation to default scope |
| `#alias {name} {cmds}` | Create or update an alias |
| `#trigger {pat} {cmds}` | Create or update a trigger |
| `#var {name} {val}` | Set a typed variable (`@name`) |
| `#math {var} {expr}` | Evaluate an expression and store in `@var` |
| `#if {cond} {cmds}` | Execute commands conditionally |
| `#loop {range} {cmds}` | Repeat commands over a count or range |
| `#forall {items} {cmds}` | Iterate over a list or dictionary |
| `#while {cond} {cmds}` | Loop while a condition evaluates true |

---

## Roadmap

* [x] Core Telnet/ANSI terminal with `.ans` / `.txt` / `.html` scrollback export
* [x] Per-MUD configuration profiles (`mud.cfg`) and volatile-memory auto-login
* [x] Class-scoped aliases, triggers, and typed variables (`variables.istar`)
* [x] Safe AST expression evaluator (`#math`, `#if`, `#loop`, `#forall`, `#while`) and built-in functions
* [x] Interactive vs. scripted echo depth handling and theme `echo` colors
* [x] Clickable MXP links and context submenus
* [ ] Timers (`timers.istar`) managed via `ClassManager`
* [ ] Alternate room names (`RoomNameTbl`), `ObjectTbl.RoomID`, and CMUD `.dbm` map importer
* [ ] **Spellbook** — Split-pane viewer/editor for classes, aliases, triggers, timers, and variables
* [ ] **Atlas** — Lazy-loaded Zone/Room tree browser
