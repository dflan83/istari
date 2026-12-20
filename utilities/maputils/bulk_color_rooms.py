#!/usr/bin/env python3
"""Bulk-populate empty ObjectTbl.RoomGraphic fields using src/classes/map_colors.py."""

from __future__ import annotations

import argparse
from collections import Counter
import sqlite3
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.classes.map_colors import lookup_terrain_color


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Apply translucent terrain colors to uncolored rooms in a .dbi map."
    )
    parser.add_argument("db_path", type=Path, help="Path to the .dbi SQLite map file")
    parser.add_argument(
        "--zone",
        type=str,
        default=None,
        help="Optional zone name filter (updates all zones if omitted)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Also overwrite rooms that already have a non-empty RoomGraphic",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview counts without committing changes to disk",
    )
    parser.add_argument(
        "--top-unmatched",
        type=int,
        default=0,
        help="Print the top N most frequent unmatched room names (e.g. --top-unmatched 20)",
    )
    args = parser.parse_args()

    if not args.db_path.exists():
        raise SystemExit(f"Database not found: {args.db_path}")

    conn = sqlite3.connect(str(args.db_path))
    conn.row_factory = sqlite3.Row

    query = """
        SELECT o.ObjID, o.RoomName, o.RoomGraphic, z.Name AS ZoneName
        FROM ObjectTbl o
        JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
    """
    params: list[object] = []
    clauses: list[str] = []

    if not args.overwrite:
        clauses.append("(o.RoomGraphic IS NULL OR TRIM(o.RoomGraphic) = '')")
    if args.zone:
        clauses.append("LOWER(z.Name) = LOWER(?)")
        params.append(args.zone.strip())

    if clauses:
        query += " WHERE " + " AND ".join(clauses)

    rows = conn.execute(query, params).fetchall()
    updates: list[tuple[str, int]] = []
    by_color: dict[str, int] = {}
    unmatched_names: Counter[str] = Counter()

    for row in rows:
        rname = str(row["RoomName"] or "").strip()
        color_hex = lookup_terrain_color(rname)
        if color_hex:
            updates.append((color_hex, int(row["ObjID"])))
            by_color[color_hex] = by_color.get(color_hex, 0) + 1
        elif rname:
            unmatched_names[rname] += 1

    print(f"Scanned {len(rows)} candidate rooms; matched {len(updates)} rooms.")
    for color_hex, count in sorted(by_color.items(), key=lambda kv: -kv[1]):
        print(f"  {color_hex}: {count} rooms")

    if args.top_unmatched > 0 and unmatched_names:
        print(f"\nTop {args.top_unmatched} unmatched room names:")
        for name, count in unmatched_names.most_common(args.top_unmatched):
            print(f"  {count:4d}x  {name}")

    if not args.dry_run and updates:
        conn.executemany(
            "UPDATE ObjectTbl SET RoomGraphic = ? WHERE ObjID = ?",
            updates,
        )
        conn.commit()
        print("Committed updates to database.")
    elif args.dry_run:
        print("Dry run complete (no changes written).")

    conn.close()


if __name__ == "__main__":
    main()
