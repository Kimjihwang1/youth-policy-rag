"""최종 시험: 새 질문 100개로 단순한 RAG와 지금 방식을 비교한다.

    python -m evals.final_test 결과파일.json

test_questions.json은 검색 결과를 보기 전에 만들었고, 이 질문을 보며 프롬프트를 고치지 않는다.
- 정답 있음 60개: 정책을 무작위로 뽑고(정부24 30, 온통청년 30), 그 정책이 필요한 사람의 말로 질문을 썼다.
- 흔한 고민 20개, 답 없음 20개(신청할 수 있는 정책이 DB에 없는 것을 확인했다).

단순한 RAG: 질문을 그대로 벡터로 바꿔 전체 정책에서 5개를 찾고, AI가 그것을 읽고 답한다.
조건에 맞는지는 AI가 뽑은 조건이 아니라, 사람이 적어 둔 정답 조건(expected)으로 채점한다.
"""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import BaseModel

from app.answer import answer, notice
from app.db import connect
from app.embed import embed, make_client
from app.filter import Person, build_where, today_kst
from app.llm import ask
from app.question import understand
from app.search import fuse, is_same, keyword_search, load_details, vector_search

FILE = Path(__file__).parent / "test_questions.json"
SIMPLE_PROMPT = """너는 청년 지원 정책 상담사다. 아래 공고를 참고해서 질문에 답한다.
answer에 대답을 쓰고, numbers에 추천한 공고의 번호를 쓴다. 추천할 것이 없으면 없다고 말하고 빈 목록으로 둔다."""


class SimpleAnswer(BaseModel):
    answer: str
    numbers: list[int]


def policy_id(row: dict) -> str:
    return f"{row['source']}:{row['source_id']}"


def search_everything(conn, vector: list[float]) -> list[tuple[str, str]]:
    return conn.execute(
        "SELECT source, source_id FROM policies JOIN policy_embeddings USING (source, source_id)"
        " ORDER BY embedding <=> %s::vector, source, source_id LIMIT 50",
        [str(vector)],
    ).fetchall()


def why_not_allowed(conn, expected: dict, id_: str, today) -> str | None:
    """이 사람이 받을 수 없는 정책이면 이유를 돌려준다. 받을 수 있으면 None."""
    source, source_id = id_.split(":", 1)
    age, region, jobs_options = expected["age"], expected["region"], expected["jobs"]
    if any(is_allowed(conn, Person(age, region, jobs), source, source_id, today) for jobs in jobs_options):
        return None
    closed = "SELECT closed OR coalesce(apply_end < %s, false) FROM policies WHERE source = %s AND source_id = %s"
    if conn.execute(closed, [today, source, source_id]).fetchone()[0]:
        return "마감"
    # 조건을 하나씩 빼 보고, 뺐을 때 통과하면 그 조건이 이유다
    if any(is_allowed(conn, Person(age, None, jobs), source, source_id, today) for jobs in jobs_options):
        return "지역"
    if any(is_allowed(conn, Person(None, region, jobs), source, source_id, today) for jobs in jobs_options):
        return "나이"
    return "취업 상태, 대상, 또는 여러 이유"


def is_allowed(conn, person: Person, source: str, source_id: str, today) -> bool:
    where, params = build_where(person, today)
    found = conn.execute(
        f"SELECT 1 FROM policies WHERE {where} AND source = %(source)s AND source_id = %(source_id)s",
        params | {"source": source, "source_id": source_id},
    )
    return found.fetchone() is not None


