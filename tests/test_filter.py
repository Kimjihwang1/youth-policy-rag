"""진짜 PostgreSQL에 가짜 정책을 넣고, 조건 하나하나가 맞게 거르는지 본다."""

from datetime import date

import pytest

from app.db import connect, init_schema, save_policies
from app.filter import Person, find_policies
from app.normalize import normalize_youthcenter

TODAY = date(2026, 12, 24)
ME = Person(age=28, region="인천 미추홀구", jobs=["미취업자"])


@pytest.fixture
def conn():
    connection = connect()
    try:
        init_schema(connection)
        yield connection
    finally:
        connection.rollback()
        connection.close()


def is_found(conn, person: Person, **changes) -> bool:
    policy = normalize_youthcenter({"plcyNo": "T1", "plcyNm": "시험용"})
    base = {"source": "test", "regions": ["전국"]}
    save_policies(conn, [policy | base | changes])
    return any(row[0] == "test" for row in find_policies(conn, person, TODAY))


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({}, True),
        # 나이
        ({"age_min": 28, "age_max": 28}, True),
        ({"age_min": 29}, False),
        ({"age_max": 27}, False),
        # 지역
        ({"regions": ["인천"]}, True),
        ({"regions": ["경기 부천시", "인천 미추홀구"]}, True),
        ({"regions": ["인천 남동구"]}, False),
        ({"regions": ["부산 기장군"]}, False),
        ({"regions": []}, False),  # 어느 지역인지 모르는 정책
        # 취업 상태
        ({"job_statuses": ["미취업자", "재직자"]}, True),
        ({"job_statuses": ["재직자"]}, False),
        # 마감
        ({"apply_end": date(2026, 12, 24)}, True),  # 오늘까지면 아직 된다
        ({"apply_end": date(2026, 12, 23)}, False),
        ({"closed": True}, False),
        # 받는 사람
        ({"audience": ["개인", "법인/시설/단체"]}, True),
        ({"audience": ["법인/시설/단체"]}, False),
        ({"audience": ["소상공인"]}, False),
    ],
)
def test_조건에_맞는_정책만_남긴다(conn, changes, expected):
    assert is_found(conn, ME, **changes) is expected


def test_말하지_않은_조건으로는_거르지_않는다(conn):
    assert is_found(conn, Person(), age_min=60, regions=["부산"], job_statuses=["재직자"])


def test_시도까지만_알면_그_안의_시군구를_남긴다(conn):
    assert is_found(conn, Person(region="인천"), regions=["인천 남동구"])
    assert not is_found(conn, Person(region="인천"), regions=["경기 부천시"])


def test_자영업자는_소상공인_지원을_본다(conn):
    assert is_found(conn, Person(jobs=["자영업자"]), audience=["소상공인"])


def test_상태가_여러_개면_하나만_맞아도_된다(conn):
    person = Person(jobs=["자영업자", "농어업인"])
    assert is_found(conn, person, job_statuses=["농어업인"])
    assert not is_found(conn, person, job_statuses=["재직자"])


def test_알바생에게_재직자와_미취업자_정책을_빼지_않는다(conn):
    part_timer = Person(jobs=["단기근로자"])
    assert is_found(conn, part_timer, job_statuses=["재직자"])
    assert is_found(conn, part_timer, job_statuses=["미취업자"])
    assert not is_found(conn, part_timer, job_statuses=["농어업인"])
