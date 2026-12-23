"""설정. 비밀 값은 .env에서 읽는다."""

import re
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # SecretStr은 print해도 ****로 나와서 키가 로그에 새지 않는다.
    data_go_kr_api_key: SecretStr = SecretStr("")
    youthcenter_api_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    database_url: str = "postgresql://youth:youth@127.0.0.1:5432/youth_policy"
    neon_database_url: SecretStr = SecretStr("")  # 배포용 DB. scripts/copy_to_neon.py만 쓴다

    # 비용을 막는 장치. 질문 하나에 약 $0.0012이므로 300개면 하루 약 $0.36이다.
    daily_question_limit: int = 300

    @field_validator("database_url", "neon_database_url", mode="before")
    @classmethod
    def find_url(cls, value: str | SecretStr) -> str | SecretStr:
        """Neon 화면에서 복사하면 psql 'postgresql://...'처럼 앞뒤에 다른 글이 붙을 때가 있다."""
        if isinstance(value, SecretStr):  # 값을 넣지 않아 기본값이 온 경우
            return value
        found = re.search(r"postgres(?:ql)?://[^\s'\"]+", value)
        return found.group() if found else value


settings = Settings()
