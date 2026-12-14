from sqlmodel import Field, SQLModel


class Node(SQLModel, table=True):
    __tablename__ = "nodes"

    id: str = Field(primary_key=True)
    x: float
    y: float


class Edge(SQLModel, table=True):
    __tablename__ = "edges"

    from_node: str = Field(foreign_key="nodes.id", primary_key=True)
    to_node: str = Field(foreign_key="nodes.id", primary_key=True)
    distance_m: float
    base_time_sec: float
    traffic_factor: float


class MapData(SQLModel):
    nodes: list[Node]
    edges: list[Edge]