"""수집 명령. 받기(fetch)와 저장하기(load)를 나눠 둔다.

    python -m app.collect fetch --sample   # 1쪽씩만 받아 보기
    python -m app.collect fetch            # 전부 받아 data/raw에 파일로 저장
    python -m app.collect load             # 그 파일을 정리해서 DB에 저장
"""

import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from app.config import ROOT, settings
from app.db import connect, init_schema, save_policies
from app.gov24 import ENDPOINTS, Gov24Error, fetch_all
from app.normalize import NATIONWIDE, known_sigungu, normalize, unexpected_codes


def raw_dir(sample: bool) -> Path:
    return ROOT / "data" / "raw" / ("gov24_sample" if sample else "gov24")


def fetch(sample: bool) -> None:
    key = settings.data_go_kr_api_key.get_secret_value().strip()
    if not key:
        raise SystemExit(".env의 DATA_GO_KR_API_KEY가 비어 있습니다.")

    with httpx.Client(timeout=30) as client, ThreadPoolExecutor(len(ENDPOINTS)) as pool:
        jobs = {
            name: pool.submit(fetch_all, client, name, key, max_pages=1 if sample else None)
            for name in ENDPOINTS
        }
        # 셋 다 성공해야 파일을 쓴다. 하나만 새 파일이 되어 서로 어긋나는 일을 막는다.
        results = {name: job.result() for name, job in jobs.items()}

    folder = raw_dir(sample)
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in results.items():
        (folder / f"{name}.json").write_text(
            json.dumps(rows, ensure_ascii=False), encoding="utf-8"
        )
        print(f"{name}: {len(rows)}건")


def load(sample: bool) -> None:
    folder = raw_dir(sample)
    if not folder.exists():
        raise SystemExit("받아 둔 파일이 없습니다. fetch를 먼저 실행하세요.")

    services, details, conditions = (
        {row["서비스ID"]: row for row in json.loads((folder / f"{n}.json").read_text("utf-8"))}
        for n in ENDPOINTS
    )
    sigungu = known_sigungu(list(services.values()))
    policies = [
        normalize(service, details.get(id_, {}), conditions.get(id_, {}), sigungu)
        for id_, service in services.items()
    ]
    with connect() as conn:  # with를 정상으로 벗어나면 commit, 오류가 나면 rollback
        init_schema(conn)
        save_policies(conn, policies)

    odd = Counter(code for row in conditions.values() for code in unexpected_codes(row))
    print(f"저장: {len(policies)}건")
    print(f"  상세 없음: {len(services.keys() - details.keys())}건")
    print(f"  지원조건 없음: {len(services.keys() - conditions.keys())}건")
    print(f"  나이 조건 있음: {sum(p['age_min'] is not None for p in policies)}건")
    nationwide = sum(p["region_sido"] == NATIONWIDE for p in policies)
    unknown = sum(p["region_sido"] is None for p in policies)
    print(f"  전국 {nationwide}건, 지역 {len(policies) - nationwide - unknown}건, 지역 모름 {unknown}건")
    print(f"  예상 못 한 코드 값: {odd.most_common(10) or '없음'}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["fetch", "load"])
    parser.add_argument("--sample", action="store_true", help="1쪽씩만")
    args = parser.parse_args()
    try:
        {"fetch": fetch, "load": load}[args.command](args.sample)
    except Gov24Error as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
