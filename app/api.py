"""두 API가 같이 쓰는 호출 함수. 실패하면 잠깐 쉬었다가 다시 시도한다."""

import time

import httpx

MAX_TRIES = 3


class ApiError(RuntimeError):
    """API 호출 실패. 주소에 인증키가 들어 있으므로 메시지에 주소를 넣지 않는다."""


def get_json(client: httpx.Client, url: str, params: dict, label: str) -> dict:
    for attempt in range(1, MAX_TRIES + 1):
        try:
            response = client.get(url, params=params)
        except httpx.TransportError as error:
            problem = type(error).__name__
        else:
            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError:
                    raise ApiError(f"{label} 호출 실패: 응답이 JSON이 아님") from None
            problem = f"HTTP {response.status_code}"
            # 키가 틀린 경우 같은 4xx는 다시 해도 똑같다. 429(호출 과다)만 재시도한다.
            if response.status_code < 500 and response.status_code != 429:
                break
        if attempt < MAX_TRIES:
            time.sleep(2**attempt)

    raise ApiError(f"{label} 호출 실패: {problem}") from None
