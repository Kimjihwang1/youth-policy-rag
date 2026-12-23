"""수집 명령. 받기(fetch)와 저장하기(load)를 나눠 둔다.

    python -m app.collect fetch                       # 둘 다 받아 data/raw에 파일로 저장
    python -m app.collect load                        # 그 파일을 정리해서 DB에 저장
    python -m app.collect fetch --source youthcenter  # 한쪽만
    python -m app.collect fetch --sample              # 1쪽씩만 받아 보기
"""

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app import gov24, youthcenter
from app.api import ApiError
from app.config import ROOT, settings
from app.db import connect, init_schema, save_policies
from app.normalize import normalize_gov24, normalize_youthcenter, odd_gov24, odd_youthcenter
from app.regions import NATIONWIDE

SOURCES = {
    "gov24": (gov24.fetch, "data_go_kr_api_key"),
    "youthcenter": (youthcenter.fetch, "youthcenter_api_key"),
}


def raw_dir(source: str, sample: bool) -> Path:
    return ROOT / "data" / "raw" / (f"{source}_sample" if sample else source)


def fetch(source: str, sample: bool) -> None:
    fetch_source, key_name = SOURCES[source]
    key = getattr(settings, key_name).get_secret_value().strip()
    if not key:
        raise SystemExit(f".env의 {key_name.upper()}가 비어 있습니다.")

    with httpx.Client(timeout=40) as client:
        results = fetch_source(client, key, max_pages=1 if sample else None)

    # 전부 받은 뒤에만 파일을 쓴다. 중간에 실패하면 예전 파일이 그대로 남는다.
    folder = raw_dir(source, sample)
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in results.items():
        (folder / f"{name}.json").write_text(
            json.dumps(rows, ensure_ascii=False), encoding="utf-8"
        )
        print(f"{source} {name}: {len(rows)}건")


def read_policies(source: str, sample: bool) -> tuple[list[dict], list[str]]:
    """받아 둔 파일 -> (정리한 정책들, 처음 보는 코드 값들)"""
    folder = raw_dir(source, sample)
    if not folder.exists():
        raise SystemExit(f"{source}: 받아 둔 파일이 없습니다. fetch를 먼저 실행하세요.")

    def read(name: str) -> list[dict]:
        return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))

    if source == "youthcenter":
        rows = read("policies")
        return [normalize_youthcenter(r) for r in rows], [o for r in rows for o in odd_youthcenter(r)]

    services, details, conditions = (
        {row["서비스ID"]: row for row in read(name)} for name in gov24.ENDPOINTS
    )
    policies = [
        normalize_gov24(service, details.get(id_, {}), conditions.get(id_, {}))
        for id_, service in services.items()
    ]
    return policies, [o for row in conditions.values() for o in odd_gov24(row)]


def load(source: str, sample: bool) -> None:
    policies, odd = read_policies(source, sample)
    oldest = min(file.stat().st_mtime for file in raw_dir(source, sample).glob("*.json"))
    with connect() as conn:  # with를 정상으로 벗어나면 commit, 오류가 나면 rollback
        init_schema(conn)
        save_policies(conn, policies, collected_at=datetime.fromtimestamp(oldest, timezone.utc))

    nationwide = sum(p["regions"] == [NATIONWIDE] for p in policies)
    unknown = sum(not p["regions"] for p in policies)
    print(f"{source} 저장: {len(policies)}건")
    print(f"  전국 {nationwide}, 지역 {len(policies) - nationwide - unknown}, 지역 모름 {unknown}")
    print(f"  나이 조건 있음: {sum(p['age_min'] is not None or p['age_max'] is not None for p in policies)}")
    print(f"  처음 보는 코드 값: {Counter(odd).most_common(10) or '없음'}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["fetch", "load"])
    parser.add_argument("--source", choices=list(SOURCES), help="없으면 둘 다")
    parser.add_argument("--sample", action="store_true", help="1쪽씩만")
    args = parser.parse_args()
    try:
        for source in [args.source] if args.source else SOURCES:
            {"fetch": fetch, "load": load}[args.command](source, args.sample)
    except ApiError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
