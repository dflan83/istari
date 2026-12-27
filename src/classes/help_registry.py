from __future__ import annotations
from dataclasses import dataclass
from src.classes.classes import parse_args


@dataclass(frozen=True)
class HelpEntry:
    name: str
    category: str
    syntax: str
    summary: str
    details: str
    aliases: tuple[str, ...] = ()
    related: tuple[str, ...] = ()


@dataclass(frozen=True)
class HelpLink:
    start: int
    end: int
    command: str
    hint: str


HELP_ENTRIES: tuple[HelpEntry, ...] = (
    # --- Connection & System ---
    HelpEntry(
        name="clear",
        category="System",
        syntax="#clear",
        summary="Clear all text from the terminal output window.",
        details="Wipes the visible terminal scrollback buffer in the main output pane.",
        related=("echo", "help"),
    ),
    HelpEntry(
        name="con",
        category="Connection",
        syntax="#con [mud_name | host port]",
        summary="Connect using the active profile, a named MUD profile, or host/port.",
        details=(
            "Connects to a MUD server.\n"
            "  #con               Reconnect using current host and port.\n"
            "  #con {mud_name}    Load muds/<mud_name>/mud.cfg and connect.\n"
            "  #con {host} {port} Connect directly to a host and port."
        ),
        related=("dis",),
    ),
    HelpEntry(
        name="dis",
        category="Connection",
        syntax="#dis",
        summary="Disconnect from the current MUD session.",
        details="Closes the active socket thread and resets login state.",
        related=("con",),
    ),
    HelpEntry(
        name="echo",
        category="System",
        syntax="#echo {text}",
        summary="Print a local message to the terminal without sending to the MUD.",
        details=(
            "Displays local text in the output pane. Variables (@var / %sys) are\n"
            "expanded before printing.\n"
            "Example: #echo {Current room: %roomname (#%roomnum)}"
        ),
        related=("if", "var"),
    ),
    HelpEntry(
        name="exit",
        category="System",
        syntax="#exit",
        summary="Disconnect and close the Istari client window.",
        details="Cleanly closes any active MUD connection and exits the application.",
        related=("dis", "clear"),
    ),
    HelpEntry(
        name="help",
        category="System",
        syntax="#help [topic]",
        summary="Show categorized command/variable help or details for a specific topic.",
        details=(
            "Lists all commands and % variables by category, or shows full syntax\n"
            "and examples for a specific topic (leading # or % is optional).\n"
            "Examples: #help  |  #help link  |  #help %roomfind"
        ),
    ),
    HelpEntry(
        name="read",
        category="Scripting",
        syntax="#read {filename}",
        summary="Load and execute Istari script commands from a local file.",
        details=(
            "Reads a script file once, ignoring blank lines and // or #nop comments,\n"
            "and executes every command (supporting multi-line braced blocks).\n"
            "Resolves relative paths against the active MUD's scripts/ folder, the\n"
            "MUD profile directory, or the current working folder.\n"
            "Examples:\n"
            "  #read {dale.istar}\n"
            "  #read {combat.txt}"
        ),
        related=("class", "alias", "trigger", "var", "timer"),
    ), 
    # --- Scripting: Aliases, Triggers & Classes ---
    HelpEntry(
        name="alias",
        category="Scripting",
        syntax="#alias [{name} [{command}] [class] [oneshot]]",
        summary="List, inspect, or define a command alias.",
        details=(
            "Expands a command shortcut into one or more ';' separated commands.\n"
            "Use %1..%9 for positional arguments and %0 for all arguments.\n"
            "  #alias                         List all defined aliases.\n"
            "  #alias {name}                  Show definition for {name}.\n"
            "  #alias {k} {kill %1} {combat}  Define persistent alias in 'combat'.\n"
            "  #alias {tmp} {look} {always} {1} Define a one-shot alias."
        ),
        related=("unalias", "class"),
    ),
    HelpEntry(
        name="unalias",
        category="Scripting",
        syntax="#unalias {name}",
        summary="Remove an existing alias.",
        details="Deletes the named alias from memory and its .istar file.",
        related=("alias",),
    ),
    HelpEntry(
        name="timer",
        category="Scripting",
        syntax="#timer [{name} [{command} {seconds} | {seconds} {command}] [class] [oneshot]]  |  #timer {name} {pause|resume|reset}",
        summary="List, inspect, create, or control a repeating or one-shot timer.",
        details=(
            "Runs {command} every {seconds} (supports decimals down to 0.1s; up to 200 timers).\n"
            "Accepts either {command} {seconds} or {seconds} {command}, and [class]/[oneshot]\n"
            "in either trailing slot. Persists in timers.istar unless marked oneshot.\n"
            "  #timer                                 List all timers and remaining time.\n"
            "  #timer {name}                          Inspect timer {name}.\n"
            "  #timer {name} {pause|resume|reset}     Pause, resume, or reset a timer.\n"
            "  #timer {keepalive} {look} {60}         Run 'look' every 60 seconds.\n"
            "  #timer {heal} {cast cure} {2.5} {combat} Schedule in 'combat' class.\n"
            "  #timer {warn} {10} {#echo {Ready!}} {oneshot} {combat} One-shot timer."
        ),
        related=("untimer", "tickoff", "tickon", "alias", "class"),
    ),
    HelpEntry(
        name="untimer",
        category="Scripting",
        syntax="#untimer {name}",
        summary="Stop and remove an existing timer.",
        details="Cancels the named timer and removes it from timers.istar.",
        related=("timer", "class"),
    ),
    HelpEntry(
        name="tickoff",
        category="Scripting",
        syntax="#tickoff",
        summary="Globally pause all active timers without resetting their countdowns.",
        details="Freezes all timers in place until #tickon is issued.",
        related=("tickon", "timer", "untimer"),
    ),
    HelpEntry(
        name="tickon",
        category="Scripting",
        syntax="#tickon",
        summary="Resume all timers after a global #tickoff pause.",
        details="Resumes every enabled timer from its remaining countdown.",
        related=("tickoff", "timer", "untimer"),
    ),
    HelpEntry(
        name="trigger",
        category="Scripting",
        syntax="#trigger [{pattern} {command} [class] [options]]",
        summary="List or create a pattern trigger on incoming MUD text.",
        details=(
            "Matches incoming lines against a CMUD wildcard or regex pattern.\n"
            "Wildcards: * (any), ? (char), %d (digits), %n (signed int), %w (letters),\n"
            "           %a (alnum), %s (spaces), %x (non-space), ~ (escape).\n"
            "Captures:  %0 (full match), %1..%9 (parenthesized capture groups).\n"
            "Options:   case | verbatim | regex | prompt | notrig | disable | oneshot"
        ),
        aliases=("trig", "tr"),
        related=("oneshot", "temp", "untrigger", "class"),
    ),
    HelpEntry(
        name="oneshot",
        category="Scripting",
        syntax="#oneshot {pattern} {command} [class] [options]",
        summary="Create a persisted class-scoped trigger that deletes itself after firing once.",
        details=(
            "Defines a one-shot trigger inside [class] (default 'always') and saves it\n"
            "to triggers.istar. Respects class toggles (#t+/#t-). Once matched, it fires\n"
            "and removes itself from both memory and disk.\n"
            "  #oneshot {You feel hungry.} {eat bread} {survival}\n"
            "  #oneshot {^Welcome back!} {look} {always} {case}"
        ),
        related=("trigger", "temp", "untrigger", "class"),
    ),
    HelpEntry(
        name="temp",
        category="Scripting",
        syntax="#temp {pattern} {command} [options]",
        summary="Create a temporary global one-shot trigger (never saved to disk).",
        details=(
            "Creates an ephemeral one-shot trigger in 'always' that disappears after\n"
            "firing once or when the client closes. Use #oneshot for class-scoped or\n"
            "persisted one-shot triggers."
        ),
        related=("oneshot", "trigger", "untrigger"),
    ),
    HelpEntry(
        name="untrigger",
        category="Scripting",
        syntax="#untrigger {pattern}",
        summary="Remove a trigger matching the exact pattern string.",
        details="Removes the first trigger matching {pattern} and updates disk storage.",
        aliases=("untrig",),
        related=("trigger", "oneshot", "temp"),
    ),
    HelpEntry(
        name="class",
        category="Scripting",
        syntax="#class [{path} [1|0|enable|disable|remove]]",
        summary="List, create, toggle, or set startup state for nested script classes.",
        details=(
            "Classes organize aliases, triggers, and variables into hierarchical\n"
            "folders (using '/' or '|' separators). Disabling a parent blocks children.\n"
            "  #class                     List all classes and their active state.\n"
            "  #class {zone/riv} 1        Enable 'zone/riv'.\n"
            "  #class {combat} {disable}  Disable on startup."
        ),
        related=("t+", "t-", "unclass", "delclass"),
    ),
    HelpEntry(
        name="t+",
        category="Scripting",
        syntax="#t+ {class}",
        summary="Enable an existing script class.",
        details="Enables {class} immediately and persists its state in classes.istar.",
        related=("t-", "class"),
    ),
    HelpEntry(
        name="t-",
        category="Scripting",
        syntax="#t- {class}",
        summary="Disable an existing script class.",
        details="Disables {class} (and blocks any nested child classes).",
        related=("t+", "class"),
    ),
    HelpEntry(
        name="unclass",
        category="Scripting",
        syntax="#unclass {path}",
        summary="Remove a class folder and move its items into 'always'.",
        details="Deletes {path} and sub-classes while preserving their items under 'always'.",
        related=("delclass", "class"),
    ),
    HelpEntry(
        name="delclass",
        category="Scripting",
        syntax="#delclass {path}",
        summary="Delete a class folder and all aliases, triggers, and variables inside it.",
        details="Permanently deletes {path}, sub-classes, and all contained script items.",
        related=("unclass", "class"),
    ),
    # --- Variables & Control Flow ---
    # --- Variables & Control Flow ---
    HelpEntry(
        name="var",
        category="Variables & Logic",
        syntax="#var [{name} [{value}] [class]]",
        summary="List, inspect, or assign typed variables (@var).",
        details=(
            "Parses values into int, float, bool, JSON list/dict, or string.\n"
            "Reference values anywhere with @name (or @list[0], @dict[key]).\n"
            "  #var                          List all variables and types.\n"
            "  #var {target} {goblin}        Set @target to 'goblin'.\n"
            "  #var {bags} {[\"pack\",\"sack\"]} Set a list variable."
        ),
        related=("unvar", "add", "math", "additem", "delitem"),
    ),
    HelpEntry(
        name="unvar",
        category="Variables & Logic",
        syntax="#unvar {name} [class]",
        summary="Delete a variable.",
        details="Removes @name from the active (or specified) class.",
        related=("var",),
    ),
    HelpEntry(
        name="add",
        category="Variables & Logic",
        syntax="#add {name} {number}",
        summary="Add a numeric delta to a variable (defaults to 0 if undefined).",
        details="Increments or decrements a numeric @var in place.",
        related=("var", "math"),
    ),
    HelpEntry(
        name="math",
        category="Variables & Logic",
        syntax="#math {name | name[key]} {expression}",
        summary="Evaluate an expression and store the result in @name (or a list/dict element).",
        details=(
            "Supports +, -, *, /, //, %, **, parentheses, @vars, and % functions.\n"
            "Also supports updating dict keys or list indices directly.\n"
            "Examples:\n"
            "  #math {dist} {%pathlen(riv) + 2}\n"
            "  #math {kills[\"orc\"]} {@kills[\"orc\"] + 1}"
        ),
        related=("var", "add", "if", "switch"),
    ),
    HelpEntry(
        name="additem",
        category="Variables & Logic",
        syntax="#additem {list_var} {item}",
        summary="Append a typed item to a list variable (creates list if undefined).",
        details="Appends {item} to @list_var and saves it to variables.istar.",
        related=("delitem", "var", "forall"),
    ),
    HelpEntry(
        name="delitem",
        category="Variables & Logic",
        syntax="#delitem {list_var} {item}",
        summary="Remove the first matching item from a list variable.",
        details="Removes {item} from @list_var.",
        related=("additem", "var"),
    ),
    HelpEntry(
        name="if",
        category="Variables & Logic",
        syntax="#if {condition} {then_commands} [{else_commands}]",
        summary="Conditionally execute commands based on a boolean expression.",
        details=(
            "Evaluates {condition} using @vars, %sys vars, comparisons, and boolean\n"
            "operators (and, or, not, in).\n"
            "Example: #if {%roomzone == \"Rivendell\"} {#echo {Safe!}} {look}"
        ),
        related=("switch", "while", "loop", "forall", "math"),
    ),
    HelpEntry(
        name="switch",
        category="Variables & Logic",
        syntax="#switch {expression} {#case {val} {commands}; ... [#default {commands}]}",
        summary="Branch execution by matching an expression against #case values.",
        details=(
            "Evaluates {expression} once and runs the first matching #case block\n"
            "(or #default if none match). Constant literals (numbers, true/false,\n"
            "none, quoted strings, and bare words) use cached O(1) lookup, while\n"
            "cases with @vars, %sysvars, or %funcs evaluate dynamically.\n"
            "Comparisons are type-safe so booleans (true/false) never collide with\n"
            "integers (1/0).\n"
            "Examples:\n"
            "  #switch {@profession} {\n"
            "    #case {archer} {wield bow};\n"
            "    #case {rogue} {wield dagger};\n"
            "    #default {wield sword}\n"
            "  }\n"
            "  #switch {@is_poisoned} {#case {true} {drink antidote}; #default {#echo Ready}}"
        ),
        aliases=("case", "default"),
        related=("if", "while", "loop", "forall", "math"),
    ),
    HelpEntry(
        name="loop",
        category="Variables & Logic",
        syntax="#loop {start} {end} {commands}",
        summary="Repeat commands across an inclusive integer range using %i.",
        details=(
            "Iterates from {start} to {end} (ascending or descending, max 1000).\n"
            "Substitutes %i with the current loop index on each iteration.\n"
            "Example: #loop {1} {3} {get %i.coin corpse}"
        ),
        related=("forall", "while", "if"),
    ),
    HelpEntry(
        name="forall",
        category="Variables & Logic",
        syntax="#forall {list_or_dict_expr} {commands}",
        summary="Iterate over each item in a list, dict (keys), or string using %i.",
        details=(
            "Evaluates {list_or_dict_expr} and runs {commands} with %i set to each element.\n"
            "Example: #forall {@targets} {kill %i}"
        ),
        related=("loop", "while", "additem"),
    ),
    HelpEntry(
        name="while",
        category="Variables & Logic",
        syntax="#while {condition} {commands}",
        summary="Repeat commands while {condition} evaluates to true (max 1000 iterations).",
        details="Re-evaluates {condition} before each iteration.",
        related=("if", "switch", "loop", "forall"),
    ),

    # --- Navigation & Automapper ---
    HelpEntry(
        name="walk",
        category="Navigation",
        syntax="#walk {room_id | room_tag | room_name}",
        summary="Pathfind and burst-speedwalk immediately to a target room.",
        details=(
            "Computes the shortest walk-only path in the active map, snaps the\n"
            "player marker to the destination, and sends all movement commands."
        ),
        related=("safewalk", "slowwalk", "stop", "teleport", "%pathlen", "%roomfind"),
    ),
    HelpEntry(
        name="safewalk",
        category="Navigation",
        syntax="#safewalk {room_id | room_tag | room_name}",
        summary="Paced speedwalk (~50ms/step) that halts on blocked exits or #nodir.",
        details=(
            "Computes the shortest path and steps briskly (~50ms per room) while\n"
            "halting immediately if a move is blocked or #nodir / #nomap fires."
        ),
        related=("walk", "slowwalk", "stop", "nodir", "nomap"),
    ),
    HelpEntry(
        name="slowwalk",
        category="Navigation",
        syntax="#slowwalk {room_id | room_tag | room_name}",
        summary="Slower paced speedwalk (~120ms/step) that halts on blocked exits.",
        details=(
            "Computes the shortest path and steps one room every ~120ms, halting\n"
            "immediately if movement fails or #nodir / #nomap / #stop is issued."
        ),
        related=("walk", "safewalk", "stop", "nodir", "nomap"),
    ),
    HelpEntry(
        name="stop",
        category="Navigation",
        syntax="#stop",
        summary="Cancel an active #walk, #safewalk, or #slowwalk immediately.",
        details=(
            "Clears any remaining speedwalk steps, pending movement queue entries,\n"
            "and path highlights on the automap."
        ),
        related=("walk", "safewalk", "slowwalk"),
    ),
    HelpEntry(
        name="ok",
        category="Navigation",
        syntax="#ok",
        summary="Confirm the oldest pending map movement without waiting for MXP.",
        details=(
            "Pops and confirms the oldest pending movement entry in the automapper\n"
            "queue (useful in dark rooms or brief mode where MXP room tags are omitted)."
        ),
        related=("nodir", "nomap", "walk"),
    ),
    HelpEntry(
        name="nodir",
        category="Navigation",
        syntax="#nodir",
        summary="Roll back the last move (and any newly created room/exit) and stop walking.",
        details=(
            "CMUD-compatible movement failure command for triggers on blocked exits\n"
            "(e.g., closed doors or walls). Reverts the player marker to the previous\n"
            "room, deletes any unconfirmed room/exit created by that step, and halts\n"
            "active speedwalks."
        ),
        related=("nomap", "ok", "stop"),
    ),
    HelpEntry(
        name="nomap",
        category="Navigation",
        syntax="#nomap",
        summary="Revert the last move due to a temporary block (exhaustion/combat) and stop walking.",
        details=(
            "CMUD-compatible command for triggers when movement is temporarily prevented\n"
            "(e.g., exhaustion, stun, or combat). Reverts the player marker and cleans\n"
            "up any unconfirmed room creation without invalidating mapped exits."
        ),
        related=("nodir", "ok", "stop"),
    ),
    HelpEntry(
        name="move",
        category="Navigation",
        syntax="#move {direction}",
        summary="Move the automap marker one step along a mapped exit without sending to the MUD.",
        details=(
            "Updates your current map room when forced to move by the server (such as\n"
            "wimpy/fleeing, knockback, or currents) without sending a command to the MUD.\n"
            "Example trigger: #trigger {You flee (%w)!} {#move {%1}}"
        ),
        related=("teleport", "ok", "nodir", "nomap"),
    ),
    HelpEntry(
        name="path",
        category="Navigation",
        syntax="#path {create|stop|show|insert|delete|save|load|run|walk|zip|unzip|clear}",
        summary="Record, edit, save (as JSON list variables), and run TinTin++-style paths.",
        details=(
            "Subcommands:\n"
            "  #path create                 Start recording movement commands.\n"
            "  #path stop                   Stop recording.\n"
            "  #path show                   Show recorded steps and current cursor.\n"
            "  #path insert {cmd}           Append a custom command (e.g. 'open door n').\n"
            "  #path delete                 Remove the last step.\n"
            "  #path save {fwd|back} {var}  Save steps as a JSON list in @var.\n"
            "  #path load {var|steps}       Load @var list or speedwalk string (e.g. 3n2e).\n"
            "  #path run [delay_sec]        Run remaining steps (all at once or paced).\n"
            "  #path walk {forward|backward} Step one move forward or inverted backward.\n"
            "  #path zip / unzip            Compress or expand compact speedwalk notation."
        ),
        related=("walk", "safewalk", "slowwalk", "stop", "var"),
    ),
    HelpEntry(
        name="teleport",
        category="Automapper",
        syntax="#teleport {room_id | room_tag | room_name}",
        summary="Move the automap marker directly to a room without sending MUD commands.",
        details="Resolves {target} in the active map and sets the current map location.",
        related=("walk", "roomid", "%roomfind"),
    ),
    HelpEntry(
        name="find",
        category="Automapper",
        syntax="#find",
        summary="Send the configured find command (default: glance) and sync to a unique room name.",
        details=(
            "Sends your configured find command (set in Options -> Find Command,\n"
            "default 'glance') to refresh the current room's MXP name, then searches\n"
            "the entire map database across all zones. If exactly one room matches,\n"
            "your map location snaps to it; otherwise prints 'Unable to sync to map'."
        ),
        related=("teleport", "ok", "move", "%roomfind"),
    ),    
    HelpEntry(
        name="delroom",
        category="Automapper",
        syntax="#delroom {obj_id | dir | room_id}",
        summary="Delete a room by ObjID, standard cardinal direction, or RoomID tag.",
        details=(
            "Permanently removes the target room and its connected exits from SQLite.\n"
            "Requires an explicit target (bare #delroom is blocked for safety).\n"
            "  #delroom {42}          Delete room ObjID #42.\n"
            "  #delroom {e}           Delete the room linked to the east.\n"
            "  #delroom {magistrate}  Delete the room tagged with RoomID 'magistrate'."
        ),
        related=("unlink", "link", "roomid"),
    ),
    HelpEntry(
        name="link",
        category="Automapper",
        syntax="#link {dir[:cmd]} {target_id} [both] [rev_dir[:cmd]]",
        summary="Link an exit direction (and optional custom command) to a target room.",
        details=(
            "Creates or updates an exit from the current room to {target_id}.\n"
            "  #link {n} {42} {both}               Two-way link north <-> south.\n"
            "  #link {n:enter} {42} {both} {s:out} Virtual cardinal with custom commands."
        ),
        related=("unlink", "exitcost", "delroom"),
    ),
    HelpEntry(
        name="unlink",
        category="Automapper",
        syntax="#unlink {dir} [both]",
        summary="Unlink an exit direction into an unlinked gold stub (optionally both ways).",
        details="Clears ToID on {dir} (and the reverse exit if 'both' is specified).",
        related=("link", "delroom"),
    ),
    HelpEntry(
        name="exitcost",
        category="Automapper",
        syntax="#exitcost {dir} {cost}",
        summary="Set pathfinding traversal cost on an exit from the current room.",
        details="Adds extra weight to {dir} when computing shortest paths.",
        related=("roomcost", "link"),
    ),
    HelpEntry(
        name="roomid",
        category="Automapper",
        syntax="#roomid [tag]",
        summary="View or set the custom string tag (e.g., 'bree') on the current room.",
        details="Sets RoomID so you can #walk or #teleport by short tag name.",
        related=("unroomid", "roomname", "roomzone", "teleport", "%roomfind"),
    ),
    HelpEntry(
        name="unroomid",
        category="Automapper",
        syntax="#unroomid",
        summary="Clear the custom RoomID tag from the current room.",
        details="Removes the RoomID tag on the active room so it is no longer matched by tag.",
        related=("roomid", "teleport", "%roomfind"),
    ),
    HelpEntry(
        name="roomcolor",
        category="Automapper",
        syntax="#roomcolor [color]",
        summary="View or set the fill color (#RRGGBB, #RRGGBBAA, or CSS name) of the current room.",
        details="Sets RoomGraphic on the active room (e.g., #roomcolor {#4ade801e}).",
        related=("unroomcolor", "roomborder", "unroomborder"),
    ),
    HelpEntry(
        name="unroomcolor",
        category="Automapper",
        syntax="#unroomcolor",
        summary="Clear the custom fill color from the current room.",
        details="Resets RoomGraphic so the room uses the default map fill color.",
        related=("roomcolor", "roomborder"),
    ),
    HelpEntry(
        name="roomborder",
        category="Automapper",
        syntax="#roomborder [color]",
        summary="View or set the border color (#RRGGBB, #RRGGBBAA, or CSS name) of the current room.",
        details="Sets RoomGraphicBorder on the active room (e.g., #roomborder {#4ade8055}).",
        related=("unroomborder", "roomcolor", "unroomcolor"),
    ),
    HelpEntry(
        name="unroomborder",
        category="Automapper",
        syntax="#unroomborder",
        summary="Clear the custom border color from the current room.",
        details="Resets RoomGraphicBorder so the room uses the default map border color.",
        related=("roomborder", "roomcolor"),
    ),
    HelpEntry(
        name="roomname",
        category="Automapper",
        syntax="#roomname [name]",
        summary="View or rename the current room.",
        details="Updates RoomName on the active room.",
        related=("roomid", "roomzone"),
    ),
    HelpEntry(
        name="roomzone",
        category="Automapper",
        syntax="#roomzone [zone_name]",
        summary="View or move the current room into a named zone.",
        details="Creates the zone if needed and assigns the active room to it.",
        related=("roomname", "roomid"),
    ),
    HelpEntry(
        name="roomflag",
        category="Automapper",
        syntax="#roomflag {noenter|stub} [on|off]",
        summary="Toggle or set NoEnter or IsStub flags on the current room.",
        details="NoEnter excludes the room from pathfinding; IsStub marks fog-of-war stubs.",
        related=("roomcost", "roomnote"),
    ),
    HelpEntry(
        name="roomcost",
        category="Automapper",
        syntax="#roomcost [number]",
        summary="View or set the pathfinding traversal cost of the current room.",
        details="Sets RoomCost (also aliased as #roomweight) for Dijkstra pathfinding.",
        aliases=("roomweight",),
        related=("exitcost", "roomflag"),
    ),
    HelpEntry(
        name="roomnote",
        category="Automapper",
        syntax="#roomnote [text]",
        summary="View or update notes attached to the current room.",
        details="Stores freeform RoomNote metadata on the active room.",
        related=("roomtype", "roomalign"),
    ),
    HelpEntry(
        name="roomtype",
        category="Automapper",
        syntax="#roomtype [type]",
        summary="View or set the terrain/category type on the current room.",
        details="Sets RoomType metadata on the active room.",
        related=("roomnote", "roomalign"),
    ),
    HelpEntry(
        name="roomalign",
        category="Automapper",
        syntax="#roomalign [align]",
        summary="View or set the alignment tag (e.g., good, evil, neutral) on the current room.",
        details="Sets RoomAlign metadata on the active room.",
        related=("roomtype", "roomnote"),
    ),
    HelpEntry(
        name="roomscript",
        category="Automapper",
        syntax="#roomscript [class_path | clear]",
        summary="View, bind, or clear the script class auto-enabled while in this room.",
        details=(
            "Binds a script class path (e.g., 'rooms/bank' or 'zones/riv/shop') to the\n"
            "current room. Istari automatically enables the class when entering the room\n"
            "and disables it when leaving.\n"
            "  #roomscript                   Show bound class on current room.\n"
            "  #roomscript {rooms/shop}      Bind and enable 'rooms/shop' here.\n"
            "  #roomscript {clear}           Remove script class binding from this room."
        ),
        related=("zonescript", "class", "%sysvars"),
    ),
    HelpEntry(
        name="zonescript",
        category="Automapper",
        syntax="#zonescript [class_path | clear]",
        summary="View, bind, or clear the script class auto-enabled while in this zone.",
        details=(
            "Binds a script class path (e.g., 'zones/rivendell') to the current room's\n"
            "zone. Istari automatically enables the class while inside the zone and\n"
            "disables it when moving to another zone.\n"
            "  #zonescript                   Show bound class on current zone.\n"
            "  #zonescript {zones/riv}       Bind and enable 'zones/riv' for this zone.\n"
            "  #zonescript {clear}           Remove script class binding from this zone."
        ),
        related=("roomscript", "class", "roomzone", "%sysvars"),
    ),
    
    # --- Read-Only System Variables & Map Functions ---
    HelpEntry(
        name="%sysvars",
        category="System Vars & Funcs",
        syntax="%roomnum | %roomid | %roomname | %roomzone | %roomscript | %zonescript | %roomexits | %roomcoords | %roomcost | %roomnote | %roomtype | %roomalign | %pathpos | %pathsize | %walking | %host | %port | %profile",
        summary="Built-in read-only system, path, and current-room variables.",
        details=(
            "Expand automatically in commands and #if/#math expressions:\n"
            "  %roomnum     Numeric ObjID of current room (0 if unmapped).\n"
            "  %roomid      Custom string tag of current room.\n"
            "  %roomname    Current room name.\n"
            "  %roomzone    Current zone name.\n"
            "  %roomscript  Bound script class path on current room.\n"
            "  %zonescript  Bound script class path on current zone.\n"
            "  %roomexits   List of exit directions from current room.\n"
            "  %roomcoords  [X, Y, Z] coordinates of current room.\n"
            "  %roomcost    Traversal cost of current room (alias: %roomweight).\n"
            "  %roomnote / %roomtype / %roomalign  Room metadata fields.\n"
            "  %pathpos     Current cursor index in the active #path (0..%pathsize).\n"
            "  %pathsize    Total number of steps in the active #path.\n"
            "  %walking     1 while #walk/#safewalk/#slowwalk is active, else 0.\n"
            "  %host / %port / %profile            Active connection info."
        ),
        related=("%roomfind", "%pathlen", "path", "var", "roomscript", "zonescript"),
    ),
    HelpEntry(
        name="%roomfind",
        category="System Vars & Funcs",
        syntax="%roomfind(query)",
        summary="Return the numeric ObjID matching a room tag or name (0 if not found).",
        details=(
            "Resolves a room tag or name against the active map.\n"
            "Example: #echo {Rivendell ID: %roomfind(riv)}"
        ),
        related=("%pathlen", "%sysvars", "walk"),
    ),
    HelpEntry(
        name="%pathlen",
        category="System Vars & Funcs",
        syntax="%pathlen(target)",
        summary="Return the step count from the current room to target (-1 if unreachable).",
        details=(
            "Calculates walk-only shortest path length to {target}.\n"
            "Example: #if {%pathlen(riv) > 0} {#walk riv}"
        ),
        related=("%roomfind", "walk", "%sysvars"),
    ),
)
_CATEGORY_ORDER: tuple[str, ...] = (
    "Connection",
    "System",
    "Scripting",
    "Variables & Logic",
    "Navigation",
    "Automapper",
    "System Vars & Funcs",
)

