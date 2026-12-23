"""AI에게 묻고, 정해 둔 모양(pydantic)으로 대답을 받는다."""

from typing import TypeVar

from openai import OpenAI
from pydantic import BaseModel

MODEL = "gpt-6-luna"
T = TypeVar("T", bound=BaseModel)


def ask(client: OpenAI, instructions: str, text: str, shape: type[T], effort: str = "none") -> T:
    """effort: 대답하기 전에 얼마나 생각할지. 간단한 정리는 none, 따져 봐야 하면 low."""
    response = client.responses.parse(
        model=MODEL,
        reasoning={"effort": effort},
        store=False,  # 사용자의 질문을 OpenAI에 남기지 않는다
        input=[{"role": "system", "content": instructions}, {"role": "user", "content": text}],
        text_format=shape,
    )
    if response.output_parsed is None:
        raise ValueError("AI가 정해 둔 모양으로 대답하지 않았습니다.")
    return response.output_parsed
