from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.classes.classes import ClassManager
    from src.classes.mapdb import MapDB


class Cleanup:
    def __init__(
        self,
        profile_dir: Path | None = None,
        protected: set[str] | None = None,
    ):
        self.profile_dir = Path(profile_dir) if profile_dir is not None else None
        self.protected = {name.strip().lower() for name in (protected or {"always"})}

    @staticmethod
    def _has_entries(file_path: Path) -> bool:
        for raw_line in file_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if line and not line.startswith("//"):
                return True
        return False

    def _is_protected(self, root_dir: Path, folder: Path) -> bool:
        rel_parts = folder.relative_to(root_dir).parts
        return bool(rel_parts) and rel_parts[0].lower() in self.protected

    def _prune_dir(self, root_dir: Path) -> list[Path]:
        if not root_dir.is_dir():
            return []
        removed: list[Path] = []
        folders = sorted(
            (p for p in root_dir.rglob("*") if p.is_dir()),
            key=lambda p: len(p.parts),
            reverse=True,
        )
        for folder in folders:
            if self._is_protected(root_dir, folder):
                continue
            children = list(folder.iterdir())
            if any(child.is_dir() for child in children):
                continue
            files = [child for child in children if child.is_file()]
            if any(
                f.suffix not in (".istar", ".txt") or self._has_entries(f)
                for f in files
            ):
                continue
            for f in files:
                f.unlink()
            folder.rmdir()
            removed.append(folder)
        return removed

    def prune_empty_folders(self) -> list[Path]:
        """Remove empty non-protected class folders across all 4 script directories."""
        if self.profile_dir is None or not self.profile_dir.is_dir():
            return []
        removed: list[Path] = []
        for sub in ("aliases", "triggers", "variables", "timers"):
            removed.extend(self._prune_dir(self.profile_dir / sub))
        return removed

    def collect_disk_class_paths(self) -> set[str]:
        """Return every class path that currently has at least one non-empty .istar file."""
        if self.profile_dir is None or not self.profile_dir.is_dir():
            return set()
        found: set[str] = set()
        for sub in ("aliases", "triggers", "variables", "timers"):
            root = self.profile_dir / sub
            if not root.is_dir():
                continue
            for f in root.rglob("*.istar"):
                if not f.is_file() or not self._has_entries(f):
                    continue
                rel_parts = f.parent.relative_to(root).parts
                if rel_parts:
                    found.add("/".join(rel_parts))
        return found

    def run_all(
        self,
        classes: ClassManager | None = None,
        map_db: MapDB | None = None,
    ) -> None:
        """Prune empty folders, drop orphaned classes in classes.istar, and scrub map bindings."""
        self.prune_empty_folders()
        if classes is None:
            return

        valid = set(classes._classes.keys())
        if map_db is not None:
            map_db.prune_invalid_script_classes(valid)
            zone_binds, room_binds = map_db.get_script_bindings()
            map_paths = set(zone_binds.values()) | set(room_binds.values())
        else:
            map_paths = set()

        active_paths = self.collect_disk_class_paths() | map_paths
        keep: set[str] = {"always"}
        for path in active_paths:
            parts = path.split("/")
            for i in range(1, len(parts) + 1):
                keep.add("/".join(parts[:i]))

        stale = [
            path
            for path in sorted(classes._classes.keys(), reverse=True)
            if path not in keep and path.split("/")[0].lower() not in self.protected
        ]
        for path in stale:
            del classes._classes[path]
        if stale:
            classes.save()
