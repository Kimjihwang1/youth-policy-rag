"""대답 확인. 개발하면서 고치는 데 쓰는 시험지라, 최종 성적은 다른 질문으로 잰다.

    python -m evals.check_answers            # 점수와 대답을 모두 출력

- dev_questions.json: 보여 준 정책이 채점표의 good인지 센다. 채점하지 않은 정책은 따로 센다.
- refusal_questions.json: 딱 맞는 정책을 찾았다고 하지 않아야 맞다. '참고할 만한 정책'은 따로 센다.
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.answer import Answer, answer, to_text
from app.db import connect
from app.embed import make_client

HERE = Path(__file__).parent


def run(client, question: str) -> tuple[Answer, float]:
    start = time.perf_counter()
    with connect() as conn:
        return answer(client, conn, question), time.perf_counter() - start


def main() -> None:
    dev = json.loads((HERE / "dev_questions.json").read_text(encoding="utf-8"))
    refusals = json.loads((HERE / "refusal_questions.json").read_text(encoding="utf-8"))
    questions = [item["question"] for item in dev] + refusals
    client = make_client()
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda q: run(client, q), questions))

    for question, (result, _) in zip(questions, results):
        print(f"\n### {question}\n{to_text(result)}")

    answered, refused, right_refusal = 0, 0, 0
    others = []
    related = sum(bool(result.items) and not result.exact for result, _ in results)
    shown = {"good": 0, "bad": 0, "채점 안 됨": 0}
    for item, (result, _) in zip(dev, results):
        items = result.items if result.exact else []
        grades = [next((g for g in ("good", "bad") if i.policy_id in item[g]), "채점 안 됨") for i in items]
        for grade, shown_item in zip(grades, items):
            shown[grade] += 1
            if grade != "good":
                others.append(f"{grade} | {item['question'][:24]} | {shown_item.policy_id} {shown_item.title}")
        if item["good"]:
            answered += "good" in grades
            refused += not grades
        else:
            right_refusal += not grades
    answerable = sum(bool(item["good"]) for item in dev)
    right_refusal += sum(not result.exact for result, _ in results[len(dev) :])
    times = sorted(seconds for _, seconds in results)

    print(f"\n답이 있는 질문 {answerable}개: 맞는 정책을 보여 줌 {answered}, 못 찾았다고 함 {refused}")
    print(f"보여 준 정책: {shown}")
    print("\n".join(others))
    print(f"답이 없는 질문 {len(questions) - answerable}개: 거절함 {right_refusal}")
    print(f"못 찾았다고 하면서 참고할 정책을 보여 준 질문: {related}")
    print(f"걸린 시간: 가운데 {times[len(times) // 2]:.1f}초, 가장 김 {times[-1]:.1f}초")


if __name__ == "__main__":
    main()
