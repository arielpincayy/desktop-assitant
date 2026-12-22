"""Conversaciones y notas de memoria en Postgres + pgvector. Solo SQL; la lógica está en agent/."""

from sqlalchemy import (
    ARRAY, BigInteger, Column, DateTime, ForeignKey, Identity, Index, Table, Text, delete, func, insert, select, update
)
from sqlalchemy.types import UserDefinedType

from .database import engine, metadata


class Vector(UserDefinedType):
    """Columna vector de pgvector; Postgres convierte el texto "[1.0, 2.0]"."""

    cache_ok = True

    def get_col_spec(self, **_):
        return "vector(768)"  # dimensiones de CONFIG.EMBED_MODEL

    def bind_processor(self, _dialect):
        return lambda value: None if value is None else str([float(x) for x in value])


# Transcripción: un intercambio por fila.
messages = Table(
    "messages",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("session_id", Text, nullable=False),
    Column("source", Text, nullable=False),
    Column("time", DateTime(timezone=True), nullable=False),
    Column("user_text", Text, nullable=False),
    Column("reply", Text, nullable=False),
    Index("messages_session", "session_id", "id"),
)

facts = Table(
    "facts",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("time", DateTime(timezone=True), nullable=False),  # hora del mensaje de origen
    Column("session_id", Text),
    Column("message_id", BigInteger, ForeignKey("messages.id", ondelete="SET NULL")),  # de dónde salió
    Column("text", Text, nullable=False),
    Column("llm_description", Text, nullable=False),
    Column("keywords", ARRAY(Text), nullable=False),
    Column("tags", ARRAY(Text), nullable=False),
    Column("linked_facts", ARRAY(BigInteger), nullable=False),
    Column("embedding", Vector, nullable=False),
    # Una nota retirada ya no se recupera; queda para deshacer errores del LLM.
    Column("retired_at", DateTime(timezone=True)),
    Column("replaced_by", BigInteger),
)

_FIELDS = [column for column in facts.c if column.name != "embedding"]


def _rows(query) -> list[dict]:
    with engine.connect() as connection:
        return [dict(row._mapping) for row in connection.execute(query)]


def add_message(session_id: str, source: str, time, user_text: str, reply: str) -> int:
    values = {"session_id": session_id, "source": source, "time": time, "user_text": user_text, "reply": reply}
    with engine.begin() as connection:
        return connection.execute(insert(messages).values(**values).returning(messages.c.id)).scalar_one()


def messages_around(ids: list[int], context: int) -> list[dict]:
    """Los mensajes pedidos y hasta `context` vecinos de su sesión a cada lado."""
    if not ids:
        return []
    wanted = set(ids)
    if context:
        with engine.connect() as connection:
            anchors = connection.execute(select(messages.c.session_id, messages.c.id).where(messages.c.id.in_(ids))).all()
            for session_id, anchor in anchors:
                same = select(messages.c.id).where(messages.c.session_id == session_id).limit(context)
                before = same.where(messages.c.id < anchor).order_by(messages.c.id.desc())
                after = same.where(messages.c.id > anchor).order_by(messages.c.id)
                wanted.update(connection.execute(before).scalars())
                wanted.update(connection.execute(after).scalars())
    return _rows(select(messages).where(messages.c.id.in_(wanted)).order_by(messages.c.time, messages.c.id))


def nearest(embedding: list[float], k: int, retired: bool = False) -> list[dict]:
    """Top-k por distancia coseno; las retiradas solo si se piden."""
    # ponytail: búsqueda exacta; si se nota lenta, índice HNSW con vector_cosine_ops.
    query = select(*_FIELDS).order_by(facts.c.embedding.op("<=>")(embedding)).limit(k)
    return _rows(query if retired else query.where(facts.c.retired_at.is_(None)))


def by_ids(ids: list[int]) -> list[dict]:
    if not ids:
        return []
    return _rows(select(*_FIELDS).where(facts.c.id.in_(ids), facts.c.retired_at.is_(None)))


def save(values: dict, updates: dict[int, dict], replaces: list[int]) -> int:
    """Inserta la nota, enlaza de vuelta, aplica la evolución y retira las reemplazadas."""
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
        if replaces:
            connection.execute(
                update(facts).where(facts.c.id.in_(replaces)).values(retired_at=func.now(), replaced_by=new_id)
            )
    return new_id


def _lineage(connection, ids) -> set[int]:
    """Los ids dados más todas las notas que reemplazaron, directa o indirectamente."""
    found: set[int] = set()
    pending = set(ids)
    while pending:
        found |= pending
        query = select(facts.c.id).where(facts.c.replaced_by.in_(pending))
        pending = set(connection.execute(query).scalars()) - found
    return found


def lineage(ids: list[int]) -> list[dict]:
    """Las notas pedidas y sus versiones anteriores, incluidas las retiradas."""
    with engine.connect() as connection:
        found = _lineage(connection, ids)
    return _rows(select(*_FIELDS).where(facts.c.id.in_(found)).order_by(facts.c.time, facts.c.id))


def forget(ids: list[int]) -> int:
    """Borra las notas y sus versiones anteriores, y los enlaces hacia ellas."""
    with engine.begin() as connection:
        gone = _lineage(connection, ids)
        if not gone:
            return 0
        for fact_id in gone:
            connection.execute(update(facts).values(linked_facts=func.array_remove(facts.c.linked_facts, fact_id)))
        return connection.execute(delete(facts).where(facts.c.id.in_(gone))).rowcount
