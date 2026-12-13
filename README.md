Istari

A lightweight Python/PySide6 MUD client with ANSI rendering, MXP support (including The Two Towers room short and typed exit parsing), themes, and nested classes, aliases, and triggers backed by .istar files.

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
For example, a profile at muds/t2t/mud.cfg can be launched using t2t. Profile-specific data (classes.istar, aliases/, and triggers/) is stored under muds/<mud_name>/.

Running

Launch with a saved profile:
bash
python3 src/main.py t2t
Use code with caution.
Or connect directly by host and port (without a profile directory):
bash
python3 src/main.py <host> <port>
Use code with caution.
If running from the parent directory containing the istari/ folder (as with python3 istari/src/main.py t2t), keep your virtual environment activated before launching.

Troubleshooting

• Qt D-Bus portal warning on Linux (org.freedesktop.portal.Desktop): Harmless startup log when xdg-desktop-portal is not installed or running. You can ignore it, install xdg-desktop-portal and xdg-desktop-portal-gtk, or run with:bash
QT_LOGGING_RULES="qt.qpa.theme.gnome.debug=false;qt.qpa.theme.gnome.warning=false" python3 src/main.py t2t
Use code with caution.
