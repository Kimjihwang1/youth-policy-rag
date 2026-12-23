"""설정. 비밀 값은 .env에서 읽는다."""

from pathlib import Path

from pydantic import SecretStr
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


settings = Settings()
