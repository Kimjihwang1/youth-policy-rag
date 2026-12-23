"""2단계: 정부24 응답 3개를 policies 테이블의 한 줄로 바꾼다."""

import re

# 정식 이름 -> 짧은 이름. 바뀌기 전 이름도 데이터에 남아 있을 수 있어 같이 둔다.
SIDO = {
    "서울특별시": "서울",
    "부산광역시": "부산",
    "대구광역시": "대구",
    "인천광역시": "인천",
    "대전광역시": "대전",
    "울산광역시": "울산",
    "세종특별자치시": "세종",
    "경기도": "경기",
    "강원특별자치도": "강원",
    "강원도": "강원",
    "충청북도": "충북",
    "충청남도": "충남",
    "전북특별자치도": "전북",
    "전라북도": "전북",
    "전남광주통합특별시": "전남광주",
    "광주광역시": "전남광주",
    "전라남도": "전남광주",
    "경상북도": "경북",
    "경상남도": "경남",
    "제주특별자치도": "제주",
}


NATIONWIDE = "전국"
NATIONWIDE_ORG_TYPES = ("중앙행정기관", "공공기관")

# '충북문화재단'처럼 줄여 쓴 이름도 찾는다. '광주'는 경기도 광주시와 헷갈려서 뺀다.
SHORT_NAMES = {short: short for short in SIDO.values() if short != "전남광주"} | {"전남": "전남광주"}

# 이름만으로는 틀리는 기관. 실제 데이터의 추정 결과를 눈으로 보고 적었다.
ORG_REGIONS = {
    "광주교통공사": ("전남광주", None),
    "광주환경공단": ("전남광주", None),
    "광주신용보증재단": ("전남광주", None),
    "광주도시관리공사": ("경기", "광주시"),
    "세종문화회관": ("서울", None),
}


def known_sigungu(services: list[dict]) -> set[tuple[str, str]]:
    """'시군구' 기관들의 이름에서 (시도, 시군구) 목록을 만든다. 예: ('서울', '용산구')"""
    pairs = set()
    for service in services:
        if service.get("소관기관유형") == "시군구":
            for full, short in SIDO.items():
                if service["소관기관명"].startswith(full + " "):
                    pairs.add((short, service["소관기관명"].split()[1]))
    return pairs


def guess_region(
    org_name: str | None, org_type: str | None, sigungu: set[tuple[str, str]]
) -> tuple[str | None, str | None]:
    """소관기관명으로 (시도, 시군구)를 추정한다. 정부24에는 지역 항목이 없다.

    전국 기관은 ('전국', None), 지역 기관인데 어디인지 모르면 (None, None)이다.
    둘을 구분해야 모르는 지역의 정책을 전국 정책처럼 보여 주지 않는다.
    """
    if org_type in NATIONWIDE_ORG_TYPES:
        return NATIONWIDE, None

    name = re.sub(r"^(\(재\)|\(사\)|재단법인|사단법인)", "", (org_name or "").strip()).strip()

    if name in ORG_REGIONS:
        return ORG_REGIONS[name]

    # 1) 시도 정식 이름으로 시작: '인천광역시 남동구', '인천광역시부평구시설관리공단'
    for full, short in SIDO.items():
        if name.startswith(full):
            rest = name[len(full):].strip()
            inside = {pair for pair in sigungu if pair[0] == short}
            return find_sigungu(rest, inside) or (short, None)

    # 2) 시군구 정식 이름으로 시작: '용산구시설관리공단'
    # 3) 시도 줄임말로 시작: '충북문화재단', '부산강서구장학회'
    # 4) 시군구 줄임말로 시작: '시흥도시공사'
    full_match = find_sigungu(name, sigungu, allow_stem=False)
    if full_match:
        return full_match
    for word, short in SHORT_NAMES.items():
        if name.startswith(word):
            inside = {pair for pair in sigungu if pair[0] == short}
            rest = name[len(word):].strip()
            return find_sigungu(rest, inside, allow_stem=False) or (short, None)
    if name.startswith("광주"):  # 광주광역시인지 경기도 광주시인지 알 수 없다
        return None, None
    return find_sigungu(name, sigungu) or (None, None)


def find_sigungu(
    name: str, candidates: set[tuple[str, str]], allow_stem: bool = True
) -> tuple[str, str] | None:
    """이름이 시군구로 시작하면 돌려준다. '중구'처럼 여러 곳에 있으면 고르지 않는다."""
    found = {pair for pair in candidates if name.startswith(pair[1])}
    if not found and allow_stem:
        found = {p for p in candidates if len(p[1]) >= 3 and name.startswith(p[1][:-1])}
    return found.pop() if len(found) == 1 else None


def to_int(value) -> int | None:
    return None if value in (None, "") else int(value)


def on_codes(conditions: dict) -> list[str]:
    """'Y'로 표시된 지원조건 코드만 모은다."""
    return sorted(k for k, v in conditions.items() if k.startswith("JA") and v == "Y")


def unexpected_codes(conditions: dict) -> list[str]:
    """Y/N/빈 값이 아닌 코드. 문서에 값 형식이 없어서, 짐작이 틀리면 여기서 드러난다."""
    ages = ("JA0110", "JA0111")
    return [
        f"{k}={v!r}"
        for k, v in conditions.items()
        if k.startswith("JA") and k not in ages and v not in ("Y", "N", "", None)
    ]


def normalize(
    service: dict, detail: dict, conditions: dict, sigungu: set[tuple[str, str]]
) -> dict:
    def text(*keys: str) -> str | None:
        # 상세 응답을 먼저 보고, 비어 있으면 목록 응답을 쓴다.
        for row in (detail, service):
            for key in keys:
                value = (row.get(key) or "").strip()
                if value:
                    return value
        return None

    org_name = text("소관기관명")
    region_sido, region_sigungu = guess_region(org_name, service.get("소관기관유형"), sigungu)
    return {
        "source": "gov24",
        "source_id": service["서비스ID"],
        "title": service["서비스명"],
        "summary": text("서비스목적", "서비스목적요약"),
        "target": text("지원대상"),
        "criteria": text("선정기준"),
        "benefit": text("지원내용"),
        "how_to_apply": text("신청방법"),
        "deadline": text("신청기한"),
        "url": text("상세조회URL"),
        "org_name": org_name,
        "region_sido": region_sido,
        "region_sigungu": region_sigungu,
        "age_min": to_int(conditions.get("JA0110")),
        "age_max": to_int(conditions.get("JA0111")),
        "condition_codes": on_codes(conditions),
        "raw": {"list": service, "detail": detail, "conditions": conditions},
    }
