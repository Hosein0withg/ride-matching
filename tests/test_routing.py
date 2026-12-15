import pytest
from app.models import Edge, MapData, Node
from app.routing import RouteNotFoundError, RoutingService


@pytest.fixture
def sample_routing_service() -> RoutingService:
    map_data = MapData(
        nodes=[
            Node(id="A", x=0, y=0),
            Node(id="B", x=100, y=0),
            Node(id="C", x=200, y=0),
            Node(id="D", x=300, y=0),
            Node(id="E", x=150, y=100),
        ],
        edges=[
            Edge(from_node="A", to_node="B", distance_m=100, base_time_sec=60, traffic_factor=1),
            Edge(from_node="B", to_node="C", distance_m=180, base_time_sec=60, traffic_factor=1),
            Edge(from_node="C", to_node="D", distance_m=100, base_time_sec=60, traffic_factor=1),
            Edge(from_node="B", to_node="E", distance_m=125, base_time_sec=50, traffic_factor=1),
            Edge(from_node="E", to_node="C", distance_m=125, base_time_sec=50, traffic_factor=1),
        ],
    )
    return RoutingService(map_data)


def test_nearest_node_tie_breaker_alphabetical(sample_routing_service: RoutingService):
    nearest = sample_routing_service.find_nearest_node(50, 0)
    assert nearest.id == "A"


def test_shortest_path_sample_example(sample_routing_service: RoutingService):
    result = sample_routing_service.find_route((8, 3), (297, 4))
    assert result.from_node == "A"
    assert result.to_node == "D"
    assert result.path == ["A", "B", "C", "D"]
    assert result.distance_m == 380.0


def test_same_start_and_destination_node(sample_routing_service: RoutingService):
    result = sample_routing_service.find_route((1, 1), (5, 2))
    assert result.from_node == "A"
    assert result.to_node == "A"
    assert result.path == ["A"]
    assert result.distance_m == 0.0
    assert result.time_sec == 0.0


def test_unreachable_destination(sample_routing_service: RoutingService):
    with pytest.raises(RouteNotFoundError):
        sample_routing_service.find_route((300, 0), (0, 0))