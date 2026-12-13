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

MAP_EXTENSION = ".dbi"
MAP_FILE_FILTER = "Istari Map (*.dbi);;CMUD Map (*.dbm);;All Files (*)"


def default_map_path(profile_dir: Path, name: str = "map") -> Path:
    return profile_dir / f"{name}{MAP_EXTENSION}"


class MapDB:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON;")
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()

    def get_room_z(self, obj_id: int) -> int:
        row = self.conn.execute(
            "SELECT Z FROM ObjectTbl WHERE ObjID = ?", (obj_id,)
        ).fetchone()
        return int(row["Z"]) if row is not None else 0

    def get_rooms_on_level(self, z: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            """
            SELECT ObjID, ZoneID, Name, X, Y, Z, NoEnter, IsStub
            FROM ObjectTbl
            WHERE Z = ?
            ORDER BY ObjID
            """,
            (z,),
        ).fetchall()

    def get_exits_for_rooms(self, room_ids: list[int]) -> list[sqlite3.Row]:
        if not room_ids:
            return []
        placeholders = ",".join("?" for _ in room_ids)
        return self.conn.execute(
            f"""
            SELECT FromID, ToID, Dir, ExitType
            FROM ExitTbl
            WHERE FromID IN ({placeholders})
            """,
            room_ids,
        ).fetchall()


    def get_origin_room_id(self) -> int | None:
        row = self.conn.execute(
            """
            SELECT ObjID FROM ObjectTbl
            WHERE X = 0 AND Y = 0 AND Z = 0
            ORDER BY ObjID
            LIMIT 1
            """
        ).fetchone()
        if row is not None:
            return int(row["ObjID"])
        fallback = self.conn.execute(
            "SELECT ObjID FROM ObjectTbl ORDER BY ObjID LIMIT 1"
        ).fetchone()
        return int(fallback["ObjID"]) if fallback is not None else None


    def ensure_zone(self, name: str = "Default") -> int:
        cur = self.conn.execute(
            "SELECT ZoneID FROM ZoneTbl WHERE Name = ?", (name,)
        )
        row = cur.fetchone()
        if row is not None:
            return int(row["ZoneID"])
        cur = self.conn.execute(
            "INSERT INTO ZoneTbl (Name) VALUES (?)", (name,)
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def seed_initial_room(self, zone_name: str, short_desc: str) -> int:
        zone_id = self.ensure_zone(zone_name)
        return self.add_room(zone_id, short_desc, x=0, y=0, z=0)

    def save(self) -> None:
        self.conn.commit()

    def add_room(
        self,
        zone_id: int,
        short_name: str,
        x: int = 0,
        y: int = 0,
        z: int = 0,
        no_enter: bool = False,
        is_stub: bool = False,
    ) -> int:
        cur = self.conn.execute(
            """
            INSERT INTO ObjectTbl (ZoneID, Name, X, Y, Z, NoEnter, IsStub)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (zone_id, short_name, x, y, z, int(no_enter), int(is_stub)),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def get_room(self, obj_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            """
            SELECT ObjID, ZoneID, Name, X, Y, Z, NoEnter, IsStub
            FROM ObjectTbl
            WHERE ObjID = ?
            """,
            (obj_id,),
        ).fetchone()

    def get_linked_exit_target(self, from_id: int, direction: str) -> int | None:
        row = self.conn.execute(
            """
            SELECT ToID FROM ExitTbl
            WHERE FromID = ? AND Dir = ? AND ToID IS NOT NULL
            """,
            (from_id, direction.lower()),
        ).fetchone()
        return int(row["ToID"]) if row is not None else None

    def find_room_at(
        self, x: int, y: int, z: int, name: str
    ) -> int | None:
        row = self.conn.execute(
            """
            SELECT ObjID FROM ObjectTbl
            WHERE X = ? AND Y = ? AND Z = ? AND LOWER(Name) = LOWER(?)
            ORDER BY ObjID
            LIMIT 1
            """,
            (x, y, z, name.strip()),
        ).fetchone()
        return int(row["ObjID"]) if row is not None else None


    def upsert_exit(
        self,
        from_id: int,
        direction: str,
        exit_type: str = "walk",
        to_id: int | None = None,
        cost: float = 1.0,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO ExitTbl (FromID, ToID, Dir, ExitType, Cost)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(FromID, Dir) DO UPDATE SET
                ToID = COALESCE(excluded.ToID, ExitTbl.ToID),
                ExitType = excluded.ExitType,
                Cost = excluded.Cost
            """,
            (from_id, to_id, direction.lower(), exit_type, cost),
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
