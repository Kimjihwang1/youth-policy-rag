"""1단계: 온통청년 API에서 데이터를 받아 온다."""

import httpx

from app.api import ApiError, get_json

URL = "https://www.youthcenter.go.kr/go/ythip/getPlcy"
PER_PAGE = 500


def fetch(
    client: httpx.Client, key: str, max_pages: int | None = None, per_page: int = PER_PAGE
) -> dict[str, list[dict]]:
    rows: list[dict] = []
    page = 1
    while True:
        params = {"apiKeyNm": key, "pageNum": page, "pageSize": per_page, "rtnType": "json"}
        body = get_json(client, URL, params, f"온통청년 {page}쪽")
        if body.get("resultCode") != 200:
            raise ApiError(f"온통청년 {page}쪽 호출 실패: resultCode {body.get('resultCode')}")

        got = body["result"]["youthPolicyList"]
        total = body["result"]["pagging"]["totCount"]  # pagging은 원본의 오타다
        rows.extend(without_names(row) for row in got)

        if len(rows) >= total or page == max_pages:
            return {"policies": rows}
        if not got:
            raise ApiError(f"온통청년: 전체 {total}건 중 {len(rows)}건만 받았다")
        page += 1


def without_names(row: dict) -> dict:
    """담당자 이름(...PicNm)은 서비스에 필요 없는 개인정보라 저장하지 않는다."""
    return {k: v for k, v in row.items() if not k.endswith("PicNm")}
