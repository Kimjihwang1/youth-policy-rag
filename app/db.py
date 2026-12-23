"""3단계: PostgreSQL에 저장한다."""

import psycopg
from psycopg.types.json import Jsonb

from app.config import ROOT, settings

COLUMNS = (
    "source", "source_id", "title", "summary", "target", "criteria", "benefit",
    "how_to_apply", "deadline", "url", "org_name", "regions", "age_min", "age_max",
    "job_statuses", "audience", "apply_end", "closed", "condition_codes", "raw",
)

# 같은 정책이 이미 있으면 새 내용으로 덮어쓴다. 그래서 몇 번을 돌려도 중복이 안 생긴다.
UPSERT = f"""
INSERT INTO policies ({", ".join(COLUMNS)})
VALUES ({", ".join(f"%({c})s" for c in COLUMNS)})
ON CONFLICT (source, source_id) DO UPDATE SET
    {", ".join(f"{c} = EXCLUDED.{c}" for c in COLUMNS[2:])},
    collected_at = now()
"""


def connect() -> psycopg.Connection:
    return psycopg.connect(settings.database_url, connect_timeout=5)


def init_schema(conn: psycopg.Connection) -> None:
    conn.execute((ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))


def save_policies(conn: psycopg.Connection, policies: list[dict]) -> None:
    with conn.cursor() as cur:
        cur.executemany(UPSERT, [{**p, "raw": Jsonb(p["raw"])} for p in policies])
