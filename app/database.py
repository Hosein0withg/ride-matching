from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence
from uuid import UUID

from sqlalchemy import event, func, Column
from sqlmodel import Session, SQLModel, create_engine, delete, select
from app.models import Edge, MapData, Node


class EdgeNotFoundError(Exception):
    pass


class MapRepository:
    def __init__(self, db_path: str = "data/routing.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(f"sqlite:///{self.db_path}")

        @event.listens_for(self.engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        self.init_tables()

    def init_tables(self) -> None:
        SQLModel.metadata.create_all(self.engine)

    def save_map(self, map_data: MapData) -> None:
        with Session(self.engine) as session:
            session.exec(delete(Edge))
            session.exec(delete(Node))

            session.add_all([Node(**n.model_dump()) for n in map_data.nodes])
            session.flush()
            session.add_all([Edge(**e.model_dump()) for e in map_data.edges])
            session.commit()

    def load_map(self) -> MapData:
        with Session(self.engine) as session:
            nodes = list(session.exec(select(Node).order_by(Node.id)).all())
            edges = list(session.exec(select(Edge)).all())
        return MapData(nodes=nodes, edges=edges)

    def get_counts(self) -> tuple[
        Column[Any] | Sequence[Any] | Mapping[Any, Any] | UUID | datetime | float | int | bool | bytes | str | None,
        Column[Any] | Sequence[Any] | Mapping[Any, Any] | UUID | datetime | float | int | bool | bytes | str | None]:
        with Session(self.engine) as session:
            node_count = session.exec(select(func.count()).select_from(Node)).one()
            edge_count = session.exec(select(func.count()).select_from(Edge)).one()
        return node_count, edge_count

    def update_edge_traffic(self, from_node: str, to_node: str, traffic_factor: float) -> Edge:
        if isinstance(traffic_factor, bool) or not isinstance(traffic_factor, (int, float)) or traffic_factor < 1:
            raise ValueError("trafficFactor must be a number >= 1.")

        with Session(self.engine) as session:
            edge = session.get(Edge, (from_node, to_node))
            if edge is None:
                raise EdgeNotFoundError(f"Edge '{from_node}' -> '{to_node}' not found.")

            edge.traffic_factor = float(traffic_factor)
            session.add(edge)
            session.commit()
            session.refresh(edge)
            return edge
