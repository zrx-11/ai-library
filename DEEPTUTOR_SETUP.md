# DeepTutor 接入 ai-library 实施方案（最佳方案版）

> 当前状态（2026-12-19）：DeepTutor **已内置在项目根 `DeepTutor\`**（与 `ai-library\` 同级，`DeepTutor\.venv-dt`），`ai-library` 启动脚本与 `app.py` 默认按相对位置 `..\DeepTutor` 解析；旧文里的 `D:\AI-Projects\DeepTutor` / Desktop 路径仅为历史安装记录，不再是当前默认。

> 结论：DeepTutor（港大 HKUDS 开源，Apache-2.0，35k★）**可接入**。它不是可嵌入 Flask 的库，而是独立 Web 产品（FastAPI 后端 + Next.js 前端），采用「独立安装 + 桥接」方式。
> 用户已确认：**DeepSeek API**（OpenAI 兼容，完全支持）+ **Node.js 已安装** + **两方案并存**。

## 一、总体架构（两方案并存）

```
┌─ 方案1：DeepTutor 独立界面（自带多智能体 UI）────────────┐
│  deeptutor start → 前端 http://127.0.0.1:3782           │
│  后端 FastAPI http://127.0.0.1:8001                     │
└──────────────────────────────────────────────────────────┘
┌─ 方案2：书库内嵌「DeepTutor 深度解题」面板 ──────────────┐
│  ai-library (Flask :5000) ──subprocess──▶ deeptutor CLI │
│  题目OCR出LaTeX → deep_solve → 答案回填书库面板           │
└──────────────────────────────────────────────────────────┘
┌─ 增值：KB 知识库（答辩卖点）─────────────────────────────┐
│  deeptutor kb create/add → 书库 PDF/EPUB 建 RAG 知识源  │
│  实现「基于你的书的问答」                                 │
└──────────────────────────────────────────────────────────┘
```

## 二、安装（命令通道恢复后执行，或在新会话执行）

### 1. 建独立目录 + 独立 venv（避免与书库 OCR 的 transformers 4.57 冲突）
```bat
mkdir C:\Users\<user>\Desktop\DeepTutor
cd C:\Users\<user>\Desktop\DeepTutor
py -3.12 -m venv .venv-dt
.\.venv-dt\Scripts\Activate.ps1
```

### 2. 安装（PyPI 完整版，含 CLI + Web；需要 Node 20+ —— 用户已装）
```bat
pip install -U deeptutor
```

### 3. 初始化（配 DeepSeek API）
```bat
deeptutor init
```
按提示：
- 后端端口 8001、前端端口 3782（默认即可）
- LLM provider：选 **OpenAI 兼容（OpenAI-compatible）**
  - Base URL：`https://api.deepseek.com/v1`
  - API Key：`sk-...`（用户在 platform.deepseek.com 创建，**不要打印/泄露**）
  - Model：`deepseek-chat`（或 `deepseek-reasoner`，推理更强但慢）
- Embedding provider：可选 Skip（KB 功能需要时再配，可用 DeepSeek 不支持 embedding，建议本地 bge 或 Skip）
- Search provider：Skip

> 安全提示：API Key 只存在 DeepTutor 的 `data/user/settings/` 本地文件里，不提交、不打印。

### 4. 启动（两方案共用的服务）
```bat
deeptutor start
```
浏览器打开 http://127.0.0.1:3782 即方案1。Ctrl+C 停止。

## 三、书库桥接（方案2）——代码已预写好见下

核心：书库后端用 subprocess 调 DeepTutor CLI（跨 venv），把能力结果解析出来。
调用形态（官方支持）：
```
deeptutor run <capability> "<问题>" --format json   # NDJSON 输出
```
可用能力：`chat`、`ask_questions`、`deep_solve`、`deep_question`、`deep_research`、`visualize`、`math_animator`、`mastery_path`、`immersive_reading`、`course_study`、`audio_overview`。

