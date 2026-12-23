"""1단계: 정부24 API에서 데이터를 받아 온다. 받은 값은 고치지 않는다."""

import time
from urllib.parse import unquote

import httpx

BASE_URL = "https://api.odcloud.kr/api/gov24/v3"
ENDPOINTS = ("serviceList", "serviceDetail", "supportConditions")
PER_PAGE = 500
MAX_TRIES = 3


class Gov24Error(RuntimeError):
    """API 호출 실패. 주소에 인증키가 들어 있으므로 메시지에 주소를 넣지 않는다."""


def fetch_page(client: httpx.Client, endpoint: str, key: str, page: int, per_page: int) -> dict:
    # 포털은 키를 Encoding/Decoding 두 가지로 준다. httpx가 다시 인코딩하므로
    # Encoding 키(%2B 등이 든 것)가 들어와도 먼저 풀어 준다.
    params = {"serviceKey": unquote(key), "page": page, "perPage": per_page}

    for attempt in range(1, MAX_TRIES + 1):
        try:
            response = client.get(f"{BASE_URL}/{endpoint}", params=params)
        except httpx.TransportError as error:
            problem = type(error).__name__
        else:
            if response.status_code == 200:
                return response.json()
            problem = f"HTTP {response.status_code}"
            # 키가 틀린 경우 같은 4xx는 다시 해도 똑같다. 429(호출 과다)만 재시도한다.
            if response.status_code < 500 and response.status_code != 429:
                break
        if attempt < MAX_TRIES:
            time.sleep(2**attempt)

    raise Gov24Error(f"{endpoint} {page}쪽 호출 실패: {problem}") from None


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
        body = fetch_page(client, endpoint, key, page, per_page)
        rows.extend(body["data"])
        total = body["totalCount"]

        if len(rows) >= total or page == max_pages:
            return rows
        if not body["data"]:
            # 일부만 받고 성공한 척하지 않는다.
            raise Gov24Error(f"{endpoint}: 전체 {total}건 중 {len(rows)}건만 받았다")
        page += 1
