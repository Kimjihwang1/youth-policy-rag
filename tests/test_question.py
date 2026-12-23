"""OpenAI는 부르지 않는다. AI의 대답을 조건으로 바꾸는 부분만 본다."""

from types import SimpleNamespace

import pytest

from app.filter import Person
from app.question import Understood, to_person, understand


def answer(**changes) -> Understood:
    base = {"wants_policy": True, "age": 28, "sido": "인천", "sigungu": "미추홀구", "jobs": ["미취업자"]}
    return Understood(**base | {"keywords": ["월세"], "search_text": "월세 지원"} | changes)


def fake_client(result: Understood | None):
    parse = lambda **_: SimpleNamespace(output_parsed=result)
    return SimpleNamespace(responses=SimpleNamespace(parse=parse))


@pytest.mark.parametrize(
    "changes, region",
    [
        ({}, "인천 미추홀구"),
        ({"sigungu": None}, "인천"),
        ({"sigungu": "없는구"}, "인천"),  # AI가 지어낸 이름은 버린다
        ({"sigungu": "해운대구"}, "인천"),  # 다른 시도에 있는 구
        ({"sido": None, "sigungu": None}, None),
    ],
)
def test_실제로_있는_지역만_쓴다(changes, region):
    assert to_person(answer(**changes)).region == region


def test_조건과_검색어를_돌려준다():
    person, keywords, text = understand(fake_client(answer()), "방세가 힘들어")
    assert person == Person(age=28, region="인천 미추홀구", jobs=["미취업자"])
    assert (keywords, text) == (["월세"], "월세 지원")


def test_정책을_찾는_질문이_아니면_검색어를_비운다():
    _, keywords, _ = understand(fake_client(answer(wants_policy=False)), "시 한 편 써 줘")
    assert keywords == []


def test_AI가_대답하지_못하면_오류를_낸다():
    with pytest.raises(ValueError):
        understand(fake_client(None), "???")
