import heapq
from dataclasses import dataclass
from enum import StrEnum
from threading import RLock
from app.models import Edge, MapData, Node


class OptimizeCriteria(StrEnum):
    DISTANCE = "distance"
    TIME = "time"


class RouteNotFoundError(Exception):
    pass


@dataclass(frozen=True)
class RouteResult:
    from_node: str
    to_node: str
    path: list[str]
    distance_m: float
    time_sec: float


class RoutingService:
    def __init__(self, map_data: MapData) -> None:
        self._lock = RLock()
        self.nodes: list[Node] = list(map_data.nodes)
        self.adjacency: dict[str, list[Edge]] = {n.id: [] for n in map_data.nodes}
        for edge in map_data.edges:
            self.adjacency[edge.from_node].append(edge)

    def update_edge_traffic(self, from_node: str, to_node: str, traffic_factor: float) -> Edge:
        if isinstance(traffic_factor, bool) or not isinstance(traffic_factor, (int, float)) or traffic_factor < 1:
            raise ValueError("trafficFactor must be a number >= 1.")

        with self._lock:
            edges = self.adjacency.get(from_node, [])
            for idx, edge in enumerate(edges):
                if edge.to_node == to_node:
                    updated_edge = Edge(
                        from_node=edge.from_node,
                        to_node=edge.to_node,
                        distance_m=edge.distance_m,
                        base_time_sec=edge.base_time_sec,
                        traffic_factor=float(traffic_factor),
                    )
                    edges[idx] = updated_edge
                    return updated_edge

        raise KeyError(f"No edge found from '{from_node}' to '{to_node}'.")

    def find_nearest_node(self, x: float, y: float) -> Node:
        if not self.nodes:
            raise RouteNotFoundError("Map contains no nodes.")

        return min(
            self.nodes,
            key=lambda n: ((n.x - x) ** 2 + (n.y - y) ** 2, n.id),
        )

    def find_route_by_nodes(
        self,
        start_id: str,
        end_id: str,
        optimize: OptimizeCriteria | str = OptimizeCriteria.DISTANCE,
    ) -> RouteResult:
        try:
            criteria = OptimizeCriteria(optimize)
        except ValueError as exc:
            raise ValueError(
                f"Invalid optimize criteria: '{optimize}'. Must be 'distance' or 'time'."
            ) from exc

        with self._lock:
            if start_id not in self.adjacency or end_id not in self.adjacency:
                raise RouteNotFoundError(f"Unknown node(s): '{start_id}' or '{end_id}'.")

            if start_id == end_id:
                return RouteResult(
                    from_node=start_id,
                    to_node=end_id,
                    path=[start_id],
                    distance_m=0.0,
                    time_sec=0.0,
                )

            pq: list[tuple[float, str]] = [(0.0, start_id)]
            costs: dict[str, float] = {start_id: 0.0}
            previous: dict[str, Edge] = {}

            while pq:
                current_cost, current_node_id = heapq.heappop(pq)

                if current_cost > costs.get(current_node_id, float("inf")):
                    continue

                if current_node_id == end_id:
                    break

                for edge in self.adjacency[current_node_id]:
                    weight = (
                        edge.distance_m
                        if criteria == OptimizeCriteria.DISTANCE
                        else edge.base_time_sec * edge.traffic_factor
                    )
                    new_cost = current_cost + weight
                    if new_cost < costs.get(edge.to_node, float("inf")):
                        costs[edge.to_node] = new_cost
                        previous[edge.to_node] = edge
                        heapq.heappush(pq, (new_cost, edge.to_node))

            if end_id not in previous:
                raise RouteNotFoundError(f"No path exists from '{start_id}' to '{end_id}'.")

            path, total_distance, total_time = self._reconstruct_path(previous, start_id, end_id)
            return RouteResult(
                from_node=start_id,
                to_node=end_id,
                path=path,
                distance_m=total_distance,
                time_sec=total_time,
            )

    def find_route(
        self,
        start_coord: tuple[float, float],
        end_coord: tuple[float, float],
        optimize: OptimizeCriteria | str = OptimizeCriteria.DISTANCE,
    ) -> RouteResult:
        start_node = self.find_nearest_node(start_coord[0], start_coord[1])
        end_node = self.find_nearest_node(end_coord[0], end_coord[1])
        return self.find_route_by_nodes(start_node.id, end_node.id, optimize=optimize)

    @staticmethod
    def _reconstruct_path(
        previous: dict[str, Edge],
        start_id: str,
        end_id: str,
    ) -> tuple[list[str], float, float]:
        path: list[str] = []
        total_distance = 0.0
        total_time = 0.0

        current_id = end_id
        while current_id != start_id:
            edge = previous[current_id]
            path.append(current_id)
            total_distance += edge.distance_m
            total_time += edge.base_time_sec * edge.traffic_factor
            current_id = edge.from_node

        path.append(start_id)
        return path[::-1], total_distance, total_time

    @property
    def lock(self):
        return self._lock