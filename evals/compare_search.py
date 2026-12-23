"""검색 방식 비교. 개발하면서 고르는 데 쓰는 시험지라, 최종 성적은 다른 질문으로 잰다.

    python -m evals.compare_search

dev_questions.json의 good/bad는 검색에 나온 정책을 읽고 직접 매긴 것이다.
AI가 이해한 내용(understood)도 저장해 두어, 몇 번을 돌려도 같은 조건에서 비교한다.
아직 채점하지 않은 정책은 틀린 것으로 세고, 몇 개인지 따로 보여 준다.
"""

import json
import re
from pathlib import Path

from app.db import connect
from app.embed import embed, make_client
from app.filter import Person
from app.search import fuse, keyword_search, load_details, vector_search

FILE = Path(__file__).parent / "dev_questions.json"


def bigrams(text: str) -> list[str]:
    """AI로 검색어를 바꾸지 않을 때: 질문을 두 글자씩 자른다. '방세가' -> 방세, 세가"""
    return [w[i : i + 2] for w in re.findall(r"[가-힣]{2,}|[a-zA-Z]{2,}", text) for i in range(len(w) - 1)]


def main() -> None:
    items = json.loads(FILE.read_text(encoding="utf-8"))
    client = make_client()
    raw_vectors, _ = embed(client, [item["question"] for item in items])
    new_vectors, _ = embed(client, [item["understood"]["search_text"] for item in items])

    scores: dict[str, list[tuple[int | None, int]]] = {}
    unjudged: dict[tuple[int, str], str] = {}
    with connect() as conn:
        for number, (item, raw, new) in enumerate(zip(items, raw_vectors, new_vectors), start=1):
            known = item["understood"]
            person = Person(known["age"], known["region"], known["jobs"])
            kw_raw = keyword_search(conn, person, bigrams(item["question"]))
            kw_new = keyword_search(conn, person, known["keywords"])
            vec_raw, vec_new = vector_search(conn, person, raw), vector_search(conn, person, new)
            methods = {
                "질문 그대로: 벡터": vec_raw,
                "질문 그대로: 키워드": kw_raw,
                "질문 그대로: 합침": fuse(kw_raw, vec_raw),
                "AI가 바꿈: 벡터": vec_new,
                "AI가 바꿈: 키워드": kw_new,
                "AI가 바꿈: 합침": fuse(kw_new, vec_new),
            }
            for name, keys in methods.items():
                top = load_details(conn, keys, 5)
                ids = [f"{row['source']}:{row['source_id']}" for row in top]
                first = next((n for n, id_ in enumerate(ids, 1) if id_ in item["good"]), None)
                scores.setdefault(name, []).append((first, sum(id_ in item["good"] for id_ in ids)))
                for id_, row in zip(ids, top):
                    if id_ not in item["good"] and id_ not in item["bad"]:
                        about = re.sub(r"\s+", " ", row["summary"] or row["benefit"] or "")[:80]
                        unjudged[number, id_] = f"{row['title'][:40]} | {about}"

    # 지금 신청할 수 있는 정책이 없는 질문은 검색 성적에서 뺀다. 이때는 '못 찾았다'가 정답이다.
    answerable = [n for n, item in enumerate(items) if item["good"]]
    print(f"질문 {len(answerable)}개 (받을 수 있는 정책이 없는 {len(items) - len(answerable)}개 제외)")
    for name, values in scores.items():
        kept = [values[n] for n in answerable]
        top1, top5 = sum(f == 1 for f, _ in kept), sum(f is not None for f, _ in kept)
        print(f"{name:<14} 1등이 맞음 {top1:>2}  5개 안에 맞는 것 있음 {top5:>2}  5개 중 맞는 것 평균 {sum(c for _, c in kept) / len(kept):.2f}개")

    print(f"\n아직 채점하지 않은 정책 {len(unjudged)}개")
    for (number, id_), about in sorted(unjudged.items()):
        print(f"{number} {id_} {about}")


if __name__ == "__main__":
    main()
