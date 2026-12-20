# LearnHarness 本地集成说明

知枢（ai-library）与开源项目 [LearnHarness](https://github.com/amosblomqvist/learnharness) 采用**并列运行 + 本地插件桥接**的方式集成，不把 LearnHarness 的 Next.js / Electron / AGPL-3.0 源码并入知枢。

- **知枢**：继续用 Flask 提供书架、阅读、全文检索与 DeepTutor，监听 `127.0.0.1:5077`。
- **LearnHarness**：作为独立服务/桌面应用运行在 `http://localhost:3000`，负责 measure → plan → teach → practice 与知识图谱。
- **桥接插件「知枢书库」**：通过 LearnHarness 官方本地插件 API v1 注册 4 个只读工具，让教师、出题与练习 Agent 能按需检索知枢书架。

## 目录布局

Windows 完整版建议把 LearnHarness 放在 `ai-library` 的同级目录：

```text
人工智能导论_大作业/
├─ ai-library/              # 本仓库
└─ LearnHarness/            # LearnHarness 源码（独立仓库，保持 AGPL-3.0）
   └─ data/plugins/zhishu-library/dist/
```

如果 LearnHarness 在别处，设置环境变量 `LEARNHARNESS_ROOT`，或给脚本传入 `-LearnHarnessRoot`。使用 LearnHarness 桌面安装版时，它的用户数据目录与源码目录不同，请用 `-DataDir` 指定实际数据目录（或设置 `LH_DATA_DIR`）。

## 首次安装

安装脚本校验插件 ID 和接口版本，仅更新 `backend.cjs`、`main.js`、`styles.css`、`manifest.json` 四个文件。其余设置与已有文件保留。安装后请重启应用并确认启用。

前置条件：**Node.js 24 及以上**（LearnHarness 官方开发环境推荐 Node 26；Windows 上实测 Node 22.23.2 的 `fs.cpSync` 在构建内置插件时会以 `0xC0000409` 崩溃），npm 可用；知枢的 Python 虚拟环境已可用。`start-learnharness.ps1` 会依次尝试 `LEARNHARNESS_NODE`、同级 `tools\node-v24.18.0-win-x64\node.exe`、PATH，并在检测到 Node < 24 时给出提示。

1. 获取 LearnHarness 源码到同级目录 `LearnHarness`（本机已下载）：

   ```powershell
   git clone --depth 1 https://github.com/amosblomqvist/learnharness.git ..\LearnHarness
   ```

2. 安装「知枢书库」插件：

   ```powershell
   .\scripts\install_learnharness_plugin.ps1
   ```

3. 启动 LearnHarness（首次会自动执行 `npm ci` 与 `npm run plugins:setup`，需要联网，可能几分钟）：

   ```powershell
   .\start-learnharness.ps1
   ```

   等价的手动步骤：

   ```powershell
   cd ..\LearnHarness
   npm ci
   npm run plugins:setup
   npm run dev
   ```

4. 打开 <http://localhost:3000>，进入 **Settings → Community plugins**：
   - 退出 Restricted mode（社区插件默认不执行）；
   - 点击 Refresh，找到「知枢书库」；
   - 启用并重启 LearnHarness（更新插件代码后也需要重启进程）。

5. 启用后，LearnHarness 左侧栏会出现 **打开知枢书库桥接**（知识图谱页也有同名入口），点击进入 `/plugins/zhishu-library/zhishu`，可看到知枢连接状态、书库计数、已加载的全文索引状态、已注册工具与「插件设置」按钮。

## 全文索引一键加载

完整模式可按需加载用户自建的索引。33.7 万块是历史实验的量级，当前数量以就绪状态返回的实值为准。课程包不附个人语料、索引和模型。`idle` 只能说明尚未加载。确认索引文件与模型均已准备好后再从以下入口启动。

- LearnHarness → 侧栏「打开知枢书库桥接」→ 点击 **启动全文索引**（`POST /api/rag_warmup`），页面每 2 秒轮询 `rag-status`，显示「加载中…」→「已就绪」；
- 知枢首页 →「学习助手」标签页顶部状态卡 → 点击 **启动全文索引**，同样自动轮询 `/api/rag_status` 直到就绪。

加载涉及索引、分词检索结构和 BGE / 重排模型，时间与硬件、数据量和本机缓存有关。中文路径通过 FAISS 回调分块读写，在线检索不额外保留训练用稠密矩阵。缺文件时按界面提示补齐并重试，重试不会自动构建历史库。轻量模式或临时演示显示 `disabled`，请使用目录、PDF 页面或条目正文。

## 日常启动

```powershell
# 两个服务各开一个终端窗口
.\start-all.ps1

# 或分别启动
.\start-ailib.ps1
.\start-learnharness.ps1

# 更新了 LearnHarness 内置插件源码后重建一次
.\start-learnharness.ps1 -RebuildPlugins
```

`start-learnharness.ps1` 检测到 `core-plugins/` 与 `dist/plugin-authoring` 已构建时，会跳过每次启动的 `plugins:build-core` / `plugins:build-authoring` 重复构建（首次或加 `-RebuildPlugins` 时构建），直接用 Node 24 启动 `next dev -H localhost -p <端口>`。

启动后在知枢首页：

- 顶部工具栏出现 **LearnHarness** 入口，点击打开 `http://localhost:3000`；
- 「学习助手」标签页顶部有 **LearnHarness 学习工作台** 状态卡，显示运行状态、知枢索引状态与「打开 LearnHarness」按钮；
- 首页通过 `GET /api/learnharness/status` 探测配置地址的 TCP 端口，默认 `http://localhost:3000`。可用 `LEARNHARNESS_URL` 指定本机实际监听的回环地址。端口可达无法确认应用身份、插件授权或口令是否正确。打开插件页并读取一条已知测试书目，才能确认双向配置可用。

## 插件工具

| 工具 | 能力 | 数据来源 |
|---|---|---|
| `zhishu_list_books` | 按书名/标签/笔记正文关键词浏览书、笔记、题目与链接，返回 id、标题、格式、标签、摘要；不依赖全文索引 | 知枢 SQLite 书目 |
| `zhishu_search_library` | 语义 + 关键词混合检索，返回书名、章节、页码与原文片段 | `POST /api/rag_search` |
| `zhishu_get_page_text` | 读取某本 PDF 的指定页文本（与检索页码对齐） | `GET /api/book_page_text` |
| `zhishu_read_item` | 按 id 读取笔记、链接、题目或 TXT/Markdown 书籍正文（超长截断） | `GET /api/learnharness/item/<id>` |

注入的每轮指令要求 Agent：基于「我的书库 / 知枢 / 某本书」讲解、出题或核对原文时先检索；引用时写明书名、章节或页码；不得声称修改知枢书架；连接失败或索引未就绪时如实说明。所有工具均为只读。

## 配置与安全

“只读”限定书架工具可执行的操作。插件将选中的书目、原文或摘要传给本机 LearnHarness。若该应用启用外部模型，相关片段可能继续交给提供方。请按材料的授权范围使用，演示优先使用公开样例。

- **插件地址**：默认 `http://127.0.0.1:5077`。插件只允许本机回环地址（`localhost` / `127.0.0.1` / `::1`），避免把访问密码发给外部主机。
- **访问密码**：仅当知枢启动时设置了 `AILIB_PASSWORD` 才需要。可在 LearnHarness 插件设置页填写，保存到 `<插件数据>/credentials.json`（模式 600，不回显明文，不写入日志）；也可用环境变量 `AILIB_PASSWORD`。未保存密码时读取环境变量兜底。
- **配置优先级**：已保存的 `settings.json` > 环境变量 `AILIB_URL` > 默认值。密码：已保存的 `credentials.json` > 环境变量 `AILIB_PASSWORD`。
- **暴露面**：新增接口均在知枢原有 Basic Auth 之后（本地未设 `AILIB_PASSWORD` 时沿用无密码行为）；`catalog` 不返回本机绝对路径，只返回条目元数据与摘要。
- **许可边界**：知枢为 MIT；LearnHarness 为 AGPL-3.0，独立目录、独立进程运行，不复制其源码进本仓库。

## 新增的知枢只读接口

| 接口 | 说明 |
|---|---|
| `GET /api/learnharness/status` | 返回 LearnHarness 地址与端口探测结果、知枢各类条目计数、RAG 状态与已注册工具名 |
| `GET /api/learnharness/catalog` | 紧凑书目/笔记目录；参数 `q`、`type=book\|note\|link\|problem\|all`、`limit`（≤100）、`offset` |
| `GET /api/learnharness/item/<id>` | 读取笔记、链接、题目、TXT/Markdown 书籍正文；参数 `max_chars`（500–20000）。PDF 返回 415 并提示改用 `zhishu_get_page_text` |

## 验证

课程包可运行 `python -B -X utf8 tests/run_demo_browser.py`。脚本对临时演示书架执行 6 项插件检查并打开浏览器，覆盖插件与书库接口。此结果不代表已在指定版本的外部桌面应用中完成启用、模型调用与出题流程。依赖见 [环境与依赖说明](../环境与依赖说明.md)。

```powershell
# 知枢接口与首页入口（按本机虚拟环境路径，如 .\venv\Scripts\python.exe）
.\venv\Scripts\python.exe -m pytest -q tests/test_learnharness.py

# 插件离线测试
node --test tests/learnharness_plugin.test.cjs

# 插件实机测试（先启动知枢 5077）
$env:AILIB_TEST_URL = 'http://127.0.0.1:5077'
node --test tests/learnharness_plugin.test.cjs
```

## 常见问题

- **LearnHarness 侧栏没有「知枢书库」**：确认插件已复制到 LearnHarness 实际使用的数据目录（`data/plugins/zhishu-library/dist/`）；退出 Restricted mode 后 Refresh；重启 LearnHarness。桌面安装版请用 `-DataDir` 指定其数据目录。
- **插件启用为 `active` 但界面无入口**：LearnHarness 前端 `activate()` 抛出的异常会被静默记为插件错误而不打印 console error。其插件 API v1 的 `registerSettings` 自定义挂载要**直接传函数**（`ctx.registerSettings((container, signal) => ...)`）；教程里 `{ mount(...) }` 的写法会被当成受控 schema 校验并抛错。可先用 `GET /api/plugins` 查看 `status`，或打开 `/plugins/zhishu-library/zhishu` 验证。
- **工具报“知枢要求访问密码（HTTP 401）”**：在 LearnHarness 插件设置里填写知枢启动时设置的 `AILIB_PASSWORD`。
- **全文检索显示未就绪**。先区分 `disabled`、未加载、正在加载和加载失败。完整模式需已有索引、模型及相应依赖。启动后等待状态变为就绪，缺失文件时按提示修复并重试。其间仍可用 `zhishu_list_books`、`zhishu_get_page_text` 与 `zhishu_read_item`。
- **加载索引报 `could not open ... dense.faiss for reading: No such file or directory`**：文件其实存在，是 Windows 上 FAISS 不识别中文路径；本仓库已通过 `rag/faiss_io.py`（memmap + `deserialize_index` / `serialize_index`）兼容，旧进程需重启知枢服务后生效。
- **端口冲突**：知枢用 `run_local.py --port 5078` 时同步改 LearnHarness 插件设置地址；LearnHarness 用 `.\start-learnharness.ps1 -Port 3001` 时同步设置知枢环境变量 `LEARNHARNESS_URL=http://127.0.0.1:3001`。
- **离线/受限时**：`zhishu_search_library` 会返回索引状态说明并建议稍后重试；不会抛裸异常中断整轮对话。
