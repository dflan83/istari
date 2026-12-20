from dataclasses import dataclass
import heapq
from typing import Any

try:
    import rustworkx as rx
except ImportError:  # pragma: no cover
    rx = None  # type: ignore[assignment]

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


@dataclass(slots=True)
class _RxCachedGraph:
    graph: Any
    id_to_idx: dict[int, int]
    idx_to_id: list[int]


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

    def _get_rx_graph(self, walk_only: bool) -> _RxCachedGraph:
        assert rx is not None
        rev = getattr(self.map_db, "revision", 0)
        cache = getattr(self.map_db, "_rx_graph_cache", None)
        cache_key = (walk_only, rev)
        if cache is not None and cache_key in cache:
            return cache[cache_key]  # type: ignore[return-value]

        rooms, edges = self.map_db.get_routing_graph(walk_only=walk_only)
        graph = rx.PyDiGraph(multigraph=True)
        id_to_idx: dict[int, int] = {}
        idx_to_id: list[int] = []

        for obj_id in rooms:
            idx = graph.add_node(obj_id)
            id_to_idx[obj_id] = idx
            idx_to_id.append(obj_id)
        edge_tuples: list[tuple[int, int, dict[str, Any]]] = []
        for from_id, to_id, direction, exit_cost, exit_cmd in edges:
            u = id_to_idx.get(from_id)
            v = id_to_idx.get(to_id)
            if u is None or v is None:
                continue
            dest_info = rooms[to_id]
            dest_room_cost = max(0.0, float(dest_info.get("room_cost", 0.0)))
            step_cost = max(0.001, float(exit_cost) + dest_room_cost)
            move_cmd = exit_cmd if exit_cmd else direction
            edge_tuples.append(
                (
                    u,
                    v,
                    {
                        "to_id": to_id,
                        "move_cmd": move_cmd,
                        "cost": step_cost,
                        "no_enter": bool(dest_info["no_enter"]),
                    },
                )
            )

        if edge_tuples:
            graph.add_edges_from(edge_tuples)

        built = _RxCachedGraph(
            graph=graph,
            id_to_idx=id_to_idx,
            idx_to_id=idx_to_id,
        )
        if cache is not None:
            cache[cache_key] = built
        return built

    def warm_cache(self, walk_only: bool = True) -> None:
        if rx is not None:
            self._get_rx_graph(walk_only=walk_only)


    def _find_path_rx(
        self,
        start_id: int,
        target_id: int,
        target_name: str,
        walk_only: bool,
    ) -> WalkResult:
        cached = self._get_rx_graph(walk_only=walk_only)
        start_idx = cached.id_to_idx.get(start_id)
        target_idx = cached.id_to_idx.get(target_id)
        if start_idx is None:
            return WalkResult(False, "Current room is not in the active map.")
        if target_idx is None:
            return WalkResult(
                False, f"No path found to #{target_id} ({target_name})."
            )

        def _weight(edge: dict[str, Any]) -> float:
            if edge["no_enter"] and edge["to_id"] != target_id:
                return float("inf")
            return edge["cost"]

        paths = rx.dijkstra_shortest_paths(
            cached.graph,
            start_idx,
            target=target_idx,
            weight_fn=_weight,
        )
        node_path = paths[target_idx] if target_idx in paths else None
        if not node_path or len(node_path) < 2:
            return WalkResult(
                False, f"No path found to #{target_id} ({target_name})."
            )

        directions: list[str] = []
        room_ids: list[int] = [cached.idx_to_id[node_path[0]]]
        total_cost = 0.0

        for step in range(len(node_path) - 1):
            u = node_path[step]
            v = node_path[step + 1]
            best_edge: dict[str, Any] | None = None
            best_cost = float("inf")
            for edge in cached.graph.get_all_edge_data(u, v):
                w = _weight(edge)
                if w < best_cost:
                    best_cost = w
                    best_edge = edge
            if best_edge is None or best_cost == float("inf"):
                return WalkResult(
                    False, f"No path found to #{target_id} ({target_name})."
                )
            directions.append(best_edge["move_cmd"])
            room_ids.append(cached.idx_to_id[v])
            total_cost += best_cost

        return WalkResult(
            True,
            f"Walking to #{target_id} ({target_name}) [{len(directions)} steps].",
            target_id=target_id,
            target_name=target_name,
            directions=directions,
            room_ids=room_ids,
            total_cost=total_cost,
        )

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

        if rx is not None:
            return self._find_path_rx(
                start_id, target_id, target_name, walk_only=walk_only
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
