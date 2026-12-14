import json
from pathlib import Path
import pytest

from app.database import MapRepository
from app.map_loader import MapLoaderService
from app.validates import MapValidationError, MapValidator


SAMPLE_MAP = {
    "nodes": [
        {"id": "A", "x": 0, "y": 0},
        {"id": "B", "x": 100, "y": 0},
        {"id": "C", "x": 200, "y": 0},
        {"id": "D", "x": 300, "y": 0},
        {"id": "E", "x": 150, "y": 100},
    ],
    "edges": [
        {"from": "A", "to": "B", "distanceM": 100, "baseTimeSec": 60, "trafficFactor": 1},
        {"from": "B", "to": "C", "distanceM": 180, "baseTimeSec": 60, "trafficFactor": 1},
        {"from": "C", "to": "D", "distanceM": 100, "baseTimeSec": 60, "trafficFactor": 1},
        {"from": "B", "to": "E", "distanceM": 125, "baseTimeSec": 50, "trafficFactor": 1},
        {"from": "E", "to": "C", "distanceM": 125, "baseTimeSec": 50, "trafficFactor": 1},
    ],
}


def _write_json(path: Path, data: dict) -> str:
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def test_import_valid_sample_map(tmp_path: Path):
    json_file = _write_json(tmp_path / "sample.json", SAMPLE_MAP)
    repo = MapRepository(db_path=str(tmp_path / "test.db"))
    service = MapLoaderService(MapValidator(), repo)

    result = service.import_from_file(json_file)

    assert result == {"nodes": 5, "edges": 5}
    assert repo.get_counts() == (5, 5)


def test_idempotent_reimport(tmp_path: Path):
    json_file = _write_json(tmp_path / "sample.json", SAMPLE_MAP)
    repo = MapRepository(db_path=str(tmp_path / "test.db"))
    service = MapLoaderService(MapValidator(), repo)

    service.import_from_file(json_file)
    service.import_from_file(json_file)

    assert repo.get_counts() == (5, 5)


def test_persistence_across_restart(tmp_path: Path):
    db_path = str(tmp_path / "test.db")
    json_file = _write_json(tmp_path / "sample.json", SAMPLE_MAP)

    # First run: import and save
    service = MapLoaderService(MapValidator(), MapRepository(db_path=db_path))
    service.import_from_file(json_file)

    # Remove the source JSON to simulate restart without input file
    Path(json_file).unlink()

    # Second run: new repository instance loads persisted data
    restarted_repo = MapRepository(db_path=db_path)
    loaded_map = restarted_repo.load_map()

    assert len(loaded_map.nodes) == 5
    assert len(loaded_map.edges) == 5


@pytest.mark.parametrize(
    "bad_map",
    [
        # Duplicate node ID
        {
            "nodes": [{"id": "A", "x": 0, "y": 0}, {"id": "A", "x": 10, "y": 10}],
            "edges": [],
        },
        # Unknown node in edge
        {
            "nodes": [{"id": "A", "x": 0, "y": 0}],
            "edges": [{"from": "A", "to": "Z", "distanceM": 100, "baseTimeSec": 60, "trafficFactor": 1}],
        },
        # Duplicate directed edge
        {
            "nodes": [{"id": "A", "x": 0, "y": 0}, {"id": "B", "x": 10, "y": 0}],
            "edges": [
                {"from": "A", "to": "B", "distanceM": 100, "baseTimeSec": 60, "trafficFactor": 1},
                {"from": "A", "to": "B", "distanceM": 120, "baseTimeSec": 70, "trafficFactor": 1},
            ],
        },
        # Non-positive distance
        {
            "nodes": [{"id": "A", "x": 0, "y": 0}, {"id": "B", "x": 10, "y": 0}],
            "edges": [{"from": "A", "to": "B", "distanceM": 0, "baseTimeSec": 60, "trafficFactor": 1}],
        },
        # Non-positive base time
        {
            "nodes": [{"id": "A", "x": 0, "y": 0}, {"id": "B", "x": 10, "y": 0}],
            "edges": [{"from": "A", "to": "B", "distanceM": 100, "baseTimeSec": -5, "trafficFactor": 1}],
        },
        # Traffic factor < 1
        {
            "nodes": [{"id": "A", "x": 0, "y": 0}, {"id": "B", "x": 10, "y": 0}],
            "edges": [{"from": "A", "to": "B", "distanceM": 100, "baseTimeSec": 60, "trafficFactor": 0.8}],
        },
    ],
)
def test_invalid_maps(tmp_path: Path, bad_map: dict):
    json_file = _write_json(tmp_path / "bad.json", bad_map)
    repo = MapRepository(db_path=str(tmp_path / "test.db"))
    service = MapLoaderService(MapValidator(), repo)

    with pytest.raises(MapValidationError):
        service.import_from_file(json_file)
