Istari

A lightweight Python/PySide6 MUD client with ANSI rendering, MXP support (including The Two Towers room short and typed exit parsing), themes, an optional side-by-side AutoMap panel, and nested classes, aliases, and triggers backed by .istar files.

Requirements

• Python 3.10+
• PySide6
• Linux, macOS, or Windows with a graphical desktop session

Installation

1. Clone the repository and enter the project directory:bash
git clone <your-repo-url> istari
cd istari
Use code with caution.
2. Create and activate a virtual environment:bash
python3 -m venv .venv
source .venv/bin/activate
Use code with caution.
On Windows (PowerShell):powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
Use code with caution.
3. Install dependencies:bash
pip install PySide6
Use code with caution.

Configuration

To launch by profile name, create muds/<mud_name>/mud.cfg:
ini
[connection]
host = example.mud.org
port = 4000
Use code with caution.
For example, a profile at muds/t2t/mud.cfg is launched with t2t. Profile data (classes.istar, aliases/, aliases.istar, triggers/, and triggers.istar) lives under muds/<mud_name>/.

Running

Launch with a saved profile:
bash
python3 src/main.py t2t
Use code with caution.
Or connect directly by host and port (without a profile directory):
bash
python3 src/main.py <host> <port>
Use code with caution.
If running from the parent directory containing istari/ (for example python3 istari/src/main.py t2t), keep your virtual environment activated before launching.

Aliases, Triggers, and Classes

Istari uses CMUD-style commands backed by .istar files (aliases.istar, triggers.istar, and classes.istar), with legacy read fallback for aliases.txt. Nested classes use / or | as separators (for example combat/healing), and an item only fires when its class and every ancestor class are enabled. Items without an explicit class live under always.

Creating an Alias

Create a command shorthand using #alias:
text
#alias {kk} {kill orc}
Use code with caution.
To assign the alias directly to a class (including a nested path), prefix or target the class:
text
#class combat/offense
#alias {kk} {kill orc}
Use code with caution.

Creating a Trigger

Match incoming plain-text MUD output and run a command or alias using #trigger:
text
#trigger {You are hungry.} {eat bread}
Use code with caution.
To place a trigger inside a specific class when creating it, switch to that class first:
text
#class survival/food
#trigger {You are hungry.} {eat bread}
Use code with caution.

Managing Classes (Enable, Disable, Add, and Remove)

• Select or create a class:text
#class combat/healing
Use code with caution.
• Enable a class (#t+):text
#t+ combat/healing
Use code with caution.
• Disable a class (#t-): Disabling a parent class prevents items in its child classes from firing until the parent is re-enabled.text
#t- combat
Use code with caution.
• Remove an item from its class without deleting it (#unclass): Moves the alias or trigger back to always.text
#unclass kk
Use code with caution.
• Delete a class and its items (#delclass): Removes the class along with the aliases and triggers inside it.text
#delclass combat/healing
Use code with caution.

Troubleshooting

• Qt D-Bus portal warning on Linux (org.freedesktop.portal.Desktop): Harmless startup log when xdg-desktop-portal is not installed or running. You can ignore it, install xdg-desktop-portal and xdg-desktop-portal-gtk, or run with:bash
QT_LOGGING_RULES="qt.qpa.theme.gnome.debug=false;qt.qpa.theme.gnome.warning=false" python3 src/main.py t2t
Use code with caution.
