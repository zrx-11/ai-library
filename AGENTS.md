# AGENTS.md · Codex 开发约定（知枢 / ai-library）

本文件位于 `ai-library\` 仓库根，Codex 在本目录工作时自动读取。开始改动前先读完本文件；项目级交接总表在 `..\CODEX_HANDOFF.md`。

## 当前状态（2026-12-26）

- 课程大作业交付已冻结，后续开发以本仓库为唯一源码仓库。
- 分支：`main`；远端：`https://github.com/zrx-11/ai-library.git`；Git 作者：`zrx-11 <104043721@qq.com>`。
- 最近发布：`v1.1.1`（标签 `v1.1.1`，便携版流式问答优化与 Windows/Android 成品重建）；历史版本 `v1.1.0` 标签指向 `a164c99`；当前 HEAD 用 `git log -1 --oneline` 查看。
- 技术栈：Python 3.12 + Flask + 原生 JS/HTML 模板 + 可选 RAG/OCR 模块；虚拟环境在 `venv\`，不要提交。
- 回归基线（2026-12-26 实测）：`.\venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider` → **150 passed**（约 23 秒）。开工前先跑一遍，收尾再跑一遍。
- 开发范围以用户当轮明确指令为准，不要自己从旧路线图挑任务开工。

## 目录与模块速查

| 路径 | 作用 |
|---|---|
| `app.py` | Flask 主应用与主要 `/api/*` 路由 |
| `portable_server.py` | Windows/Android 便携版统一启动入口，含内置 API 直连 |
| `agent.py` / `agent_dt.py` | 问答代理与 DeepTutor 调用（本地 CLI / API 直连） |
| `learnharness_builtin.py` + `templates/learnharness.html` | 内置 LearnHarness 学习工作台（API 版） |
| `templates/index.html` | 书架主界面 |
| `db.py`、`books.py`、`reading.py`、`book_files.py`、`links.py`、`study.py` | 数据层、阅读、笔记、题目、研读台 |
| `rag/`、`page_align.py`、`page_locate.py` | 大库检索、重排与页码对齐 |
| `ocr_vlm.py`、`ocr_xiaomi.py`、`problems.py` | OCR 后端与题目处理 |
| `tests/` | Python 回归测试；不要依赖个人模型权重或历史书库 |
| `docs/` | 原理、部署、实验记录与集成说明 |
| `deploy/` | Linux 轻量版部署文件与 Windows 完整版说明 |
| `portable/` | Windows / Android 便携版构建源码与文档（PyInstaller spec、Android Java/manifest、`build_apk.sh`、验证与避坑记录） |
| `integrations/`、`obsidian-plugin/` | LearnHarness 插件与 Obsidian 集成 |
| `scripts/` | 初始化、审计、下载等辅助脚本 |

外部依赖（默认只读，不要挪动、清理或提交）：`..\DeepTutor\`、`..\Ollama\`、`..\语料库\`、`..\LearnHarness\`、`..\portable_build\`、`..\便携包\`。其中 `..\portable_build\` 仅在重建便携包时改，`..\便携包\` 是发布产物与验证记录。

## 常用命令（PowerShell，在 `ai-library\` 下）

```powershell
# 回归测试（不加载个人权重，不碰个人数据库）
.\venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider

# 单模块测试
.\venv\Scripts\python.exe -m pytest tests/test_learnharness.py -q -p no:cacheprovider

# 环境自检（25 项）
.\venv\Scripts\python.exe selfcheck.py

# 启动完整书库（通常从项目根双击“启动个人图书馆.bat”；仅启动书库用下面入口）
.\start-ailib.ps1
```

便携版重建入口与说明见 `..\便携包\README.md` 和 `..\便携包\验证记录.md`；构建工程在 `..\portable_build\win\` 与 `..\portable_build\android\android_kit\`。

## 硬约束

1. **不提交运行数据与凭据**：`data/`、`models/`、`venv/`、`build/`、`dist/`、`logs/`、`.env*`、`*.key`、API Key/Cookie/个人数据库都在 `.gitignore` 内；设置页和接口不得回显明文密钥。
2. **测试必须保持通过**：改业务代码后跑全量 `pytest`；新功能补对应测试。若测试因真实行为变化而需更新，必须在回复里说明是测试预期变更还是业务回归。
3. **课程交付物冻结**：不要修改仓库外的 `..\重构版\`、`..\重构版提交包\`、`..\个人书库_大作业_20261209_v2\`、根目录提交 ZIP、`..\历史归档\`；除非用户明确要求。
4. **个人运行数据与依赖只读**：不要为了“清理”删改 `..\语料库\`、`..\DeepTutor\`、`..\Ollama\`、`..\LearnHarness\`、本仓库 `data\models\venv`。
5. **Git 工作流**：新功能先开 `feat/<短名>` 分支，一次只做用户指定的一条任务；提交信息写清改了什么；推送前脱敏。本机直连 `github.com` 可能失败（hosts 被指向 127.0.0.1），此前用临时本地 CONNECT 代理推送，不要改 hosts；网络不通时先向用户说明，不要伪造推送成功。
6. **发布规则**：更新 GitHub Release 时附件名用 ASCII，不覆盖历史发布资产；同步更新 `..\便携包\README.md`、`..\便携包\验证记录.md`。便携版只支持内置 API 直连模式，不含 OCR/本地向量模型/个人书库数据。
7. **Android 真机状态**：v1.1.0 APK 构建期只做 APK/rootfs 校验与 x86 PRoot + qemu-aarch64 等价实跑；2026-12-27 用户反馈已在 Android 真机安装 v1.1.0 并正常使用（书架可启动、问答可调用 API），但反馈问答响应偏慢。v1.1.1 已针对问答做 SSE 流式/客户端复用/预热优化并重建 Windows EXE 与 Android APK（versionCode 3、rootfs v3），但 v1.1.1 尚未在真机复测；涉及未记录的机型/性能数据不要写成已验证。
8. **交流与交付风格**：中文、客观、直接，不吹捧、不编造实测数字；交付时说明改了哪些文件、测试结果、未覆盖项和下一步。

## 文档入口

- 项目总交接与目录地图：`..\CODEX_HANDOFF.md`
- 仓库门面：`README.md`
- 环境与依赖：`环境与依赖说明.md`
- 双版本部署：`docs\轻量版部署.md`、`deploy\windows-full\README.md`
- 便携包交付与本轮验证：`..\便携包\README.md`、`..\便携包\验证记录.md`、`..\便携包\方案调研与避坑记录.md`
- 历史课程交付手册（已冻结，仅查阅）：`..\AGENT.md`、`..\项目交接_20261219\`