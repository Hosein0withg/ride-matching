from pathlib import Path
from sqlalchemy import event, func
from sqlmodel import Session, SQLModel, create_engine, delete, select
from app.models import Edge, MapData, Node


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

    def get_counts(self) -> tuple[int, int]:
        with Session(self.engine) as session:
            node_count = session.exec(select(func.count()).select_from(Node)).one()
            edge_count = session.exec(select(func.count()).select_from(Edge)).one()
        return node_count, edge_count
