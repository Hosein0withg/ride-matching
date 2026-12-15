from pathlib import Path
import pytest

from app.database import EdgeNotFoundError, MapRepository
from app.models import Edge, MapData, Node
from app.routing import RoutingService


def _sample_map() -> MapData:
    return MapData(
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


def test_fastest_route_with_default_traffic():
    service = RoutingService(_sample_map())
    result = service.find_route((8, 3), (297, 4), optimize="time")

    assert result.path == ["A", "B", "C", "D"]
    assert result.distance_m == 380.0
    assert result.time_sec == 180.0


def test_traffic_update_changes_fastest_but_not_shortest():
    service = RoutingService(_sample_map())
    service.update_edge_traffic("B", "C", 3.0)

    fastest = service.find_route((8, 3), (297, 4), optimize="time")
    assert fastest.path == ["A", "B", "E", "C", "D"]
    assert fastest.distance_m == 450.0
    assert fastest.time_sec == 220.0

    shortest = service.find_route((8, 3), (297, 4), optimize="distance")
    assert shortest.path == ["A", "B", "C", "D"]
    assert shortest.distance_m == 380.0
    assert shortest.time_sec == 300.0


def test_traffic_update_persists_in_database(tmp_path: Path):
    db_path = str(tmp_path / "traffic.db")
    repo = MapRepository(db_path=db_path)
    repo.save_map(_sample_map())

    repo.update_edge_traffic("B", "C", 3.0)

    reloaded_map = MapRepository(db_path=db_path).load_map()
    service = RoutingService(reloaded_map)
    fastest = service.find_route((8, 3), (297, 4), optimize="time")

    assert fastest.path == ["A", "B", "E", "C", "D"]
    assert fastest.distance_m == 450.0
    assert fastest.time_sec == 220.0


def test_invalid_traffic_update_rejected(tmp_path: Path):
    repo = MapRepository(db_path=str(tmp_path / "traffic.db"))
    repo.save_map(_sample_map())

    with pytest.raises(ValueError):
        repo.update_edge_traffic("B", "C", 0.5)

    with pytest.raises(EdgeNotFoundError):
        repo.update_edge_traffic("D", "A", 2.0)