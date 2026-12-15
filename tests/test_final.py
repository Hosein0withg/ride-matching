from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
import pytest

from app.database import MapRepository
from app.models import Edge, MapData, Node
from app.queue_service import Clock, RideQueueService, RideStatus
from app.ride_sharing import RideRequestSpec, RideSharingService
from app.routing import OptimizeCriteria, RouteNotFoundError, RoutingService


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


def test_acceptance_map_restart_reimport_and_routing(tmp_path: Path):
    db_path = str(tmp_path / "acceptance.db")
    repo = MapRepository(db_path=db_path)
    repo.save_map(_sample_map())

    routing = RoutingService(repo.load_map())

    assert routing.find_nearest_node(50, 0).id == "A"

    shortest = routing.find_route((0, 0), (300, 0), optimize=OptimizeCriteria.DISTANCE)
    assert shortest.path == ["A", "B", "C", "D"]
    assert shortest.distance_m == 380.0

    with pytest.raises(RouteNotFoundError):
        routing.find_route((300, 0), (0, 0))

    repo.update_edge_traffic("B", "C", 3.0)

    restarted_routing = RoutingService(MapRepository(db_path=db_path).load_map())
    fastest = restarted_routing.find_route((0, 0), (300, 0), optimize=OptimizeCriteria.TIME)
    assert fastest.path == ["A", "B", "E", "C", "D"]
    assert fastest.distance_m == 450.0
    assert fastest.time_sec == 220.0

    repo.save_map(_sample_map())
    reimported_routing = RoutingService(MapRepository(db_path=db_path).load_map())
    reset_fastest = reimported_routing.find_route((0, 0), (300, 0), optimize=OptimizeCriteria.TIME)
    assert reset_fastest.path == ["A", "B", "C", "D"]
    assert reset_fastest.time_sec == 180.0


def test_acceptance_detour_caps_queue_states_and_exact_timeout():
    routing = RoutingService(_sample_map())
    sharing = RideSharingService(routing)

    r1_25 = RideRequestSpec(rider_id="r1", origin_node="A", destination_node="D", max_detour_pct=25)
    r2_25 = RideRequestSpec(rider_id="r2", origin_node="E", destination_node="D", max_detour_pct=25)
    assert sharing.evaluate_pair(r1_25, r2_25) is not None

    r1_20 = RideRequestSpec(rider_id="r1", origin_node="A", destination_node="D", max_detour_pct=20)
    assert sharing.evaluate_pair(r1_20, r2_25) is None

    clock = Clock(0.0)
    queue = RideQueueService(routing, sharing, clock=clock, instant_match_threshold=8.5)

    maryam = queue.submit_request("maryam", (0, 0), (300, 0), max_wait_sec=60)
    navid = queue.submit_request("navid", (200, 0), (300, 0), max_wait_sec=60)
    assert maryam.status == RideStatus.WAITING
    assert navid.status == RideStatus.WAITING

    clock.advance(10.0)
    sara = queue.submit_request("sara", (0, 0), (300, 0), max_wait_sec=60)
    assert maryam.status == RideStatus.MATCHED
    assert sara.status == RideStatus.MATCHED
    assert maryam.shared_ride_id is not None
    assert maryam.shared_ride_id == sara.shared_ride_id

    queue.advance_clock(49.9)
    assert clock.now() == 59.9
    assert navid.status == RideStatus.WAITING

    expired_list = queue.advance_clock(0.1)
    assert clock.now() == 60.0
    assert navid.status == RideStatus.EXPIRED
    assert [r.ride_id for r in expired_list] == [navid.ride_id]


def test_acceptance_concurrent_requests_only_two_match():
    routing = RoutingService(_sample_map())
    sharing = RideSharingService(routing)
    clock = Clock(0.0)
    queue = RideQueueService(routing, sharing, clock=clock, instant_match_threshold=8.5)

    maryam = queue.submit_request("maryam", (0, 0), (300, 0), max_wait_sec=60)
    assert maryam.status == RideStatus.WAITING

    barrier = Barrier(2)

    def submit_concurrent(rider_id: str):
        barrier.wait()
        return queue.submit_request(rider_id, (0, 0), (300, 0), max_wait_sec=60)

    with ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(submit_concurrent, "sara")
        f2 = executor.submit(submit_concurrent, "ali")
        sara = f1.result()
        ali = f2.result()

    all_requests = [maryam, sara, ali]
    matched = [r for r in all_requests if r.status == RideStatus.MATCHED]
    waiting = [r for r in all_requests if r.status == RideStatus.WAITING]

    assert len(matched) == 2
    assert len(waiting) == 1
    assert matched[0].shared_ride_id is not None
    assert matched[0].shared_ride_id == matched[1].shared_ride_id
    assert waiting[0].shared_ride_id is None
