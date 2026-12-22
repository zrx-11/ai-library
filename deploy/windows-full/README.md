# Windows 完整版

同一份源码在 Windows 本机默认以完整模式运行：**不要设置 `AILIB_LIGHTWEIGHT=1`**，即可保留本地 OCR、本地向量检索（按需安装）以及 DeepTutor 完整配置。

## 启动方式

在仓库根目录（PowerShell）：

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe run_local.py
```

课程包可直接使用以下 Windows 入口。

在完整个人环境可运行 `python -B -X utf8 selfcheck.py` 核查依赖、运行目录和端口。已有本机书库且健康接口正常时可继续使用原窗口。仅想试课堂演示时，按以下入口选择。

- `答辩自检.bat`、`启动离线研读台.bat`、`复现实验.bat` 使用 Python 3.12 标准库。
- `启动演示书架.bat` 需先装 `requirements-library.txt`，使用临时的公版书库。
- `start-ailib.bat` 或 `start-ailib.ps1` 启动个人书库。未指定 `AILIB_HOST` 时，这两个入口默认在 `0.0.0.0:5077` 监听。未设访问密码时，能连通此端口的设备可能直接访问个人书库。仅本机演示请用 `python run_local.py --demo` 或离线研读台。仅本机使用个人书架可运行 `python run_local.py`，或先将 `AILIB_HOST` 设为 `127.0.0.1` 再运行启动脚本。按 Ctrl+C 停止。
- `start-all.ps1` 可在另备 LearnHarness 后联动启动，详见 [集成说明](../../docs/LearnHarness集成说明.md)。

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
