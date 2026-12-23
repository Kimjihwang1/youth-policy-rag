"""질문을 이해한다: 사람의 조건과, 공고에 쓰일 만한 검색어를 뽑는다.

'인천 미추홀구 사는 28살 취준생인데 방세가 힘들어'
  -> 28살, 인천 미추홀구, 미취업자 / 검색어: 월세, 임차료, 주거비

AI는 여기서 말을 알아듣는 일만 한다. 받을 수 있는지 거르는 일은 filter.py의 SQL이 한다.
"""

from typing import Literal

from openai import OpenAI
from pydantic import BaseModel, Field

from app.filter import Person
from app.regions import SIDO, SIGUNGU

MODEL = "gpt-6-luna"

Sido = Literal[tuple(dict.fromkeys(SIDO.values()))]
Job = Literal[
    "미취업자", "재직자", "자영업자", "창업자", "농어업인", "학생", "프리랜서", "일용근로자", "단기근로자"
]

PROMPT = """너는 청년 지원 정책 검색 서비스에서 질문을 정리하는 역할이다.

조건 (질문에 나온 것만 적고, 추측하지 않는다. 없으면 null이나 빈 목록)
- age: 만 나이로 보고 숫자만. '20대'처럼 정확하지 않으면 null.
- sido, sigungu: 사는 곳. 시군구는 '미추홀구', '수원시'처럼 정식 이름으로 쓴다. 시군구만 말했어도
  어느 시도인지 확실하면 sido를 채운다. 광주광역시와 전라남도는 '전남광주'다. 경기도 광주는 경기의 '광주시'다.
- jobs: 해당하는 것을 모두. 취준생, 백수, 퇴사한 사람은 미취업자, 회사원은 재직자, 창업을 준비하는
  사람은 창업자, 대학생은 학생, 아르바이트는 단기근로자. 일을 하는지 말하지 않았으면 비워 둔다.

검색어
- keywords: 정부 공고의 제목이나 본문에 실제로 쓰일 만한 짧은 낱말 3~6개. 일상말은 공고에서 쓰는 말로
  바꾼다. (방세 -> 월세, 임차료 / 복비 -> 중개보수) 중요한 것부터 쓴다.
  '지원', '정책', '청년', 지역 이름처럼 어디에나 나오는 말은 넣지 않는다.
- search_text: 찾는 정책을 공고 제목처럼 쓴 짧은 문장 하나. 예: '청년 월세 및 임차료 지원'
- 무엇을 원하는지 말하지 않았으면, 그 사람의 처지에 맞는 것으로 쓴다. 취준생이면 구직, 취업, 자격증 등."""


class Understood(BaseModel):
    age: int | None
    sido: Sido | None
    sigungu: str | None
    jobs: list[Job]
    keywords: list[str] = Field(max_length=8)
    search_text: str


def understand(client: OpenAI, question: str) -> tuple[Person, list[str], str]:
    """(조건, 검색어 목록, 벡터 검색용 문장)"""
    response = client.responses.parse(
        model=MODEL,
        reasoning={"effort": "none"},  # 간단한 정리라서 오래 생각하게 하지 않는다
        store=False,  # 사용자의 질문을 OpenAI에 남기지 않는다
        input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": question}],
        text_format=Understood,
    )
    result = response.output_parsed
    if result is None:
        raise ValueError("질문을 이해하지 못했습니다.")
    return to_person(result), result.keywords, result.search_text


def to_person(result: Understood) -> Person:
    """AI가 쓴 지역 이름을 그대로 믿지 않고, 실제로 있는 시군구인지 확인한다."""
    region = result.sido
    if region and (region, result.sigungu) in SIGUNGU:
        region = f"{region} {result.sigungu}"
    return Person(age=result.age, region=region, jobs=result.jobs)
