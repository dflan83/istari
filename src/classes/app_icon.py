from __future__ import annotations

import os
from pathlib import Path
import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication


def _rounded_dock_pixmap(icon_path: Path, size: int = 256) -> QPixmap:
    """Scale the icon and clip outer corners to a transparent rounded squircle."""
    src = QPixmap(str(icon_path))
    if src.isNull():
        return QPixmap()

    # Crop slightly inward so any outer border/background margin is trimmed cleanly
    margin = int(min(src.width(), src.height()) * 0.095)
    cropped = src.copy(
        margin,
        margin,
        src.width() - margin * 2,
        src.height() - margin * 2,
    ).scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )

    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)

    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    radius = size * 0.22
    path.addRoundedRect(QRectF(0.0, 0.0, float(size), float(size)), radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, cropped)
    painter.end()
    return out


def configure_app_icon(app: QApplication) -> None:
    """Attach the bundled Istari icon and register a user .desktop entry on Linux."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("istari.mudclient.app")
        except Exception:
            pass

    repo_root = Path(__file__).resolve().parents[2]
    icon_path = repo_root / "assets" / "icons" / "istari.png"
    if not icon_path.exists():
        return

    rounded = _rounded_dock_pixmap(icon_path, size=256)
    if not rounded.isNull():
        app.setWindowIcon(QIcon(rounded))
        if sys.platform.startswith("linux"):
            cache_dir = Path(
                os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")
            ) / "istari"
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                masked_path = cache_dir / "istari_dock.png"
                rounded.save(str(masked_path), "PNG")
                icon_path = masked_path
            except OSError:
                pass
    else:
        app.setWindowIcon(QIcon(str(icon_path)))

    app.setApplicationName("istari")
    app.setDesktopFileName("istari")

    if sys.platform.startswith("linux"):
        _ensure_linux_desktop_entry(repo_root, icon_path)


def _ensure_linux_desktop_entry(repo_root: Path, icon_path: Path) -> None:
    apps_dir = Path(
        os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")
    ) / "applications"
    desktop_file = apps_dir / "istari.desktop"
    main_script = repo_root / "src" / "main.py"

    content = (
        "[Desktop Entry]\n"
        "Name=Istari\n"
        "Comment=Istari MUD Client\n"
        f"Exec={sys.executable} {main_script}\n"
        f"Icon={icon_path}\n"
        "Terminal=false\n"
        "Type=Application\n"
        "Categories=Game;\n"
        "StartupWMClass=istari\n"
    )
    try:
        if desktop_file.exists() and desktop_file.read_text(encoding="utf-8") == content:
            return
        apps_dir.mkdir(parents=True, exist_ok=True)
        desktop_file.write_text(content, encoding="utf-8")
    except OSError:
        pass
