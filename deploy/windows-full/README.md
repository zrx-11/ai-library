# Windows 完整版

同一份源码在 Windows 本机默认以完整模式运行：**不要设置 `AILIB_LIGHTWEIGHT=1`**，即可保留本地 OCR、本地向量检索（按需安装）以及 DeepTutor 完整配置。

## 启动方式

在仓库根目录（PowerShell）：

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe run_local.py
```

也可以双击仓库根目录的 Windows 启动器：

- `start.bat`：普通启动入口；
- `start-ailib.bat` / `start-ailib.ps1`：静默/后台启动个人书库；
- `stop-ailib.bat` / `stop-ailib.ps1`：停止后台服务；
- `allow-lan.ps1`、`开放局域网.bat`：局域网访问；
- `启动离线研读台.bat`、`复现实验.bat`：离线研读台与课程复现。

## 完整版可选组件

- 基础依赖：`requirements.txt`；
- 本地 OCR：在 `venv` 中按 `requirements.txt` 注释安装 `torch`、`transformers>=5.3.0`、`pix2tex` 等，并将模型权重放入 `models/`（权重不入库）；
- Agent L2 本地向量检索：`pip install chromadb fastembed`，未安装时自动降级 L1 关键词检索；
- 全库 RAG：需要本地语料库、索引与本地 bge-m3 / 重排模型，见根目录 `README.md` 与 `docs/`；
- DeepTutor：随项目根目录 `DeepTutor/` 一起放置，Windows venv 默认位于 `DeepTutor/.venv-dt/Scripts/python.exe`，可用 `DEEPTUTOR_ROOT` / `DEEPTUTOR_PYTHON` 覆盖。

## 数据与配置

- 数据默认在 `data/`，可用 `AILIB_DATA` 指向其他可写目录；挂载书库用 `AILIB_BOOK_DIR`。
- API Key、Cookie、`data/library.db`、`.env` 和模型权重均不要提交到公开仓库。
- 完整的 Windows 使用说明与测试命令见 [根 README](../../README.md)。
- 服务器部署请改用 [Linux 服务器轻量版](../../docs/轻量版部署.md)。