### 桥接模块 agent_dt.py（放进 ai-library 目录）
> 已核实的调用细节（来源：DeepTutor 源码 deeptutor_cli）：
> - `run` 默认回答语言是英文，**必须加 `-l zh`**
> - `--format json` 输出是 **NDJSON 事件流**：每行一个 JSON 事件，`content` 字段为文本块，最终回答在 `metadata.call_role == "finish"` 的块里（chat/deep_solve）
> - 可用参数：`--kb 库名`、`--config key=value`、`--session 会话id`（多轮）
```python
"""agent_dt.py — DeepTutor 桥接：书库后端 → deeptutor CLI"""
import subprocess, json, os

DT_EXE = r"C:\Users\<user>\Desktop\DeepTutor\.venv-dt\Scripts\deeptutor.exe"
DT_HOME = r"C:\Users\<user>\Desktop\DeepTutor"   # runtime home（init 所在目录）

def _parse_ndjson(out: str) -> str:
    """解析 NDJSON 事件流，按序拼接最终答案文本（call_role=finish 优先）。"""
    texts = []
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except Exception:
            continue
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        role = str(meta.get("call_role") or "")
        content = str(item.get("content") or "")
        if role == "finish" and content.strip():
            texts.append(content.strip())
        elif item.get("type") == "content" and content.strip() and role != "narration":
            texts.append(content.strip())
    return "\n".join(texts).strip()

def dt_run(capability: str, message: str, timeout: int = 300, extra=None):
    """调用 DeepTutor 能力，返回 {ok, text, raw}。"""
    try:
        env = dict(os.environ)
        env["DEEPTUTOR_HOME"] = DT_HOME
        cmd = [DT_EXE, "run", capability, message, "-l", "zh", "--format", "json"]
        for k, v in (extra or {}).items():
            cmd += [f"--{k}", v]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           cwd=DT_HOME, env=env, encoding="utf-8", errors="replace")
        out = (p.stdout or "") + (p.stderr or "")
        text = _parse_ndjson(out)
        if not text:
            # 回退：取最后几行里的有效 JSON 文本字段
            for line in reversed(out.splitlines()):
                line = line.strip()
                if line.startswith("{"):
                    try:
                        d = json.loads(line)
                        t = (d.get("content") or d.get("text") or "")
                        if str(t).strip():
                            text = str(t).strip()
                            break
                    except Exception:
                        pass
        if not text:
            return {"ok": False, "text": ("无回答输出。CLI 末尾：\n" + out[-800:])}
        return {"ok": True, "text": text, "raw": out[-300:]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "text": f"DeepTutor 调用超时（>{timeout}s）。"}
    except FileNotFoundError:
        return {"ok": False, "text": "未找到 deeptutor.exe，请先完成 DeepTutor 安装（见 DEEPTUTOR_SETUP.md）。"}
    except Exception as e:
        return {"ok": False, "text": f"桥接失败：{type(e).__name__}: {e}"}
```

### app.py 加路由（插入合适位置）
```python
@app.post("/api/deeptutor")
def api_deeptutor():
    d = request.get_json(silent=True) or {}
    cap = (d.get("capability") or "chat").strip()
    msg = (d.get("message") or "").strip()
    if not msg:
        return jsonify(ok=False, text="问题为空")
    try:
        import agent_dt
        r = agent_dt.dt_run(cap, msg)
        return jsonify(ok=r["ok"], text=r["text"], capability=cap)
    except Exception as e:
        return jsonify(ok=False, text=f"桥接异常：{e}")
```

### 前端：题目页/Agent 面板加输入框 + 按钮（模板中加）
```html
<div class="upload">
  <select id="dt_cap">
    <option value="chat">Chat 问答</option>
    <option value="deep_solve" selected>Deep Solve 深度解题</option>
    <option value="ask_questions">Ask Questions 出题</option>
    <option value="mastery_path">Mastery Path 学习路径</option>
  </select>
  <input type="text" id="dt_msg" placeholder="输入问题（题目OCR结果可直接粘贴）" style="flex:1">
  <button class="btn" onclick="askDt()">DeepTutor 求解</button>
</div>
<pre id="dt_out" class="hint" style="white-space:pre-wrap;max-height:300px;overflow:auto"></pre>
<script>
async function askDt() {
  const msg = document.getElementById('dt_msg').value.trim();
  if (!msg) return alert('先输入问题');
  const out = document.getElementById('dt_out');
  out.textContent = 'DeepTutor 思考中…（首次调用较慢）';
  try {
    const r = await fetch('/api/deeptutor', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({capability: document.getElementById('dt_cap').value, message: msg})
    }).then(x => x.json());
    out.textContent = r.ok ? r.text : ('调用失败：' + r.text);
  } catch (e) { out.textContent = '请求异常：' + e; }
}
</script>
```

