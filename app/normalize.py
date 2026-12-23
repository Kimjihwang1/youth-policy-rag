"""2단계: 두 API의 응답을 policies 테이블의 같은 모양으로 바꾼다."""

import re
from datetime import date, datetime

from app.deadline import parse_deadline
from app.regions import CODES, regions_from_codes, regions_from_org


def clean(*values: str | None) -> str | None:
    """앞에서부터 비어 있지 않은 첫 값을 고른다."""
    return next((v.strip() for v in values if v and v.strip()), None)


def closed_in_title(title: str) -> bool:
    """신청 기간은 남았는데 제목에 '(접수마감)', '[2026년 마감]'이라고만 적어 둔 정책이 있다."""
    return bool(re.search(r"(접수|모집|신청)\s*마감|마감\s*[)\]]", title))


# ---------- 정부24 ----------

GOV24_JOBS = {
    "JA0326": "재직자",
    "JA0327": "미취업자",
    "JA0313": "농어업인",
    "JA0314": "농어업인",
    "JA0315": "농어업인",
    "JA0316": "농어업인",
    "JA0317": "학생",
    "JA0318": "학생",
    "JA0319": "학생",
    "JA0320": "학생",
    "JA1101": "창업자",
    "JA1102": "자영업자",
    "JA1103": "자영업자",
}
GOV24_NO_JOB_LIMIT = "JA0322"  # '해당사항없음' = 직업을 따지지 않음


def normalize_gov24(service: dict, detail: dict, conditions: dict) -> dict:
    def text(*keys: str) -> str | None:
        # 상세 응답을 먼저 보고, 비어 있으면 목록 응답을 쓴다.
        return clean(*(row.get(key) for row in (detail, service) for key in keys))

    codes = sorted(k for k, v in conditions.items() if k.startswith("JA") and v == "Y")
    return {
        "source": "gov24",
        "source_id": service["서비스ID"],
        "title": service["서비스명"].strip(),
        "summary": text("서비스목적", "서비스목적요약"),
        "target": text("지원대상"),
        "criteria": text("선정기준"),
        "benefit": text("지원내용"),
        "how_to_apply": text("신청방법"),
        "deadline": text("신청기한"),
        "url": text("상세조회URL"),
        "org_name": text("소관기관명"),
        "regions": regions_from_org(text("소관기관명"), service.get("소관기관유형")),
        "age_min": conditions.get("JA0110"),
        "age_max": conditions.get("JA0111"),
        "job_statuses": []
        if GOV24_NO_JOB_LIMIT in codes
        else sorted({GOV24_JOBS[c] for c in codes if c in GOV24_JOBS}),
        "audience": [a for a in (service.get("사용자구분") or "").split("||") if a],
        "apply_end": parse_deadline(text("신청기한")),
        "closed": closed_in_title(service["서비스명"]),
        "condition_codes": codes,
        "raw": {"list": service, "detail": detail, "conditions": conditions},
    }


def odd_gov24(conditions: dict) -> list[str]:
    """Y/N/빈 값이 아닌 코드. 값 형식이 바뀌면 여기서 드러난다."""
    ages = ("JA0110", "JA0111")
    return [
        f"{k}={v!r}"
        for k, v in conditions.items()
        if k.startswith("JA") and k not in ages and v not in ("Y", "N", "", None)
    ]


# ---------- 온통청년 ----------

# 이름은 온통청년 검색 화면에 나온 것과 같다.
YOUTH_JOBS = {
    "0013001": "재직자",
    "0013002": "자영업자",
    "0013003": "미취업자",
    "0013004": "프리랜서",
    "0013005": "일용근로자",
    "0013006": "창업자",
    "0013007": "단기근로자",
    "0013008": "농어업인",
}
YOUTH_NO_JOB_LIMIT = {"0013009", "0013010"}  # 기타, 제한없음. '기타'는 누구를 뺄지 알 수 없다
YOUTH_ALWAYS_OPEN = "0057002"
YOUTH_CLOSED = "0057003"
YOUTH_PAGE = "https://www.youthcenter.go.kr/youthPolicy/ythPlcyTotalSearch/ythPlcyDetail/"


def normalize_youthcenter(row: dict) -> dict:
    jobs = split_codes(row.get("jobCd"))
    period = clean(row.get("aplyYmd"))
    status = row.get("aplyPrdSeCd")
    return {
        "source": "youthcenter",
        "source_id": row["plcyNo"],
        "title": row["plcyNm"].strip(),
        "summary": clean(row.get("plcyExplnCn")),
        "target": clean(row.get("addAplyQlfcCndCn")),
        "criteria": clean(row.get("earnEtcCn")),
        "benefit": clean(row.get("plcySprtCn")),
        "how_to_apply": clean(row.get("plcyAplyMthdCn")),
        "deadline": period or {YOUTH_ALWAYS_OPEN: "상시", YOUTH_CLOSED: "마감"}.get(status),
        "url": YOUTH_PAGE + row["plcyNo"],
        "org_name": clean(row.get("sprvsnInstCdNm")),
        "regions": regions_from_codes(split_codes(row.get("zipCd"))),
        "age_min": age(row.get("sprtTrgtMinAge")),
        "age_max": age(row.get("sprtTrgtMaxAge")),
        "job_statuses": []
        if YOUTH_NO_JOB_LIMIT & set(jobs)
        else sorted({YOUTH_JOBS[c] for c in jobs if c in YOUTH_JOBS}),
        "audience": [],  # 온통청년에는 이 구분이 없다
        "apply_end": last_date(period),
        "closed": status == YOUTH_CLOSED or closed_in_title(row["plcyNm"]),
        "condition_codes": sorted({*jobs, *split_codes(row.get("earnCndSeCd"))}),
        "raw": row,
    }


def odd_youthcenter(row: dict) -> list[str]:
    """표에 없는 지역 코드와 취업 상태 코드."""
    known_jobs = YOUTH_JOBS.keys() | YOUTH_NO_JOB_LIMIT
    return [f"지역 {c}" for c in split_codes(row.get("zipCd")) if c not in CODES] + [
        f"취업 {c}" for c in split_codes(row.get("jobCd")) if c not in known_jobs
    ]


def split_codes(value: str | None) -> list[str]:
    return [code.strip() for code in (value or "").split(",") if code.strip()]


def age(value: str | None) -> int | None:
    """0은 '제한 없음'이다. 원본의 연령제한 여부(Y/N)는 나이와 안 맞는 정책이 많아 쓰지 않는다."""
    return int(value) or None if value and value.strip() else None


def last_date(period: str | None) -> date | None:
    """'20260119 ~ 20260209' -> 2026-02-09. 기간이 여러 개면 가장 늦은 날."""
    days = re.findall(r"\d{8}", period or "")
    return datetime.strptime(max(days), "%Y%m%d").date() if days else None
