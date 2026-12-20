#!/usr/bin/env bash
# 轻量版原生安装脚本（Ubuntu/Debian 等 Linux，2 核 4G 可用）
# 用法：在仓库根目录执行 bash deploy/lightweight/install.sh
# 只安装 ai-library 的 Python 依赖与目录；不会安装 torch / Ollama / OCR 模型。
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_DIR"

if ! command -v python3 >/dev/null 2>&1; then
  echo "未找到 python3，请先安装 Python 3.10+：sudo apt install -y python3 python3-venv python3-pip" >&2
  exit 1
fi

if ! python3 -c 'import venv' >/dev/null 2>&1; then
  echo "缺少 python3-venv，请先执行：sudo apt install -y python3-venv" >&2
  exit 1
fi

if [ ! -x "$REPO_DIR/venv/bin/python" ]; then
  echo "[1/4] 创建虚拟环境 venv ..."
  python3 -m venv "$REPO_DIR/venv"
else
  echo "[1/4] 复用已有 venv"
fi

echo "[2/4] 安装轻量部署依赖（requirements-deploy.txt，不含本地模型）..."
"$REPO_DIR/venv/bin/python" -m pip install --upgrade pip -q
"$REPO_DIR/venv/bin/pip" install -q -r "$REPO_DIR/requirements-deploy.txt"

echo "[3/4] 创建数据目录..."
mkdir -p "$REPO_DIR/data" "$REPO_DIR/data/books" "$REPO_DIR/data/problems" \
         "$REPO_DIR/data/covers" "$REPO_DIR/data/snapshots" "$REPO_DIR/books"

echo "[4/4] 准备环境变量文件..."
if [ ! -f "$REPO_DIR/.env" ]; then
  cp "$REPO_DIR/deploy/lightweight/systemd.env.example" "$REPO_DIR/.env"
  chmod 600 "$REPO_DIR/.env"
  echo "已生成 $REPO_DIR/.env：请编辑 AILIB_PASSWORD 后再启动服务。" >&2
else
  echo "已存在 $REPO_DIR/.env，未覆盖；请确认其中 AILIB_PASSWORD 与目录配置。"
fi

echo
echo "安装完成。下一步："
echo "  1) nano $REPO_DIR/.env"
echo "  2) 部署 systemd 单元："
echo "     sudo cp $REPO_DIR/deploy/lightweight/ai-library.service /etc/systemd/system/"
echo "     sudo systemctl daemon-reload && sudo systemctl enable --now ai-library"
echo "  3) 本机检查：curl http://127.0.0.1:8000/api/health"
echo "  4) 详见 docs/轻量版部署.md"