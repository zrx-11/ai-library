# 知枢书库 · LearnHarness 本地插件

LearnHarness 插件 API v1 插件，把本地知枢（ai-library）的只读接口注册成 LearnHarness 的 Agent 工具。

- 插件 id：`zhishu-library`
- 当前版本：`1.1.0`（插件 API v1）
- 适用 Agent：`prober` / `teacher` / `practice`
- 默认知枢地址：`http://127.0.0.1:5077`
- 安装位置：`<LearnHarness 数据目录>/plugins/zhishu-library/dist/`

## 工具

| 工具 | 作用 | 调用的知枢接口 |
|---|---|---|
| `zhishu_list_books` | 按关键词浏览书架、笔记、题目与链接（不依赖全文索引） | `GET /api/learnharness/catalog` |
| `zhishu_search_library` | 全文混合检索，返回书名、章节、页码与片段 | `POST /api/rag_search` |
| `zhishu_get_page_text` | 读取 PDF 指定页文本 | `GET /api/book_page_text` |
| `zhishu_read_item` | 按 id 读取笔记、题目、链接或 TXT/Markdown 书籍 | `GET /api/learnharness/item/<id>` |

所有工具都是只读的，不会修改知枢书架或学习记录。

## 全文索引一键加载

插件页在知枢 `rag.state=idle/error` 时会出现 **启动全文索引** 按钮：后端 handler `warmup-rag` 调用 `POST /api/rag_warmup`，随后前端轮询 `rag-status`（`GET /api/rag_status`），状态变为 `ready` 后自动隐藏按钮。`zhishu_search_library` 在索引未就绪时会返回明确引导（`state=idle` 提示点击该按钮，`state=loading` 提示稍后重试）。

## 安装

在 `ai-library` 根目录执行：

```powershell
.\scripts\install_learnharness_plugin.ps1
```

默认从同级目录 `../LearnHarness` 读取数据目录并写入 `data/plugins/zhishu-library/dist/`；可用 `-LearnHarnessRoot`、`-DataDir` 或环境变量 `LEARNHARNESS_ROOT`、`LH_DATA_DIR` 覆盖。脚本只替换 `dist/`，保留插件自己的 `data/`。

安装后重启 LearnHarness，进入 **Settings → Community plugins**，退出 Restricted mode，点击 Refresh，然后启用「知枢书库」。启用后侧栏会出现 **打开知枢书库桥接**，点开即是插件状态页与设置入口。

## 设置

在 LearnHarness 的插件设置页可配置：

- **知枢地址**：只允许 `localhost` / `127.0.0.1` / `::1`，默认 `http://127.0.0.1:5077`。
- **访问密码（可选）**：仅当知枢启动时设置了 `AILIB_PASSWORD` 才需要填写；保存到插件数据目录的 `credentials.json`，不会回显。
- 未保存配置时回退到环境变量 `AILIB_URL` / `AILIB_PASSWORD`。

## 文件

- `dist/manifest.json`：插件清单（API v1）
- `dist/backend.cjs`：Node 后端，注册工具、每轮指令与配置处理
- `dist/main.js`：前端视图、侧栏入口与设置页
- `dist/styles.css`：样式

## 开发验证

```powershell
# 离线：清单、配置、前端注册
node --test tests/learnharness_plugin.test.cjs

# 实机：先启动知枢 5077，再跑含 live 用例的测试
$env:AILIB_TEST_URL = 'http://127.0.0.1:5077'
node --test tests/learnharness_plugin.test.cjs
```