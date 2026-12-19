#!/usr/bin/env python3
"""Standalone CMUD (.dbm) to Istari (.dbi) map database importer."""

from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path
import sqlite3
import sys

_HERE = Path(__file__).resolve()
for _cand in (*_HERE.parents, Path.cwd()):
    if (_cand / "src" / "classes" / "mapdb.py").is_file():
        if str(_cand) not in sys.path:
            sys.path.insert(0, str(_cand))
        break

from src.classes.map_constants import CANONICAL_DIRS
from src.classes.mapdb import MapDB

_CANONICAL_SET = set(CANONICAL_DIRS.values())


def _decode_text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _build_zone_rank_maps(
    rows: list[sqlite3.Row],
) -> tuple[
    dict[int, dict[float, int]],
    dict[int, dict[float, int]],
    dict[int, dict[float, int]],
]:
    """Map each zone's sorted distinct raw X, Y, Z values to clean integer indices."""
    xs_by_zone: dict[int, set[float]] = {}
    ys_by_zone: dict[int, set[float]] = {}
    zs_by_zone: dict[int, set[float]] = {}

    for row in rows:
        zid = int(row["ZoneID"]) if row["ZoneID"] is not None else -1
        xs_by_zone.setdefault(zid, set()).add(float(row["X"] or 0))
        ys_by_zone.setdefault(zid, set()).add(float(row["Y"] or 0))
        zs_by_zone.setdefault(zid, set()).add(float(row["Z"] or 0))

    x_maps: dict[int, dict[float, int]] = {}
    y_maps: dict[int, dict[float, int]] = {}
    z_maps: dict[int, dict[float, int]] = {}

    for zid in xs_by_zone:
        sorted_x = sorted(xs_by_zone[zid])
        sorted_y = sorted(ys_by_zone[zid])
        sorted_z = sorted(zs_by_zone[zid])
        x_maps[zid] = {val: idx for idx, val in enumerate(sorted_x)}
        y_maps[zid] = {val: idx for idx, val in enumerate(sorted_y)}
        z_maps[zid] = {val: idx for idx, val in enumerate(sorted_z)}
    return x_maps, y_maps, z_maps


def _propagate_vertical_z(dst: MapDB) -> None:
    """Ensure rooms connected by same-zone 'u'/'d' exits sit on distinct Z levels."""
    rooms = {
        int(r["ObjID"]): [int(r["ZoneID"]), int(r["Z"])]
        for r in dst.conn.execute("SELECT ObjID, ZoneID, Z FROM ObjectTbl")
    }
    adj: dict[int, list[tuple[int, int]]] = {}
    for e in dst.conn.execute(
        "SELECT FromID, ToID, LOWER(Dir) AS d FROM ExitTbl WHERE ToID IS NOT NULL"
    ):
        u, v, d = int(e["FromID"]), int(e["ToID"]), str(e["d"])
        if u not in rooms or v not in rooms:
            continue
        if rooms[u][0] != rooms[v][0]:
            continue
        if d == "u":
            adj.setdefault(u, []).append((v, 1))
            adj.setdefault(v, []).append((u, -1))
        elif d == "d":
            adj.setdefault(u, []).append((v, -1))
            adj.setdefault(v, []).append((u, 1))

    visited: set[int] = set()
    updated = False
    for start_id in rooms:
        if start_id in visited or start_id not in adj:
            continue
        visited.add(start_id)
        queue = deque([start_id])
        while queue:
            curr = queue.popleft()
            curr_z = rooms[curr][1]
            for nxt, delta in adj.get(curr, ()):
                if nxt in visited:
                    continue
                visited.add(nxt)
                if rooms[nxt][1] == curr_z:
                    rooms[nxt][1] = curr_z + delta
                    updated = True
                queue.append(nxt)

    if updated:
        dst.conn.executemany(
            "UPDATE ObjectTbl SET Z = ? WHERE ObjID = ?",
            [(info[1], oid) for oid, info in rooms.items()],
        )


def _load_dir_map(src: sqlite3.Connection) -> dict[int, str]:
    dir_map: dict[int, str] = {}
    try:
        zero_indexed = (
            src.execute(
                "SELECT 1 FROM ExitTbl WHERE DirType = 0 LIMIT 1"
            ).fetchone()
            is not None
        )
        offset = -1 if zero_indexed else 0
        for row in src.execute("SELECT DirId, DirName FROM DirTbl"):
            did = int(row["DirId"]) + offset
            raw = str(row["DirName"] or "").strip().lower()
            if raw in CANONICAL_DIRS:
                dir_map[did] = CANONICAL_DIRS[raw]
            elif raw:
                dir_map[did] = raw
    except sqlite3.Error:
        pass
    return dir_map


