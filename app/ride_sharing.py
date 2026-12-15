from dataclasses import dataclass
from typing import Optional
from app.routing import OptimizeCriteria, RouteNotFoundError, RoutingService


@dataclass(frozen=True)
class RideRequestSpec:
    rider_id: str
    origin_node: str
    destination_node: str
    max_detour_pct: float = 25.0


@dataclass(frozen=True)
class StopEvent:
    rider_id: str
    action: str
    node_id: str


@dataclass(frozen=True)
class RiderTripSummary:
    rider_id: str
    solo_time_sec: float
    in_car_time_sec: float
    detour_pct: float


@dataclass(frozen=True)
class SharedRidePlan:
    rider1: RiderTripSummary
    rider2: RiderTripSummary
    stops: list[StopEvent]
    total_driving_time_sec: float
    time_saved_sec: float
    score: float


class RideSharingService:
    def __init__(self, routing_service: RoutingService) -> None:
        self.routing_service = routing_service

    def evaluate_pair(
        self,
        req1: RideRequestSpec,
        req2: RideRequestSpec,
    ) -> Optional[SharedRidePlan]:
        if req1.rider_id == req2.rider_id:
            return None

        with self.routing_service._lock:
            try:
                solo1 = self.routing_service.find_route_by_nodes(
                    req1.origin_node, req1.destination_node, OptimizeCriteria.TIME
                ).time_sec
                solo2 = self.routing_service.find_route_by_nodes(
                    req2.origin_node, req2.destination_node, OptimizeCriteria.TIME
                ).time_sec
            except RouteNotFoundError:
                return None

            if solo1 <= 0 or solo2 <= 0:
                return None

            candidate_orders = [
                [
                    StopEvent(req1.rider_id, "pickup", req1.origin_node),
                    StopEvent(req2.rider_id, "pickup", req2.origin_node),
                    StopEvent(req1.rider_id, "dropoff", req1.destination_node),
                    StopEvent(req2.rider_id, "dropoff", req2.destination_node),
                ],
                [
                    StopEvent(req1.rider_id, "pickup", req1.origin_node),
                    StopEvent(req2.rider_id, "pickup", req2.origin_node),
                    StopEvent(req2.rider_id, "dropoff", req2.destination_node),
                    StopEvent(req1.rider_id, "dropoff", req1.destination_node),
                ],
                [
                    StopEvent(req2.rider_id, "pickup", req2.origin_node),
                    StopEvent(req1.rider_id, "pickup", req1.origin_node),
                    StopEvent(req1.rider_id, "dropoff", req1.destination_node),
                    StopEvent(req2.rider_id, "dropoff", req2.destination_node),
                ],
                [
                    StopEvent(req2.rider_id, "pickup", req2.origin_node),
                    StopEvent(req1.rider_id, "pickup", req1.origin_node),
                    StopEvent(req2.rider_id, "dropoff", req2.destination_node),
                    StopEvent(req1.rider_id, "dropoff", req1.destination_node),
                ],
            ]

            best_plan: Optional[SharedRidePlan] = None
            for stops in candidate_orders:
                plan = self._evaluate_order(req1, req2, solo1, solo2, stops)
                if plan is None:
                    continue
                if best_plan is None or self._is_better(plan, best_plan):
                    best_plan = plan

            return best_plan

    def _evaluate_order(
        self,
        req1: RideRequestSpec,
        req2: RideRequestSpec,
        solo1: float,
        solo2: float,
        stops: list[StopEvent],
    ) -> Optional[SharedRidePlan]:
        segment_times: list[float] = []
        shared_segment_edges = 0

        for idx in range(3):
            try:
                route = self.routing_service.find_route_by_nodes(
                    stops[idx].node_id,
                    stops[idx + 1].node_id,
                    OptimizeCriteria.TIME,
                )
            except RouteNotFoundError:
                return None

            segment_times.append(route.time_sec)
            if idx == 1:
                shared_segment_edges = len(route.path) - 1

        if shared_segment_edges < 1:
            return None

        total_driving_time = sum(segment_times)
        time_saved = (solo1 + solo2) - total_driving_time
        if time_saved <= 0:
            return None

        in_car_1 = self._rider_in_car_time(req1.rider_id, stops, segment_times)
        in_car_2 = self._rider_in_car_time(req2.rider_id, stops, segment_times)

        detour1_pct = ((in_car_1 - solo1) / solo1) * 100.0
        detour2_pct = ((in_car_2 - solo2) / solo2) * 100.0

        if detour1_pct > req1.max_detour_pct or detour2_pct > req2.max_detour_pct:
            return None

        score = self._calculate_score(solo1, solo2, time_saved, detour1_pct, detour2_pct)

        return SharedRidePlan(
            rider1=RiderTripSummary(req1.rider_id, solo1, in_car_1, round(detour1_pct, 2)),
            rider2=RiderTripSummary(req2.rider_id, solo2, in_car_2, round(detour2_pct, 2)),
            stops=stops,
            total_driving_time_sec=total_driving_time,
            time_saved_sec=time_saved,
            score=round(score, 4),
        )

    @staticmethod
    def _rider_in_car_time(
        rider_id: str,
        stops: list[StopEvent],
        segment_times: list[float],
    ) -> float:
        pickup_idx = next(i for i, s in enumerate(stops) if s.rider_id == rider_id and s.action == "pickup")
        dropoff_idx = next(i for i, s in enumerate(stops) if s.rider_id == rider_id and s.action == "dropoff")
        return sum(segment_times[pickup_idx:dropoff_idx])

    @staticmethod
    def _calculate_score(
        solo1: float,
        solo2: float,
        time_saved: float,
        detour1_pct: float,
        detour2_pct: float,
    ) -> float:
        saving_score = min(1.0, (time_saved / (solo1 + solo2)) * 2.0)
        saving_points = saving_score * 5.0

        penalty = min(1.0, (detour1_pct + detour2_pct) / 100.0)
        penalty_points = (1.0 - penalty) * 5.0

        return saving_points + penalty_points

    @staticmethod
    def _is_better(candidate: SharedRidePlan, current_best: SharedRidePlan) -> bool:
        return (
            candidate.score,
            candidate.time_saved_sec,
            -candidate.total_driving_time_sec,
        ) > (
            current_best.score,
            current_best.time_saved_sec,
            -current_best.total_driving_time_sec,
        )
