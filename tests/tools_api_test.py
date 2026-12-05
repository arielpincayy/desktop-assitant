"""Ejecutar: .venv/bin/python tests/tools_api_test.py (SQLite en memoria, sin Postgres)"""

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("POSTGRES_PASSWORD", "test")  # db.config la exige; el engine real no se usa

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from db import tools as db_tools

engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
db_tools.tools.create(engine)
app = FastAPI()
app.include_router(db_tools.router)
client = TestClient(app)

with tempfile.TemporaryDirectory() as tmp, patch.object(db_tools, "engine", engine), patch.object(
    db_tools, "TOOLS_DIR", Path(tmp)
):
    sh = Path(tmp) / "hola.sh"
    sh.write_text("#!/usr/bin/env bash\necho hi\n")

    r = client.post("/tools", json={"name": "hola", "description": "saluda", "script": "hola.sh"})
    assert r.status_code == 201, r.text
    tool = r.json()
    assert tool["exists"] is False  # existe pero no es ejecutable
    sh.chmod(0o755)
    assert client.get(f"/tools/{tool['id']}").json()["exists"] is True

    # duplicado → 409; inválidos → 422
    dup = {"name": "hola", "description": "otra", "script": "otra.sh"}
    assert client.post("/tools", json=dup).status_code == 409
    for bad in ({"name": "A b", "description": "d", "script": "a.sh"}, {"name": "a", "description": "d", "script": "../a.sh"}):
        assert client.post("/tools", json=bad).status_code == 422

    other = client.post("/tools", json={"name": "abc", "description": "d", "script": "abc.sh"}).json()
    assert [t["name"] for t in client.get("/tools").json()] == ["abc", "hola"]  # orden por nombre

    r = client.patch(f"/tools/{tool['id']}", json={"description": "nueva"})
    assert r.status_code == 200 and r.json()["description"] == "nueva" and r.json()["script"] == "hola.sh"
    assert client.patch(f"/tools/{tool['id']}", json={"name": "abc"}).status_code == 409
    assert client.patch(f"/tools/{tool['id']}", json={}).status_code == 400
    assert client.patch(f"/tools/{tool['id']}", json={"otro": 1}).status_code == 422
    assert client.patch("/tools/999", json={"description": "x"}).status_code == 404

    assert client.delete(f"/tools/{other['id']}").status_code == 204
    assert client.delete(f"/tools/{other['id']}").status_code == 404
    assert client.get(f"/tools/{other['id']}").status_code == 404

print("ok")