def _load_notes(src: sqlite3.Connection) -> dict[int, str]:
    notes_by_obj: dict[int, list[str]] = {}
    try:
        for row in src.execute(
            "SELECT ObjID, Note FROM NoteTbl WHERE LOWER(IFNULL(CAST(Deleted AS TEXT), '0')) IN ('', '0', 'false', 'f', 'no', 'n') ORDER BY NoteId"
        ):
            oid = int(row["ObjID"])
            text = str(row["Note"] or "").strip()
            if oid > 0 and text:
                notes_by_obj.setdefault(oid, []).append(text)
    except sqlite3.Error:
        pass
    return {oid: "\n---\n".join(parts) for oid, parts in notes_by_obj.items()}


def _load_favorites(src: sqlite3.Connection) -> dict[int, str]:
    favs: dict[int, str] = {}
    try:
        for row in src.execute("SELECT ObjID, Name FROM FavTbl ORDER BY FavId"):
            oid = int(row["ObjID"])
            name = str(row["Name"] or "").strip()
            if oid > 0 and name and oid not in favs:
                favs[oid] = name
    except sqlite3.Error:
        pass
    return favs
def import_cmud_dbm(
    dbm_path: Path,
    dbi_path: Path,
    *,
    grid_scale: float | None = None,
    include_deleted: bool = False,
    overwrite: bool = False,
) -> dict[str, int]:
    if not dbm_path.is_file():
        raise FileNotFoundError(f"CMUD database not found: {dbm_path}")

    if dbi_path.exists():
        if not overwrite:
            raise FileExistsError(
                f"Target file already exists: {dbi_path} (pass --overwrite to replace)"
            )
        dbi_path.unlink()

    src = sqlite3.connect(str(dbm_path))
    src.text_factory = _decode_text
    src.row_factory = sqlite3.Row
    dst = MapDB(dbi_path)

    stats = {
        "zones": 0,
        "rooms": 0,
        "exits": 0,
        "notes": 0,
        "skipped_deleted": 0,
    }
    dir_map = _load_dir_map(src)
    notes_map = _load_notes(src)
    favs_map = _load_favorites(src)
    try:
        # 1. Import Zones
        zone_id_map: dict[int, int] = {}
        for row in src.execute("SELECT ZoneId, Name FROM ZoneTbl ORDER BY ZoneId"):
            old_zid = int(row["ZoneId"])
            zname = str(row["Name"] or "").strip() or f"Zone {old_zid}"
            zone_id_map[old_zid] = dst.ensure_zone(zname)
            stats["zones"] += 1

        default_zone_id = dst.ensure_zone("Imported")

        # 2. Filter and rank-map room coordinates per zone
        active_rows: list[sqlite3.Row] = []
        for row in src.execute("SELECT * FROM ObjectTbl ORDER BY ObjId"):
            deleted_val = str(row["Deleted"] or "").strip().lower()
            if not include_deleted and deleted_val not in ("", "0", "false", "f", "no", "n"):
                stats["skipped_deleted"] += 1
                continue
            active_rows.append(row)

        x_maps, y_maps, z_maps = _build_zone_rank_maps(active_rows)

        imported_room_ids: set[int] = set()
        for row in active_rows:
            obj_id = int(row["ObjId"])
            old_zid = int(row["ZoneID"]) if row["ZoneID"] is not None else -1
            zone_id = zone_id_map.get(old_zid, default_zone_id)

            room_name = str(row["Name"] or "").strip() or f"Room #{obj_id}"
            room_tag = str(row["IDName"] or "").strip() or favs_map.get(obj_id, "")

            raw_x = float(row["X"] or 0)
            raw_y = float(row["Y"] or 0)
            raw_z = float(row["Z"] or 0)

            if grid_scale is not None and grid_scale > 0:
                grid_x = round(raw_x / grid_scale)
                grid_y = -round(raw_y / grid_scale)
                grid_z = round(raw_z / grid_scale)
            else:
                grid_x = x_maps[old_zid][raw_x]
                grid_y = -y_maps[old_zid][raw_y]
                grid_z = z_maps[old_zid][raw_z]

            room_cost = float(row["Cost"] or 0.0)
            enabled_val = str(row["Enabled"] if row["Enabled"] is not None else "1").strip().lower()
            no_enter = 1 if enabled_val in ("0", "false", "f", "no", "n") else 0

            desc_parts = [
                str(row["Hint"] or "").strip(),
                str(row["Desc"] or "").strip(),
                notes_map.get(obj_id, ""),
            ]
            room_note = "\n".join(p for p in desc_parts if p)
            if room_note:
                stats["notes"] += 1

            dst.conn.execute(
                """
                INSERT INTO ObjectTbl (
                    ObjID, ZoneID, RoomName, RoomID, X, Y, Z,
                    NoEnter, IsStub, RoomCost, RoomNote
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    obj_id,
                    zone_id,
                    room_name,
                    room_tag,
                    grid_x,
                    grid_y,
                    grid_z,
                    no_enter,
                    room_cost,
                    room_note,
                ),
            )
            imported_room_ids.add(obj_id)
            stats["rooms"] += 1

        # 3. Import Exits from ExitTbl
        for row in src.execute("SELECT * FROM ExitTbl ORDER BY ExitId"):
            from_id = int(row["FromID"]) if row["FromID"] is not None else -1
            if from_id not in imported_room_ids:
                continue

            raw_to = int(row["ToID"]) if row["ToID"] is not None else -1
            to_id = raw_to if raw_to in imported_room_ids else None

            dir_type = int(row["DirType"]) if row["DirType"] is not None else 0
            raw_name = str(row["Name"] or "").strip()
            raw_param = str(row["Param"] or "").strip()

            mapped_dir = dir_map.get(dir_type, "")
            if not mapped_dir and raw_name.lower() in CANONICAL_DIRS:
                mapped_dir = CANONICAL_DIRS[raw_name.lower()]

            exit_cmd = ""
            if mapped_dir in _CANONICAL_SET:
                dir_key = mapped_dir
                if raw_param and raw_param.lower() != dir_key:
                    exit_cmd = raw_param
                elif raw_name and raw_name.lower() not in CANONICAL_DIRS:
                    exit_cmd = raw_name
            else:
                custom_cmd = raw_param or raw_name or mapped_dir
                if not custom_cmd:
                    continue
                dir_key = custom_cmd.lower()
                exit_cmd = custom_cmd

            dist = float(row["Distance"] or 0)
            exit_cost = dist if dist > 0 else 1.0

            dst.conn.execute(
                """
                INSERT INTO ExitTbl (FromID, ToID, Dir, ExitCommand, ExitType, ExitCost)
                VALUES (?, ?, ?, ?, 'walk', ?)
                ON CONFLICT(FromID, Dir) DO UPDATE SET
                    ToID = COALESCE(excluded.ToID, ExitTbl.ToID),
                    ExitCommand = CASE
                        WHEN excluded.ExitCommand != '' THEN excluded.ExitCommand
                        ELSE ExitTbl.ExitCommand
                    END,
                    ExitCost = excluded.ExitCost
                """,
                (from_id, to_id, dir_key, exit_cmd, exit_cost),
            )
            stats["exits"] += 1

        _propagate_vertical_z(dst)
        dst._commit()
        return stats
    finally:
        src.close()
        dst.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert a CMUD (.dbm) map database into an Istari (.dbi) database."
    )
    parser.add_argument("source", type=Path, help="Path to input CMUD .dbm file")
    parser.add_argument("output", type=Path, help="Path to output Istari .dbi file")
    parser.add_argument(
        "--grid-scale",
        type=float,
        default=None,
        help="Optional fixed coordinate divisor (default: rank-compressed per zone)",
    )
    parser.add_argument(
        "--include-deleted",
        action="store_true",
        help="Also import rooms marked Deleted=1 in ObjectTbl",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite the output .dbi file if it already exists",
    )
    args = parser.parse_args()
    stats = import_cmud_dbm(
        args.source,
        args.output,
        grid_scale=args.grid_scale,
        include_deleted=args.include_deleted,
        overwrite=args.overwrite,
    )
    print(
        f"Imported {stats['rooms']} rooms, {stats['exits']} exits, "
        f"{stats['zones']} zones, and {stats['notes']} room notes "
        f"(skipped {stats['skipped_deleted']} deleted) -> {args.output}"
    )


if __name__ == "__main__":
    main()
