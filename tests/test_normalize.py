from datetime import date

import pytest

from app.normalize import (
    normalize_gov24, normalize_youthcenter, odd_gov24, odd_youthcenter,
)


def test_정부24_세_응답을_한_줄로_합친다():
    policy = normalize_gov24(
        {"서비스ID": "A1", "서비스명": "청년 월세", "소관기관명": "인천광역시",
         "지원내용": "짧은 설명", "상세조회URL": "https://example.com/A1"},
        {"지원내용": "자세한 설명", "신청방법": " "},
        {"JA0110": 19, "JA0111": 34, "JA0327": "Y", "JA0201": "Y", "JA0326": None},
    )
    assert policy["benefit"] == "자세한 설명"
    assert policy["how_to_apply"] is None
    assert (policy["age_min"], policy["age_max"]) == (19, 34)
    assert policy["condition_codes"] == ["JA0201", "JA0327"]
    assert policy["job_statuses"] == ["미취업자"]
    assert policy["regions"] == ["인천"]


@pytest.mark.parametrize(
    "conditions, expected",
    [
        ({}, []),
        ({"JA0313": "Y", "JA0314": "Y"}, ["농어업인"]),
        ({"JA0322": "Y", "JA0313": "Y"}, []),  # '해당사항없음'이면 직업 제한이 없다
    ],
)
def test_정부24_취업_상태(conditions, expected):
    policy = normalize_gov24({"서비스ID": "A1", "서비스명": "이름"}, {}, conditions)
    assert policy["job_statuses"] == expected


def youth(**changes) -> dict:
    row = {"plcyNo": "Y1", "plcyNm": "청년 정책", "zipCd": "28200", "jobCd": "0013003",
           "earnCndSeCd": "0043001", "sprtTrgtMinAge": "19", "sprtTrgtMaxAge": "39",
           "aplyPrdSeCd": "0057001", "aplyYmd": "20260119 ~ 20260209"}
    return normalize_youthcenter(row | changes)


def test_온통청년_정책을_정리한다():
    policy = youth()
    assert policy["regions"] == ["인천 남동구"]
    assert (policy["age_min"], policy["age_max"]) == (19, 39)
    assert policy["job_statuses"] == ["미취업자"]
    assert policy["apply_end"] == date(2026, 2, 9)
    assert policy["closed"] is False
    assert policy["url"].endswith("/ythPlcyDetail/Y1")


def test_온통청년_나이_0은_제한_없음이다():
    policy = youth(sprtTrgtMinAge="0", sprtTrgtMaxAge="39")
    assert (policy["age_min"], policy["age_max"]) == (None, 39)


@pytest.mark.parametrize("jobs", ["0013010", "0013001,0013009"])
def test_온통청년_제한없음과_기타는_아무도_빼지_않는다(jobs):
    assert youth(jobCd=jobs)["job_statuses"] == []


def test_온통청년_마감과_여러_기간():
    assert youth(aplyPrdSeCd="0057003", aplyYmd="")["closed"] is True
    periods = youth(aplyYmd="20260101 ~ 20261231\\N20270101 ~ 20271231")
    assert periods["apply_end"] == date(2027, 12, 31)


@pytest.mark.parametrize(
    "title, expected",
    [("청년 컬처페이 (접수마감)", True), ("[2026년 마감][연수구] 난임 지원", True), ("마감재 시공 교육", False), ("청년 월세 지원", False)],
)
def test_제목에_마감이라고_적힌_정책은_마감이다(title, expected):
    assert youth(plcyNm=title)["closed"] is expected


def test_처음_보는_코드_값을_찾아낸다():
    assert odd_gov24({"JA0110": 19, "JA0201": "Y", "JA0202": None, "JA0327": "1"}) == ["JA0327='1'"]
    assert odd_youthcenter({"zipCd": "28200,99999", "jobCd": "0013003,0013099"}) == [
        "지역 99999", "취업 0013099",
    ]
