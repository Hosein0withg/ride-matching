import pytest
from app.models import Edge, MapData, Node
from app.ride_sharing import RideRequestSpec, RideSharingService
from app.routing import RoutingService


@pytest.fixture
def sharing_service() -> RideSharingService:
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
    return RideSharingService(RoutingService(map_data))


def test_sample_shared_ride_accepted_with_25_pct_cap(sharing_service: RideSharingService):
    r1 = RideRequestSpec(rider_id="r1", origin_node="A", destination_node="D", max_detour_pct=25)
    r2 = RideRequestSpec(rider_id="r2", origin_node="E", destination_node="D", max_detour_pct=25)

    plan = sharing_service.evaluate_pair(r1, r2)

    assert plan is not None
    assert plan.rider1.solo_time_sec == 180.0
    assert plan.rider1.in_car_time_sec == 220.0
    assert plan.rider2.solo_time_sec == 110.0
    assert plan.rider2.in_car_time_sec == 110.0
    assert plan.total_driving_time_sec == 220.0
    assert plan.time_saved_sec == 70.0


def test_sample_shared_ride_rejected_with_20_pct_cap(sharing_service: RideSharingService):
    r1 = RideRequestSpec(rider_id="r1", origin_node="A", destination_node="D", max_detour_pct=20)
    r2 = RideRequestSpec(rider_id="r2", origin_node="E", destination_node="D", max_detour_pct=25)

    plan = sharing_service.evaluate_pair(r1, r2)

    assert plan is None


def test_same_rider_cannot_match_with_self(sharing_service: RideSharingService):
    r1 = RideRequestSpec(rider_id="maryam", origin_node="A", destination_node="D", max_detour_pct=25)
    r2 = RideRequestSpec(rider_id="maryam", origin_node="A", destination_node="D", max_detour_pct=25)

    assert sharing_service.evaluate_pair(r1, r2) is None


def test_no_shared_edge_is_rejected(sharing_service: RideSharingService):
    r1 = RideRequestSpec(rider_id="r1", origin_node="A", destination_node="B", max_detour_pct=25)
    r2 = RideRequestSpec(rider_id="r2", origin_node="B", destination_node="C", max_detour_pct=25)

    assert sharing_service.evaluate_pair(r1, r2) is None


def test_identical_trip_scores_higher_than_partial_overlap(sharing_service: RideSharingService):
    maryam = RideRequestSpec(rider_id="maryam", origin_node="A", destination_node="D", max_detour_pct=25)
    navid = RideRequestSpec(rider_id="navid", origin_node="C", destination_node="D", max_detour_pct=25)
    sara = RideRequestSpec(rider_id="sara", origin_node="A", destination_node="D", max_detour_pct=25)

    plan_navid = sharing_service.evaluate_pair(maryam, navid)
    plan_sara = sharing_service.evaluate_pair(maryam, sara)

    assert plan_navid is not None and plan_sara is not None
    assert plan_navid.time_saved_sec == 60.0
    assert plan_sara.time_saved_sec == 180.0
    assert plan_sara.score > plan_navid.score
