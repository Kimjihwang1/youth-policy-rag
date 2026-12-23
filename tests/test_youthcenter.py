import httpx
import pytest

from app.api import ApiError
from app.youthcenter import fetch


def server(total: int, available: int | None = None, result_code: int = 200) -> httpx.Client:
    rows = [{"plcyNo": str(i), "sprvsnInstPicNm": "홍길동"} for i in range(available or total)]

    def handler(request):
        page, size = int(request.url.params["pageNum"]), int(request.url.params["pageSize"])
        return httpx.Response(200, json={
            "resultCode": result_code,
            "result": {"pagging": {"totCount": total},
                       "youthPolicyList": rows[(page - 1) * size : page * size]},
        })

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_모든_쪽을_모으고_담당자_이름은_버린다():
    assert fetch(server(5), "key", per_page=2) == {"policies": [{"plcyNo": str(i)} for i in range(5)]}


def test_덜_받았으면_오류를_낸다():
    with pytest.raises(ApiError, match="5건 중 3건"):
        fetch(server(5, available=3), "key", per_page=3)


def test_실패_코드가_오면_오류를_낸다():
    with pytest.raises(ApiError, match="resultCode 401"):
        fetch(server(1, result_code=401), "key")
