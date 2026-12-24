"""OpenAI와 DB의 사용 횟수는 건드리지 않는다. 서버가 브라우저에 무엇을 보내는지 본다."""

import json

import pytest
from fastapi.testclient import TestClient

from app import web
from app.answer import Answer, Item
from app.db import connect, init_schema
from app.filter import Person

ITEM = Item("gov24:1", "월세 지원", "인천광역시", "월 20만원을 받아요.", "월 최대 20만원", "상시", "https://real", "정부24")


@pytest.fixture
def browser(monkeypatch):
    web.recent.clear()
    web.app.state.client = None
    monkeypatch.setattr(web, "count_question", lambda *_: 1)
    monkeypatch.setattr(web, "answer_steps", lambda *_: iter(["읽는 중", Answer("찾았어요", Person(28), True, [ITEM])]))
    return TestClient(web.app)


def ask(browser, question="월세가 부담돼요"):
    return browser.post("/api/ask", json={"question": question})


def lines(response) -> list[dict]:
    return [json.loads(text) for text in response.text.splitlines()]


def test_진행_상황을_먼저_보내고_마지막에_답을_보낸다(browser):
    first, last = lines(ask(browser))
    assert first == {"step": "읽는 중"}
    assert last["answer"]["message"] == "찾았어요"
    assert last["answer"]["items"][0]["url"] == "https://real"


@pytest.mark.parametrize("question", ["", "   ", "가", "가" * 301])
def test_빈_질문과_너무_긴_질문은_받지_않는다(browser, question):
    assert ask(browser, question).status_code == 422


def test_한_사람이_너무_많이_물으면_막고_시간이_지나면_푼다(browser):
    for _ in range(web.PER_PERSON):
        web.check_limits("1.1.1.1", now=0)
    with pytest.raises(web.HTTPException) as error:
        web.check_limits("1.1.1.1", now=1)
    assert error.value.status_code == 429
    web.check_limits("2.2.2.2", now=1)  # 다른 사람은 쓸 수 있다
    web.check_limits("1.1.1.1", now=web.WINDOW + 1)


def test_주소를_속여도_제한을_피할_수_없다(browser):
    def ask_as(forged: str) -> int:
        headers = {"CF-Connecting-IP": "1.1.1.1", "X-Forwarded-For": forged}
        return browser.post("/api/ask", json={"question": "월세가 부담돼요"}, headers=headers).status_code

    codes = [ask_as(f"9.9.9.{number}") for number in range(web.PER_PERSON + 1)]
    assert codes == [200] * web.PER_PERSON + [429]


def test_하루_질문_수를_넘으면_AI를_부르지_않는다(browser, monkeypatch):
    monkeypatch.setattr(web, "count_question", lambda *_: web.settings.daily_question_limit + 1)
    monkeypatch.setattr(web, "answer_steps", lambda *_: pytest.fail("AI를 불렀다"))
    response = ask(browser)
    assert response.status_code == 429 and "내일" in response.json()["detail"]


def test_중간에_오류가_나도_자세한_내용과_질문을_드러내지_않는다(browser, monkeypatch, caplog):
    def broken(client, conn, question):
        yield "읽는 중"
        raise ValueError(question)

    monkeypatch.setattr(web, "answer_steps", broken)
    response = ask(browser)
    assert lines(response)[-1] == {"error": web.FAILED}
    assert "ValueError" in caplog.text and "월세" not in response.text + caplog.text


def test_화면과_공고_정보를_보낸다(browser):
    with connect() as conn:
        init_schema(conn)  # 처음 받아 DB가 비어 있어도 테스트가 되게
    assert "청년 지원 정책 찾기" in browser.get("/").text
    info = browser.get("/api/info")
    assert set(info.json()) == {"policies", "collected"}
    assert info.headers["Access-Control-Allow-Origin"] == "*"  # 안내 페이지가 읽을 수 있어야 한다
