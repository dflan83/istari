from pathlib import Path
import sqlite3

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ZoneTbl (
    ZoneID INTEGER PRIMARY KEY AUTOINCREMENT,
    Name TEXT NOT NULL UNIQUE,
    ScriptClass TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS ObjectTbl (
    ObjID INTEGER PRIMARY KEY AUTOINCREMENT,
    ZoneID INTEGER NOT NULL,
    RoomName TEXT NOT NULL,
    RoomID TEXT NOT NULL DEFAULT '',
    X INTEGER NOT NULL DEFAULT 0,
    Y INTEGER NOT NULL DEFAULT 0,
    Z INTEGER NOT NULL DEFAULT 0,
    NoEnter INTEGER NOT NULL DEFAULT 0,
    IsStub INTEGER NOT NULL DEFAULT 0,
    RoomCost REAL NOT NULL DEFAULT 0.0,
    RoomNote TEXT NOT NULL DEFAULT '',
    RoomType TEXT NOT NULL DEFAULT '',
    RoomAlign TEXT NOT NULL DEFAULT 'neutral',
    RoomGraphic TEXT NOT NULL DEFAULT '',
    RoomGraphicBorder TEXT NOT NULL DEFAULT '',
    ScriptClass TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (ZoneID) REFERENCES ZoneTbl(ZoneID)
);

CREATE TABLE IF NOT EXISTS ExitTbl (
    ExitID INTEGER PRIMARY KEY AUTOINCREMENT,
    FromID INTEGER NOT NULL,
    ToID INTEGER,
    Dir TEXT NOT NULL,
    ExitCommand TEXT NOT NULL DEFAULT '',
    ExitType TEXT NOT NULL DEFAULT 'walk',
    ExitCost REAL NOT NULL DEFAULT 1.0,
    FOREIGN KEY (FromID) REFERENCES ObjectTbl(ObjID),
    FOREIGN KEY (ToID) REFERENCES ObjectTbl(ObjID),
    UNIQUE (FromID, Dir)
);

CREATE TABLE IF NOT EXISTS RoomNameTbl (
    NameID INTEGER PRIMARY KEY AUTOINCREMENT,
    ObjID INTEGER NOT NULL,
    RoomName TEXT NOT NULL,
    FOREIGN KEY (ObjID) REFERENCES ObjectTbl(ObjID) ON DELETE CASCADE,
    UNIQUE (ObjID, RoomName)
);

"""


class MapDB:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA_SQL)
        self._migrate_schema()
        self.conn.commit()
        self._local_rev: int = 0
        self._rx_graph_cache: dict[tuple[bool, tuple[int, int]], object] = {}

    @property
    def revision(self) -> tuple[int, int]:
        row = self.conn.execute("PRAGMA data_version").fetchone()
        db_ver = int(row[0]) if row is not None else 0
        return (self._local_rev, db_ver)

    def _commit(self) -> None:
        self.conn.commit()
        self._local_rev += 1
        self._rx_graph_cache.clear()

    def _migrate_schema(self) -> None:
        zone_cols = {
            row["name"]
            for row in self.conn.execute("PRAGMA table_info(ZoneTbl)").fetchall()
        }
        if "ScriptClass" not in zone_cols:
            self.conn.execute(
                "ALTER TABLE ZoneTbl ADD COLUMN ScriptClass TEXT NOT NULL DEFAULT ''"
            )

        obj_cols = {
            row["name"]
            for row in self.conn.execute("PRAGMA table_info(ObjectTbl)").fetchall()
        }

        if "Name" in obj_cols and "RoomName" not in obj_cols:
            self.conn.execute("ALTER TABLE ObjectTbl RENAME COLUMN Name TO RoomName")
            obj_cols.remove("Name")
            obj_cols.add("RoomName")
        if "Cost" in obj_cols and "RoomCost" not in obj_cols:
            self.conn.execute("ALTER TABLE ObjectTbl RENAME COLUMN Cost TO RoomCost")
            obj_cols.remove("Cost")
            obj_cols.add("RoomCost")
        if "Note" in obj_cols and "RoomNote" not in obj_cols:
            self.conn.execute("ALTER TABLE ObjectTbl RENAME COLUMN Note TO RoomNote")
            obj_cols.remove("Note")
            obj_cols.add("RoomNote")

        obj_migrations = [
            ("RoomID", "TEXT NOT NULL DEFAULT ''"),
            ("RoomCost", "REAL NOT NULL DEFAULT 0.0"),
            ("RoomNote", "TEXT NOT NULL DEFAULT ''"),
            ("RoomType", "TEXT NOT NULL DEFAULT ''"),
            ("RoomAlign", "TEXT NOT NULL DEFAULT 'neutral'"),
            ("RoomGraphic", "TEXT NOT NULL DEFAULT ''"),
            ("RoomGraphicBorder", "TEXT NOT NULL DEFAULT ''"),
            ("ScriptClass", "TEXT NOT NULL DEFAULT ''"),
        ]
        for col, col_def in obj_migrations:
            if col not in obj_cols:
                self.conn.execute(
                    f"ALTER TABLE ObjectTbl ADD COLUMN {col} {col_def}"
                )

        exit_cols = {
            row["name"]
            for row in self.conn.execute("PRAGMA table_info(ExitTbl)").fetchall()
        }
        if "Command" in exit_cols and "ExitCommand" not in exit_cols:
            self.conn.execute(
                "ALTER TABLE ExitTbl RENAME COLUMN Command TO ExitCommand"
            )
            exit_cols.remove("Command")
            exit_cols.add("ExitCommand")
        if "Cost" in exit_cols and "ExitCost" not in exit_cols:
            self.conn.execute(
                "ALTER TABLE ExitTbl RENAME COLUMN Cost TO ExitCost"
            )
            exit_cols.remove("Cost")
            exit_cols.add("ExitCost")

        if "ExitCommand" not in exit_cols:
            self.conn.execute(
                "ALTER TABLE ExitTbl ADD COLUMN ExitCommand TEXT NOT NULL DEFAULT ''"
            )
        if "ExitCost" not in exit_cols:
            self.conn.execute(
                "ALTER TABLE ExitTbl ADD COLUMN ExitCost REAL NOT NULL DEFAULT 1.0"
            )

        rn_cols = {
            row["name"]
            for row in self.conn.execute("PRAGMA table_info(RoomNameTbl)").fetchall()
        }
        if "Name" in rn_cols and "RoomName" not in rn_cols:
            self.conn.execute(
                "ALTER TABLE RoomNameTbl RENAME COLUMN Name TO RoomName"
            )

        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_object_roomid ON ObjectTbl(RoomID)"
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_object_zone_z ON ObjectTbl(ZoneID, Z)"
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_roomname_name ON RoomNameTbl(RoomName)"
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_exit_from_to ON ExitTbl(FromID, ToID)"
        )

    def close(self) -> None:
        self.conn.close()

    def save(self) -> None:
        self._commit()

    # --- Zones ---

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
        self._commit()
        return int(cur.lastrowid)

    def get_all_zones(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT ZoneID, Name, ScriptClass FROM ZoneTbl ORDER BY ZoneID"
        ).fetchall()

    def get_zone_script_class(self, zone_id: int) -> str:
        row = self.conn.execute(
            "SELECT ScriptClass FROM ZoneTbl WHERE ZoneID = ?",
            (int(zone_id),),
        ).fetchone()
        return str(row["ScriptClass"]).strip() if row is not None else ""

    def set_zone_script_class(self, zone_id: int, script_class: str) -> None:
        self.conn.execute(
            "UPDATE ZoneTbl SET ScriptClass = ? WHERE ZoneID = ?",
            (script_class.strip(), int(zone_id)),
        )
        self._commit()

    def get_script_bindings(self) -> tuple[dict[int, str], dict[int, str]]:
        """Return ({zone_id: script_class}, {obj_id: script_class}) for non-empty bindings."""
        zone_rows = self.conn.execute(
            "SELECT ZoneID, ScriptClass FROM ZoneTbl WHERE ScriptClass != ''"
        ).fetchall()
        room_rows = self.conn.execute(
            "SELECT ObjID, ScriptClass FROM ObjectTbl WHERE ScriptClass != ''"
        ).fetchall()
        zones = {int(r["ZoneID"]): str(r["ScriptClass"]).strip() for r in zone_rows}
        rooms = {int(r["ObjID"]): str(r["ScriptClass"]).strip() for r in room_rows}
        return zones, rooms
    def clear_script_class_prefix(self, prefix: str) -> int:
        """Clear ZoneTbl/ObjectTbl ScriptClass matching `prefix` or `prefix/*`."""
        clean = prefix.strip()
        if not clean:
            return 0
        sub = f"{clean}/%"
        cur_z = self.conn.execute(
            "UPDATE ZoneTbl SET ScriptClass = '' WHERE ScriptClass = ? OR ScriptClass LIKE ?",
            (clean, sub),
        )
        cur_r = self.conn.execute(
            "UPDATE ObjectTbl SET ScriptClass = '' WHERE ScriptClass = ? OR ScriptClass LIKE ?",
            (clean, sub),
        )
        total = cur_z.rowcount + cur_r.rowcount
        if total > 0:
            self._commit()
        return total

    def prune_invalid_script_classes(self, valid_classes: set[str]) -> int:
        """Clear any ZoneTbl/ObjectTbl ScriptClass not present in `valid_classes`."""
        zones, rooms = self.get_script_bindings()
        bad_zones = [zid for zid, cls in zones.items() if cls not in valid_classes]
        bad_rooms = [oid for oid, cls in rooms.items() if cls not in valid_classes]
        if not bad_zones and not bad_rooms:
            return 0
        for zid in bad_zones:
            self.conn.execute(
                "UPDATE ZoneTbl SET ScriptClass = '' WHERE ZoneID = ?",
                (zid,),
            )
        for oid in bad_rooms:
            self.conn.execute(
                "UPDATE ObjectTbl SET ScriptClass = '' WHERE ObjID = ?",
                (oid,),
            )
        self._commit()
        return len(bad_zones) + len(bad_rooms)


    # --- Rooms (CRUD) ---

    def add_room(
        self,
        zone_id: int,
        name: str,
        x: int = 0,
        y: int = 0,
        z: int = 0,
        no_enter: int = 0,
        is_stub: int = 0,
        room_id: str = "",
        room_cost: float = 0.0,
        room_note: str = "",
        room_type: str = "",
        room_align: str = "neutral",
        room_graphic: str = "",
        room_graphic_border: str = "",
        script_class: str = "",
    ) -> int:
        clean_align = room_align.strip().lower() or "neutral"
        cur = self.conn.execute(
            """
            INSERT INTO ObjectTbl (
                ZoneID, RoomName, RoomID, X, Y, Z,
                NoEnter, IsStub, RoomCost, RoomNote,
                RoomType, RoomAlign, RoomGraphic, RoomGraphicBorder,
                ScriptClass
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(zone_id),
                name.strip(),
                room_id.strip(),
                int(x),
                int(y),
                int(z),
                int(no_enter),
                int(is_stub),
                float(room_cost),
                room_note.strip(),
                room_type.strip().lower(),
                clean_align,
                room_graphic.strip(),
                room_graphic_border.strip(),
                script_class.strip(),
            ),
        )
        self._commit()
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
            """
            SELECT o.*, z.Name AS ZoneName, z.ScriptClass AS ZoneScriptClass
            FROM ObjectTbl o
            JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
            WHERE o.ObjID = ?
            """,
            (int(obj_id),),
        ).fetchone()

    def delete_room(self, obj_id: int) -> bool:
        target_id = int(obj_id)
        existing = self.conn.execute(
            "SELECT ObjID FROM ObjectTbl WHERE ObjID = ?",
            (target_id,),
        ).fetchone()
        if existing is None:
            return False
        self.conn.execute(
            "UPDATE ExitTbl SET ToID = NULL WHERE ToID = ?",
            (target_id,),
        )
        self.conn.execute(
            "DELETE FROM ExitTbl WHERE FromID = ?",
            (target_id,),
        )
        self.conn.execute(
            "DELETE FROM RoomNameTbl WHERE ObjID = ?",
            (target_id,),
        )
        self.conn.execute(
            "DELETE FROM ObjectTbl WHERE ObjID = ?",
            (target_id,),
        )
        self._commit()
        return True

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
        self._commit()

    def move_rooms_by_delta(
        self, obj_ids: list[int], dx: int, dy: int
    ) -> None:
        if not obj_ids or (dx == 0 and dy == 0):
            return
        unique_ids = list({int(oid) for oid in obj_ids})
        placeholders = ",".join("?" for _ in unique_ids)
        self.conn.execute(
            f"""
            UPDATE ObjectTbl
            SET X = X + ?, Y = Y + ?
            WHERE ObjID IN ({placeholders})
            """,
            [int(dx), int(dy), *unique_ids],
        )
        self._commit()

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
        room_id: str | None = None,
        room_cost: float | None = None,
        room_note: str | None = None,
        room_type: str | None = None,
        room_align: str | None = None,
        room_graphic: str | None = None,
        room_graphic_border: str | None = None,
        script_class: str | None = None,
    ) -> None:
        fields = [
            "ZoneID = ?",
            "RoomName = ?",
            "X = ?",
            "Y = ?",
            "Z = ?",
            "NoEnter = ?",
            "IsStub = ?",
        ]
        params: list[object] = [
            int(zone_id),
            name.strip(),
            int(x),
            int(y),
            int(z),
            int(no_enter),
            int(is_stub),
        ]

        if room_id is not None:
            fields.append("RoomID = ?")
            params.append(room_id.strip())
        if room_cost is not None:
            fields.append("RoomCost = ?")
            params.append(float(room_cost))
        if room_note is not None:
            fields.append("RoomNote = ?")
            params.append(room_note.strip())
        if room_type is not None:
            fields.append("RoomType = ?")
            params.append(room_type.strip().lower())
        if room_align is not None:
            fields.append("RoomAlign = ?")
            params.append(room_align.strip().lower() or "neutral")
        if room_graphic is not None:
            fields.append("RoomGraphic = ?")
            params.append(room_graphic.strip())
        if room_graphic_border is not None:
            fields.append("RoomGraphicBorder = ?")
            params.append(room_graphic_border.strip())
        if script_class is not None:
            fields.append("ScriptClass = ?")
            params.append(script_class.strip())

        params.append(int(obj_id))
        self.conn.execute(
            f"UPDATE ObjectTbl SET {', '.join(fields)} WHERE ObjID = ?",
            params,
        )
        self._commit()

    # --- Room Metadata Setters ---

    def set_room_id(self, obj_id: int, room_id: str) -> None:
        self.conn.execute(
            "UPDATE ObjectTbl SET RoomID = ? WHERE ObjID = ?",
            (room_id.strip(), int(obj_id)),
        )
        self._commit()

    def set_room_cost(self, obj_id: int, room_cost: float) -> None:
        self.conn.execute(
            "UPDATE ObjectTbl SET RoomCost = ? WHERE ObjID = ?",
            (float(room_cost), int(obj_id)),
        )
        self._commit()

    def set_room_name(self, obj_id: int, room_name: str) -> None:
        self.conn.execute(
            "UPDATE ObjectTbl SET RoomName = ? WHERE ObjID = ?",
            (room_name.strip(), int(obj_id)),
        )
        self._commit()

    def set_room_zone(self, obj_id: int, zone_id: int) -> None:
        self.conn.execute(
            "UPDATE ObjectTbl SET ZoneID = ? WHERE ObjID = ?",
            (int(zone_id), int(obj_id)),
        )
        self._commit()

    def set_room_zone_name(self, obj_id: int, zone_name: str) -> int:
        zone_id = self.ensure_zone(zone_name)
        self.set_room_zone(obj_id, zone_id)
        return zone_id

    def set_room_flag(self, obj_id: int, flag: str, enabled: bool) -> bool:
        clean = flag.strip().lower()
        col_map = {
            "noenter": "NoEnter",
            "no_enter": "NoEnter",
            "stub": "IsStub",
            "isstub": "IsStub",
            "is_stub": "IsStub",
        }
        col = col_map.get(clean)
        if col is None:
            return False
        self.conn.execute(
            f"UPDATE ObjectTbl SET {col} = ? WHERE ObjID = ?",
            (1 if enabled else 0, int(obj_id)),
        )
        self._commit()
        return True

    def set_room_note(self, obj_id: int, room_note: str) -> None:
        self.conn.execute(
            "UPDATE ObjectTbl SET RoomNote = ? WHERE ObjID = ?",
            (room_note.strip(), int(obj_id)),
        )
        self._commit()

    def set_room_type(self, obj_id: int, room_type: str) -> None:
        self.conn.execute(
            "UPDATE ObjectTbl SET RoomType = ? WHERE ObjID = ?",
            (room_type.strip().lower(), int(obj_id)),
        )
        self._commit()

    def set_room_align(self, obj_id: int, room_align: str) -> None:
        clean_align = room_align.strip().lower() or "neutral"
        self.conn.execute(
            "UPDATE ObjectTbl SET RoomAlign = ? WHERE ObjID = ?",
            (clean_align, int(obj_id)),
        )
        self._commit()

    def set_room_graphic(self, obj_id: int, room_graphic: str) -> None:
        self.conn.execute(
            "UPDATE ObjectTbl SET RoomGraphic = ? WHERE ObjID = ?",
            (room_graphic.strip(), int(obj_id)),
        )
        self._commit()

    def set_room_graphic_border(
        self, obj_id: int, room_graphic_border: str
    ) -> None:
        self.conn.execute(
            "UPDATE ObjectTbl SET RoomGraphicBorder = ? WHERE ObjID = ?",
            (room_graphic_border.strip(), int(obj_id)),
        )
        self._commit()

    def set_room_script_class(self, obj_id: int, script_class: str) -> None:
        self.conn.execute(
            "UPDATE ObjectTbl SET ScriptClass = ? WHERE ObjID = ?",
            (script_class.strip(), int(obj_id)),
        )
        self._commit()
    # --- Alternate / Day-Night Room Names (RoomNameTbl) ---

    def add_room_name(self, obj_id: int, alt_name: str) -> None:
        clean = alt_name.strip()
        if not clean:
            return
        self.conn.execute(
            """
            INSERT INTO RoomNameTbl (ObjID, RoomName)
            VALUES (?, ?)
            ON CONFLICT(ObjID, RoomName) DO NOTHING
            """,
            (int(obj_id), clean),
        )
        self._commit()

    def remove_room_name(self, obj_id: int, alt_name: str) -> None:
        self.conn.execute(
            """
            DELETE FROM RoomNameTbl
            WHERE ObjID = ? AND LOWER(RoomName) = LOWER(?)
            """,
            (int(obj_id), alt_name.strip()),
        )
        self._commit()

    def get_room_names(self, obj_id: int) -> list[str]:
        rows = self.conn.execute(
            "SELECT RoomName FROM RoomNameTbl WHERE ObjID = ? ORDER BY NameID",
            (int(obj_id),),
        ).fetchall()
        return [str(r["RoomName"]) for r in rows]

    # --- Exit CRUD & Linking ---

    def unlink_exit(self, exit_id: int) -> None:
        self.conn.execute(
            "UPDATE ExitTbl SET ToID = NULL WHERE ExitID = ?",
            (int(exit_id),),
        )
        self._commit()

    def delete_exit(self, exit_id: int) -> None:
        self.conn.execute(
            "DELETE FROM ExitTbl WHERE ExitID = ?",
            (int(exit_id),),
        )
        self._commit()

    def unlink_exit_dir(self, from_id: int, direction: str) -> bool:
        cur = self.conn.execute(
            """
            UPDATE ExitTbl
            SET ToID = NULL
            WHERE FromID = ? AND LOWER(Dir) = LOWER(?)
            """,
            (int(from_id), direction.strip()),
        )
        self._commit()
        return cur.rowcount > 0

    def delete_exit_dir(self, from_id: int, direction: str) -> bool:
        cur = self.conn.execute(
            """
            DELETE FROM ExitTbl
            WHERE FromID = ? AND LOWER(Dir) = LOWER(?)
            """,
            (int(from_id), direction.strip()),
        )
        self._commit()
        return cur.rowcount > 0

    def set_exit_cost(
        self, from_id: int, direction: str, exit_cost: float
    ) -> bool:
        cur = self.conn.execute(
            """
            UPDATE ExitTbl
            SET ExitCost = ?
            WHERE FromID = ? AND LOWER(Dir) = LOWER(?)
            """,
            (float(exit_cost), int(from_id), direction.strip()),
        )
        self._commit()
        return cur.rowcount > 0

    def set_exit_command(
        self, from_id: int, direction: str, exit_command: str
    ) -> bool:
        cur = self.conn.execute(
            """
            UPDATE ExitTbl
            SET ExitCommand = ?
            WHERE FromID = ? AND LOWER(Dir) = LOWER(?)
            """,
            (exit_command.strip(), int(from_id), direction.strip()),
        )
        self._commit()
        return cur.rowcount > 0

    def get_exit_by_dir(
        self, from_id: int, direction: str
    ) -> sqlite3.Row | None:
        return self.conn.execute(
            """
            SELECT *
            FROM ExitTbl
            WHERE FromID = ? AND LOWER(Dir) = LOWER(?)
            LIMIT 1
            """,
            (int(from_id), direction.strip()),
        ).fetchone()

    def upsert_exit(
        self,
        from_id: int,
        direction: str,
        exit_type: str = "walk",
        to_id: int | None = None,
        cost: float = 1.0,
        command: str = "",
        allow_clear_target: bool = False,
    ) -> None:
        clean_dir = direction.strip().lower()
        clean_type = (exit_type or "walk").strip().lower()
        clean_cmd = command.strip()

        if allow_clear_target:
            self.conn.execute(
                """
                INSERT INTO ExitTbl (FromID, ToID, Dir, ExitCommand, ExitType, ExitCost)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(FromID, Dir) DO UPDATE SET
                    ToID = excluded.ToID,
                    ExitCommand = excluded.ExitCommand,
                    ExitType = excluded.ExitType,
                    ExitCost = excluded.ExitCost
                """,
                (int(from_id), to_id, clean_dir, clean_cmd, clean_type, float(cost)),
            )
        else:
            self.conn.execute(
                """
                INSERT INTO ExitTbl (FromID, ToID, Dir, ExitCommand, ExitType, ExitCost)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(FromID, Dir) DO UPDATE SET
                    ToID = COALESCE(excluded.ToID, ExitTbl.ToID),
                    ExitCommand = CASE
                        WHEN excluded.ExitCommand != '' THEN excluded.ExitCommand
                        ELSE ExitTbl.ExitCommand
                    END,
                    ExitType = excluded.ExitType,
                    ExitCost = excluded.ExitCost
                """,
                (int(from_id), to_id, clean_dir, clean_cmd, clean_type, float(cost)),
            )
        self._commit()
    # --- Room Lookups & Queries ---

    def find_unique_room_by_name(self, name: str) -> int | None:
        """Return ObjID iff exact room name (or alt RoomNameTbl) matches one room globally."""
        clean = name.strip()
        if not clean:
            return None
        rows = self.conn.execute(
            """
            SELECT DISTINCT o.ObjID
            FROM ObjectTbl o
            LEFT JOIN RoomNameTbl rn ON rn.ObjID = o.ObjID
            WHERE LOWER(o.RoomName) = LOWER(?) OR LOWER(rn.RoomName) = LOWER(?)
            LIMIT 2
            """,
            (clean, clean),
        ).fetchall()
        return int(rows[0]["ObjID"]) if len(rows) == 1 else None


    def find_room_at(
        self, x: int, y: int, z: int, name: str
    ) -> int | None:
        clean = name.strip()
        row = self.conn.execute(
            """
            SELECT ObjID
            FROM ObjectTbl
            WHERE X = ? AND Y = ? AND Z = ? AND LOWER(RoomName) = LOWER(?)
            ORDER BY ObjID
            LIMIT 1
            """,
            (int(x), int(y), int(z), clean),
        ).fetchone()
        if row is not None:
            return int(row["ObjID"])

        alt_row = self.conn.execute(
            """
            SELECT o.ObjID
            FROM ObjectTbl o
            JOIN RoomNameTbl rn ON rn.ObjID = o.ObjID
            WHERE o.X = ? AND o.Y = ? AND o.Z = ? AND LOWER(rn.RoomName) = LOWER(?)
            ORDER BY o.ObjID
            LIMIT 1
            """,
            (int(x), int(y), int(z), clean),
        ).fetchone()
        return int(alt_row["ObjID"]) if alt_row is not None else None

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

    def find_rooms_by_room_id(
        self, room_id: str, zone_id: int | None = None
    ) -> list[sqlite3.Row]:
        clean = room_id.strip()
        if not clean:
            return []
        if zone_id is not None:
            return self.conn.execute(
                """
                SELECT o.ObjID, o.ZoneID, z.Name AS ZoneName, o.RoomName, o.RoomID
                FROM ObjectTbl o
                JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
                WHERE o.ZoneID = ? AND LOWER(o.RoomID) = LOWER(?)
                ORDER BY o.ObjID
                """,
                (int(zone_id), clean),
            ).fetchall()
        return self.conn.execute(
            """
            SELECT o.ObjID, o.ZoneID, z.Name AS ZoneName, o.RoomName, o.RoomID
            FROM ObjectTbl o
            JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
            WHERE LOWER(o.RoomID) = LOWER(?)
            ORDER BY o.ObjID
            """,
            (clean,),
        ).fetchall()

    def find_rooms_by_name(
        self, name: str, zone_id: int | None = None
    ) -> list[sqlite3.Row]:
        clean = name.strip()
        if zone_id is not None:
            exact = self.conn.execute(
                """
                SELECT DISTINCT o.ObjID, o.ZoneID, z.Name AS ZoneName, o.RoomName, o.RoomID
                FROM ObjectTbl o
                JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
                LEFT JOIN RoomNameTbl rn ON rn.ObjID = o.ObjID
                WHERE o.ZoneID = ?
                  AND (LOWER(o.RoomName) = LOWER(?) OR LOWER(rn.RoomName) = LOWER(?))
                ORDER BY o.ObjID
                """,
                (int(zone_id), clean, clean),
            ).fetchall()
            if exact:
                return exact
            return self.conn.execute(
                """
                SELECT DISTINCT o.ObjID, o.ZoneID, z.Name AS ZoneName, o.RoomName, o.RoomID
                FROM ObjectTbl o
                JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
                LEFT JOIN RoomNameTbl rn ON rn.ObjID = o.ObjID
                WHERE o.ZoneID = ?
                  AND (LOWER(o.RoomName) LIKE LOWER(?) OR LOWER(rn.RoomName) LIKE LOWER(?))
                ORDER BY o.ObjID
                """,
                (int(zone_id), f"%{clean}%", f"%{clean}%"),
            ).fetchall()

        exact = self.conn.execute(
            """
            SELECT DISTINCT o.ObjID, o.ZoneID, z.Name AS ZoneName, o.RoomName, o.RoomID
            FROM ObjectTbl o
            JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
            LEFT JOIN RoomNameTbl rn ON rn.ObjID = o.ObjID
            WHERE LOWER(o.RoomName) = LOWER(?) OR LOWER(rn.RoomName) = LOWER(?)
            ORDER BY o.ObjID
            """,
            (clean, clean),
        ).fetchall()
        if exact:
            return exact
        return self.conn.execute(
            """
            SELECT DISTINCT o.ObjID, o.ZoneID, z.Name AS ZoneName, o.RoomName, o.RoomID
            FROM ObjectTbl o
            JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
            LEFT JOIN RoomNameTbl rn ON rn.ObjID = o.ObjID
            WHERE LOWER(o.RoomName) LIKE LOWER(?) OR LOWER(rn.RoomName) LIKE LOWER(?)
            ORDER BY o.ObjID
            """,
            (f"%{clean}%", f"%{clean}%"),
        ).fetchall()

    def get_routing_graph(
        self, walk_only: bool = True
    ) -> tuple[dict[int, dict], list[tuple[int, int, str, float, str]]]:
        room_rows = self.conn.execute(
            """
            SELECT ObjID, ZoneID, RoomName, RoomID, NoEnter, IsStub,
                   RoomCost, RoomType, RoomAlign
            FROM ObjectTbl
            """
        ).fetchall()
        rooms = {
            int(r["ObjID"]): {
                "zone_id": int(r["ZoneID"]),
                "room_name": str(r["RoomName"]),
                "room_id": str(r["RoomID"]),
                "no_enter": bool(r["NoEnter"]),
                "is_stub": bool(r["IsStub"]),
                "room_cost": float(r["RoomCost"]),
                "room_type": str(r["RoomType"]),
                "room_align": str(r["RoomAlign"]),
            }
            for r in room_rows
        }

        if walk_only:
            exit_rows = self.conn.execute(
                """
                SELECT FromID, ToID, Dir, ExitCost, ExitCommand
                FROM ExitTbl
                WHERE ToID IS NOT NULL AND LOWER(ExitType) = 'walk'
                """
            ).fetchall()
        else:
            exit_rows = self.conn.execute(
                """
                SELECT FromID, ToID, Dir, ExitCost, ExitCommand
                FROM ExitTbl
                WHERE ToID IS NOT NULL
                """
            ).fetchall()

        edges = [
            (
                int(e["FromID"]),
                int(e["ToID"]),
                str(e["Dir"]).strip().lower(),
                float(e["ExitCost"]),
                str(e["ExitCommand"]).strip(),
            )
            for e in exit_rows
        ]
        return rooms, edges

    def get_rooms_on_level(
        self,
        z: int,
        zone_id: int | None = None,
        bounds: tuple[int, int, int, int] | None = None,
    ) -> list[sqlite3.Row]:
        clauses = ["o.Z = ?"]
        params: list[object] = [int(z)]

        if zone_id is not None:
            clauses.append("o.ZoneID = ?")
            params.append(int(zone_id))

        if bounds is not None:
            min_x, max_x, min_y, max_y = bounds
            clauses.append("o.X BETWEEN ? AND ? AND o.Y BETWEEN ? AND ?")
            params.extend([int(min_x), int(max_x), int(min_y), int(max_y)])

        where_sql = " AND ".join(clauses)
        return self.conn.execute(
            f"""
            SELECT o.ObjID, o.ZoneID, z.Name AS ZoneName,
                   o.RoomName, o.RoomID, o.X, o.Y, o.Z,
                   o.NoEnter, o.IsStub, o.RoomCost, o.RoomNote,
                   o.RoomType, o.RoomAlign, o.RoomGraphic, o.RoomGraphicBorder,
                   o.ScriptClass
            FROM ObjectTbl o
            JOIN ZoneTbl z ON z.ZoneID = o.ZoneID
            WHERE {where_sql}
            ORDER BY o.ObjID
            """,
            params,
        ).fetchall()

    def get_exits_for_rooms(self, room_ids: list[int]) -> list[sqlite3.Row]:
        if not room_ids:
            return []
        placeholders = ",".join("?" for _ in room_ids)
        return self.conn.execute(
            f"""
            SELECT
                e.ExitID,
                e.FromID,
                e.ToID,
                e.Dir,
                e.ExitCommand,
                e.ExitType,
                e.ExitCost,
                dest.ZoneID AS DestZoneID,
                CASE
                    WHEN e.ToID IS NOT NULL AND EXISTS (
                        SELECT 1 FROM ExitTbl rev
                        WHERE rev.FromID = e.ToID AND rev.ToID = e.FromID
                    ) THEN 1
                    ELSE 0
                END AS IsTwoWay
            FROM ExitTbl e
            LEFT JOIN ObjectTbl dest ON dest.ObjID = e.ToID
            WHERE e.FromID IN ({placeholders})
            ORDER BY e.ExitID
            """,
            [int(rid) for rid in room_ids],
        ).fetchall()
