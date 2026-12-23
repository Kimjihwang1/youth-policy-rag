"""정부24의 신청기한 문장에서 마감일을 뽑는다.

    '2026. 1. 29.(목) ~ 9. 30.(수)'  -> 2026-09-30
    '2026. 3. 3. ~ 자금 소진 시'     -> None (언제 끝나는지 모름)
    '매년 1월'                       -> None (연도가 없음)
    '2026년 상반기'                  -> 2026-06-30

잘못 읽으면 받을 수 있는 정책이 사라진다. 그래서 확실할 때만 날짜를 돌려주고,
날짜가 여러 개면 가장 늦은 날을 고른다.
"""

import calendar
import re
from datetime import date

# 이런 말이 있으면 적힌 날짜가 신청 마감일이 아닐 수 있다.
UNSURE = re.compile(r"매년|매해|매월|매달|해마다|상시|연중|수시|이내|보험|보장|사고|기준|부터|미정|미달|추가모집|출시|미지원|지원 ?없음")

# 날짜가 아닌 숫자: 요일 괄호, 시각, '6개월', '1차', '2학기', '3분기', '4회'
NOISE = re.compile(
    r"\([월화수목금토일](요일)?\)|\d{1,2}:\d{2}|\d{1,2}시(\s*\d{1,2}분)?|\d+\s*개월|제?\s*\d+\s*(차|학기|분기|회|기)(?![가-힣]*월)"
)

# '2026. 1. 29.', '2026-01-29', '2026년 1월 29일', '1. 29.', '3월', '15일' 같은 숫자 묶음
NUMBERS = re.compile(r"\d+(?:\s*[.\-/년월]\s*\d+)*\s*[.년월일]?")


def parse_deadline(text: str | None) -> date | None:
    text = re.sub(r"[～∼〜˜]", "~", text or "")
    if UNSURE.search(text):
        return None
    text = NOISE.sub(" ", text)
    text = re.sub(r"['’‘`´](\d{2})(?!\d)", r"20\1", text)  # '26 -> 2026
    text = re.sub(r"(20\d{2})\s*[년.]?\s*상반기", r"\1년 6월", text)
    text = re.sub(r"(20\d{2})\s*[년.]?\s*하반기", r"\1년 12월", text)
    text = re.sub(r"(?<!\d)(\d{1,2})\s*~\s*(\d{1,2})\s*월", r"\1월 ~ \2월", text)  # 2~3월

    ends: list[date] = []
    year = month = None
    has_day = False
    last_end = 0
    for match in NUMBERS.finditer(text):
        parts = _split(match.group(), month_only=month is not None and not has_day)
        if parts is None:
            return None  # 못 읽은 숫자가 있으면 추측하지 않는다
        new_year, new_month, day = parts
        if new_month is None and day is None:  # '2026년'만 적힌 경우
            year = new_year
            continue

        after_tilde = "~" in text[last_end : match.start()]
        if new_month is None:
            new_month = month  # '2. 23. ~ 27.'
        if new_year is None and after_tilde and month and new_month and new_month < month:
            new_year = year + 1 if year else None  # '2025. 12. 1. ~ 1. 31.'
        year = new_year or year
        month, has_day, last_end = new_month, day is not None, match.end()
        if year is None or month is None:
            return None
        try:
            ends.append(date(year, month, day or calendar.monthrange(year, month)[1]))
        except (ValueError, calendar.IllegalMonthError):
            return None

    # '2026. 3. 3. ~ 소진 시'처럼 물결 뒤에 날짜가 없으면 끝나는 날을 모른다.
    if not ends or "~" in text[last_end:]:
        return None
    return max(ends)


def _split(group: str, month_only: bool) -> tuple[int | None, int | None, int | None] | None:
    """숫자 묶음을 (연, 월, 일)로 나눈다. 모양을 모르면 None."""
    raw = re.findall(r"\d+", group)
    if len(raw) == 1 and len(raw[0]) == 8:
        raw = [raw[0][:4], raw[0][4:6], raw[0][6:]]
    numbers = [int(n) for n in raw]

    year = None
    if 2000 <= numbers[0] <= 2099:
        year = numbers.pop(0)
    elif len(numbers) >= 2 and 12 < numbers[0] <= 99:  # '26. 5. 11.'
        year = 2000 + numbers.pop(0)

    if not numbers:
        return year, None, None
    if len(numbers) == 2:
        return year, numbers[0], numbers[1]
    if len(numbers) == 1:
        if year or group.rstrip().endswith("월") or (month_only and not group.rstrip().endswith("일")):
            return year, numbers[0], None
        return None, None, numbers[0]
    return None
