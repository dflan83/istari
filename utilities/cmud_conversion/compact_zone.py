#!/usr/bin/env python3
"""Tighten 2x-spaced zones in an Istari (.dbi) map database without altering angles."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sqlite3
import statistics

def compact_zone(
    dbi_path: Path,
    zone_name: str,
    *,
    factor_x: int | None = None,
    factor_y: int | None = None,
) -> tuple[int, int, int]:
    if not dbi_path.is_file():
        raise FileNotFoundError(f"Map database not found: {dbi_path}")

    backup_path = dbi_path.with_suffix(dbi_path.suffix + ".bak")
    shutil.copy2(dbi_path, backup_path)

    conn = sqlite3.connect(str(dbi_path))
    conn.row_factory = sqlite3.Row
    try:
        zone = conn.execute(
            "SELECT ZoneID, Name FROM ZoneTbl WHERE LOWER(Name) = LOWER(?)",
            (zone_name.strip(),),
        ).fetchone()
        if zone is None:
            raise ValueError(f"Zone '{zone_name}' not found in ZoneTbl.")

        zone_id = int(zone["ZoneID"])
        rooms = conn.execute(
            "SELECT ObjID, X, Y, Z FROM ObjectTbl WHERE ZoneID = ?",
            (zone_id,),
        ).fetchall()
        if not rooms:
            return 0, 1, 1

        edges = conn.execute(
            """
            SELECT ABS(b.X - a.X) AS dx, ABS(b.Y - a.Y) AS dy
            FROM ExitTbl e
            JOIN ObjectTbl a ON a.ObjID = e.FromID
            JOIN ObjectTbl b ON b.ObjID = e.ToID
            WHERE a.ZoneID = ? AND b.ZoneID = ? AND a.Z = b.Z
            """,
            (zone_id, zone_id),
        ).fetchall()

        if factor_x is not None and factor_x >= 1:
            fx = factor_x
        else:
            dxs = [int(r["dx"]) for r in edges if int(r["dx"]) > 0]
            fx = max(1, round(statistics.median(dxs))) if dxs else 1

        if factor_y is not None and factor_y >= 1:
            fy = factor_y
        else:
            dys = [int(r["dy"]) for r in edges if int(r["dy"]) > 0]
            fy = max(1, round(statistics.median(dys))) if dys else 1

        if fx == 1 and fy == 1:
            return len(rooms), 1, 1

        updates = [
            (round(int(r["X"]) / fx), round(int(r["Y"]) / fy), int(r["ObjID"]))
            for r in rooms
        ]
        conn.executemany(
            "UPDATE ObjectTbl SET X = ?, Y = ? WHERE ObjID = ?",
            updates,
        )
        conn.commit()
        return len(updates), fx, fy
    finally:
        conn.close()

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compact 2x+ grid spacing in a specific zone of an Istari .dbi map."
    )
    parser.add_argument("dbi", type=Path, help="Path to Istari .dbi map file")
    parser.add_argument("zone", type=str, help="Exact zone name (e.g. 'South Gondor')")
    parser.add_argument(
        "--factor-x",
        type=int,
        default=None,
        help="Optional explicit X divisor (default: auto-detected from median step)",
    )
    parser.add_argument(
        "--factor-y",
        type=int,
        default=None,
        help="Optional explicit Y divisor (default: auto-detected from median step)",
    )
    args = parser.parse_args()
    count, fx, fy = compact_zone(
        args.dbi, args.zone, factor_x=args.factor_x, factor_y=args.factor_y
    )
    print(
        f"Updated {count} rooms in '{args.zone}' (scale factor X=/{fx}, Y=/{fy}). "
        f"Backup saved to {args.dbi}.bak"
    )

if __name__ == "__main__":
    main()
