from pathlib import Path
import sqlite3

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ZoneTbl (
    ZoneID INTEGER PRIMARY KEY AUTOINCREMENT,
    Name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS ObjectTbl (
    ObjID INTEGER PRIMARY KEY AUTOINCREMENT,
    ZoneID INTEGER NOT NULL,
    Name TEXT NOT NULL,
    X INTEGER NOT NULL DEFAULT 0,
    Y INTEGER NOT NULL DEFAULT 0,
    Z INTEGER NOT NULL DEFAULT 0,
    NoEnter INTEGER NOT NULL DEFAULT 0,
    IsStub INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (ZoneID) REFERENCES ZoneTbl(ZoneID)
);

CREATE TABLE IF NOT EXISTS ExitTbl (
    ExitID INTEGER PRIMARY KEY AUTOINCREMENT,
    FromID INTEGER NOT NULL,
    ToID INTEGER,
    Dir TEXT NOT NULL,
    ExitType TEXT NOT NULL DEFAULT 'walk',
    Cost REAL NOT NULL DEFAULT 1.0,
    FOREIGN KEY (FromID) REFERENCES ObjectTbl(ObjID),
    FOREIGN KEY (ToID) REFERENCES ObjectTbl(ObjID),
    UNIQUE (FromID, Dir)
);
"""


class MapDB:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def save(self) -> None:
        self.conn.commit()

    def ensure_zone(self, name: str) -> int:
        clean = name.strip()
        row = self.conn.execute(
            "SELECT ZoneID FROM ZoneTbl WHERE Name = ?",
            (clean,),
        ).fetchone()
        if row is not None:
            return int(row["ZoneID"])
        cur = self.conn.execute(
            "INSERT INTO ZoneTbl (Name) VALUES (?)",
            (clean,),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def add_room(
        self,
        zone_id: int,
        name: str,
        x: int = 0,
        y: int = 0,
        z: int = 0,
        no_enter: int = 0,
        is_stub: int = 0,
    ) -> int:
        cur = self.conn.execute(
            """
            INSERT INTO ObjectTbl (ZoneID, Name, X, Y, Z, NoEnter, IsStub)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(zone_id),
                name.strip(),
                int(x),
                int(y),
                int(z),
                int(no_enter),
                int(is_stub),
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def seed_initial_room(self, zone_name: str, room_name: str) -> int:
        zone_id = self.ensure_zone(zone_name)
        existing = self.conn.execute(
            "SELECT ObjID FROM ObjectTbl ORDER BY ObjID LIMIT 1"
        ).fetchone()
        if existing is not None:
            return int(existing["ObjID"])
        return self.add_room(zone_id, room_name, x=0, y=0, z=0)

    def get_origin_room_id(self) -> int | None:
        row = self.conn.execute(
            "SELECT ObjID FROM ObjectTbl ORDER BY ObjID LIMIT 1"
        ).fetchone()
        return int(row["ObjID"]) if row is not None else None

    def get_room(self, obj_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM ObjectTbl WHERE ObjID = ?",
            (int(obj_id),),
        ).fetchone()

    def update_room_coords(
        self, obj_id: int, x: int, y: int, z: int | None = None
    ) -> None:
        if z is None:
            self.conn.execute(
                "UPDATE ObjectTbl SET X = ?, Y = ? WHERE ObjID = ?",
                (int(x), int(y), int(obj_id)),
            )
        else:
            self.conn.execute(
                "UPDATE ObjectTbl SET X = ?, Y = ?, Z = ? WHERE ObjID = ?",
                (int(x), int(y), int(z), int(obj_id)),
            )
        self.conn.commit()

    def get_all_zones(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT ZoneID, Name FROM ZoneTbl ORDER BY ZoneID"
        ).fetchall()

    def update_room(
        self,
        obj_id: int,
        zone_id: int,
        name: str,
        x: int,
        y: int,
        z: int,
        no_enter: int,
        is_stub: int,
    ) -> None:
        self.conn.execute(
            """
            UPDATE ObjectTbl
            SET ZoneID = ?, Name = ?, X = ?, Y = ?, Z = ?,
                NoEnter = ?, IsStub = ?
            WHERE ObjID = ?
            """,
            (
                int(zone_id),
                name.strip(),
                int(x),
                int(y),
                int(z),
                int(no_enter),
                int(is_stub),
                int(obj_id),
            ),
        )
        self.conn.commit()

    def unlink_exit(self, exit_id: int) -> None:
        self.conn.execute(
            "UPDATE ExitTbl SET ToID = NULL WHERE ExitID = ?",
            (int(exit_id),),
        )
        self.conn.commit()

    def delete_exit(self, exit_id: int) -> None:
        self.conn.execute(
            "DELETE FROM ExitTbl WHERE ExitID = ?",
            (int(exit_id),),
        )
        self.conn.commit()

    def find_room_at(
        self, x: int, y: int, z: int, name: str
    ) -> int | None:
        row = self.conn.execute(
            """
            SELECT ObjID
            FROM ObjectTbl
            WHERE X = ? AND Y = ? AND Z = ? AND LOWER(Name) = LOWER(?)
            ORDER BY ObjID
            LIMIT 1
            """,
            (int(x), int(y), int(z), name.strip()),
        ).fetchone()
        return int(row["ObjID"]) if row is not None else None

    def get_linked_exit_target(
        self, from_id: int, direction: str
    ) -> int | None:
        row = self.conn.execute(
            """
            SELECT ToID
            FROM ExitTbl
            WHERE FromID = ? AND LOWER(Dir) = LOWER(?)
            LIMIT 1
            """,
            (int(from_id), direction.strip()),
        ).fetchone()
        if row is None or row["ToID"] is None:
            return None
        return int(row["ToID"])

    def find_rooms_by_name(
        self, name: str, zone_id: int | None = None
    ) -> list[sqlite3.Row]:
        clean = name.strip()
        if zone_id is not None:
            exact = self.conn.execute(
                """
                SELECT o.ObjID, o.ZoneID, z.Name AS ZoneName, o.Name
                FROM ObjectTbl o
                JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
                WHERE o.ZoneID = ? AND LOWER(o.Name) = LOWER(?)
                ORDER BY o.ObjID
                """,
                (int(zone_id), clean),
            ).fetchall()
            if exact:
                return exact
            return self.conn.execute(
                """
                SELECT o.ObjID, o.ZoneID, z.Name AS ZoneName, o.Name
                FROM ObjectTbl o
                JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
                WHERE o.ZoneID = ? AND LOWER(o.Name) LIKE LOWER(?)
                ORDER BY o.ObjID
                """,
                (int(zone_id), f"%{clean}%"),
            ).fetchall()

        exact = self.conn.execute(
            """
            SELECT o.ObjID, o.ZoneID, z.Name AS ZoneName, o.Name
            FROM ObjectTbl o
            JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
            WHERE LOWER(o.Name) = LOWER(?)
            ORDER BY o.ObjID
            """,
            (clean,),
        ).fetchall()
        if exact:
            return exact
        return self.conn.execute(
            """
            SELECT o.ObjID, o.ZoneID, z.Name AS ZoneName, o.Name
            FROM ObjectTbl o
            JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
            WHERE LOWER(o.Name) LIKE LOWER(?)
            ORDER BY o.ObjID
            """,
            (f"%{clean}%",),
        ).fetchall()

    def get_routing_graph(
        self, walk_only: bool = True
    ) -> tuple[dict[int, dict], list[tuple[int, int, str, float]]]:
        room_rows = self.conn.execute(
            "SELECT ObjID, ZoneID, Name, NoEnter, IsStub FROM ObjectTbl"
        ).fetchall()
        rooms = {
            int(r["ObjID"]): {
                "zone_id": int(r["ZoneID"]),
                "name": str(r["Name"]),
                "no_enter": bool(r["NoEnter"]),
                "is_stub": bool(r["IsStub"]),
            }
            for r in room_rows
        }

        if walk_only:
            exit_rows = self.conn.execute(
                """
                SELECT FromID, ToID, Dir, Cost
                FROM ExitTbl
                WHERE ToID IS NOT NULL AND LOWER(ExitType) = 'walk'
                """
            ).fetchall()
        else:
            exit_rows = self.conn.execute(
                """
                SELECT FromID, ToID, Dir, Cost
                FROM ExitTbl
                WHERE ToID IS NOT NULL
                """
            ).fetchall()

        edges = [
            (
                int(e["FromID"]),
                int(e["ToID"]),
                str(e["Dir"]).strip().lower(),
                float(e["Cost"]),
            )
            for e in exit_rows
        ]
        return rooms, edges


    def upsert_exit(
        self,
        from_id: int,
        direction: str,
        exit_type: str = "walk",
        to_id: int | None = None,
        cost: float = 1.0,
    ) -> None:
        clean_dir = direction.strip().lower()
        clean_type = (exit_type or "walk").strip().lower()
        self.conn.execute(
            """
            INSERT INTO ExitTbl (FromID, ToID, Dir, ExitType, Cost)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(FromID, Dir) DO UPDATE SET
                ToID = COALESCE(excluded.ToID, ExitTbl.ToID),
                ExitType = excluded.ExitType,
                Cost = excluded.Cost
            """,
            (int(from_id), to_id, clean_dir, clean_type, float(cost)),
        )
        self.conn.commit()

    def get_rooms_on_level(
        self, z: int, zone_id: int | None = None
    ) -> list[sqlite3.Row]:
        if zone_id is not None:
            return self.conn.execute(
                """
                SELECT o.ObjID, o.ZoneID, z.Name AS ZoneName,
                       o.Name, o.X, o.Y, o.Z, o.NoEnter, o.IsStub
                FROM ObjectTbl o
                JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
                WHERE o.Z = ? AND o.ZoneID = ?
                ORDER BY o.ObjID
                """,
                (int(z), int(zone_id)),
            ).fetchall()
        return self.conn.execute(
            """
            SELECT o.ObjID, o.ZoneID, z.Name AS ZoneName,
                   o.Name, o.X, o.Y, o.Z, o.NoEnter, o.IsStub
            FROM ObjectTbl o
            JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
            WHERE o.Z = ?
            ORDER BY o.ObjID
            """,
            (int(z),),
        ).fetchall()

    def get_exits_for_rooms(self, room_ids: list[int]) -> list[sqlite3.Row]:
        if not room_ids:
            return []
        placeholders = ",".join("?" for _ in room_ids)
        return self.conn.execute(
            f"""
            SELECT ExitID, FromID, ToID, Dir, ExitType, Cost
            FROM ExitTbl
            WHERE FromID IN ({placeholders})
            ORDER BY ExitID
            """,
            [int(rid) for rid in room_ids],
        ).fetchall()
