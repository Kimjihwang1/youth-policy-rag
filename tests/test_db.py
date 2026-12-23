"""실제 PostgreSQL로 확인한다. 먼저 docker compose up -d --wait 가 필요하다."""

from datetime import date, datetime, timezone

import pytest

from app.db import connect, count_question, init_schema, save_policies
from app.normalize import normalize_gov24


@pytest.fixture
def conn():
    connection = connect()
    try:
        init_schema(connection)
        yield connection
    finally:
        connection.rollback()  # 테스트 데이터를 DB에 남기지 않는다
        connection.close()


def policy(title: str) -> dict:
    row = normalize_gov24(
        {"서비스ID": "T1", "서비스명": title, "소관기관명": "인천광역시 남동구"},
        {},
        {"JA0110": 19, "JA0111": 34, "JA0327": "Y"},
    )
    return {**row, "source": "test"}


def test_두_번_저장해도_한_줄이고_내용은_새것이다(conn):
    save_policies(conn, [policy("옛 이름")])
    save_policies(conn, [policy("새 이름")])
    rows = conn.execute(
        "SELECT title, regions, age_min, job_statuses, raw->'list'->>'서비스ID'"
        " FROM policies WHERE source = 'test'"
    ).fetchall()
    assert rows == [("새 이름", ["인천 남동구"], 19, ["미취업자"], "T1")]


def test_pgvector가_동작한다(conn):
    distance = conn.execute("SELECT '[1,0]'::vector <-> '[1,3]'::vector").fetchone()[0]
    assert distance == 3


def test_공고를_받은_시각을_저장한다(conn):
    received = datetime(2026, 12, 1, tzinfo=timezone.utc)
    save_policies(conn, [policy("이름")], collected_at=received)
    assert conn.execute("SELECT collected_at FROM policies WHERE source = 'test'").fetchone()[0] == received


def test_하루_질문_수를_날짜별로_센다(conn):
    assert [count_question(conn, date(2000, 1, 1)) for _ in range(3)] == [1, 2, 3]
    assert count_question(conn, date(2000, 1, 2)) == 1
