"""정책의 대상 지역을 ['인천'], ['인천 남동구', '경기 부천시'], ['전국'] 같은 목록으로 만든다.

빈 목록은 "모름"이다. 모르는 지역의 정책을 전국 정책처럼 보여 주지 않으려고 구분한다.
"""

import csv
import re
from pathlib import Path

NATIONWIDE = "전국"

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


def _load_codes() -> dict[str, tuple[str, list[str]]]:
    """'28200' -> ('인천', ['남동구']).

    온통청년 데이터에는 옆 지역 코드로 잘못 등록된 정책이 있다. 그런 코드는 양쪽을 모두
    뜻하는 것으로 읽는다. 옆 지역 정책이 가끔 섞이더라도, 받을 정책이 빠지는 것보다 낫다.
    - 제물포구 코드에 영종구, 검단구 코드에 서해구 정책 (2026년에 인천의 구가 바뀐 영향)
    - 태안군 코드에 서산시 정책
    """
    with (Path(__file__).parent / "regions.csv").open(encoding="utf-8") as file:
        return {
            row["code"]: (row["sido"], [name for name in row["sigungu"].split("|") if name])
            for row in csv.DictReader(file)
        }


CODES = _load_codes()
SIGUNGU = {(sido, name) for sido, names in CODES.values() for name in names}


# ---------- 온통청년: 지역 코드가 있다 ----------

def regions_from_codes(codes: list[str]) -> list[str]:
    found: dict[str, set[str]] = {}
    whole: set[str] = set()
    for code in codes:
        if code not in CODES:
            continue
        sido, names = CODES[code]
        found.setdefault(sido, set()).update(names)
        if not names:  # 세종처럼 시도 전체를 뜻하는 코드
            whole.add(sido)

    # 한 시도의 시군구가 전부 있으면 시도 하나로 줄인다. 모든 시도가 그러면 전국이다.
    for sido, names in found.items():
        if names == {name for s, name in SIGUNGU if s == sido}:
            whole.add(sido)
    if whole == set(SIDO.values()):
        return [NATIONWIDE]
    parts = {f"{s} {name}" for s, names in found.items() if s not in whole for name in names}
    return sorted(whole | parts)


# ---------- 정부24: 지역 항목이 없어 기관명으로 추정한다 ----------

NATIONWIDE_ORG_TYPES = ("중앙행정기관", "공공기관")

# '충북문화재단'처럼 줄여 쓴 이름도 찾는다. '광주'는 경기도 광주시와 헷갈려서 뺀다.
SHORT_NAMES = {s: s for s in SIDO.values() if s != "전남광주"} | {"전남": "전남광주"}

# 이름만으로는 틀리는 기관. 실제 데이터의 추정 결과를 눈으로 보고 적었다.
ORG_REGIONS = {
    "광주교통공사": "전남광주",
    "광주환경공단": "전남광주",
    "광주신용보증재단": "전남광주",
    "광주도시관리공사": "경기 광주시",
    "세종문화회관": "서울",
}


def regions_from_org(org_name: str | None, org_type: str | None) -> list[str]:
    if org_type in NATIONWIDE_ORG_TYPES:
        return [NATIONWIDE]
    region = _guess(re.sub(r"^(\(재\)|\(사\)|재단법인|사단법인)", "", (org_name or "").strip()).strip())
    return [region] if region else []


def _guess(name: str) -> str | None:
    if name in ORG_REGIONS:
        return ORG_REGIONS[name]

    # 1) 시도 정식 이름으로 시작: '인천광역시 남동구', '인천광역시부평구시설관리공단'
    for full, short in SIDO.items():
        if name.startswith(full):
            return _find_sigungu(name[len(full):].strip(), short) or short

    # 2) 시군구 정식 이름으로 시작: '용산구시설관리공단'
    found = _find_sigungu(name, allow_stem=False)
    if found:
        return found

    # 3) 시도 줄임말로 시작: '충북문화재단', '부산강서구장학회'
    for word, short in SHORT_NAMES.items():
        if name.startswith(word):
            return _find_sigungu(name[len(word):].strip(), short, allow_stem=False) or short

    # 4) 시군구 줄임말로 시작: '시흥도시공사'
    if name.startswith("광주"):  # 광주광역시인지 경기도 광주시인지 알 수 없다
        return None
    return _find_sigungu(name)


def _find_sigungu(name: str, sido: str | None = None, allow_stem: bool = True) -> str | None:
    """이름이 시군구로 시작하면 돌려준다. '중구'처럼 여러 곳에 있으면 고르지 않는다."""
    candidates = [pair for pair in SIGUNGU if sido in (None, pair[0])]
    found = [pair for pair in candidates if name.startswith(pair[1])]
    if not found and allow_stem:
        found = [p for p in candidates if len(p[1]) >= 3 and name.startswith(p[1][:-1])]
    return " ".join(found[0]) if len(found) == 1 else None
