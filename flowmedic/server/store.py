"""Triage state in the existing SQLite DB (data/flowmedic.db): the audit log of engineer actions.
Signature bins an engineer closed (approved a verified fix) drive the queue's REGRESSED tag."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from flowmedic.memory import DB_FILE

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, ts REAL, run_id TEXT, case_id TEXT, action TEXT, actor TEXT, detail TEXT);
"""


@contextmanager
def connect(db: Path = DB_FILE) -> Iterator[sqlite3.Connection]:
    from flowmedic.memory import connect as memory_connect
    with memory_connect(db) as con:      # restores the DB from its snapshot if needed
        con.executescript(SCHEMA)
        yield con


def log(action: str, run_id: str = "", case_id: str = "", detail: dict | None = None, actor: str = "engineer",
        db: Path = DB_FILE) -> None:
    with connect(db) as con:
        con.execute("INSERT INTO audit (ts, run_id, case_id, action, actor, detail) VALUES (?,?,?,?,?,?)",
                    (time.time(), run_id, case_id, action, actor, json.dumps(detail or {})))


def entries(limit: int = 200, db: Path = DB_FILE) -> list[dict]:
    with connect(db) as con:
        rows = con.execute("SELECT ts, run_id, case_id, action, actor, detail FROM audit ORDER BY id DESC LIMIT ?",
                           (limit,)).fetchall()
    return [{"ts": r[0], "run_id": r[1], "case_id": r[2], "action": r[3], "actor": r[4], "detail": json.loads(r[5])}
            for r in rows]


def approved_bins(db: Path = DB_FILE) -> dict[str, list[tuple[float, str]]]:
    """Failure signatures with an engineer-approved fix: signature -> [(when, case_id)]."""
    with connect(db) as con:
        rows = con.execute("SELECT ts, case_id, detail FROM audit WHERE action = 'approve'").fetchall()
    out: dict[str, list[tuple[float, str]]] = {}
    for ts, case_id, detail in rows:
        sig = json.loads(detail).get("signature", "")
        if sig:
            out.setdefault(sig, []).append((ts, case_id))
    return out


# ---------------------------------------------------------------- triage (13B)
# Every triage action is an audit entry; the current state is folded from them in order, so the
# audit log is the single source of truth (who did what, and when).


TRIAGE_ACTIONS = {"assign", "duplicate", "waive", "unwaive", "comment", "rebin"}
CASE_ID = re.compile(r"^[A-Za-z0-9_\-]{1,80}$")
MAX_TEXT = 2000


def triage(action: str, case_ids: list[str], value: str, actor: str = "engineer", db: Path = DB_FILE) -> None:
    """Record one triage action for each case (validated first; nothing is written on error)."""
    value = (value or "").strip()
    if action not in TRIAGE_ACTIONS:
        raise ValueError(f"unknown triage action {action!r}")
    if not case_ids or any(not CASE_ID.match(c or "") for c in case_ids):
        raise ValueError("give one or more valid case ids")
    if action != "unwaive" and not value:
        raise ValueError(f"{action} needs a value")
    if len(value) > MAX_TEXT:
        raise ValueError(f"value is longer than {MAX_TEXT} characters")
    if action == "duplicate" and (not CASE_ID.match(value) or value in case_ids):
        raise ValueError("duplicate needs another case's id")
    for cid in case_ids:
        log(action, case_id=cid, detail={"value": value}, actor=actor, db=db)


def _blank() -> dict:
    return {"owner": "", "assigned_by": "", "assigned_at": None, "duplicate_of": None,
            "waived": None, "comments": [], "bin": None}


def triage_state(db: Path = DB_FILE) -> dict[str, dict]:
    """{case_id: owner, assigned_by/at, duplicate_of, waived (reason or None), comments, bin}."""
    with connect(db) as con:
        rows = con.execute("SELECT ts, case_id, action, actor, detail FROM audit WHERE action IN "
                           f"({','.join('?' * len(TRIAGE_ACTIONS))}) ORDER BY id", tuple(TRIAGE_ACTIONS)).fetchall()
    state: dict[str, dict] = {}
    for ts, cid, action, actor, detail in rows:
        s = state.setdefault(cid, _blank())
        value = json.loads(detail).get("value", "")
        if action == "assign":
            s.update(owner=value, assigned_by=actor, assigned_at=ts)
        elif action == "duplicate":
            s["duplicate_of"] = value
        elif action == "waive":
            s["waived"] = value
        elif action == "unwaive":
            s["waived"] = None
        elif action == "comment":
            s["comments"].append({"ts": ts, "actor": actor, "text": value})
        elif action == "rebin":
            s["bin"] = value
    return state
