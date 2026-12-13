from pathlib import Path


class Cleanup:
    def __init__(self, aliases_dir: Path | None = None, protected: set[str] | None = None):
        self.aliases_dir = Path(aliases_dir) if aliases_dir is not None else None
        self.protected = {name.strip().lower() for name in (protected or {"always"})}

    @staticmethod
    def _has_entries(file_path: Path) -> bool:
        for raw_line in file_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if line and not line.startswith("//"):
                return True
        return False

    def _is_protected(self, folder: Path) -> bool:
        assert self.aliases_dir is not None
        rel_parts = folder.relative_to(self.aliases_dir).parts
        return bool(rel_parts) and rel_parts[0].lower() in self.protected

    def prune_empty_folders(self) -> list[Path]:
        """Remove non-protected class folders whose data files are empty or absent."""
        if self.aliases_dir is None or not self.aliases_dir.is_dir():
            return []

        removed: list[Path] = []
        folders = sorted(
            (p for p in self.aliases_dir.rglob("*") if p.is_dir()),
            key=lambda p: len(p.parts),
            reverse=True,
        )

        for folder in folders:
            if self._is_protected(folder):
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
