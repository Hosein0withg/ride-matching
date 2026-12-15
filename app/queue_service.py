from dataclasses import dataclass
from enum import StrEnum
from threading import RLock
from uuid import uuid4

from app.ride_sharing import RideRequestSpec, RideSharingService, SharedRidePlan
from app.routing import RoutingService


class RideStatus(StrEnum):
    WAITING = "waiting"
    MATCHED = "matched"
    EXPIRED = "expired"


class Clock:
    def __init__(self, start_time: float = 0.0) -> None:
        self._now = float(start_time)

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> float:
        if seconds < 0:
            raise ValueError("seconds must be >= 0.")
        self._now += float(seconds)
        return self._now


@dataclass
class RideRequest:
    ride_id: str
    rider_id: str
    origin_node: str
    destination_node: str
    created_at: float
    max_wait_sec: float
    max_detour_pct: float
    status: RideStatus = RideStatus.WAITING
    matched_plan: SharedRidePlan | None = None
    shared_ride_id: str | None = None

    @property
    def expires_at(self) -> float:
        return self.created_at + self.max_wait_sec

    def to_spec(self) -> RideRequestSpec:
        return RideRequestSpec(
            rider_id=self.rider_id,
            origin_node=self.origin_node,
            destination_node=self.destination_node,
            max_detour_pct=self.max_detour_pct,
        )


class RideQueueService:
    def __init__(
        self,
        routing_service: RoutingService,
        sharing_service: RideSharingService,
        clock: Clock | None = None,
        instant_match_threshold: float = 8.75,
    ) -> None:
        self._lock = RLock()
        self.routing_service = routing_service
        self.sharing_service = sharing_service
        self.clock = clock or Clock()
        self.instant_match_threshold = instant_match_threshold
        self._requests: dict[str, RideRequest] = {}
        self._waiting_ids: list[str] = []

    def submit_request(
        self,
        rider_id: str,
        origin_coord: tuple[float, float],
        destination_coord: tuple[float, float],
        max_wait_sec: float = 60.0,
        max_detour_pct: float = 25.0,
    ) -> RideRequest:
        if max_wait_sec < 0:
            raise ValueError("max_wait_sec must be >= 0.")
        if max_detour_pct < 0:
            raise ValueError("max_detour_pct must be >= 0.")

        with self._lock:
            origin_node = self.routing_service.find_nearest_node(origin_coord[0], origin_coord[1])
            dest_node = self.routing_service.find_nearest_node(destination_coord[0], destination_coord[1])

            req = RideRequest(
                ride_id=str(uuid4()),
                rider_id=rider_id,
                origin_node=origin_node.id,
                destination_node=dest_node.id,
                created_at=self.clock.now(),
                max_wait_sec=float(max_wait_sec),
                max_detour_pct=float(max_detour_pct),
            )
            self._requests[req.ride_id] = req

            best_partner, best_plan = self._find_best_partner(
                req,
                min_score=self.instant_match_threshold,
            )
            if best_partner is not None and best_plan is not None:
                self._finalize_match(req, best_partner, best_plan)
                return req

            if req.max_wait_sec == 0:
                best_partner, best_plan = self._find_best_partner(req, min_score=0.0)
                if best_partner is not None and best_plan is not None:
                    self._finalize_match(req, best_partner, best_plan)
                else:
                    req.status = RideStatus.EXPIRED
                return req

            self._waiting_ids.append(req.ride_id)
            return req

    def advance_clock(self, seconds: float) -> list[RideRequest]:
        with self._lock:
            self.clock.advance(seconds)
            now = self.clock.now()
            finalized: list[RideRequest] = []

            expired_ids = sorted(
                [rid for rid in self._waiting_ids if self._requests[rid].expires_at <= now],
                key=lambda rid: (self._requests[rid].expires_at, self._requests[rid].created_at),
            )

            for ride_id in expired_ids:
                req = self._requests[ride_id]
                if req.status != RideStatus.WAITING:
                    continue

                self._waiting_ids.remove(ride_id)
                best_partner, best_plan = self._find_best_partner(req, min_score=0.0)

                if best_partner is not None and best_plan is not None:
                    self._finalize_match(req, best_partner, best_plan)
                    finalized.extend([req, best_partner])
                else:
                    req.status = RideStatus.EXPIRED
                    finalized.append(req)

            return finalized

    def get_request(self, ride_id: str) -> RideRequest:
        with self._lock:
            if ride_id not in self._requests:
                raise KeyError(f"Ride '{ride_id}' not found.")
            return self._requests[ride_id]

    def _find_best_partner(
        self,
        req: RideRequest,
        min_score: float,
    ) -> tuple[RideRequest | None, SharedRidePlan | None]:
        best_partner: RideRequest | None = None
        best_plan: SharedRidePlan | None = None

        for waiting_id in self._waiting_ids:
            if waiting_id == req.ride_id:
                continue
            candidate = self._requests[waiting_id]
            plan = self.sharing_service.evaluate_pair(req.to_spec(), candidate.to_spec())
            if plan is None or plan.score < min_score:
                continue

            if best_plan is None or self._is_better_match(plan, candidate, best_plan, best_partner):
                best_partner = candidate
                best_plan = plan

        return best_partner, best_plan

    def _finalize_match(
        self,
        req1: RideRequest,
        req2: RideRequest,
        plan: SharedRidePlan,
    ) -> None:
        if req1.ride_id in self._waiting_ids:
            self._waiting_ids.remove(req1.ride_id)
        if req2.ride_id in self._waiting_ids:
            self._waiting_ids.remove(req2.ride_id)

        shared_id = str(uuid4())
        req1.status = RideStatus.MATCHED
        req1.shared_ride_id = shared_id
        req1.matched_plan = plan
        req2.status = RideStatus.MATCHED
        req2.shared_ride_id = shared_id
        req2.matched_plan = plan

    @staticmethod
    def _is_better_match(
        plan: SharedRidePlan,
        candidate: RideRequest,
        best_plan: SharedRidePlan,
        best_partner: RideRequest | None,
    ) -> bool:
        assert best_partner is not None
        return (
            plan.score,
            -candidate.created_at,
            plan.time_saved_sec,
        ) > (
            best_plan.score,
            -best_partner.created_at,
            best_plan.time_saved_sec,
        )