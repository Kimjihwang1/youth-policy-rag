"""OpenAI는 부르지 않는다. 돈을 두 번 내지 않게 건너뛰는지를 확인한다."""

import httpx
import pytest
from openai import OpenAI, RateLimitError

from app import embed as embed_module
from app.db import connect, init_schema, save_policies
from app.embed import MAX_CHARS, embed, find_pending, policy_text, save
from app.normalize import normalize_youthcenter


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


def pending(conn) -> list[str]:
    return [text for source, _, text in find_pending(conn) if source == "test"]


def add_policy(conn, title: str) -> None:
    save_policies(conn, [normalize_youthcenter({"plcyNo": "T1", "plcyNm": title}) | {"source": "test"}])


def test_만든_것은_건너뛰고_글이_바뀌면_다시_만든다(conn):
    add_policy(conn, "월세 지원")
    assert pending(conn) == ["월세 지원"]

    save(conn, [("test", "T1", "월세 지원")], [[0.1] * 1536])
    assert pending(conn) == []

    add_policy(conn, "월세 지원 (변경)")
    assert pending(conn) == ["월세 지원 (변경)"]


def test_빈_칸은_빼고_너무_긴_글은_자른다():
    assert policy_text("제목", None, "내용") == "제목\n내용"
    assert len(policy_text("제목", "가" * 10000)) == MAX_CHARS


def fake_openai(replies: list[httpx.Response]) -> OpenAI:
    transport = httpx.MockTransport(lambda request: replies.pop(0))
    return OpenAI(api_key="test", max_retries=0, http_client=httpx.Client(transport=transport))


def refused(code: str) -> httpx.Response:
    return httpx.Response(429, json={"error": {"message": "", "type": code, "code": code}})


def test_사용량_제한이면_쉬었다가_다시_한다(monkeypatch):
    waits = []
    monkeypatch.setattr(embed_module.time, "sleep", waits.append)
    ok = httpx.Response(200, json={
        "object": "list", "model": "m", "usage": {"prompt_tokens": 3, "total_tokens": 3},
        "data": [{"object": "embedding", "index": 0, "embedding": [0.5]}],
    })
    assert embed(fake_openai([refused("rate_limit_exceeded"), ok]), ["글"]) == ([[0.5]], 3)
    assert len(waits) == 1


def test_잔액_부족이면_바로_멈춘다(monkeypatch):
    monkeypatch.setattr(embed_module.time, "sleep", lambda s: pytest.fail("기다리면 안 된다"))
    with pytest.raises(RateLimitError):
        embed(fake_openai([refused("insufficient_quota")]), ["글"])
