from dataclasses import asdict

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.database import EdgeNotFoundError, MapRepository
from app.queue_service import Clock, RideQueueService, RideRequest
from app.ride_sharing import RideSharingService
from app.routing import OptimizeCriteria, RouteNotFoundError, RoutingService


class PointSchema(BaseModel):
    x: float
    y: float


class RouteRequestSchema(BaseModel):
    origin: PointSchema
    destination: PointSchema
    optimize: OptimizeCriteria = OptimizeCriteria.DISTANCE


class TrafficUpdateSchema(BaseModel):
    from_node: str
    to_node: str
    traffic_factor: float = Field(ge=1.0)


class RideRequestSchema(BaseModel):
    rider_id: str = Field(min_length=1)
    origin: PointSchema
    destination: PointSchema
    max_wait_sec: float = Field(default=60.0, ge=0.0)
    max_detour_pct: float = Field(default=25.0, ge=0.0)


class ClockAdvanceSchema(BaseModel):
    seconds: float = Field(ge=0.0)


def _serialize_ride(req: RideRequest) -> dict:
    return {
        "ride_id": req.ride_id,
        "rider_id": req.rider_id,
        "origin_node": req.origin_node,
        "destination_node": req.destination_node,
        "created_at": req.created_at,
        "max_wait_sec": req.max_wait_sec,
        "max_detour_pct": req.max_detour_pct,
        "status": req.status.value,
        "shared_ride_id": req.shared_ride_id,
        "matched_plan": asdict(req.matched_plan) if req.matched_plan else None,
    }


def create_app(
    repository: MapRepository | None = None,
    clock: Clock | None = None,
    instant_match_threshold: float = 8.5,
) -> FastAPI:
    repo = repository or MapRepository()
    map_data = repo.load_map()
    routing_service = RoutingService(map_data)
    sharing_service = RideSharingService(routing_service)
    queue_service = RideQueueService(
        routing_service=routing_service,
        sharing_service=sharing_service,
        clock=clock or Clock(),
        instant_match_threshold=instant_match_threshold,
    )

    app = FastAPI(title="Ride Matching Service")

    @app.post("/routes")
    def calculate_route(payload: RouteRequestSchema) -> dict:
        try:
            result = routing_service.find_route(
                (payload.origin.x, payload.origin.y),
                (payload.destination.x, payload.destination.y),
                optimize=payload.optimize,
            )
            return asdict(result)
        except RouteNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.patch("/traffic")
    def update_traffic(payload: TrafficUpdateSchema) -> dict:
        try:
            repo.update_edge_traffic(payload.from_node, payload.to_node, payload.traffic_factor)
            updated = routing_service.update_edge_traffic(
                payload.from_node,
                payload.to_node,
                payload.traffic_factor,
            )
            return {
                "from_node": updated.from_node,
                "to_node": updated.to_node,
                "traffic_factor": updated.traffic_factor,
            }
        except (EdgeNotFoundError, KeyError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/rides")
    def create_ride(payload: RideRequestSchema) -> dict:
        try:
            req = queue_service.submit_request(
                rider_id=payload.rider_id,
                origin_coord=(payload.origin.x, payload.origin.y),
                destination_coord=(payload.destination.x, payload.destination.y),
                max_wait_sec=payload.max_wait_sec,
                max_detour_pct=payload.max_detour_pct,
            )
            return _serialize_ride(req)
        except RouteNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/rides/{ride_id}")
    def get_ride(ride_id: str) -> dict:
        try:
            return _serialize_ride(queue_service.get_request(ride_id))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/clock/advance")
    def advance_clock(payload: ClockAdvanceSchema) -> dict:
        finalized = queue_service.advance_clock(payload.seconds)
        return {
            "now": queue_service.clock.now(),
            "finalized_rides": [_serialize_ride(r) for r in finalized],
        }

    return app