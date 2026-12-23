import pytest

from app.regions import CODES, SIDO, regions_from_codes, regions_from_org


@pytest.mark.parametrize(
    "org_name, org_type, expected",
    [
        ("인천광역시", "광역시도", ["인천"]),
        ("인천광역시 남동구", "시군구", ["인천 남동구"]),
        ("인천광역시부평구시설관리공단", "지방공기업", ["인천 부평구"]),
        ("인천광역시교육청", "교육청", ["인천"]),
        ("전남광주통합특별시 영암군", "시군구", ["전남광주 영암군"]),
        ("전라북도", "광역시도", ["전북"]),
        ("용산구시설관리공단", "지방공기업", ["서울 용산구"]),
        ("시흥도시공사", "지방공기업", ["경기 시흥시"]),
        ("부산강서구장학회", "지방출자_출연기관", ["부산 강서구"]),
        ("(재)충북문화재단", "지방출자_출연기관", ["충북"]),
        ("광주시문화재단", "지방출자_출연기관", ["경기 광주시"]),
        ("광주교통공사", "지방공기업", ["전남광주"]),
        ("재단법인세종문화회관", "지방출자_출연기관", ["서울"]),
        ("고용노동부", "중앙행정기관", ["전국"]),
        ("서울올림픽기념국민체육진흥공단", "공공기관", ["전국"]),
        ("광주어떤재단", "지방출자_출연기관", []),  # 어느 광주인지 모른다
        ("중구문화재단", "지방출자_출연기관", []),  # 여러 시도에 있다
        (None, None, []),
    ],
)
def test_기관명으로_지역을_추정한다(org_name, org_type, expected):
    assert regions_from_org(org_name, org_type) == expected


def codes_of(sido: str) -> list[str]:
    return [code for code, (name, _) in CODES.items() if name == sido]


def test_코드로_시군구를_찾는다():
    assert regions_from_codes(["28200", "41192"]) == ["경기 부천시", "인천 남동구"]


def test_시군구가_전부면_시도로_줄인다():
    assert regions_from_codes(codes_of("인천")) == ["인천"]
    assert regions_from_codes(["36110"]) == ["세종"]


def test_하나라도_빠지면_줄이지_않는다():
    regions = regions_from_codes([c for c in codes_of("인천") if c != "28200"])
    assert "인천" not in regions and "인천 남동구" not in regions and "인천 부평구" in regions


def test_모든_시도면_전국이고_한_시도가_빠지면_아니다():
    assert regions_from_codes(list(CODES)) == ["전국"]
    without_gyeongnam = regions_from_codes([c for c in CODES if c not in codes_of("경남")])
    assert set(without_gyeongnam) == set(SIDO.values()) - {"경남"}


@pytest.mark.parametrize(
    "code, expected",
    [
        ("28125", ["인천 영종구", "인천 제물포구"]),
        ("28290", ["인천 검단구", "인천 서해구"]),
        ("44825", ["충남 서산시", "충남 태안군"]),
    ],
)
def test_원본에서_섞여_쓰인_코드는_양쪽을_뜻한다(code, expected):
    assert regions_from_codes([code]) == expected


def test_모르는_코드만_있으면_모름이다():
    assert regions_from_codes(["99999"]) == []
