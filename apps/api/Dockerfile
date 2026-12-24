# API 서버 이미지 (TRD 6장). Railway가 Root Directory apps/api에서 이 파일로 빌드합니다
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY . .
RUN pip install --no-cache-dir .

# 스케줄러·작업 큐가 프로세스 안에 있어 워커 1개 (TRD 6장). PORT는 배포처가 넣어 줌
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
