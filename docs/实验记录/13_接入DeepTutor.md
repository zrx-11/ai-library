# 13 把书库检索接进 DeepTutor

DeepTutor 是 HKUDS 开源的学习助手（agent-native，带 RAG、学习记忆、多智能体解题）。这一节记录怎么让它的检索工具直接用 ai-library 的索引，而不是把 6,608 份 PDF 再灌一遍。

## 13.1 为什么走 provider，不灌库

DeepTutor 默认的 llamaindex provider 会自己切块、自己算 embedding、自己建向量库。照那条路走，同一批 PDF 要重建一次索引：切块参数不同（它按 token，我们按 512 字重叠 64）、中文没有 jieba 分词、没有 BM25 融合、没有 bge-reranker 重排，还要再占十几 GB。E8 到 E11 那四层去重与版本识别的成果也全部作废。

DeepTutor 本身给了另一条路：它已经支持 `lightrag-server`、`ima`、`weknora`、`kiwix` 这几种"连接指针"型 KB——文档和索引都在外面，DeepTutor 只存一个地址，检索时通过 HTTP 问过去。照这个模式加一个 `ai_library` provider，改动面最小，语义也最对：**索引的所有权留在 ai-library**。

## 13.2 改了哪几处

DeepTutor 是 pip 安装的（`deeptutor 1.6.15`，装在 `D:\AI-Projects\DeepTutor\.venv-dt`），所以直接改 site-packages。改动前的原文件备份在 `_patch_backup/`，改后的完整文件归档在 `_patch_ai_library/`。

| 文件 | 改动 |
| --- | --- |
| `services/rag/pipelines/ai_library/pipeline.py` | 新增。实现 `search` / `initialize` / `add_documents` / `delete` 四个方法，检索走 `POST {server_url}/api/rag_search` |
| `services/rag/pipelines/ai_library/__init__.py` | 新增。导出 pipeline |
| `services/rag/factory.py` | 加 `AI_LIBRARY_PROVIDER` 常量、进 `KNOWN_PROVIDERS`、进 `version_matches_provider` 的排除集、加 `_build_pipeline` 分支 |
| `knowledge/kb_types.py` | 加 `AI_LIBRARY_KB_TYPE`，进 `CONNECTED_KB_TYPES`（让 manager 跳过建索引、跳过孤块清理、跳过 embedding 对齐）与 `__all__` |
| `knowledge/manager.py` | 加 `register_ai_library_kb(name, server_url, book, top_k, rerank)` |
| `api/routers/knowledge.py` | 加 `POST /knowledge-bases/probe-ai-library` 与 `POST /knowledge-bases/connect-ai-library` |

`initialize` 与 `add_documents` 直接抛错，`delete` 只返回 True 不删对方的库——这三条是为了让"这里不能灌文档"在接口层就显式失败，而不是悄悄写进一个空目录。

## 13.3 映射关系

ai-library 的每条命中带 `book / chapter / page_start / page_end / text / versions`，转成 DeepTutor 的 source：

```
[1] 机器学习-周志华-书签带目录 · 6.7 · p.153
[书] 机器学习-周志华-书签带目录 > 6.7
.对核函数的研究更早，Mercer 定理[...] 可追溯到1909 年……
```

`versions`（E11 识别出的同组其他书名）保留在 source 里，但没有接进 DeepTutor 的引用卡片——它的 citation 结构没有这个字段，硬塞会被前端丢掉。

`book` 参数可以绑到单个 KB：建一个 `ai-library-机器学习` 的指针，检索就只在那本书里走。这是把方案 B 的"显式选书"从网页搬到了 DeepTutor 的 KB 列表里。

## 13.4 实测

注册两个指针（`ai-library-全库`、`ai-library-机器学习`），后端 8001、前端 3782 都拉起来：

| 场景 | 命令 | 结果 |
| --- | --- | --- |
| 列库 | `deeptutor kb list` | 三个库，`ai-library-全库` 为默认，provider 显示 `ai_library` |
| 全库检索 | `deeptutor kb search ai-library-全库 "梯度下降 学习率"` | 命中《机器学习个人笔记完整版v4-21》4.4 梯度下降法实践2-学习率 p.52、《动手学深度学习》11.3.3 自适应方法 p.468 |
| 限书检索 | `deeptutor kb search ai-library-机器学习 "支持向量机 核函数"` | top-1 落在周志华《机器学习》6.7 核函数 p.153 |
| 前端 | `http://localhost:3782/knowledge-bases` | Knowledge Center 列出三个库，两个 ai-library 指针带 `Ai_library` 标签 |

延迟 776–864 ms，与直接调 Flask 接口一致，多出来的是 DeepTutor 这层的序列化开销。

## 13.5 现在的边界

1. **LLM 没配**。DeepTutor 启动日志一直在报 `No active LLM model is configured`。检索通了，但"带引用的问答"要等用户在 Settings → Catalog 里填一个 OpenAI 兼容的 key（装的时候留的说明是 DeepSeek）。不配就只能用 `kb search` 这种纯检索，不能聊天。
2. **界面显示 0 docs**。连接指针在本地没有文档，Knowledge Center 的 `0 docs` 是正确反映，不是空库。这一点容易被误读成"没接上"，实际检索是通的。
3. **改的是 site-packages**。`pip install --upgrade deeptutor` 会覆盖掉这六处改动。重装后把 `_patch_ai_library/` 里的文件按原路径覆盖回去即可，`_patch_backup/` 是回滚用的原件。
4. **DeepTutor 的 embedding 是 ollama bge-m3**，和我们的 bge-m3 同模型但不同索引。两边向量不通用，走 provider 就绕开了这个问题；如果哪天想让它读我们的 faiss，维度对得上（1024）但归一化与切块口径不同，不能直接混用。
5. **`my 书库`（10 份文档 / 3,384 块）与 ai-library 并存**。它是早前灌进去的一小批，留着当对照；要做正式问答，默认库应该设在 `ai-library-全库` 上（现在已经是默认）。

## 13.6 复跑

```powershell
# 书库侧先起来
cd D:\AI-Projects\ai-library
$env:PORT="5077"; venv\Scripts\python.exe app.py

# DeepTutor 侧
cd D:\AI-Projects\DeepTutor
.\.venv-dt\Scripts\python.exe -m deeptutor_cli start --no-browser
# 后端 8001，前端 3782

# 注册指针（幂等：同名会报已存在）
.\.venv-dt\Scripts\python.exe -m deeptutor_cli kb list
```

注册走 HTTP：

```powershell
$body = '{"name":"ai-library-全库","server_url":"http://127.0.0.1:5077","book":"","top_k":6,"rerank":true}'
Invoke-RestMethod -Uri "http://127.0.0.1:8001/api/knowledge-bases/connect-ai-library" -Method Post `
  -Body ([System.Text.Encoding]::UTF8.GetBytes($body)) -ContentType "application/json"
```
