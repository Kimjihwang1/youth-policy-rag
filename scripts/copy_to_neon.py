"""이 컴퓨터의 공고와 벡터를 배포용 DB(Neon)로 복사한다. 여러 번 실행해도 된다.

    python -m scripts.copy_to_neon

원본은 읽기만 한다. 중간에 실패하면 배포용 DB는 복사하기 전 그대로 남는다.
"""

import os
import subprocess

import psycopg

from app.config import ROOT, settings
from app.db import init_schema

TABLES = ("policies", "policy_embeddings")
COPY = (
    "set -o pipefail;"
    f" pg_dump -U youth -d youth_policy -Fc --no-owner --no-acl {' '.join('-t ' + t for t in TABLES)}"
    ' | pg_restore --clean --if-exists --no-owner --no-acl --single-transaction -d "$TARGET"'
)


def main() -> None:
    # 복사는 '-pooler'가 없는 직접 연결 주소로 해야 한다 (Neon 안내)
    target = settings.neon_database_url.get_secret_value().replace("-pooler.", ".")
    if not target.startswith("postgres"):
        raise SystemExit(".env의 NEON_DATABASE_URL이 비어 있거나 주소가 아닙니다.")

    with psycopg.connect(target, connect_timeout=15) as conn:
        init_schema(conn)

    # 주소에 비밀번호가 있어서 명령줄에 적지 않고 환경변수로 넘긴다
    command = ["docker", "compose", "exec", "-T", "-e", "TARGET", "db", "bash", "-c", COPY]
    subprocess.run(command, cwd=ROOT, env=os.environ | {"TARGET": target}, check=True)

    with psycopg.connect(settings.database_url) as here, psycopg.connect(target) as there:
        for table in TABLES:
            counts = [c.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for c in (here, there)]
            print(f"{table}: 이 컴퓨터 {counts[0]:,}건, 배포용 DB {counts[1]:,}건")
            if counts[0] != counts[1]:
                raise SystemExit("건수가 다릅니다.")


if __name__ == "__main__":
    main()
