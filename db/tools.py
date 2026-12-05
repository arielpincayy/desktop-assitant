"""Registro de tools personalizadas: nombre, descripción y el .sh que vive en ulu_tools/."""

import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, Integer, Table, Text, delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from .database import engine, metadata

TOOLS_DIR = Path(__file__).resolve().parent.parent / "ulu_tools"
NAME = r"^[a-z0-9_-]{1,64}$"
SCRIPT = r"^[A-Za-z0-9_.-]+\.sh$"  # sin "/": no puede salir de ulu_tools/

tools = Table(
    "tools",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", Text, nullable=False, unique=True),
    Column("description", Text, nullable=False),
    Column("script", Text, nullable=False),
    Column("created_at", Text, nullable=False, server_default=func.current_timestamp()),
)


class ToolCreate(BaseModel):
    name: str = Field(pattern=NAME)
    description: str = Field(min_length=1)
    script: str = Field(pattern=SCRIPT)


class ToolPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, pattern=NAME)
    description: str | None = Field(default=None, min_length=1)
    script: str | None = Field(default=None, pattern=SCRIPT)


def _out(row) -> dict[str, Any]:
    d = dict(row._mapping)
    script = TOOLS_DIR / d["script"]
    d["exists"] = script.is_file() and os.access(script, os.X_OK)
    return d


def _conflict() -> HTTPException:
    return HTTPException(status_code=409, detail="Ya existe una tool con ese nombre")


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Tool not found")


router = APIRouter(prefix="/tools", tags=["Tools"])


@router.get("")
def list_tools() -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [_out(r) for r in connection.execute(select(tools).order_by(tools.c.name))]


@router.get("/{tool_id}")
def get_tool(tool_id: int) -> dict[str, Any]:
    with engine.connect() as connection:
        row = connection.execute(select(tools).where(tools.c.id == tool_id)).first()
    if row is None:
        raise _not_found()
    return _out(row)


@router.post("", status_code=201)
def create_tool(tool: ToolCreate) -> dict[str, Any]:
    try:
        with engine.begin() as connection:
            row = connection.execute(insert(tools).values(**tool.model_dump()).returning(tools)).one()
    except IntegrityError:
        raise _conflict()
    return _out(row)


@router.patch("/{tool_id}")
def update_tool(tool_id: int, tool: ToolPatch) -> dict[str, Any]:
    changes = tool.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="No fields to update")
    try:
        with engine.begin() as connection:
            row = connection.execute(
                update(tools).where(tools.c.id == tool_id).values(**changes).returning(tools)
            ).first()
    except IntegrityError:
        raise _conflict()
    if row is None:
        raise _not_found()
    return _out(row)


@router.delete("/{tool_id}", status_code=204)
def delete_tool(tool_id: int) -> None:
    with engine.begin() as connection:
        result = connection.execute(delete(tools).where(tools.c.id == tool_id))
    if result.rowcount == 0:
        raise _not_found()
