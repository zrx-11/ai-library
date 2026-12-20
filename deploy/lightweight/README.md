# Linux 服务器轻量版

对应 `AILIB_LIGHTWEIGHT=1` 模式：关闭本地 bge-m3 / 重排 / fastembed / OCR，只保留 Flask + SQLite 书架、笔记与 DeepTutor 学习助手（LLM 走远程 API，可选远程 embedding API）。

完整的 2 核 4G 服务器部署步骤、数据迁移、DeepTutor 配置与验证清单见 [轻量版部署](../../docs/轻量版部署.md)。

## 目录内容

| 文件 | 用途 |
| --- | --- |
| `install.sh` | Linux 原生安装：创建 venv、安装 `requirements-deploy.txt`、建数据目录、生成 `.env` |
| `systemd.env.example` | 原生 / systemd 部署环境变量示例 |
| `ai-library.service` | systemd 单元（单 worker 多线程、内存限制） |
| `Caddyfile.example` | Caddy HTTPS 反向代理示例 |
| `Dockerfile` / `docker-compose.yml` | 仅部署书库的轻量容器（不含 DeepTutor） |
| `docker.env.example` | Docker Compose 环境变量示例 |
| `configure_deeptutor_embedding.py` | 把 DeepTutor embedding 从本地 Ollama 切到 OpenAI 兼容远程 API |
| `migrate_paths.py` | 把旧 Windows 数据库路径改写到 Linux 服务器目录 |

快速验证：

```bash
python -m pytest tests/test_lightweight.py -q
AILIB_LIGHTWEIGHT=1 AILIB_WARMUP=0 AILIB_DATA=/tmp/ailib-test \
  gunicorn -w 1 -k gthread --threads 4 -b 127.0.0.1:8000 app:app
curl -s http://127.0.0.1:8000/api/health
```

注意：`.env`、`data/`、`books/` 和真实 API Key 均不入库；当前第三方 API只有 chat 模型，embedding 需另配。