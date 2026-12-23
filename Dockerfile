# 어느 컴퓨터에서든 똑같이 켜지게 한다. 배포한 Render도 이 파일로 서버를 만든다.
FROM python:3.14-slim
ENV PYTHONUNBUFFERED=1
WORKDIR /srv

# 코드만 바꿨을 때 패키지를 다시 설치하지 않게, 패키지를 먼저 설치한다
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app app
COPY db db
USER nobody

# 배포한 곳에서는 중간 서버를 거쳐 들어오므로, 그 서버가 알려 주는 접속 주소를 쓴다
CMD ["sh", "-c", "exec uvicorn app.web:app --host 0.0.0.0 --port ${PORT:-10000} --proxy-headers --forwarded-allow-ips '*'"]