class HelpManager:
    _TOPIC_DIVIDER: str = "_" * 60

    def __init__(self, entries: tuple[HelpEntry, ...] = HELP_ENTRIES):
        self._entries: list[HelpEntry] = list(entries)
        self._index: dict[str, HelpEntry] = {}
        for entry in self._entries:
            self._register(entry)

    def _register(self, entry: HelpEntry):
        self._index[entry.name.lower()] = entry
        self._index[entry.name.lstrip("#%").lower()] = entry
        for alias in entry.aliases:
            self._index[alias.lower()] = entry
            self._index[alias.lstrip("#%").lower()] = entry

    def format_overview_rich(self) -> tuple[str, list[HelpLink]]:
        grouped: dict[str, list[HelpEntry]] = {cat: [] for cat in _CATEGORY_ORDER}
        for entry in self._entries:
            grouped.setdefault(entry.category, []).append(entry)

        lines: list[str] = ["[Istari Help]"]
        links: list[HelpLink] = []
        offset = len(lines[0])

        for cat, items in grouped.items():
            if not items:
                continue
            header = f"\n\n{cat}:"
            lines.append(header)
            offset += len(header)
            for item in items:
                label = self._display_name(item.name)
                prefix = "\n  "
                padded = f"{label:<13} {item.summary}"
                start = offset + len(prefix)
                end = start + len(label)
                links.append(
                    HelpLink(
                        start=start,
                        end=end,
                        command=f"#help {item.name}",
                        hint=f"#help {item.name}",
                    )
                )
                lines.append(prefix + padded)
                offset += len(prefix) + len(padded)

        footer = "\n\nClick any command above or type #help <topic> for syntax and examples."
        lines.append(footer)
        return "".join(lines), links

    def format_topic_rich(self, raw_topic: str) -> tuple[str, list[HelpLink]]:
        key = raw_topic.strip().lower()
        entry = self._index.get(key) or self._index.get(key.lstrip("#%"))
        if entry is None:
            return self.format_topic(raw_topic), []

        title = self._display_name(entry.name)
        parts: list[str] = [
            f"{self._TOPIC_DIVIDER}\n",
            f"[Help: {title}] ({entry.category})\n",
            f"Syntax:  {entry.syntax}\n",
        ]
        if entry.aliases:
            alias_str = ", ".join(self._display_name(a) for a in entry.aliases)
            parts.append(f"Aliases: {alias_str}\n")
        parts.append(f"\n{entry.details}")

        text = "".join(parts)
        links: list[HelpLink] = []
        if entry.related:
            text += "\n\nRelated: "
            for idx, rel in enumerate(entry.related):
                if idx > 0:
                    text += ", "
                rel_entry = self._index.get(rel.lower()) or self._index.get(rel.lstrip("#%").lower())
                label = self._display_name(rel_entry.name) if rel_entry else self._display_name(rel)
                target = rel_entry.name if rel_entry else rel
                start = len(text)
                text += label
                links.append(
                    HelpLink(
                        start=start,
                        end=len(text),
                        command=f"#help {target}",
                        hint=f"#help {target}",
                    )
                )
        text += f"\n{self._TOPIC_DIVIDER}"
        return text, links

    @staticmethod
    def _display_name(name: str) -> str:
        return name if name.startswith("%") else f"#{name}"

    def format_overview(self) -> str:
        grouped: dict[str, list[HelpEntry]] = {cat: [] for cat in _CATEGORY_ORDER}
        for entry in self._entries:
            grouped.setdefault(entry.category, []).append(entry)

        lines: list[str] = ["[Istari Help]"]
        for cat, items in grouped.items():
            if not items:
                continue
            lines.append(f"\n{cat}:")
            for item in items:
                label = self._display_name(item.name)
                lines.append(f"  {label:<13} {item.summary}")
        lines.append("\nType #help <topic> for syntax and examples.")
        return "\n".join(lines)

    def format_topic(self, raw_topic: str) -> str:
        key = raw_topic.strip().lower()
        entry = self._index.get(key) or self._index.get(key.lstrip("#%"))
        if entry is None:
            needle = key.lstrip("#%")
            matches = [
                self._display_name(e.name)
                for e in self._entries
                if needle and (needle in e.name.lower() or needle in e.summary.lower())
            ]
            if matches:
                return (
                    f"[Help] No exact entry for '{raw_topic}'. "
                    f"Did you mean: {', '.join(matches)}?"
                )
            return f"[Help] No help entry found for '{raw_topic}'. Type #help for a full list."

        title = self._display_name(entry.name)
        out: list[str] = [
            self._TOPIC_DIVIDER,
            f"[Help: {title}] ({entry.category})",
            f"Syntax:  {entry.syntax}",
        ]
        if entry.aliases:
            alias_str = ", ".join(self._display_name(a) for a in entry.aliases)
            out.append(f"Aliases: {alias_str}")
        out.append("")
        out.append(entry.details)
        if entry.related:
            rel_str = ", ".join(self._display_name(r) for r in entry.related)
            out.append(f"\nRelated: {rel_str}")
        out.append(self._TOPIC_DIVIDER)
        return "\n".join(out)

    def handle_command(self, line: str) -> tuple[bool, str]:
        stripped = line.strip()
        lower = stripped.lower()
        if lower == "#help":
            return True, self.format_overview()
        if lower.startswith("#help "):
            tokens = parse_args(stripped[6:].strip())
            if not tokens:
                return True, self.format_overview()
            return True, self.format_topic(tokens[0])
        return False, ""

