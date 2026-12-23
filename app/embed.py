"""정책 글을 벡터(숫자 1,536개)로 바꿔 저장한다. 뜻이 비슷한 글은 숫자도 비슷하다.

    python -m app.embed --limit 5   # 조금만 해 보기
    python -m app.embed             # 전부

OpenAI에 돈을 내는 작업이라, 이미 만든 것은 글이 바뀌지 않았으면 건너뛴다.
묶음마다 바로 저장하므로 중간에 멈춰도 다시 실행하면 이어서 한다.
"""

import argparse
import hashlib
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import psycopg
from openai import OpenAI, OpenAIError, RateLimitError

from app.config import settings
from app.db import connect, init_schema

MODEL = "text-embedding-3-small"
PRICE_PER_TOKEN = 0.02 / 1_000_000  # 달러. 2026-12-24에 확인
MAX_CHARS = 6000  # 모델 한도(8,191토큰)를 넘지 않게 자른다
BATCH = 200
WORKERS = 4
MAX_TRIES = 10
WAIT_SECONDS = 20


def policy_text(title: str, *parts: str | None) -> str:
    return "\n".join([title, *(p for p in parts if p)])[:MAX_CHARS]


def text_hash(text: str) -> str:
    return hashlib.sha256(f"{MODEL}\n{text}".encode()).hexdigest()


def find_pending(conn: psycopg.Connection) -> list[tuple[str, str, str]]:
    """아직 안 만들었거나 글이 바뀐 정책만 (출처, 번호, 글)로 돌려준다."""
    rows = conn.execute(
        "SELECT p.source, p.source_id, e.text_hash, p.title, p.summary, p.target, p.criteria, p.benefit"
        " FROM policies p LEFT JOIN policy_embeddings e USING (source, source_id)"
        " ORDER BY p.source, p.source_id"
    ).fetchall()
    texts = [(source, id_, old, policy_text(*parts)) for source, id_, old, *parts in rows]
    return [(source, id_, text) for source, id_, old, text in texts if old != text_hash(text)]


def embed(client: OpenAI, texts: list[str]) -> tuple[list[list[float]], int]:
    for attempt in range(1, MAX_TRIES + 1):
        try:
            response = client.embeddings.create(model=MODEL, input=texts)
            return [item.embedding for item in response.data], response.usage.total_tokens
        except RateLimitError as error:
            # 1분에 100만 토큰까지라서 조금 쉬면 풀린다. 잔액 부족은 기다려도 소용없다.
            if error.code == "insufficient_quota" or attempt == MAX_TRIES:
                raise
            time.sleep(WAIT_SECONDS)


def save(conn: psycopg.Connection, batch: list[tuple[str, str, str]], vectors: list[list[float]]) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO policy_embeddings (source, source_id, text_hash, embedding)"
            " VALUES (%s, %s, %s, %s::vector)"
            " ON CONFLICT (source, source_id) DO UPDATE SET"
            " text_hash = EXCLUDED.text_hash, embedding = EXCLUDED.embedding",
            [(s, i, text_hash(t), str(v)) for (s, i, t), v in zip(batch, vectors, strict=True)],
        )
    conn.commit()


def make_client() -> OpenAI:
    key = settings.openai_api_key.get_secret_value().strip()
    if not key:
        raise SystemExit(".env의 OPENAI_API_KEY가 비어 있습니다.")
    return OpenAI(api_key=key, timeout=60)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()

    client = make_client()
    with connect() as conn, ThreadPoolExecutor(WORKERS) as pool:
        init_schema(conn)
        conn.commit()
        pending = find_pending(conn)[: args.limit]
        batches = [pending[i : i + BATCH] for i in range(0, len(pending), BATCH)]
        jobs = {pool.submit(embed, client, [t for _, _, t in b]): b for b in batches}
        done = tokens = 0
        try:
            for job in as_completed(jobs):
                vectors, used = job.result()
                save(conn, jobs[job], vectors)
                done, tokens = done + len(vectors), tokens + used
                print(f"{done:,}/{len(pending):,}건", flush=True)
        except OpenAIError as error:
            pool.shutdown(cancel_futures=True)
            # 오류 글에 키 일부가 들어올 수 있어 종류만 보여 준다.
            raise SystemExit(f"OpenAI 호출 실패: {type(error).__name__}. {done:,}건까지 저장됨") from None
    print(f"끝. {tokens:,}토큰, 약 ${tokens * PRICE_PER_TOKEN:.4f}")


if __name__ == "__main__":
    main()
