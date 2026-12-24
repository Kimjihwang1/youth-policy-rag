"""브라우저와 답변 코드를 잇는 서버.

    python -m uvicorn app.web:app --reload     # http://127.0.0.1:8000

답이 6~12초 걸리므로 다 끝난 뒤에 한 번에 주지 않고, 진행 상황을 한 줄씩 먼저 보낸다.
한 줄이 JSON 하나다: {"step": "질문 읽기"} ... {"answer": {...}} 또는 {"error": "..."}
"""

import json
import logging
import threading
import time
import traceback
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI
from pydantic import BaseModel, StringConstraints

from app.answer import Answer, answer_steps
from app.config import ROOT, settings
from app.db import connect, count_question, init_schema
from app.embed import make_client
from app.filter import KST, today_kst

PER_PERSON = 10  # 한 사람이 WINDOW 동안 할 수 있는 질문 수
WINDOW = 600  # 초
FAILED = "지금은 답을 만들지 못했어요. 잠시 뒤에 다시 해 주세요."

logger = logging.getLogger("uvicorn.error")
recent: dict[str, deque[float]] = defaultdict(deque)  # 접속 주소별 최근 질문 시각. 서버를 끄면 사라진다
lock = threading.Lock()  # 여러 질문이 동시에 와도 recent를 한 번에 하나씩만 고친다


@asynccontextmanager
async def prepare(app: FastAPI) -> AsyncIterator[None]:
    """키가 없거나 DB에 연결할 수 없으면 질문을 받기 전에, 서버를 켤 때 멈춘다."""
    app.state.client = make_client().with_options(timeout=40)
    with connect() as conn:
        init_schema(conn)
    yield


app = FastAPI(title="청년 지원 정책 찾기", lifespan=prepare)


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=300)]


@app.get("/api/info")
def info(response: Response) -> dict:
    """화면 아래에 적을 공고 수와 받은 날. 두 사이트를 받은 날이 다르면 더 오래된 쪽을 적는다.

    다른 주소에 있는 안내 페이지(docs/index.html)도 이 응답을 읽어 서버가 켜졌는지 확인한다.
    """
    response.headers["Access-Control-Allow-Origin"] = "*"  # 공개해도 되는 정보라 어디서든 읽게 둔다
    with connect() as conn:
        count, collected = conn.execute(
            "SELECT sum(n), min(latest) FROM (SELECT count(*) n, max(collected_at) latest"
            " FROM policies GROUP BY source) s"
        ).fetchone()
    return {"policies": int(count or 0), "collected": collected and str(collected.astimezone(KST).date())}


@app.post("/api/ask")
def ask(body: Question, request: Request) -> StreamingResponse:
    check_limits(visitor_address(request), time.monotonic())
    return StreamingResponse(
        stream(request.app.state.client, body.question),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},  # 중간 서버가 모아 두지 않게
    )


def visitor_address(request: Request) -> str:
    """누가 물었는지 구분할 접속 주소.

    배포한 곳에서 X-Forwarded-For는 방문자가 가짜로 적을 수 있어서 제한을 피할 수 있었다.
    CF-Connecting-IP는 앞단의 Cloudflare가 적고, 방문자가 적어 보내면 거절한다.
    """
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "")


def check_limits(address: str, now: float) -> None:
    with lock:
        times = recent[address]
        while times and times[0] <= now - WINDOW:
            times.popleft()
        if len(times) >= PER_PERSON:
            raise HTTPException(429, "질문을 너무 빨리 많이 했어요. 10분쯤 뒤에 다시 해 주세요.")
        times.append(now)
        for old in [key for key, value in recent.items() if value[-1] <= now - WINDOW]:
            del recent[old]

    with connect() as conn:
        used = count_question(conn, today_kst())
    if used > settings.daily_question_limit:
        raise HTTPException(429, "오늘 받을 수 있는 질문이 다 찼어요. 내일 다시 찾아 주세요.")


def stream(client: OpenAI, question: str) -> Iterator[str]:
    try:
        with connect() as conn:
            for step in answer_steps(client, conn, question):
                yield line(answer=asdict(step)) if isinstance(step, Answer) else line(step=step)
    except Exception as error:
        # 오류 글에 질문 내용이 섞일 수 있어서, 종류와 위치만 남긴다
        logger.error("답변 실패: %s\n%s", type(error).__name__, "".join(traceback.format_tb(error.__traceback__)))
        yield line(error=FAILED)


def line(**data) -> str:
    return json.dumps(data, ensure_ascii=False) + "\n"


# 맨 아래에 둔다. 위의 주소에 해당하지 않으면 static 폴더의 파일을 보낸다.
app.mount("/", StaticFiles(directory=ROOT / "app" / "static", html=True))
