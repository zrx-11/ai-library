FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    AILIB_DATA=/data

WORKDIR /app

COPY requirements.txt requirements-deploy.txt ./
RUN pip install -r requirements-deploy.txt

COPY . .
RUN mkdir -p /data
VOLUME ["/data"]
EXPOSE 8000

# 单 worker + 多线程：SQLite 单写多读，多进程反而容易 database is locked
# 默认 8000；部署平台要求别的端口时用 -e PORT=xxxx 覆盖
CMD gunicorn -w 1 -k gthread --threads 8 -b 0.0.0.0:${PORT:-8000} app:app
