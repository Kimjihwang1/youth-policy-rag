import pytest

from app.config import Settings

URL = "postgresql://me:pw@ep-x-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"


def test_아무_값도_넣지_않아도_켜진다(monkeypatch):
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    assert Settings(_env_file=None).neon_database_url.get_secret_value() == ""


@pytest.mark.parametrize("pasted", [URL, f"psql '{URL}'", f'  "{URL}"\n'])
def test_복사한_글에서_DB_주소만_꺼낸다(pasted):
    settings = Settings(_env_file=None, database_url=pasted, neon_database_url=pasted)
    assert settings.database_url == settings.neon_database_url.get_secret_value() == URL
