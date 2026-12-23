"""OpenAI는 부르지 않는다. AI가 틀리게 말해도 코드가 걸러 내는지 본다."""

from datetime import date

import pytest

from app import answer as answer_module
from app.answer import NEED_MORE, NOT_FOUND, RELATED, Review, Reviews, answer, answer_steps, has_unknown_number, is_quoted, may_show, to_text
from app.db import connect, init_schema, save_policies
from app.filter import Person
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


def policy(number="T1", source="youthcenter", **changes) -> dict:
    base = normalize_youthcenter({"plcyNo": number, "plcyNm": "뿅뿅 월세 지원"})
    text = {"summary": "월세를 도와준다", "benefit": "○ 월 최대 20만원, 연 2,400,000원 지급", "org_name": "인천광역시"}
    return base | text | {"source": source, "regions": ["인천"], "deadline": "상시", "url": "https://real"} | changes


def review(**changes) -> Review:
    base = {"number": 1, "who": "청년", "can_apply": True, "helps": "직접", "check": ""}
    return Review(**base | {"evidence": "월 최대 20만원", "reason": "월 20만원을 받아요."} | changes)


@pytest.fixture
def reply(conn, monkeypatch):
    """검색 결과와 AI의 대답을 정해 놓고, 사용자가 받을 답을 만든다."""

    def make(policies: list[dict], reviews: list[Review], person: Person = ME, keywords=("월세",)):
        monkeypatch.setattr(answer_module, "understand", lambda *_: (person, list(keywords), "월세"))
        monkeypatch.setattr(answer_module, "embed", lambda *_: ([[0.0]], 0))
        monkeypatch.setattr(answer_module, "search", lambda *_, **__: policies)
        monkeypatch.setattr(answer_module, "ask", lambda *_, **__: Reviews(reviews=reviews))
        return answer(None, conn, "28살인데 월세가 부담돼", TODAY)

    return make


def test_맞는_정책을_근거와_링크를_붙여_보여_준다(reply):
    result = reply([policy()], [review()])
    text = to_text(result)
    assert "월 20만원을 받아요." in text and "https://real" in text and '"월 최대 20만원"' in text


@pytest.mark.parametrize(
    "changes",
    [
        {"can_apply": False},
        {"helps": "아님"},
        {"evidence": "월 최대 50만원"},  # 공고에 없는 문장
        {"evidence": ""},
        {"number": 7},  # 없는 공고 번호
    ],
)
def test_맞지_않거나_근거가_가짜면_못_찾았다고_한다(reply, changes):
    result = reply([policy()], [review(**changes)])
    assert (result.items, result.message) == ([], NOT_FOUND)


def test_딱_맞는_것이_없으면_그렇게_말하고_참고할_것을_보여_준다(reply):
    result = reply([policy()], [review(helps="간접")])
    assert (result.exact, result.message, len(result.items)) == (False, RELATED, 1)


def test_딱_맞는_것이_있으면_간접적인_것은_보여_주지_않는다(reply):
    result = reply([policy(), policy("T2", title="생활비 대출")], [review(), review(number=2, helps="간접")])
    assert result.exact and [item.title for item in result.items] == ["뿅뿅 월세 지원"]


@pytest.mark.parametrize(
    "question, jobs, expected",
    [
        ("노트북 사는 비용 지원돼?", [], False),
        ("콘서트 보러 가는 비행기값 지원돼?", ["미취업자"], False),
        ("면접 때 입을 정장 빌려주는 데 있어?", ["미취업자"], False),
        ("가게 운영비를 빌리고 싶어", [], True),
        ("이자 싼 돈 좀 빌리고 싶어", [], True),
        ("등록금이 부담돼", ["학생"], True),
        ("신용점수가 낮아서 은행 대출이 안 돼", [], True),
        ("씨앗 값이 만만치 않아", ["농어업인"], True),
    ],
)
def test_꼭_필요한_일이_아니면_대출을_참고용으로도_보여_주지_않는다(question, jobs, expected):
    assert may_show(policy(title="햇살론유스"), question, Person(jobs=jobs)) == expected
    assert may_show(policy(title="물품 대여"), question, Person(jobs=jobs))


