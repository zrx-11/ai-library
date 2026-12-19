# AI-Library 架构可视化 · 说明

用 [Graphify](https://github.com/Graphify-Labs/graphify) 对本项目 9 个 Python 模块做静态代码图谱，再把结果整理成三张可离线打开的图。

## 文件

| 文件 | 内容 | 说明 |
|---|---|---|
| `架构总览.html` | 分层依赖图 + 跨模块调用矩阵 + 三条结论 | **建议先看这张**，一屏看完架构 |
| `架构图.html` | 236 个函数节点 / 503 条边的力导向交互图 | 按社区着色（9 个模块），悬停看函数名，可拖动、可搜索 |
| `架构树.html` | 文件 → 函数的两级折叠树 | 适合逐个模块展开看函数清单 |
| `graph.json` | 原始图谱数据（NetworkX node-link 格式） | 可复查、可二次处理 |

三个 HTML 都已把前端库内联，**双击即可打开，不需要联网**。

## 数据来源与口径

- 工具：Graphify 0.9.104，`graphify extract --code-only`（只跑 tree-sitter AST，不调用 LLM）
- 范围：`app.py`、`db.py`、`books.py`、`links.py`、`agent.py`、`weread.py`、`fanqie.py`、`problems.py`、`agent_dt.py` 共 2460 行
- 产出：236 节点、503 边、9 个社区
- 边类型：100% `EXTRACTED`（源码中直接可见的调用/导入），无推断边
- 成本：0 输入 token、0 输出 token

社区划分刚好落在模块边界上，因此直接用模块名命名：

| 社区 | 节点数 | 主体 |
|---|---|---|
| 0 | 48 | links.py |
| 1 | 43 | app.py + problems.py |
| 2 | 35 | db.py + app.py 的分类/笔记路由 |
| 3 | 35 | books.py |
| 4 | 30 | agent.py |
| 5 | 21 | fanqie.py |
| 6 | 12 | weread.py |
| 7 | 9 | agent_dt.py |
| 8 | 3 | app.py 杂项 |

## 已知盲区（必须说明）

1. **`app.py → agent_dt.py` 这条边静态解析不到**。`app.py` 第 257 行是函数内 `import agent_dt`（延迟导入，避免启动时加载子进程依赖），AST 的模块级 import 分析看不见。图上用虚线标注。
2. **跨模块边只占 44%**（220/503），其余是文件内部调用。第三方库调用（Flask、requests、trafilatura、chromadb 等）被合并成"外部库"一列，共 115 次。
3. **前端未入图**。tree-sitter 不解析 HTML，`templates/index.html`（913 行）与 `reader.html`（718 行）的结构关系用文字描述，未进图谱。

## 复现命令（Windows PowerShell）

```powershell
python -m venv $env:TEMP\graphify-venv
& "$env:TEMP\graphify-venv\Scripts\python.exe" -m pip install graphifyy
$work = "$env:TEMP\graphify-ai-lib"; New-Item -ItemType Directory -Path $work -Force | Out-Null
Copy-Item "C:\Users\<user>\Desktop\ai-library\*.py" -Destination $work -Force
& "$env:TEMP\graphify-venv\Scripts\graphify.exe" extract $work --code-only --out $work
& "$env:TEMP\graphify-venv\Scripts\graphify.exe" cluster-only $work --no-label --no-viz
& "$env:TEMP\graphify-venv\Scripts\graphify.exe" export html --graph "$work\graphify-out\graph.json"
& "$env:TEMP\graphify-venv\Scripts\graphify.exe" tree --graph "$work\graphify-out\graph.json" --output "$work\graphify-out\GRAPH_TREE.html" --label "AI-Library 架构"
```

注意：PyPI 包名是 **`graphifyy`**（双 y），CLI 命令仍是 `graphify`。不要 `pip install graphify`，那是同名的另一个包。

## 为什么没接入项目

Graphify 是给 AI 编程助手用的"查图代替读仓库"技能，它的检索方式是**图遍历**（实体关系），不是向量检索。本项目书库问答需要的是"哪段原文和问题意思接近"，走的是 bge + Chroma 的向量召回，两者不能互相替代。这里只用它的 AST 建图能力做架构可视化，不引入运行时依赖。
