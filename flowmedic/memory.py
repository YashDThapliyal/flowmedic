"""Retrieval: knowledge-base search and past-fix memory, stored in SQLite.

    data/flowmedic.db
      docs(id, source, chunk, text, embedding)                      -- kb/*.md, chunked
      past_fixes(id, case_id, run_id, design, category, error_signature, root_cause, diff, embedding)
      embedding_cache(key, model, embedding)                         -- avoids paying twice for the same text

Embeddings come from OpenAI (`FLOWMEDIC_EMBED_MODEL`, default text-embedding-3-large) and
are stored as float32 blobs; search is cosine similarity over all rows (the tables are tiny).

The live DB is a gitignored working copy. Git tracks a compact snapshot,
data/flowmedic.seed.db, which `connect()` copies into place when the live DB is missing
(`make db` does the same explicitly). `make memory` rebuilds from kb/ and results.csv with
the API and refreshes the snapshot. Lookups add rows to the embedding cache, so keeping the
live file out of git stops it showing as modified after every test run.

Eval hygiene: past fixes are only ever built from **dev-split** cases (`build_memory`
refuses anything else), and `search_past_fixes` never returns the case being debugged.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Sequence

import numpy as np

from flowmedic.config import BENCH_DIR, KB_DIR, ROOT, RUNS_DIR, get_settings

DATA_DIR = ROOT / "data"
DB_FILE = DATA_DIR / "flowmedic.db"
SEED_FILE = DATA_DIR / "flowmedic.seed.db"    # tracked snapshot of DB_FILE
CHUNK_CHARS = 900
SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (
    id INTEGER PRIMARY KEY, source TEXT, chunk INTEGER, text TEXT, model TEXT, embedding BLOB);
CREATE TABLE IF NOT EXISTS past_fixes (
    id INTEGER PRIMARY KEY, case_id TEXT UNIQUE, run_id TEXT, design TEXT, category TEXT,
    error_signature TEXT, root_cause TEXT, diff TEXT, model TEXT, embedding BLOB);
CREATE TABLE IF NOT EXISTS embedding_cache (key TEXT PRIMARY KEY, model TEXT, embedding BLOB);
"""
RUN_ID = re.compile(r"^(?P<case>.+)-\d{8}-\d{6}-[0-9a-f]{4}$")


