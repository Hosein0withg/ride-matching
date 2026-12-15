from pathlib import Path
from fastapi.testclient import TestClient

from app.api import create_app
from app.database import MapRepository
from app.models import Edge, MapData, Node
from app.queue_service import Clock, RideQueueService, RideStatus
from app.ride_sharing import RideSharingService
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


def test_maryam_waits_for_sara_instead_of_instant_match_with_navid():
    routing = RoutingService(_sample_map())
    sharing = RideSharingService(routing)
    clock = Clock(0.0)
    queue = RideQueueService(routing, sharing, clock=clock, instant_match_threshold=8.5)

    maryam = queue.submit_request("maryam", (0, 0), (300, 0), max_wait_sec=60)
    navid = queue.submit_request("navid", (200, 0), (300, 0), max_wait_sec=60)

    assert maryam.status == RideStatus.WAITING
    assert navid.status == RideStatus.WAITING

    clock.advance(10)
    sara = queue.submit_request("sara", (0, 0), (300, 0), max_wait_sec=60)

    assert sara.status == RideStatus.MATCHED
    assert maryam.status == RideStatus.MATCHED
    assert navid.status == RideStatus.WAITING
    assert sara.matched_plan is not None
    assert sara.matched_plan.score == 10.0

    finalized = queue.advance_clock(50)
    assert len(finalized) == 1
    assert navid.status == RideStatus.EXPIRED


def test_timeout_falls_back_to_best_available_waiting_partner():
    routing = RoutingService(_sample_map())
    sharing = RideSharingService(routing)
    clock = Clock(0.0)
    queue = RideQueueService(routing, sharing, clock=clock, instant_match_threshold=8.5)

    maryam = queue.submit_request("maryam", (0, 0), (300, 0), max_wait_sec=60)
    navid = queue.submit_request("navid", (200, 0), (300, 0), max_wait_sec=60)

    assert maryam.status == RideStatus.WAITING
    assert navid.status == RideStatus.WAITING

    finalized = queue.advance_clock(60)
    assert len(finalized) == 2
    assert maryam.status == RideStatus.MATCHED
    assert navid.status == RideStatus.MATCHED
    assert maryam.matched_plan is not None
    assert maryam.matched_plan.time_saved_sec == 60.0


def test_api_end_to_end(tmp_path: Path):
    repo = MapRepository(db_path=str(tmp_path / "api.db"))
    repo.save_map(_sample_map())
    app = create_app(repository=repo, clock=Clock(0.0), instant_match_threshold=8.5)
    client = TestClient(app)

    route_res = client.post(
        "/routes",
        json={"origin": {"x": 8, "y": 3}, "destination": {"x": 297, "y": 4}, "optimize": "time"},
    )
    assert route_res.status_code == 200
    assert route_res.json()["time_sec"] == 180.0

    traffic_res = client.patch(
        "/traffic",
        json={"from_node": "B", "to_node": "C", "traffic_factor": 3.0},
    )
    assert traffic_res.status_code == 200

    route_after_traffic = client.post(
        "/routes",
        json={"origin": {"x": 8, "y": 3}, "destination": {"x": 297, "y": 4}, "optimize": "time"},
    )
    assert route_after_traffic.json()["path"] == ["A", "B", "E", "C", "D"]
    assert route_after_traffic.json()["time_sec"] == 220.0

    r1 = client.post(
        "/rides",
        json={"rider_id": "maryam", "origin": {"x": 0, "y": 0}, "destination": {"x": 300, "y": 0}},
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "waiting"

    r2 = client.post(
        "/rides",
        json={"rider_id": "sara", "origin": {"x": 0, "y": 0}, "destination": {"x": 300, "y": 0}},
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == "matched"

    r1_check = client.get(f"/rides/{r1.json()['ride_id']}")
    assert r1_check.status_code == 200
    assert r1_check.json()["status"] == "matched"

    clock_res = client.post("/clock/advance", json={"seconds": 60})
    assert clock_res.status_code == 200
    assert clock_res.json()["now"] == 60.0
