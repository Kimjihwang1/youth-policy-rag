"""3단계: PostgreSQL에 저장한다."""

from datetime import date, datetime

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
INSERT INTO policies ({", ".join(COLUMNS)}, collected_at)
VALUES ({", ".join(f"%({c})s" for c in COLUMNS)}, coalesce(%(collected_at)s, now()))
ON CONFLICT (source, source_id) DO UPDATE SET
    {", ".join(f"{c} = EXCLUDED.{c}" for c in COLUMNS[2:])},
    collected_at = EXCLUDED.collected_at
"""


def connect() -> psycopg.Connection:
    # 배포한 DB는 5분 쉬면 잠들어서, 깨어날 시간을 준다
    return psycopg.connect(settings.database_url, connect_timeout=15)


def init_schema(conn: psycopg.Connection) -> None:
    conn.execute((ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))


def save_policies(
    conn: psycopg.Connection, policies: list[dict], collected_at: datetime | None = None
) -> None:
    """collected_at은 사이트에서 받은 시각이다. 저장만 다시 했을 때 새 자료처럼 보이지 않게 한다."""
    with conn.cursor() as cur:
        cur.executemany(
            UPSERT, [{**p, "raw": Jsonb(p["raw"]), "collected_at": collected_at} for p in policies]
        )


def count_question(conn: psycopg.Connection, day: date) -> int:
    """오늘 들어온 질문 수를 하나 늘리고 돌려준다. 질문 내용은 저장하지 않는다."""
    return conn.execute(
        "INSERT INTO daily_usage (day, questions) VALUES (%s, 1)"
        " ON CONFLICT (day) DO UPDATE SET questions = daily_usage.questions + 1 RETURNING questions",
        [day],
    ).fetchone()[0]
