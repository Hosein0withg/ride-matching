from typing import Any, TypeGuard
from app.models import Edge, MapData, Node


class MapValidationError(Exception):
    pass


class MapValidator:

    @staticmethod
    def _is_number(value: Any) -> TypeGuard[int | float]:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def validate(self, raw_data: Any) -> MapData:
        raw_nodes, raw_edges = self._validate_root(raw_data)
        nodes, node_ids = self._validate_nodes(raw_nodes)
        edges = self._validate_edges(raw_edges, node_ids)
        return MapData(nodes=nodes, edges=edges)

    @staticmethod
    def _validate_root(raw_data: Any) -> tuple[list[Any], list[Any]]:
        if not isinstance(raw_data, dict):
            raise MapValidationError("Map JSON root must be an object")

        if "nodes" not in raw_data or "edges" not in raw_data:
            raise MapValidationError("Root must contain 'nodes' and 'edges'")

        raw_nodes = raw_data.get("nodes")
        raw_edges = raw_data.get("edges")

        if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
            raise MapValidationError("'nodes' and 'edges' must be arrays")

        return raw_nodes, raw_edges

    def _validate_nodes(self, raw_nodes: list[Any]) -> tuple[list[Node], set[str]]:
        nodes: list[Node] = []
        seen_ids: set[str] = set()

        for index, item in enumerate(raw_nodes):
            node = self._validate_single_node(item, index, seen_ids)
            seen_ids.add(node.id)
            nodes.append(node)

        return nodes, seen_ids

    def _validate_single_node(self, item: Any, index: int, seen_ids: set[str]) -> Node:
        if not isinstance(item, dict):
            raise MapValidationError(f"Node at index {index} must be an object")

        node_id = item.get("id")
        x = item.get("x")
        y = item.get("y")

        if not isinstance(node_id, str) or not node_id.strip():
            raise MapValidationError(f"Node at index {index} must have a string 'id'")
        if node_id in seen_ids:
            raise MapValidationError(f"Node at index {index} has a duplicate 'id'")
        if not self._is_number(x):
            raise MapValidationError(f"Node at index {index} must have a number 'x'")
        if not self._is_number(y):
            raise MapValidationError(f"Node at index {index} must have a number 'y'")

        return Node(id=node_id, x=float(x), y=float(y))

    def _validate_edges(self, raw_edges: list[Any], valid_node_ids: set[str]) -> list[Edge]:
        edges: list[Edge] = []
        seen_edges: set[tuple[str, str]] = set()

        for index, item in enumerate(raw_edges):
            edge = self._validate_single_edge(item, index, valid_node_ids, seen_edges)
            seen_edges.add((edge.from_node, edge.to_node))
            edges.append(edge)

        return edges

    def _validate_single_edge(
        self,
        item: Any,
        index: int,
        valid_node_ids: set[str],
        seen_edges: set[tuple[str, str]],
    ) -> Edge:
        if not isinstance(item, dict):
            raise MapValidationError(f"Edge at index {index} must be an object")

        from_node = item.get("from")
        to_node = item.get("to")
        distance_m = item.get("distanceM")
        base_time_sec = item.get("baseTimeSec")
        traffic_factor = item.get("trafficFactor")

        if not isinstance(from_node, str) or from_node not in valid_node_ids:
            raise MapValidationError(f"Edge at index {index} references unknown 'from' node: '{from_node}'.")

        if not isinstance(to_node, str) or to_node not in valid_node_ids:
            raise MapValidationError(f"Edge at index {index} references unknown 'to' node: '{to_node}'.")

        if (from_node, to_node) in seen_edges:
            raise MapValidationError(f"Duplicate directed edge detected: '{from_node}' -> '{to_node}'.")

        if not self._is_number(distance_m) or distance_m <= 0:
            raise MapValidationError(f"Edge '{from_node}' -> '{to_node}' must have positive 'distanceM'.")

        if not self._is_number(base_time_sec) or base_time_sec <= 0:
            raise MapValidationError(f"Edge '{from_node}' -> '{to_node}' must have positive 'baseTimeSec'.")

        if not self._is_number(traffic_factor) or traffic_factor < 1:
            raise MapValidationError(f"Edge '{from_node}' -> '{to_node}' must have 'trafficFactor' >= 1.")

        return Edge(
            from_node=from_node,
            to_node=to_node,
            distance_m=float(distance_m),
            base_time_sec=float(base_time_sec),
            traffic_factor=float(traffic_factor),
        )