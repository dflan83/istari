from dataclasses import dataclass
import heapq
from src.classes.mapdb import MapDB


@dataclass(slots=True)
class WalkResult:
    ok: bool
    message: str
    target_id: int | None = None
    target_name: str = ""
    directions: list[str] | None = None
    room_ids: list[int] | None = None
    total_cost: float = 0.0


class Pathfinder:
    def __init__(self, map_db: MapDB):
        self.map_db = map_db

    def resolve_target(
        self,
        query: str,
        active_zone_id: int | None = None,
    ) -> tuple[int | None, str]:
        clean = query.strip()
        if not clean:
            return None, "Usage: #walk <room_id | room_tag | room_name>"

        if clean.startswith("#") and clean[1:].isdigit():
            clean = clean[1:]

        if clean.isdigit():
            room = self.map_db.get_room(int(clean))
            if room is None:
                return None, f"Room #{clean} not found."
            return int(room["ObjID"]), ""

        # Check landmark RoomID tags first (active zone, then global)
        id_matches = self.map_db.find_rooms_by_room_id(
            clean, zone_id=active_zone_id
        )
        if not id_matches and active_zone_id is not None:
            id_matches = self.map_db.find_rooms_by_room_id(clean, zone_id=None)

        if len(id_matches) == 1:
            return int(id_matches[0]["ObjID"]), ""
        if len(id_matches) > 1:
            choices = ", ".join(
                f"#{int(r['ObjID'])} ({r['RoomName']} [{r['ZoneName']}])"
                for r in id_matches[:6]
            )
            return None, f"Multiple rooms match RoomID '{clean}': {choices}"

        # Fall back to RoomName (including RoomNameTbl alternates)
        matches = self.map_db.find_rooms_by_name(clean, zone_id=active_zone_id)
        if not matches and active_zone_id is not None:
            matches = self.map_db.find_rooms_by_name(clean, zone_id=None)

        if not matches:
            return None, f"No room matching '{clean}'."

        if len(matches) > 1:
            choices = ", ".join(
                f"#{int(r['ObjID'])} ({r['RoomName']} [{r['ZoneName']}])"
                for r in matches[:6]
            )
            return None, f"Multiple rooms match '{clean}': {choices}"

        return int(matches[0]["ObjID"]), ""

    def find_path(
        self,
        start_id: int,
        target_id: int,
        walk_only: bool = True,
    ) -> WalkResult:
        target_room = self.map_db.get_room(target_id)
        if target_room is None:
            return WalkResult(
                False, f"Destination room #{target_id} does not exist."
            )

        target_name = str(target_room["RoomName"])
        if start_id == target_id:
            return WalkResult(
                True,
                f"Already at #{target_id} ({target_name}).",
                target_id=target_id,
                target_name=target_name,
                directions=[],
                room_ids=[start_id],
                total_cost=0.0,
            )

        rooms, edges = self.map_db.get_routing_graph(walk_only=walk_only)
        if start_id not in rooms:
            return WalkResult(False, "Current room is not in the active map.")

        adj: dict[int, list[tuple[int, str, float]]] = {rid: [] for rid in rooms}
        for from_id, to_id, direction, exit_cost, exit_cmd in edges:
            if from_id not in adj or to_id not in rooms:
                continue
            dest_info = rooms[to_id]
            if dest_info["no_enter"] and to_id != target_id:
                continue
            dest_room_cost = max(0.0, float(dest_info.get("room_cost", 0.0)))
            step_cost = max(0.001, float(exit_cost) + dest_room_cost)
            move_cmd = exit_cmd if exit_cmd else direction
            adj[from_id].append((to_id, move_cmd, step_cost))

        dist: dict[int, float] = {start_id: 0.0}
        prev: dict[int, tuple[int, str]] = {}
        heap: list[tuple[float, int]] = [(0.0, start_id)]

        while heap:
            cur_cost, u = heapq.heappop(heap)
            if cur_cost > dist.get(u, float("inf")):
                continue
            if u == target_id:
                break
            for v, move_cmd, weight in adj.get(u, ()):
                new_cost = cur_cost + weight
                if new_cost < dist.get(v, float("inf")):
                    dist[v] = new_cost
                    prev[v] = (u, move_cmd)
                    heapq.heappush(heap, (new_cost, v))

        if target_id not in prev:
            return WalkResult(
                False,
                f"No path found to #{target_id} ({target_name}).",
            )

        directions: list[str] = []
        room_ids: list[int] = [target_id]
        cur = target_id
        while cur != start_id:
            parent_id, move_cmd = prev[cur]
            directions.append(move_cmd)
            room_ids.append(parent_id)
            cur = parent_id
        directions.reverse()
        room_ids.reverse()

        return WalkResult(
            True,
            f"Walking to #{target_id} ({target_name}) [{len(directions)} steps].",
            target_id=target_id,
            target_name=target_name,
            directions=directions,
            room_ids=room_ids,
            total_cost=dist[target_id],
        )
