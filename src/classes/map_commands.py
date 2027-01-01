from __future__ import annotations
from typing import TYPE_CHECKING
from PySide6.QtGui import QColor
from src.classes.classes import parse_args, validate_class_path
from src.classes.map_constants import CANONICAL_DIRS, REVERSE_DIRS
from src.classes.pathfinding import Pathfinder

if TYPE_CHECKING:
    from src.classes.automap import AutoMapPanel

MAP_COMMANDS = frozenset(
    {
        "#ok",
        "#nodir",
        "#nomap",
        "#move",
        "#find",
        "#teleport",
        "#delroom",
        "#roomid",
        "#unroomid",
        "#roomcolor",
        "#unroomcolor",
        "#roomborder",
        "#unroomborder",
        "#roomzone",
        "#roomname",
        "#roomflag",
        "#roomcost",
        "#roomweight",
        "#roomnote",
        "#roomtype",
        "#roomalign",
        "#roomscript",
        "#zonescript",
        "#exitcost",
        "#link",
        "#unlink",
    }
)


class MapCommandHandler:
    def __init__(self, panel: AutoMapPanel):
        self.panel = panel

    @staticmethod
    def parse_link_dir(raw_spec: str) -> tuple[str, str]:
        spec = raw_spec.strip()
        if ":" in spec:
            left, right = spec.split(":", 1)
            dir_key = CANONICAL_DIRS.get(left.strip().lower(), left.strip().lower())
            return dir_key, right.strip()
        canon = CANONICAL_DIRS.get(spec.lower())
        if canon is not None:
            return canon, ""
        return spec.lower(), spec

    def get_map_variables(self) -> dict[str, object]:
        db = self.panel.map_db
        cur_id = self.panel.active_room_id
        if db is None or cur_id is None:
            return {
                "roomnum": 0,
                "roomid": "",
                "roomname": "",
                "roomzone": "",
                "roomcost": 0.0,
                "roomweight": 0.0,
                "roomnote": "",
                "roomtype": "",
                "roomalign": "neutral",
                "roomscript": "",
                "zonescript": "",
                "roomexits": [],
                "roomcoords": [],
            }
        room = db.get_room(cur_id)
        if room is None:
            return {}
        exits = db.get_exits_for_rooms([cur_id])
        exit_dirs = [str(e["Dir"]) for e in exits]
        rcost = float(room["RoomCost"] or 0.0)
        return {
            "roomnum": int(room["ObjID"]),
            "roomid": str(room["RoomID"] or ""),
            "roomname": str(room["RoomName"] or ""),
            "roomzone": str(room["ZoneName"] or ""),
            "roomcost": rcost,
            "roomweight": rcost,
            "roomnote": str(room["RoomNote"] or ""),
            "roomtype": str(room["RoomType"] or ""),
            "roomalign": str(room["RoomAlign"] or "neutral"),
            "roomscript": str(room["ScriptClass"] or ""),
            "zonescript": str(room["ZoneScriptClass"] or ""),
            "roomexits": exit_dirs,
            "roomcoords": [int(room["X"]), int(room["Y"]), int(room["Z"])],
        }

    def room_find(self, query: str) -> int:
        db = self.panel.map_db
        if db is None:
            return 0
        pf = Pathfinder(db)
        tid, _err = pf.resolve_target(query, active_zone_id=self.panel.active_zone_id)
        return tid or 0

    def path_len(self, target: str) -> int:
        db = self.panel.map_db
        cur_id = self.panel.active_room_id
        if db is None or cur_id is None:
            return -1
        pf = Pathfinder(db)
        tid, _err = pf.resolve_target(target, active_zone_id=self.panel.active_zone_id)
        if tid is None:
            return -1
        res = pf.find_path(cur_id, tid, walk_only=True)
        if not res.ok or res.directions is None:
            return -1
        return len(res.directions)

    def handle_command(self, line: str) -> tuple[bool, str]:
        stripped = line.strip()
        parts = stripped.split(None, 1)
        cmd = parts[0].lower() if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""

        if cmd not in MAP_COMMANDS:
            return False, ""

        if cmd == "#ok":
            self.panel.mover.confirm_ok()
            return True, ""

        if cmd == "#nodir":
            self.panel.mover.rollback_nodir("blocked (#nodir)")
            return True, ""

        if cmd == "#nomap":
            self.panel.mover.rollback_nomap("ignored (#nomap)")
            return True, ""

        db = self.panel.map_db
        if db is None:
            return True, "[Map] No active map."

        tokens = parse_args(rest)

        if cmd == "#teleport":
            if not tokens:
                return True, "[Map] Usage: #teleport {room_id | room_tag | room_name}"
            pf = Pathfinder(db)
            target_id, err = pf.resolve_target(
                tokens[0], active_zone_id=self.panel.active_zone_id
            )
            if target_id is None:
                return True, f"[Map] {err}"
            self.panel.set_location(target_id)
            room = db.get_room(target_id)
            name = str(room["RoomName"]) if room is not None else ""
            return True, f"[Map] Location set to #{target_id} ({name})."

        if cmd == "#find":
            self.panel.trigger_find()
            return True, ""

        cur_id = self.panel.active_room_id
        if cur_id is None:
            return True, "[Map] No active current room."


        cur_id = self.panel.active_room_id
        if cur_id is None:
            return True, "[Map] No active current room."

        if cmd == "#move":
            if not tokens:
                return True, "[Map] Usage: #move {direction}"
            direction = self.panel.mover.resolve_direction(tokens[0])
            if direction is None:
                return True, f"[Map] Unknown direction '{tokens[0]}'."
            if self.panel.mover.is_speedwalking:
                self.panel.mover.reset(clear_highlight=True)
            target_id = db.get_linked_exit_target(cur_id, direction)
            if target_id is None:
                return True, f"[Map] No linked exit '{direction}' from room #{cur_id}."
            self.panel.mover._set_active_room(
                target_id, center=True, render=True, force_rebuild=False
            )
            self.panel._load_room_editor(target_id)
            return True, ""

        if cmd == "#delroom":
            if not tokens:
                return True, "[Map] Usage: #delroom {obj_id | dir | room_id}"

            raw_arg = tokens[0].strip()
            raw_num = raw_arg.lstrip("#")
            canon_dir = CANONICAL_DIRS.get(raw_arg.lower())
            target_id: int | None = None

            if raw_num.isdigit():
                target_id = int(raw_num)
            elif canon_dir is not None and canon_dir in REVERSE_DIRS:
                target_id = db.get_linked_exit_target(cur_id, canon_dir)
                if target_id is None:
                    return True, f"[Map] No linked room to the '{canon_dir}'."
            else:
                pf = Pathfinder(db)
                tid, err = pf.resolve_target(
                    raw_arg, active_zone_id=self.panel.active_zone_id
                )
                if tid is None:
                    return True, f"[Map] {err}"
                room_check = db.get_room(tid)
                if (
                    room_check is None
                    or str(room_check["RoomID"] or "").lower() != raw_arg.lower()
                ):
                    return (
                        True,
                        f"[Map] No room found with RoomID '{raw_arg}'.",
                    )
                target_id = tid

            neighbors = [
                int(e["ToID"])
                for e in db.get_exits_for_rooms([target_id])
                if e["ToID"] is not None and int(e["ToID"]) != target_id
            ]
            if not db.delete_room(target_id):
                return True, f"[Map] Room #{target_id} not found."
            if target_id == cur_id:
                next_id = neighbors[0] if neighbors else db.get_origin_room_id()
                self.panel.active_room_id = next_id
                self.panel.active_zone_id = None
                if next_id is not None:
                    nr = db.get_room(next_id)
                    if nr is not None:
                        self.panel.active_zone_id = int(nr["ZoneID"])
                self.panel.sync_location_scripts()
            self.panel.render_map()
            return True, f"[Map] Deleted room #{target_id}."


        if cmd == "#roomid":
            if not tokens:
                room = db.get_room(cur_id)
                val = str(room["RoomID"]) if room is not None else ""
                return True, f"[Map] Room #{cur_id} RoomID: '{val}'"
            new_tag = tokens[0]
            db.set_room_id(cur_id, new_tag)
            self.panel.render_map(center_on_active=False)
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} RoomID set to '{new_tag}'."

        if cmd == "#unroomid":
            db.set_room_id(cur_id, "")
            self.panel.render_map(center_on_active=False)
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} RoomID has been cleared."

        if cmd == "#roomcolor":
            if not tokens:
                room = db.get_room(cur_id)
                val = str(room["RoomGraphic"] or "") if room is not None else ""
                return True, f"[Map] Room #{cur_id} color: '{val}'"
            color_val = tokens[0].strip()
            if not QColor(color_val).isValid():
                return (
                    True,
                    f"[Map] Invalid color '{color_val}' (use hex like #4ade801e or a color name).",
                )
            db.set_room_graphic(cur_id, color_val)
            self.panel.render_map(center_on_active=False, force_rebuild=True)
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} color set to '{color_val}'."

        if cmd == "#unroomcolor":
            db.set_room_graphic(cur_id, "")
            self.panel.render_map(center_on_active=False, force_rebuild=True)
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} color cleared."

        if cmd == "#roomborder":
            if not tokens:
                room = db.get_room(cur_id)
                val = str(room["RoomGraphicBorder"] or "") if room is not None else ""
                return True, f"[Map] Room #{cur_id} border: '{val}'"
            border_val = tokens[0].strip()
            if not QColor(border_val).isValid():
                return (
                    True,
                    f"[Map] Invalid color '{border_val}' (use hex like #4ade8055 or a color name).",
                )
            db.set_room_graphic_border(cur_id, border_val)
            self.panel.render_map(center_on_active=False, force_rebuild=True)
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} border set to '{border_val}'."

        if cmd == "#unroomborder":
            db.set_room_graphic_border(cur_id, "")
            self.panel.render_map(center_on_active=False, force_rebuild=True)
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} border cleared."

        if cmd == "#roomzone":
            if not tokens:
                room = db.get_room(cur_id)
                val = str(room["ZoneName"]) if room is not None else ""
                return True, f"[Map] Room #{cur_id} Zone: '{val}'"
            zid = db.set_room_zone_name(cur_id, tokens[0])
            self.panel.active_zone_id = zid
            self.panel.sync_location_scripts()
            self.panel.render_map(center_on_active=False)
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} moved to zone '{tokens[0]}'."

        if cmd == "#roomname":
            if not tokens:
                room = db.get_room(cur_id)
                val = str(room["RoomName"]) if room is not None else ""
                return True, f"[Map] Room #{cur_id} Name: '{val}'"
            db.set_room_name(cur_id, tokens[0])
            self.panel.render_map(center_on_active=False)
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} name set to '{tokens[0]}'."

        if cmd == "#roomflag":
            if not tokens:
                return True, "[Map] Usage: #roomflag {noenter|stub} [on|off]"
            flag = tokens[0]
            if len(tokens) >= 2:
                enabled = tokens[1].lower() in ("1", "true", "on", "yes")
            else:
                room = db.get_room(cur_id)
                col = "NoEnter" if flag.lower().startswith("no") else "IsStub"
                enabled = not bool(room[col]) if room is not None else True
            if not db.set_room_flag(cur_id, flag, enabled):
                return True, f"[Map] Unknown flag '{flag}'. Use noenter or stub."
            self.panel.render_map(center_on_active=False)
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} flag '{flag}' = {enabled}."

        if cmd in ("#roomcost", "#roomweight"):
            if not tokens:
                room = db.get_room(cur_id)
                val = float(room["RoomCost"]) if room is not None else 0.0
                return True, f"[Map] Room #{cur_id} cost: {val}"
            try:
                cost = max(0.0, float(tokens[0]))
            except ValueError:
                return True, f"[Map] Usage: {cmd} {{number}}"
            db.set_room_cost(cur_id, cost)
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} cost set to {cost}."

        if cmd == "#roomnote":
            if not tokens:
                room = db.get_room(cur_id)
                val = str(room["RoomNote"]) if room is not None else ""
                return True, f"[Map] Room #{cur_id} note: '{val}'"
            db.set_room_note(cur_id, tokens[0])
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} note updated."

        if cmd == "#roomtype":
            if not tokens:
                room = db.get_room(cur_id)
                val = str(room["RoomType"]) if room is not None else ""
                return True, f"[Map] Room #{cur_id} type: '{val}'"
            db.set_room_type(cur_id, tokens[0])
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} type set to '{tokens[0]}'."

        if cmd == "#roomalign":
            if not tokens:
                room = db.get_room(cur_id)
                val = str(room["RoomAlign"]) if room is not None else "neutral"
                return True, f"[Map] Room #{cur_id} align: '{val}'"
            db.set_room_align(cur_id, tokens[0])
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} align set to '{tokens[0]}'."

        if cmd == "#roomscript":
            if not tokens:
                room = db.get_room(cur_id)
                val = str(room["ScriptClass"] or "") if room is not None else ""
                return True, f"[Map] Room #{cur_id} script class: '{val}'"
            raw_cls = tokens[0].strip()
            if raw_cls.lower() in ("none", "clear", "-"):
                raw_cls = ""
            if raw_cls:
                ok, norm_or_err = validate_class_path(raw_cls)
                if not ok:
                    return True, norm_or_err
                raw_cls = norm_or_err
                if self.panel.class_manager is not None:
                    self.panel.class_manager.set_enabled(
                        raw_cls, False, create=True, startup="disable", persist=True
                    )
            db.set_room_script_class(cur_id, raw_cls)
            self.panel.sync_location_scripts()
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Room #{cur_id} script class set to '{raw_cls}'."

        if cmd == "#zonescript":
            room = db.get_room(cur_id)
            if room is None:
                return True, "[Map] Current room not found."
            zid = int(room["ZoneID"])
            zname = str(room["ZoneName"] or "")
            if not tokens:
                val = str(room["ZoneScriptClass"] or "")
                return True, f"[Map] Zone '{zname}' (#{zid}) script class: '{val}'"
            raw_cls = tokens[0].strip()
            if raw_cls.lower() in ("none", "clear", "-"):
                raw_cls = ""
            if raw_cls:
                ok, norm_or_err = validate_class_path(raw_cls)
                if not ok:
                    return True, norm_or_err
                raw_cls = norm_or_err
                if self.panel.class_manager is not None:
                    self.panel.class_manager.set_enabled(
                        raw_cls, False, create=True, startup="disable", persist=True
                    )
            db.set_zone_script_class(zid, raw_cls)
            self.panel.sync_location_scripts()
            return True, f"[Map] Zone '{zname}' (#{zid}) script class set to '{raw_cls}'."


        if cmd == "#exitcost":
            if len(tokens) < 2:
                return True, "[Map] Usage: #exitcost {dir} {cost}"
            dir_key = CANONICAL_DIRS.get(tokens[0].lower(), tokens[0].lower())
            try:
                cost = max(0.0, float(tokens[1]))
            except ValueError:
                return True, "[Map] Exit cost must be a number."
            if not db.set_exit_cost(cur_id, dir_key, cost):
                return True, f"[Map] Exit '{dir_key}' not found in room #{cur_id}."
            return True, f"[Map] Exit '{dir_key}' cost set to {cost}."

        if cmd == "#unlink":
            if not tokens:
                return True, "[Map] Usage: #unlink {dir} [both]"
            dir_key = CANONICAL_DIRS.get(tokens[0].lower(), tokens[0].lower())
            both = len(tokens) >= 2 and tokens[1].lower() == "both"
            target_id = db.get_linked_exit_target(cur_id, dir_key)
            if not db.unlink_exit_dir(cur_id, dir_key):
                return True, f"[Map] Exit '{dir_key}' not found in room #{cur_id}."
            if both and target_id is not None and dir_key in REVERSE_DIRS:
                db.unlink_exit_dir(target_id, REVERSE_DIRS[dir_key])
            self.panel.render_map(center_on_active=False)
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Unlinked exit '{dir_key}' from room #{cur_id}."

        if cmd == "#link":
            if len(tokens) < 2:
                return (
                    True,
                    "[Map] Usage: #link {dir[:cmd]} {target_id} [both] [rev_dir[:cmd]]",
                )
            dir_key, exit_cmd = self.parse_link_dir(tokens[0])
            raw_target = tokens[1].lstrip("#")
            if not raw_target.isdigit():
                return True, "[Map] Target room must be a numeric ObjID."
            target_id = int(raw_target)
            both = len(tokens) >= 3 and tokens[2].lower() == "both"

            target_room = db.get_room(target_id)
            if target_room is None:
                db.upsert_exit(
                    cur_id,
                    dir_key,
                    exit_type="walk",
                    to_id=None,
                    command=exit_cmd,
                    allow_clear_target=True,
                )
                self.panel.render_map(center_on_active=False)
                self.panel._load_room_editor(cur_id)
                note = " (skipped {both}: target does not exist yet)" if both else ""
                return (
                    True,
                    f"[Map] Created floating exit '{dir_key}' -> #{target_id}{note}.",
                )

            db.upsert_exit(
                cur_id,
                dir_key,
                exit_type="walk",
                to_id=target_id,
                command=exit_cmd,
                allow_clear_target=True,
            )

            rev_note = ""
            if both:
                if len(tokens) >= 4:
                    rev_dir, rev_cmd = self.parse_link_dir(tokens[3])
                elif dir_key in REVERSE_DIRS:
                    rev_dir, rev_cmd = REVERSE_DIRS[dir_key], ""
                else:
                    rev_dir, rev_cmd = "", ""

                if rev_dir:
                    db.upsert_exit(
                        target_id,
                        rev_dir,
                        exit_type="walk",
                        to_id=cur_id,
                        command=rev_cmd,
                        allow_clear_target=True,
                    )
                    rev_note = f" <-> '{rev_dir}'"

            self.panel.render_map(center_on_active=False)
            self.panel._load_room_editor(cur_id)
            return True, f"[Map] Linked '{dir_key}' -> #{target_id}{rev_note}."

        return False, ""