## 四、KB 知识库（答辩卖点，可选但强烈建议）

```bat
deeptutor kb create --name "我的书库"
deeptutor kb add "我的书库" --source "C:\Users\<user>\Desktop\ai-library\data\books"
deeptutor kb sync "我的书库"
deeptutor kb search "我的书库" "支持向量机 原理"
```
> KB 需要 embedding provider（DeepSeek 无 embedding 接口）。可选：Ollama 本地 embedding，或在 DeepTutor Settings 配一个 OpenAI 兼容 embedding（如火山方舟 doubao-embedding / siliconflow bge）。Skip 的话 KB 不可用，先保证 Chat/DeepSolve 演示。

## 五、演示流程设计（答辩脚本）

1. 打开书库 → 题目页 → 拍照上传手写数学题 → OCR 出 LaTeX ✅（已装）
2. 把 LaTeX 粘贴进「DeepTutor 深度解题」→ deep_solve 给出完整解题步骤（DeepSeek 推理）
3. 打开 DeepTutor 独立界面（3782）→ course_study / mastery_path 展示多智能体学习规划
4. （加分）KB 建库后问「《XX书》里关于XX的结论」→ 展示 RAG 溯源

## 六、风险与兜底

- DeepSeek API 需联网 + 有余额。现场断网兜底：Ollama 本地模型（另装，模型几GB）
- DeepTutor 首次启动 + 首次能力调用都偏慢（10-60s），演示前先预热一次
- 与书库 venv 隔离：两个 venv 互不干扰；桥接走 subprocess，不动书库进程
- 若 deeptutor start 的 Next.js 构建失败：确认 Node ≥20、网络可达 npm registry（国内可用镜像：npm config set registry https://registry.npmmirror.com）

## 七、待办清单（命令通道恢复后顺序执行）

- [ ] 验证 Bash 通道恢复 → 检测 node -v / py -3.12
- [ ] 安装 DeepTutor（第二节 1-4 步）→ 用 DeepSeek key 完成 init
- [ ] 用户现场确认 DeepTutor 前端 3782 可打开、Chat 可回答
- [ ] 落地 agent_dt.py + app.py 路由 + 前端面板 → 重启书库 → 实测 deep_solve
- [ ] （可选）KB 建库 + sync + 溯源问答
- [ ] （遗留）exe 内 OCR 最终验证 + 若通过则重打包 443MB 版


## 6. 知识库 RAG（基于你的书的问答）— 已完成

- Embedding：本地 Ollama bge-m3（本机已装 Ollama 0.40.11，pull bge-m3，1024 维，零 API 成本）
  - DeepTutor 配置：`config apply` {"embedding":{"provider":"ollama","model":"bge-m3","base_url":"http://127.0.0.1:11434/api/embed","dimension":1024}}
- 知识库：`deeptutor kb create "我的书库" --docs-dir C:\Users\<user>\Desktop\ai-library\data\books`
  - 10 文档，llamaindex，ready，已设 default
  - 注意：kb create 的库名是位置参数，`--name` 不存在
- 验证：`kb search "我的书库" "关键词"`；带库问答 `run chat "问" -l zh --kb "我的书库" --format json`（实测引用库内 txt 并如实回答，cost≈0.004 USD/次）
- 已知局限：书库内 5 本 126.6MB 数学 PDF 为扫描版（无文本层），llamaindex 标为 Unsearchable PDF page，RAG 取不到内容；需带文字层的 PDF/EPUB/MD/DOCX 才能进索引。演示建议导入一本有文本层的教材/讲义（md/pdf）再建库或 add。
- 书库前端：Agent 页 DeepTutor 面板新增「基于知识库」复选框，勾选后走 --kb "我的书库"。
