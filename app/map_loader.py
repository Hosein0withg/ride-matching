import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence
from uuid import UUID

from sqlalchemy import Column

from app.database import MapRepository
from app.validates import MapValidationError, MapValidator


class MapLoaderService:
    def __init__(self, validator: MapValidator, repository: MapRepository) -> None:
        self.validator = validator
        self.repository = repository

    def import_from_file(self, file_path: str) -> dict[str, Column[Any] | Sequence[Any] | Mapping[
        Any, Any] | UUID | datetime | float | int | bool | bytes | str | None]:
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"Map file not found: {file_path}")

        try:
            with path.open("r", encoding="utf-8") as f:
                raw_data = json.load(f)
        except json.JSONDecodeError as exc:
            raise MapValidationError(f"Invalid JSON format: {exc}") from exc

        map_data = self.validator.validate(raw_data)
        self.repository.save_map(map_data)

        node_count, edge_count = self.repository.get_counts()
        return {"nodes": node_count, "edges": edge_count}