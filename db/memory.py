"""Notas de la memoria A-MEM en Postgres + pgvector. Solo SQL; la lógica está en agent/memory.py."""

from sqlalchemy import ARRAY, BigInteger, Column, DateTime, Identity, Table, Text, func, insert, select, update
from sqlalchemy.types import UserDefinedType

from .database import engine, metadata


class Vector(UserDefinedType):
    """Columna vector de pgvector; Postgres convierte el texto "[1.0, 2.0]"."""

    cache_ok = True

    def get_col_spec(self, **_):
        return "vector(768)"  # dimensiones de CONFIG.EMBED_MODEL

    def bind_processor(self, _dialect):
        return lambda value: None if value is None else str([float(x) for x in value])


facts = Table(
    "facts",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("time", DateTime(timezone=True), nullable=False),
    Column("text", Text, nullable=False),
    Column("llm_description", Text, nullable=False),
    Column("keywords", ARRAY(Text), nullable=False),
    Column("tags", ARRAY(Text), nullable=False),
    Column("linked_facts", ARRAY(BigInteger), nullable=False),
    Column("embedding", Vector, nullable=False),
)

_FIELDS = [column for column in facts.c if column.name != "embedding"]


def _rows(query) -> list[dict]:
    with engine.connect() as connection:
        return [dict(row._mapping) for row in connection.execute(query)]


def nearest(embedding: list[float], k: int) -> list[dict]:
    """Top-k por distancia coseno."""
    # ponytail: búsqueda exacta; si se nota lenta, índice HNSW con vector_cosine_ops.
    return _rows(select(*_FIELDS).order_by(facts.c.embedding.op("<=>")(embedding)).limit(k))


def by_ids(ids: list[int]) -> list[dict]:
    return _rows(select(*_FIELDS).where(facts.c.id.in_(ids))) if ids else []


def save(values: dict, updates: dict[int, dict]) -> int:
    """Inserta la nota, enlaza de vuelta a sus vecinas y aplica su evolución."""
    with engine.begin() as connection:
        new_id = connection.execute(insert(facts).values(**values).returning(facts.c.id)).scalar_one()
        for fact_id, changes in updates.items():
            connection.execute(update(facts).where(facts.c.id == fact_id).values(**changes))
        if values["linked_facts"]:
            connection.execute(
                update(facts)
                .where(facts.c.id.in_(values["linked_facts"]))
                .values(linked_facts=func.array_append(facts.c.linked_facts, new_id))
            )
    return new_id
