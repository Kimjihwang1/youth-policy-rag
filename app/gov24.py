"""1단계: 정부24 API에서 데이터를 받아 온다. 받은 값은 고치지 않는다."""

from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote

import httpx

from app.api import ApiError, get_json

BASE_URL = "https://api.odcloud.kr/api/gov24/v3"
ENDPOINTS = ("serviceList", "serviceDetail", "supportConditions")
PER_PAGE = 500


def fetch(client: httpx.Client, key: str, max_pages: int | None = None) -> dict[str, list[dict]]:
    """세 API를 동시에 받는다. 하나라도 실패하면 전체가 실패한다."""
    with ThreadPoolExecutor(len(ENDPOINTS)) as pool:
        jobs = {
            name: pool.submit(fetch_all, client, name, key, max_pages=max_pages)
            for name in ENDPOINTS
        }
        return {name: job.result() for name, job in jobs.items()}


def fetch_all(
    client: httpx.Client,
    endpoint: str,
    key: str,
    per_page: int = PER_PAGE,
    max_pages: int | None = None,
) -> list[dict]:
    """끝까지 넘기며 전부 모은다. max_pages를 주면 그만큼만 받는다."""
    rows: list[dict] = []
    page = 1
    while True:
        # 포털은 키를 Encoding/Decoding 두 가지로 준다. httpx가 다시 인코딩하므로
        # Encoding 키(%2B 등이 든 것)가 들어와도 먼저 풀어 준다.
        params = {"serviceKey": unquote(key), "page": page, "perPage": per_page}
        body = get_json(client, f"{BASE_URL}/{endpoint}", params, f"{endpoint} {page}쪽")
        rows.extend(body["data"])
        total = body["totalCount"]

        if len(rows) >= total or page == max_pages:
            return rows
        if not body["data"]:
            # 일부만 받고 성공한 척하지 않는다.
            raise ApiError(f"{endpoint}: 전체 {total}건 중 {len(rows)}건만 받았다")
        page += 1