@contextmanager
def connect(db: Path = DB_FILE) -> Iterator[sqlite3.Connection]:
    db.parent.mkdir(parents=True, exist_ok=True)
    if db == DB_FILE and not db.exists() and SEED_FILE.exists():
        restore_db()
    con = sqlite3.connect(db, timeout=30)   # several MCP server processes may share the DB
    try:
        con.executescript(SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def restore_db() -> None:
    """Replace the live DB with the tracked snapshot (offline; no API calls)."""
    shutil.copyfile(SEED_FILE, DB_FILE)


def save_snapshot() -> None:
    """Write a compacted copy of the live DB to the tracked snapshot."""
    SEED_FILE.unlink(missing_ok=True)
    con = sqlite3.connect(DB_FILE)
    try:
        con.execute("VACUUM INTO ?", (str(SEED_FILE),))
    finally:
        con.close()


# ---------------------------------------------------------------- embeddings

def _key(model: str, text: str) -> str:
    return hashlib.sha256(f"{model}\n{text}".encode()).hexdigest()


def _to_blob(v: np.ndarray) -> bytes:
    return np.asarray(v, dtype=np.float32).tobytes()


def _from_blob(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype=np.float32)


def embed(texts: Sequence[str], db: Path = DB_FILE, model: str | None = None) -> np.ndarray:
    """Embed texts (rows are unit-normalized).

    The embedding cache always lives in the main DB (DB_FILE), whichever DB the caller's
    tables are in, so a scratch DB in a test reuses cached embeddings and makes no API calls.
    `db` is accepted for symmetry with the other functions and is not used here.
    """
    model = model or get_settings().embed_model
    out: list[np.ndarray | None] = [None] * len(texts)
    missing = []
    with connect(DB_FILE) as con:
        for i, t in enumerate(texts):
            row = con.execute("SELECT embedding FROM embedding_cache WHERE key=?", (_key(model, t),)).fetchone()
            if row:
                out[i] = _from_blob(row[0])
            else:
                missing.append(i)
        if missing:
            from openai import OpenAI
            client = OpenAI(api_key=get_settings().openai_api_key)
            for start in range(0, len(missing), 64):
                batch = missing[start: start + 64]
                resp = client.embeddings.create(model=model, input=[texts[i] for i in batch])
                for i, item in zip(batch, resp.data):
                    v = np.asarray(item.embedding, dtype=np.float32)
                    v = v / (np.linalg.norm(v) or 1.0)
                    out[i] = v
                    con.execute("INSERT OR REPLACE INTO embedding_cache VALUES (?,?,?)",
                                (_key(model, texts[i]), model, _to_blob(v)))
    return np.vstack(out) if out else np.zeros((0, 1), dtype=np.float32)


def top_k(query_vec: np.ndarray, matrix: np.ndarray, k: int) -> list[tuple[int, float]]:
    if len(matrix) == 0:
        return []
    scores = matrix @ query_vec
    order = np.argsort(-scores)[:k]
    return [(int(i), float(scores[i])) for i in order]


# ---------------------------------------------------------------- knowledge base

def chunk_markdown(text: str, max_chars: int = CHUNK_CHARS) -> list[str]:
    """Split on blank lines, packing paragraphs into chunks; each chunk keeps the doc title."""
    title = next((l for l in text.splitlines() if l.startswith("# ")), "").strip()
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if cur and len(cur) + len(p) > max_chars:
            chunks.append(cur)
            cur = ""
        cur = f"{cur}\n\n{p}" if cur else p
    if cur:
        chunks.append(cur)
    return [c if c.startswith("# ") else f"{title}\n\n{c}" for c in chunks]


def build_docs(kb_dir: Path = KB_DIR, db: Path = DB_FILE) -> int:
    """(Re)index kb/*.md. Returns the number of chunks."""
    rows = []
    for f in sorted(kb_dir.glob("*.md")):
        for i, c in enumerate(chunk_markdown(f.read_text())):
            rows.append((f.name, i, c))
    vecs = embed([r[2] for r in rows], db)
    model = get_settings().embed_model
    with connect(db) as con:
        con.execute("DELETE FROM docs")
        con.executemany("INSERT INTO docs (source, chunk, text, model, embedding) VALUES (?,?,?,?,?)",
                        [(s, i, t, model, _to_blob(v)) for (s, i, t), v in zip(rows, vecs)])
    return len(rows)


def lookup_docs(query: str, k: int = 4, db: Path = DB_FILE) -> list[dict]:
    with connect(db) as con:
        rows = con.execute("SELECT source, chunk, text, embedding FROM docs").fetchall()
    if not rows:
        build_docs(db=db)
        with connect(db) as con:
            rows = con.execute("SELECT source, chunk, text, embedding FROM docs").fetchall()
    matrix = np.vstack([_from_blob(r[3]) for r in rows])
    q = embed([query], db)[0]
    return [{"source": rows[i][0], "chunk": rows[i][1], "score": round(s, 3), "text": rows[i][2]}
            for i, s in top_k(q, matrix, k)]


# ---------------------------------------------------------------- past fixes

def error_signature(checks: dict | None) -> str:
    """A compact description of what failed (failing checks and their summaries)."""
    if not checks:
        return ""
    parts = []
    for name in ("lint", "sim", "synth"):
        c = checks.get(name) or {}
        if not c.get("ok", True):
            summary = re.sub(r"/work/\S+|runs/\S+", "", c.get("summary", ""))
            parts.append(f"{name} failed: {summary.strip()}")
    return "\n".join(parts)[:1500]


def case_id_from_workdir(workdir: str | Path) -> str:
    """runs/<case_id>-<date>-<time>-<hex>/work -> <case_id> (or the folder name)."""
    wd = Path(workdir)
    name = wd.parent.name if wd.name == "work" else wd.name
    m = RUN_ID.match(name)
    return m.group("case") if m else name


def dev_case_ids(bench_dir: Path = BENCH_DIR) -> set[str]:
    with open(bench_dir / "manifest.csv") as f:
        return {r["case_id"] for r in csv.DictReader(f) if r["split"] == "dev"}


MEMORY_CONDITION_PREFERENCE = ("full", "no_retrieval", "with_memory", "no_verify")


def _past_fix_row(record: dict) -> tuple:
    case_id = record["case_id"]
    diag = record.get("diagnosis") or {}
    return (case_id, record.get("run_id"), case_id.rsplit("_bug_", 1)[0], diag.get("category", ""),
            error_signature(record.get("initial_checks")), diag.get("root_cause", ""), record["diff"],
            get_settings().embed_model)


def _insert_past_fixes(con: sqlite3.Connection, rows: list[tuple], vecs: np.ndarray) -> None:
    con.executemany("INSERT OR REPLACE INTO past_fixes (case_id, run_id, design, category, error_signature, "
                    "root_cause, diff, model, embedding) VALUES (?,?,?,?,?,?,?,?,?)",
                    [(*r, _to_blob(v)) for r, v in zip(rows, vecs)])


def add_past_fix(record: dict, db: Path = DB_FILE, allowed: set[str] | None = None) -> bool:
    """Store one solved run as a past fix. Only dev-split cases are accepted."""
    allowed = dev_case_ids() if allowed is None else allowed
    if record.get("case_id") not in allowed:
        raise ValueError(f"{record.get('case_id')} is not a dev-split case; past-fix memory is built from dev only")
    if record.get("outcome") != "fixed" or not record.get("diff"):
        return False
    row = _past_fix_row(record)
    vecs = embed([row[4]], db)
    with connect(db) as con:
        _insert_past_fixes(con, [row], vecs)
    return True


def build_memory(results_csv: Path, db: Path = DB_FILE, model: str | None = None) -> int:
    """Rebuild past-fix memory from solved dev-split agent runs listed in a results CSV.

    One run per case, chosen by condition preference (MEMORY_CONDITION_PREFERENCE), so the
    result does not depend on row order. Embeddings are computed before the table is
    replaced, so a failure part-way leaves the old memory intact."""
    allowed = dev_case_ids()
    with open(results_csv, newline="") as f:
        rows = [r for r in csv.DictReader(f)
                if r.get("split") == "dev" and r.get("status") == "done" and r.get("fix_success") == "1"
                and r.get("condition") in MEMORY_CONDITION_PREFERENCE and (model is None or r.get("model") == model)
                and r["case_id"] in allowed]   # belt and braces: never a test case
    best: dict[str, dict] = {}
    rank = {c: i for i, c in enumerate(MEMORY_CONDITION_PREFERENCE)}
    for r in sorted(rows, key=lambda r: (r["case_id"], rank[r["condition"]], r["run_id"])):
        best.setdefault(r["case_id"], r)
    records = []
    for r in best.values():
        path = RUNS_DIR / r["run_id"] / "run.json"
        if path.exists():
            rec = json.loads(path.read_text())
            if rec.get("outcome") == "fixed" and rec.get("diff") and rec.get("case_id") in allowed:
                records.append(rec)
    fix_rows = [_past_fix_row(rec) for rec in records]
    vecs = embed([r[4] for r in fix_rows], db) if fix_rows else np.zeros((0, 1), dtype=np.float32)
    with connect(db) as con:
        con.execute("DELETE FROM past_fixes")
        if fix_rows:
            _insert_past_fixes(con, fix_rows, vecs)
    return len(fix_rows)


def search_past_fixes(error_text: str, k: int = 3, exclude_case: str | None = None,
                      db: Path = DB_FILE) -> list[dict]:
    with connect(db) as con:
        rows = con.execute("SELECT case_id, design, category, error_signature, root_cause, diff, embedding "
                           "FROM past_fixes").fetchall()
    rows = [r for r in rows if r[0] != exclude_case]
    if not rows:
        return []
    matrix = np.vstack([_from_blob(r[6]) for r in rows])
    q = embed([error_text], db)[0]
    return [{"case_id": rows[i][0], "design": rows[i][1], "category": rows[i][2], "score": round(s, 3),
             "error_signature": rows[i][3], "root_cause": rows[i][4], "diff": rows[i][5]}
            for i, s in top_k(q, matrix, k)]


def memory_case_ids(db: Path = DB_FILE) -> set[str]:
    with connect(db) as con:
        return {r[0] for r in con.execute("SELECT case_id FROM past_fixes")}


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="Build the docs index and the past-fix memory (dev split only).")
    ap.add_argument("--results", default=str(ROOT / "results" / "results.csv"))
    ap.add_argument("--model", default=None, help="only use runs of this model")
    ap.add_argument("--restore", action="store_true", help="only copy the tracked snapshot into place")
    args = ap.parse_args()
    if args.restore:
        restore_db()
        print(f"restored {DB_FILE.relative_to(ROOT)} from {SEED_FILE.relative_to(ROOT)}")
        return
    print(f"docs: {build_docs()} chunks from {KB_DIR.relative_to(ROOT)}/")
    print(f"past fixes: {build_memory(Path(args.results), model=args.model)} solved dev-split runs")
    save_snapshot()
    print(f"snapshot: {SEED_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
