"""조건 필터: 이 사람이 받을 수 없는 정책을 SQL로 뺀다. AI는 쓰지 않는다.

    python -m app.filter --age 28 --region "인천 미추홀구" --job 미취업자

모르는 것은 빼지 않는다. 사용자가 나이를 말하지 않았으면 나이로 거르지 않고,
정책에 나이가 안 적혀 있으면 나이 때문에 빠지지 않는다.
"""

import argparse
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import psycopg

from app.db import connect
from app.regions import NATIONWIDE

KST = timezone(timedelta(hours=9))
BUSINESS_JOBS = {"자영업자", "창업자"}

# 상태는 칼같이 나뉘지 않는다. 알바생은 '재직자' 대상인 체불임금 지원을 받을 수 있고,
# 짧게 일하는 사람이나 학생을 '미취업자'로 보는 정책도 많다. 그래서 이런 정책은 빼지 않는다.
ALSO_CHECK = {
    "단기근로자": ["재직자", "미취업자"],
    "일용근로자": ["재직자", "미취업자"],
    "프리랜서": ["재직자", "미취업자"],
    "학생": ["미취업자"],
}


@dataclass
class Person:
    age: int | None = None
    region: str | None = None  # '인천' 또는 '인천 미추홀구'
    jobs: list[str] = field(default_factory=list)  # '미취업자', '학생' 등 해당하는 것 모두


def today_kst() -> date:
    return datetime.now(KST).date()


def build_where(person: Person, today: date | None = None) -> tuple[str, dict]:
    """(SQL 조건문, 값)을 만든다. 값은 따로 넘겨서 SQL 인젝션을 막는다."""
    params: dict = {"today": today or today_kst()}

    # 1) 마감된 정책은 뺀다. 마감일을 모르면(NULL) 남긴다.
    rules = ["NOT closed", "(apply_end IS NULL OR apply_end >= %(today)s)"]

    # 2) 회사나 단체만 받는 지원은 뺀다. 자영업자와 창업자에게는 소상공인 지원을 남긴다.
    audience = ["개인", "가구"] + (["소상공인"] if set(person.jobs) & BUSINESS_JOBS else [])
    params["audience"] = audience
    rules.append("(audience = '{}' OR audience && %(audience)s::text[])")

    # 3) 나이
    if person.age is not None:
        params["age"] = person.age
        rules.append("(age_min IS NULL OR age_min <= %(age)s)")
        rules.append("(age_max IS NULL OR age_max >= %(age)s)")

    # 4) 지역: 전국 정책 + 우리 시도 정책 + 우리 시군구 정책
    if person.region:
        sido, _, sigungu = person.region.partition(" ")
        params["regions"] = list(dict.fromkeys([NATIONWIDE, sido, person.region]))
        rule = "regions && %(regions)s::text[]"
        if not sigungu:  # '인천'까지만 알면 인천 안의 모든 구를 남긴다
            params["prefix"] = sido + " "
            rule = f"({rule} OR EXISTS (SELECT 1 FROM unnest(regions) r WHERE starts_with(r, %(prefix)s)))"
        rules.append(rule)

    # 5) 취업 상태
    if person.jobs:
        params["jobs"] = [j for job in person.jobs for j in [job, *ALSO_CHECK.get(job, [])]]
        rules.append("(job_statuses = '{}' OR job_statuses && %(jobs)s::text[])")

    return "\n  AND ".join(rules), params


def find_policies(conn: psycopg.Connection, person: Person, today: date | None = None) -> list[tuple]:
    where, params = build_where(person, today)
    return conn.execute(
        f"SELECT source, source_id, title, org_name, regions FROM policies WHERE {where}"
        " ORDER BY source, source_id",
        params,
    ).fetchall()


def count_policies(conn: psycopg.Connection, person: Person, today: date | None = None) -> tuple[int, int]:
    """(전체 공고 수, 조건으로 거르고 남은 수)"""
    where, params = build_where(person, today)
    return conn.execute(f"SELECT count(*), count(*) FILTER (WHERE {where}) FROM policies", params).fetchone()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--age", type=int)
    parser.add_argument("--region")
    parser.add_argument("--job", action="append", default=[], help="여러 번 쓸 수 있다")
    args = parser.parse_args()
    with connect() as conn:
        rows = find_policies(conn, Person(args.age, args.region, args.job))
        total, _ = count_policies(conn, Person(args.age, args.region, args.job))
    print(f"전체 {total:,}건 중 {len(rows):,}건이 남았습니다. 그중 10건:")
    for _, _, title, org, regions in rows[:: max(1, len(rows) // 10)][:10]:
        print(f"- {title} ({org}) {regions if len(regions) <= 3 else f'{len(regions)}개 지역'}")


if __name__ == "__main__":
    main()
