import pytest

from app.normalize import guess_region, known_sigungu, normalize, unexpected_codes


SIGUNGU = {
    ("인천", "남동구"), ("인천", "부평구"), ("인천", "중구"), ("서울", "중구"),
    ("서울", "용산구"), ("경기", "시흥시"), ("경기", "광주시"), ("전남광주", "영암군"),
    ("부산", "강서구"), ("서울", "강서구"),
}


@pytest.mark.parametrize(
    "org_name, org_type, expected",
    [
        ("인천광역시", "광역시도", ("인천", None)),
        ("인천광역시 남동구", "시군구", ("인천", "남동구")),
        ("인천광역시 중구", "시군구", ("인천", "중구")),
        ("인천광역시부평구시설관리공단", "지방공기업", ("인천", "부평구")),
        ("인천광역시교육청", "교육청", ("인천", None)),
        ("전남광주통합특별시 영암군", "시군구", ("전남광주", "영암군")),
        ("전라북도", "광역시도", ("전북", None)),
        ("용산구시설관리공단", "지방공기업", ("서울", "용산구")),
        ("시흥도시공사", "지방공기업", ("경기", "시흥시")),
        ("(재)충북문화재단", "지방출자_출연기관", ("충북", None)),
        ("광주시문화재단", "지방출자_출연기관", ("경기", "광주시")),
        ("부산강서구장학회", "지방출자_출연기관", ("부산", "강서구")),
        ("광주교통공사", "지방공기업", ("전남광주", None)),
        ("광주어떤재단", "지방출자_출연기관", (None, None)),  # 어느 광주인지 모른다
        ("재단법인세종문화회관", "지방출자_출연기관", ("서울", None)),
        ("고용노동부", "중앙행정기관", ("전국", None)),
        ("서울올림픽기념국민체육진흥공단", "공공기관", ("전국", None)),
        ("중구문화재단", "지방출자_출연기관", (None, None)),  # 서울에도 인천에도 있다
        (None, None, (None, None)),
    ],
)
def test_기관명으로_지역을_추정한다(org_name, org_type, expected):
    assert guess_region(org_name, org_type, SIGUNGU) == expected


def test_시군구_목록은_시군구_기관에서만_만든다():
    services = [
        {"소관기관명": "인천광역시 남동구", "소관기관유형": "시군구"},
        {"소관기관명": "인천광역시 무슨재단", "소관기관유형": "지방출자_출연기관"},
    ]
    assert known_sigungu(services) == {("인천", "남동구")}


def test_세_응답을_한_줄로_합친다():
    policy = normalize(
        {"서비스ID": "A1", "서비스명": "청년 월세", "소관기관명": "인천광역시",
         "지원내용": "짧은 설명", "상세조회URL": "https://example.com/A1"},
        {"지원내용": "자세한 설명", "신청방법": " "},
        {"JA0110": 19, "JA0111": 34, "JA0327": "Y", "JA0201": "Y", "JA0326": None},
        SIGUNGU,
    )
    assert policy["benefit"] == "자세한 설명"
    assert policy["how_to_apply"] is None
    assert (policy["age_min"], policy["age_max"]) == (19, 34)
    assert policy["condition_codes"] == ["JA0201", "JA0327"]
    assert policy["region_sido"] == "인천"
    assert policy["url"] == "https://example.com/A1"


def test_조건이_없으면_None으로_둔다():
    policy = normalize({"서비스ID": "A1", "서비스명": "이름"}, {}, {}, SIGUNGU)
    assert policy["age_min"] is None
    assert policy["age_max"] is None
    assert policy["condition_codes"] == []


def test_예상_못_한_코드_값을_찾아낸다():
    row = {"서비스ID": "A1", "JA0110": 19, "JA0201": "Y", "JA0202": None, "JA0327": "1"}
    assert unexpected_codes(row) == ["JA0327='1'"]
