"""진짜 DB에 가짜 정책을 넣고 검색 순서를 본다. 끝나면 되돌린다. OpenAI는 부르지 않는다.

DB에 실제 정책이 들어 있어도 결과가 같도록, 실제 공고에 없는 낱말(뿅뿅, 쾅쾅)로 찾는다.
"""

import pytest

from app.db import connect, init_schema, save_policies
from app.embed import save
from app.filter import Person
from app.normalize import normalize_youthcenter
from app.search import fuse, keyword_search, load_details, search, short_title, vector_search

ME = Person(age=28, region="인천 미추홀구", jobs=["미취업자"])


@pytest.fixture
def conn(monkeypatch):
    connection = connect()
    try:
        init_schema(connection)
        monkeypatch.setattr(connection, "commit", lambda: None)  # 테스트 데이터를 남기지 않는다
        yield connection
    finally:
        connection.rollback()
        connection.close()


def add(conn, number: str, title: str, **changes) -> None:
    policy = normalize_youthcenter({"plcyNo": number, "plcyNm": title})
    save_policies(conn, [policy | {"source": "test", "regions": ["전국"]} | changes])


def add_vector(conn, number: str, *numbers: float) -> None:
    save(conn, [("test", number, "글")], [vector(*numbers)])


def vector(*numbers: float) -> list[float]:
    return [*numbers] + [0.0] * (1536 - len(numbers))


def found(conn, *keywords: str) -> list[str]:
    return [number for _, number in keyword_search(conn, ME, list(keywords))]


def test_제목에_있는_것이_내용에만_있는_것보다_먼저다(conn):
    add(conn, "내용", "시험", summary="뿅뿅 비용을 준다")
    add(conn, "제목", "뿅뿅 지원")
    add(conn, "없음", "시험")
    assert found(conn, "뿅뿅") == ["제목", "내용"]


def test_드문_낱말이_흔한_낱말보다_점수가_크다(conn):
    for number in ("흔함1", "흔함2", "흔함3"):
        add(conn, number, "시험", summary="뿅뿅")
    add(conn, "드묾", "시험", summary="쾅쾅")
    assert found(conn, "뿅뿅", "쾅쾅")[0] == "드묾"


@pytest.mark.parametrize("title, keyword", [("뿅뿅쾅쾅", "뿅뿅 쾅쾅"), ("뿅뿅 쾅쾅", "뿅뿅쾅쾅")])
def test_띄어쓰기가_달라도_찾는다(conn, title, keyword):
    add(conn, "T1", title)
    assert found(conn, keyword) == ["T1"]


def test_조건에_안_맞으면_검색에_나오지_않는다(conn):
    add(conn, "T1", "뿅뿅 지원", age_max=27)
    add_vector(conn, "T1", 1)
    assert found(conn, "뿅뿅") == []
    assert ("test", "T1") not in vector_search(conn, ME, vector(1))


def test_검색어가_없으면_빈_목록이다(conn):
    assert found(conn) == []


def test_벡터가_가까운_순서로_나온다(conn):
    for number in ("멂", "가까움"):
        add(conn, number, "시험")
    add_vector(conn, "멂", 0.9, 0.4)
    add_vector(conn, "가까움", 1, 0.1)
    assert vector_search(conn, ME, vector(1))[:2] == [("test", "가까움"), ("test", "멂")]


def test_두_검색에서_모두_높은_것이_위로_온다():
    a, b, c = ("s", "a"), ("s", "b"), ("s", "c")
    assert fuse([a, b], [c, b]) == [b, a, c]
    assert fuse([], [a, b]) == [a, b]


def test_같은_정책은_한_번만_보여_준다(conn):
    add(conn, "T1", "청년 월세 지원", regions=["인천"])
    add(conn, "T2", "(인천) 청년월세 지원사업", regions=["인천"])
    add(conn, "T3", "청년 월세 지원", regions=["부산"])  # 이름만 같고 다른 지역의 정책
    keys = [("test", "T2"), ("test", "T1"), ("test", "T3")]
    assert [row["source_id"] for row in load_details(conn, keys, 5)] == ["T2", "T3"]
    assert [row["source_id"] for row in load_details(conn, keys, 1)] == ["T2"]


def test_키워드와_벡터를_합쳐서_찾는다(conn):
    add(conn, "둘다", "뿅뿅 지원")
    add_vector(conn, "둘다", 1)
    add(conn, "뜻만", "시험")
    add_vector(conn, "뜻만", 1, 0.1)
    rows = search(conn, ME, ["뿅뿅"], vector(1), limit=2)
    assert [row["source_id"] for row in rows] == ["둘다", "뜻만"]


@pytest.mark.parametrize(
    "title, expected",
    [
        ("(미추홀구) 청년 월세 지원 사업", "청년월세지원"),
        ("[인천] K-패스", "K패스"),
        ("(전체가 괄호)", "(전체가 괄호)"),  # 다 지워지면 원래 제목을 쓴다
    ],
)
def test_제목을_비교하기_좋게_줄인다(title, expected):
    assert short_title(title) == expected
