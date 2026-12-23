"""검색: 받을 수 있는 정책 중에서 질문과 관련 있는 것을 고른다.

    python -m app.search "인천 미추홀구 사는 28살 취준생인데 방세가 힘들어"

키워드 검색은 글자가 같은 것을, 벡터 검색은 뜻이 비슷한 것을 잘 찾는다. 둘의 순위를 합친다.
"""

import argparse
import re
from collections import defaultdict
from datetime import date

import psycopg
from psycopg.rows import dict_row

from app.db import connect
from app.embed import embed, make_client
from app.filter import Person, build_where
from app.question import understand

Key = tuple[str, str]  # (출처, 정책 번호)
TOP = 50  # 각 검색에서 몇 등까지 합칠지


def keyword_search(
    conn: psycopg.Connection, person: Person, keywords: list[str], today: date | None = None
) -> list[Key]:
    """검색어가 제목에 있으면 3점, 내용에 있으면 1점. 흔한 말일수록 점수를 깎는다.

    '지원'은 거의 모든 정책에 있으니 0점에 가깝고, '응시료'는 드물어서 점수가 크다.
    """
    # '자산형성'과 '자산 형성'을 같은 말로 보려고 양쪽 모두 빈칸을 없애고 비교한다.
    words = [w for k in keywords for w in (k.replace(" ", ""), *k.split())]
    terms = list(dict.fromkeys(w.lower() for w in words if len(w) >= 2))
    where, params = build_where(person, today)
    rows = conn.execute(
        rf"""
        WITH candidates AS (
            SELECT source, source_id, regexp_replace(lower(title), '\s', '', 'g') AS title,
                   regexp_replace(lower(concat_ws(' ', summary, benefit)), '\s', '', 'g') AS body
            FROM policies WHERE {where}
        ), hits AS (
            SELECT source, source_id, term,
                   CASE WHEN strpos(title, term) > 0 THEN 3 ELSE 1 END AS points
            FROM candidates CROSS JOIN unnest(%(terms)s::text[]) AS t(term)
            WHERE strpos(title, term) > 0 OR strpos(body, term) > 0
        ), weights AS (
            SELECT term, ln((SELECT count(*) FROM candidates)::float / count(*)) AS weight
            FROM hits GROUP BY term
        )
        SELECT source, source_id FROM hits JOIN weights USING (term)
        GROUP BY source, source_id
        ORDER BY sum(points * weight) DESC, source, source_id LIMIT {TOP}
        """,
        params | {"terms": terms},
    )
    return rows.fetchall()


def vector_search(
    conn: psycopg.Connection, person: Person, vector: list[float], today: date | None = None
) -> list[Key]:
    """질문 벡터와 가까운 순서. 조건으로 거른 뒤라 후보가 적어서 전부 비교해도 빠르다."""
    where, params = build_where(person, today)
    rows = conn.execute(
        f"SELECT source, source_id FROM policies JOIN policy_embeddings USING (source, source_id)"
        f" WHERE {where} ORDER BY embedding <=> %(vector)s::vector, source, source_id LIMIT {TOP}",
        params | {"vector": str(vector)},
    )
    return rows.fetchall()


def fuse(*rankings: list[Key]) -> list[Key]:
    """여러 순위를 하나로 합친다(RRF). 등수만 쓰므로 점수의 단위가 달라도 된다.

    1등은 1/61점, 2등은 1/62점... 두 검색에서 모두 높은 정책이 위로 온다.
    """
    scores: dict[Key, float] = defaultdict(float)
    for ranking in rankings:
        for rank, key in enumerate(ranking, start=1):
            scores[key] += 1 / (60 + rank)
    return sorted(scores, key=lambda key: (-scores[key], key))


def load_details(conn: psycopg.Connection, keys: list[Key], limit: int) -> list[dict]:
    """순위대로 내용을 붙인다. 두 사이트에 같이 올라온 정책은 앞의 것만 남긴다."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT source, source_id, title, org_name, regions, summary, target, criteria, benefit,"
            " how_to_apply, deadline, apply_end, url FROM policies"
            " WHERE (source, source_id) IN (SELECT * FROM unnest(%s::text[], %s::text[]))",
            [[k[0] for k in keys], [k[1] for k in keys]],
        )
        rows = {(row["source"], row["source_id"]): row for row in cur}

    results: list[dict] = []
    for row in (rows[key] for key in keys):
        if not any(is_same(row, kept) for kept in results):
            results.append(row)
        if len(results) == limit:
            break
    return results


def is_same(a: dict, b: dict) -> bool:
    return short_title(a["title"]) == short_title(b["title"]) and bool(
        set(a["regions"]) & set(b["regions"])
    )


def short_title(title: str) -> str:
    """'(미추홀구) 청년 월세 지원 사업' -> '청년월세지원'"""
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", title)
    return re.sub(r"[\W_]", "", text).removesuffix("사업") or title


def search(
    conn: psycopg.Connection,
    person: Person,
    keywords: list[str],
    vector: list[float],
    limit: int = 5,
    today: date | None = None,
) -> list[dict]:
    keys = fuse(
        keyword_search(conn, person, keywords, today), vector_search(conn, person, vector, today)
    )
    return load_details(conn, keys, limit)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    args = parser.parse_args()

    client = make_client()
    person, keywords, search_text = understand(client, args.question)
    vectors, _ = embed(client, [search_text or args.question])
    print(f"이해한 조건: 나이 {person.age}, 지역 {person.region}, 상태 {person.jobs}")
    print(f"검색어: {', '.join(keywords)} / {search_text}\n")
    with connect() as conn:
        for number, row in enumerate(search(conn, person, keywords, vectors[0]), start=1):
            print(f"{number}. {row['title']} ({row['org_name']})\n   신청: {row['deadline']}\n   {row['url']}")


if __name__ == "__main__":
    main()
