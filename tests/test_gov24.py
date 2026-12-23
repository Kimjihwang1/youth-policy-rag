"""가짜 서버로 수집 코드를 확인한다. 실제 API는 부르지 않는다."""

import httpx
import pytest

from app import api
from app.api import ApiError
from app.gov24 import fetch_all

KEY = "secret+key=="


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(api.time, "sleep", lambda seconds: None)


def client_with(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def paged(total: int, available: int | None = None):
    rows = [{"서비스ID": str(i)} for i in range(total if available is None else available)]

    def handler(request):
        page, size = int(request.url.params["page"]), int(request.url.params["perPage"])
        return httpx.Response(
            200, json={"totalCount": total, "data": rows[(page - 1) * size : page * size]}
        )

    return handler


def test_모든_쪽을_모은다():
    rows = fetch_all(client_with(paged(5)), "serviceList", KEY, per_page=2)
    assert [r["서비스ID"] for r in rows] == ["0", "1", "2", "3", "4"]


def test_샘플은_한_쪽만_받는다():
    assert len(fetch_all(client_with(paged(5)), "serviceList", KEY, per_page=2, max_pages=1)) == 2


def test_덜_받았으면_오류를_낸다():
    with pytest.raises(ApiError, match="5건 중 3건"):
        fetch_all(client_with(paged(5, available=3)), "serviceList", KEY, per_page=3)


def test_서버_오류는_다시_시도한다():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(500) if len(calls) < 3 else paged(1)(request)

    assert len(fetch_all(client_with(handler), "serviceList", KEY)) == 1
    assert len(calls) == 3


def test_키가_틀리면_바로_멈추고_키를_노출하지_않는다():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(401)

    with pytest.raises(ApiError) as caught:
        fetch_all(client_with(handler), "serviceList", KEY)
    assert len(calls) == 1
    assert "401" in str(caught.value)
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize("key", ["secret+key==", "secret%2Bkey%3D%3D"])
def test_인코딩_키와_디코딩_키가_똑같이_전송된다(key):
    seen = []

    def handler(request):
        seen.append(request.url.params["serviceKey"])
        return paged(1)(request)

    fetch_all(client_with(handler), "serviceList", key)
    assert seen == ["secret+key=="]
