# 变更记录

按时间倒序，只记影响使用或值得回看的内容。

## 2026-11-30

### 新增

- `paths.py`：数据根目录统一解析。本地用 `./data`，云端读 `AILIB_DATA`，打包后仍指向 exe 同目录。
- `Dockerfile`、`.dockerignore`、`render.yaml`、`requirements-deploy.txt`：容器与 Render 部署配置。
- `docs/部署说明.md`：三条部署路线、环境变量、线上限制、数据上云的两种办法。

### 变更

- `app.py`：端口读 `PORT`（默认 5000）、监听地址读 `AILIB_HOST`；新增 `AILIB_PASSWORD` HTTP Basic 认证，不设环境变量则不启用，本地行为不变。
- `db.py`、`books.py`、`links.py`、`fanqie.py`、`agent.py`：数据路径改从 `paths.DATA_ROOT` 取，不再各自拼 `data`。
- `README.md`：目录树补新增文件，「推送到 GitHub」改为已推送状态，加「部署成在线站点」一节。

### 验证

- 七个改动模块 `py_compile` 通过；`selfcheck.py` 25 项全过，库仍 519 条；启动后首页 HTTP 200、525,905 字节。
- 仓库已推送到 `https://github.com/zrx-11/ai-library`，`main` 分支。


## 2026-11-26

### 新增

- `docs/项目说明.md`：项目定位、七个模块、数据模型、技术选型、能力边界。
- `docs/项目流程.md`：安装启动顺序、三类内容入库链路、阅读与 Agent 流程、开发验证流程。
- `docs/交付说明.md`：交付清单、环境要求、实跑验证结果、隐私说明、未完成项。
- `docs/文档索引.md`：八份文档的分工与三条阅读路线。
- `CHANGELOG.md`：本文件。
- `install.bat`：首次安装，找 python、建 venv、装依赖、跑自检，可选装 OCR 与向量检索。
- `selfcheck.py`：纯标准库的环境自检，25 项检查，返回码 0/1。

### 变更

- `README.md` 重写：补架构图与文档索引，数据口径按实际库统计改写，清掉面向评审的说法。
- `start.bat` 增加 5000 端口占用检测，探测改用 venv 内的 python，不依赖系统命令。
- 全项目初始化 git 仓库，首次提交。

## 2026-11

### 新增

- `docs/graph/`：架构总览、力导向图、折叠树、原始图数据，236 节点 503 边。
- `docs/_build/_verify.py`：反向比对报告第十章代码块与源文件。
- `DEEPTUTOR_SETUP.md`：DeepTutor 独立安装与对接。

### 变更

- 放弃 exe 分发。双击 exe 仍然是浏览器界面，还会多弹一个黑窗口，改用 `start.bat`。
- `app.py` 打开浏览器的条件从「仅打包后」扩展为「打包后或设了 `AILIB_OPEN_BROWSER=1`」。
- 报告第十一章重写为「新意来自课程之后的判断」，去掉评分导向的表述。

### 修复

- `start.bat` 原来用 powershell 延时开浏览器，会阻塞三秒且浏览器先于服务弹出。改为由 `app.py` 的定时器负责，启动脚本只设环境变量。

## 2026-11 上旬

### 首次建成

- 九个业务模块：`app.py`、`db.py`、`books.py`、`links.py`、`weread.py`、`fanqie.py`、`problems.py`、`agent.py`、`agent_dt.py`，共 2,460 行。
- 前端两套模板：`index.html`、`reader.html`，共 1,631 行。
- 37 个路由，六种书格式、链接分层存档、微信读书网关、番茄目录、题目 OCR、两级检索 Agent。
- `items` 单表统一数据模型，`settings` 存本机配置。
