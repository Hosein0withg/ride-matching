from dataclasses import dataclass
from app.models import MapData, Node, Edge
import heapq

class RouteNotFoundError(Exception):
    pass

@dataclass(frozen=True)
class RouteResult:
    from_node: str
    to_node: str
    path: list[str]
    distance_m: float

class RoutingService:
    def __init__(self, map_data: MapData) -> None:
        self.nodes: list[Node] = map_data.nodes
        self.adjacency: dict[str, list[Edge]] = {n.id: [] for n in map_data.nodes}
        for edge in map_data.edges:
            self.adjacency[edge.from_node].append(edge)

    def find_nearest_node(self, x: float, y: float) -> Node:
        if not self.nodes:
            raise RouteNotFoundError("Map contains no nodes.")

        return min(
            self.nodes,
            key=lambda n: ((n.x - x) ** 2 + (n.y - y) ** 2, n.id),
        )

    def find_shortest_path_by_nodes(self, start_id: str, end_id: str) -> RouteResult:
        if start_id not in self.adjacency or end_id not in self.adjacency:
            raise RouteNotFoundError("Invalid node")

        if start_id == end_id:
            return RouteResult(from_node=start_id, to_node=end_id, path=[start_id], distance_m=0.0)

        pq: list[tuple[float, str]] = [(0.0, start_id)]
        distances: dict[str, float] = {start_id: 0.0}
        previous: dict[str, str] = {}

        while pq:
            current_distance, current_node_id = heapq.heappop(pq)
            if current_distance > distances.get(current_node_id, float('inf')):
                continue
            if current_node_id == end_id:
                break

            for edge in self.adjacency[current_node_id]:
                new_distance = current_distance + edge.distance_m
                if new_distance < distances.get(edge.to_node, float('inf')):
                    distances[edge.to_node] = new_distance
                    previous[edge.to_node] = current_node_id
                    heapq.heappush(pq, (new_distance, edge.to_node))

        if end_id not in previous:
            raise RouteNotFoundError("No path found")

        path = self._reconstruct_path(previous, start_id, end_id)
        return RouteResult(from_node=start_id, to_node=end_id, path=path, distance_m=distances[end_id])

    @staticmethod
    def _reconstruct_path(previous: dict[str, str], start_id: str, end_id: str) -> list[str]:
        path = []
        current_id = end_id
        while current_id != start_id:
            path.append(current_id)
            current_id = previous[current_id]
        path.append(start_id)
        return path[::-1]

    def find_shortest_path(self, start_coord: tuple[float, float], end_coord: tuple[float, float]) -> RouteResult:
        start_node = self.find_nearest_node(start_coord[0], start_coord[1])
        end_node = self.find_nearest_node(end_coord[0], end_coord[1])
        return self.find_shortest_path_by_nodes(start_node.id, end_node.id)