def test_보여_줄_수_없는_대출만_남으면_못_찾았다고_한다(reply, monkeypatch):
    monkeypatch.setattr(answer_module, "may_show", lambda *_: False)
    result = reply([policy(title="뿅뿅 대출")], [review(helps="간접")])
    assert (result.items, result.message) == ([], NOT_FOUND)


def test_찾은_정책이_없으면_못_찾았다고_한다(reply):
    assert reply([], []).message == NOT_FOUND


def test_무엇을_원하는지_모르면_되묻는다(reply):
    assert reply([policy()], [review()], keywords=()).message == NEED_MORE


def test_설명에_공고에_없는_숫자가_있으면_공고의_요약을_쓴다(reply):
    result = reply([policy()], [review(reason="월 70만원을 받아요.", check="25세 이하인지 확인하세요.")])
    assert result.items[0].reason == "월세를 도와준다"
    assert result.items[0].checks == ["지원 대상 조건을 공고에서 확인하세요."]


@pytest.mark.parametrize(
    "person, expected",
    [(Person(), "나이와 사는 곳을"), (Person(age=28), "사는 곳을"), (Person(region="인천"), "나이를")],
)
def test_빠진_조건을_알려_달라고_한다(reply, person, expected):
    assert expected in reply([policy()], [review()], person).message


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({"deadline": "상시"}, []),
        ({"deadline": "접수기관 별 상이"}, ["마감일이 분명하지 않으니"]),
        ({"deadline": "20260101 ~ 20261231", "apply_end": date(2026, 12, 31)}, []),
        ({"regions": ["전국"], "org_name": "세종특별자치시 청년과"}, ["세종특별자치시에서 운영하니"]),
        ({"regions": ["전국"], "org_name": "국토교통부"}, []),
    ],
)
def test_확인할_점을_코드로_붙인다(reply, changes, expected):
    checks = reply([policy(**changes)], [review()]).items[0].checks
    assert len(checks) == len(expected) and all(e in c for e, c in zip(expected, checks))


@pytest.mark.parametrize(
    "other, expected",
    [
        ({"apply_end": date(2026, 12, 11)}, "온통청년에는 2026년 12월 11일에 마감된 것으로"),
        ({"closed": True}, "온통청년에는 마감으로"),
        ({"apply_end": date(2026, 12, 31)}, None),  # 거기서도 아직 신청할 수 있다
        ({"closed": True, "regions": ["부산"]}, None),  # 이름만 같은 다른 지역 정책
    ],
)
def test_다른_사이트에_마감으로_나와_있으면_알려_준다(conn, reply, other, expected):
    save_policies(conn, [policy("other", title="(인천) 뿅뿅월세 지원사업") | other])
    item = reply([policy(source="gov24")], [review()]).items[0]
    assert item.maybe_closed == bool(expected)
    assert not expected or expected in item.checks[0]


def test_마감됐을지_모르는_정책은_뒤로_보낸다(conn, reply):
    save_policies(conn, [policy("other", closed=True)])
    first, second = policy(source="gov24"), policy("T2", source="gov24", title="다른 지원")
    result = reply([first, second], [review(), review(number=2)])
    assert [item.title for item in result.items] == ["다른 지원", "뿅뿅 월세 지원"]


def test_답을_만드는_동안_진행_상황을_알려_준다(conn, reply):
    reply([policy()], [review()])
    *steps, last = answer_steps(None, conn, "28살인데 월세가 부담돼", TODAY)
    assert "28살, 인천 미추홀구, 미취업자" in steps[1] and "공고 1개 읽기" in steps[-1]
    assert last.exact


def test_근거는_띄어쓰기와_기호만_달라도_인정한다():
    text = "○ (지원내용)  월 최대\n20만원 지급"
    assert is_quoted("지원내용: 월 최대 20만원", text)
    assert not is_quoted("월 최대 30만원", text)
    assert is_quoted("청년층 : 30%", "청년층 : 30% 환급")
    assert not is_quoted("20만원", text)  # 너무 짧으면 근거로 보지 않는다


def test_공고에_없는_숫자를_찾는다():
    assert not has_unknown_number("연 2400000원", "연 2,400,000원")
    assert has_unknown_number("월 30만원", "월 20만원, 130명")