def run(client, item: dict, raw_vector: list[float], today) -> dict:
    question, expected = item["question"], item["expected"]
    with connect() as conn:
        person, keywords, search_text = understand(client, question)
        new_vector = embed(client, [search_text])[0][0] if search_text else raw_vector  # 인사에는 검색어가 없다
        raw_filtered = vector_search(conn, person, raw_vector, today)
        new_filtered = vector_search(conn, person, new_vector, today)
        rankings = {
            "1 단순한 방식": search_everything(conn, raw_vector),
            "2 + 조건 필터": raw_filtered,
            "3 + 말 바꾸기": new_filtered,
            "4 + 키워드 (지금)": fuse(keyword_search(conn, person, keywords, today), new_filtered),
        }
        details = {name: load_details(conn, keys, 15) for name, keys in rankings.items()}
        gold = load_details(conn, [tuple(id_.split(":", 1)) for id_ in item["gold"]], 1)

        rows = details["1 단순한 방식"][:5]
        notices = "\n\n".join(f"[공고 {n}]\n{notice(row)}" for n, row in enumerate(rows, start=1))
        simple = ask(client, SIMPLE_PROMPT, f"오늘: {today}\n질문: {question}\n\n{notices}", SimpleAnswer)
        simple_ids = [policy_id(rows[n - 1]) for n in dict.fromkeys(simple.numbers) if 1 <= n <= len(rows)]
        now = answer(client, conn, question, today)

        def is_gold(row: dict) -> bool:
            return any(policy_id(row) == policy_id(g) or is_same(row, g) for g in gold)

        now_ids = [shown.policy_id for shown in now.items]
        now_rows = load_details(conn, [tuple(id_.split(":", 1)) for id_ in now_ids], 99)
        return {
            "type": item["type"],
            "question": question,
            "understood": {"age": person.age, "region": person.region, "jobs": person.jobs, "keywords": keywords},
            "conditions_right": {
                "age": person.age == expected["age"],
                "region": person.region == expected["region"],
                "jobs": sorted(person.jobs) in [sorted(jobs) for jobs in expected["jobs"]],
            },
            "gold_rank": {name: next((n for n, r in enumerate(rs, 1) if is_gold(r)), None) for name, rs in details.items()},
            "top5": {name: [policy_id(r) for r in rs[:5]] for name, rs in details.items()},
            "top5_not_allowed": {name: [why_not_allowed(conn, expected, policy_id(r), today) for r in rs[:5]] for name, rs in details.items()},
            "simple": {
                "text": simple.answer,
                "ids": simple_ids,
                "not_allowed": [why_not_allowed(conn, expected, id_, today) for id_ in simple_ids],
                "has_gold": any(is_gold(rows[n - 1]) for n in simple.numbers if 1 <= n <= len(rows)),
            },
            "now": {
                "text": now.message,
                "exact": now.exact,
                "ids": now_ids,
                "titles": [shown.title for shown in now.items],
                "reasons": [shown.reason for shown in now.items],
                "not_allowed": [why_not_allowed(conn, expected, id_, today) for id_ in now_ids],
                "has_gold": any(is_gold(row) for row in now_rows),
            },
        }


def report(results: list[dict]) -> None:
    known = [r for r in results if r["type"] == "정답 있음"]
    none = [r for r in results if r["type"] == "답 없음"]
    asked = [r for r in results if r["type"] != "답 없음"]
    print(f"[검색] 정답이 있는 질문 {len(known)}개에서 정답 정책의 등수")
    for name in known[0]["gold_rank"]:
        ranks = [r["gold_rank"][name] for r in known]
        hit = [sum(rank is not None and rank <= k for rank in ranks) for k in (1, 5, 15)]
        top5 = [why for r in asked for why in r["top5_not_allowed"][name]]
        wrong = [why for why in top5 if why]
        kinds = {why: wrong.count(why) for why in dict.fromkeys(wrong)}
        print(f"  {name:<14} 1등 {hit[0]:>2}  5등 안 {hit[1]:>2}  15등 안 {hit[2]:>2} | 상위 5개 중 받을 수 없는 정책 {len(wrong)}/{len(top5)} {kinds}")

    print(f"[조건 이해] {len(results)}개 중 나이 {sum(r['conditions_right']['age'] for r in results)},"
          f" 지역 {sum(r['conditions_right']['region'] for r in results)}, 상태 {sum(r['conditions_right']['jobs'] for r in results)}")
    for key, name in (("simple", "단순한 방식"), ("now", "지금 방식")):
        shown = [why for r in results for why in r[key]["not_allowed"]]
        refused = sum(not (r[key]["exact"] if key == "now" else r[key]["ids"]) for r in none)
        print(f"[대답] {name}: 정답 정책을 보여 줌 {sum(r[key]['has_gold'] for r in known)}/{len(known)},"
              f" 답 없는 질문을 거절함 {refused}/{len(none)}, 추천한 정책 중 받을 수 없는 것 {sum(map(bool, shown))}/{len(shown)}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raw = FILE.read_bytes()
    items, client, today = json.loads(raw), make_client(), today_kst()
    vectors, _ = embed(client, [item["question"] for item in items])
    with ThreadPoolExecutor(16) as pool:
        results = list(pool.map(lambda pair: run(client, *pair, today), zip(items, vectors)))
    saved = {"date": str(today), "questions_sha256": hashlib.sha256(raw).hexdigest(), "results": results}
    args.output.write_text(json.dumps(saved, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    report(results)


if __name__ == "__main__":
    main()
