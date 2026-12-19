# 轻量版专用镜像：不装 torch / transformers / chromadb / fastembed / pix2tex，
# 只保留 Flask + SQLite + PDF 渲染等基础依赖，供 2 核 4G 服务器常驻。
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    AILIB_DATA=/data \
    AILIB_LIGHTWEIGHT=1 \
    AILIB_WARMUP=0 \
    AILIB_HOST=0.0.0.0

WORKDIR /app

# PyMuPDF 运行所需的系统库（PDF 阅读/封面），不安装浏览器或 GPU 组件
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-deploy.txt ./
RUN pip install -r requirements-deploy.txt

COPY . .
RUN useradd -m -u 10001 ailib \
    && mkdir -p /data /books \
    && chown -R ailib:ailib /data /app
USER ailib

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

# 单 worker + 多线程：SQLite 写入串行，避免多进程 database is locked；
# 2 核 4G 下 4 个线程足够（配合 --timeout 120 处理长请求）。
CMD ["gunicorn", "-w", "1", "-k", "gthread", "--threads", "4", "--timeout", "120", "-b", "0.0.0.0:8000", "app:app"]