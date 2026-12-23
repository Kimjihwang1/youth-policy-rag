"""실제 PostgreSQL로 확인한다. 먼저 docker compose up -d --wait 가 필요하다."""

import pytest

from app.db import connect, init_schema, save_policies
from app.normalize import normalize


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
    row = normalize(
        {"서비스ID": "T1", "서비스명": title, "소관기관명": "인천광역시 남동구"},
        {},
        {"JA0110": 19, "JA0111": 34, "JA0327": "Y"},
        {("인천", "남동구")},
    )
    return {**row, "source": "test"}


def test_두_번_저장해도_한_줄이고_내용은_새것이다(conn):
    save_policies(conn, [policy("옛 이름")])
    save_policies(conn, [policy("새 이름")])
    rows = conn.execute(
        "SELECT title, region_sido, age_min, condition_codes, raw->'list'->>'서비스ID'"
        " FROM policies WHERE source = 'test'"
    ).fetchall()
    assert rows == [("새 이름", "인천", 19, ["JA0327"], "T1")]


def test_pgvector가_동작한다(conn):
    distance = conn.execute("SELECT '[1,0]'::vector <-> '[1,3]'::vector").fetchone()[0]
    assert distance == 3
