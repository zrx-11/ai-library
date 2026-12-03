# 17 接入第三方 OpenAI 兼容 API

## 17.1 缘起

手上多了一个中转站：`https://ai-api.minekuai.cn/v1`，每天一千万 tokens，说明是给项目内部测试与使用。

诉求只有一句：接进项目，然后继续。没说接到哪一层，也没说要不要换掉默认模型。

## 17.2 接口探测

### 17.2.1 可用性

`GET /v1/models` 返回 200，`data` 里只有一个 id：`deepseek-v4.1-flash-1017`。没有别的模型可选。

`POST /v1/chat/completions`（非流式）返回 200，回答正确，`usage` 里带 `reasoning_tokens`，说明这个模型会先想再答。

### 17.2.2 时延分布

同一句「一句话解释什么是过拟合」，连打 8 次流式请求：

| 序号 | 首字 | 总时长 | reasoning tokens |
|---|---|---|---|
| 1 | 1.78 s | 2.25 s | 22 |
| 2 | 66.11 s | 66.71 s | 35 |
| 3 | 1.50 s | 2.09 s | 41 |
| 4 | 3.06 s | 3.46 s | 29 |
| 5 | 1.90 s | 2.62 s | 47 |
| 6 | 1.76 s | 2.06 s | 28 |
| 7 | 2.07 s | 2.55 s | 57 |
| 8 | 1.83 s | 2.18 s | 55 |

中位数 2.40 s，最快 2.06 s，最慢 66.71 s。另有一次探测撞上 107 s。

**结论：平时比官方 DeepSeek 还快，但会偶发 60–110 s 的排队尖刺。**

### 17.2.3 关 thinking 的尝试

试过四个开关：`reasoning_effort: none`（反而 107 s，不用）、`minimal`（4.6 s）、`enable_thinking: false`（5.8 s）、`chat_template_kwargs: {"enable_thinking": false}`（2.6 s，最快但答案只有 62 字）。

关掉 thinking 单次能快四成左右，但 DeepTutor 的检索改写依赖推理，关了会掉检索质量。而且**配置层没有透传这些参数的入口**（`model_catalog.json` 只认 `extra_headers`，不认 `extra_body`），要用就得改 site-packages，代价大于收益。

## 17.3 配置落在哪

DeepTutor 的模型配置在 `D:\AI-Projects\DeepTutor\data\user\settings\model_catalog.json`，结构是 `services.llm.profiles[]` 加 `active_profile_id` / `active_model_id`。

做法是**新增一个 profile，不覆盖原来的**：

- id：`llm-profile-minekuai`，binding 仍用 `openai`，base_url 换成中转站，模型填 `deepseek-v4.1-flash-1017`
- 原 `llm-profile-agent-setup`（官方 `api.deepseek.com` + `deepseek-chat`）原样留着，随时可回去

**密钥只写在这个文件里，不写进 ai-library 仓库。** 该文件位于 DeepTutor 的 `data/` 下，DeepTutor 目录不是 git 仓库，不会被误提交。

改前备份 `model_catalog.json.bak-20261203`。

## 17.4 端到端实测

预热索引至 ready（103.9 s），同一会话三问，走 `/api/ask_stream`：

| 阶段 | 官方 deepseek-chat | 中转站 deepseek-v4.1-flash |
|---|---|---|
| 检索 | 3.89 s | 4.22 s |
| 首问首字 | 10.60 s | 19.62 s |
| 首问总 | 12.21 s | 25.82 s |
| 追问 1 首字 | 2.67 s | 13.01 s |
| 追问 1 总 | 4.64 s | 19.08 s |
| 追问 2 首字 | 2.76 s | 10.98 s |
| 追问 2 总 | 6.16 s | 34.47 s |

另一轮（带 20 s 空闲超时）更差：首问首字 45.54 s、总 60.91 s。

**答案本身没问题，慢在等。** DeepTutor 一轮问答内部要调好几次模型（改写、检索、汇总），每次调用都可能撞上尖刺，撞一次整轮就拖长几十秒。

## 17.5 一个真问题：90 秒硬编码

`deeptutor/services/llm/provider_core/openai_compat_provider.py` 里流式调用的空闲超时写死成 `idle_timeout_s = 90`。意思是：只要模型 90 秒没吐新字，才判失败。

排队 66 秒的请求会被静静等完；超过 90 秒的会被掐断，然后返回一句 `stream stalled for more than 90 seconds` 当成答案的一部分——不抛异常，上层重试也就不会触发。

**这是尖刺杀伤力被放大的原因。**

## 17.6 改了什么

### 17.6.1 空闲超时可配

把那一行改成从环境变量读，默认仍是 90，不设就等于没改：

```python
idle_timeout_s = int(os.environ.get("DEEPTUTOR_LLM_IDLE_TIMEOUT", "90") or 90)
```

文件头补 `import os`。

`start-ailib.ps1` 里设成 20：

```powershell
$env:DEEPTUTOR_LLM_IDLE_TIMEOUT = '20'
```

20 秒的依据是实测：正常首字 1.8–3.6 s，正常流式的 chunk 间隔远小于 20 s，只有撞尖刺才会长时间无输出。

这条对官方模型同样安全——实测回退后首问首字 6.99 s、追问 2.84 s，没有被误杀。

### 17.6.2 模型切换脚本

新增 `switch-model.ps1`（UTF-8 带 BOM）和 `switch-model.bat`（纯 ASCII 转发，沿用 `start-ailib.bat` 的老套路）。

- 不带参数：列出所有 profile，标出当前用的那个
- `switch-model.bat deepseek`：切回官方
- `switch-model.bat minekuai`：切到中转站
- 加 `-Restart`：切完顺手重启服务

脚本按 id、名称、模型名做模糊匹配，改的是 `active_profile_id` 和 `active_model_id` 两个字段。

**踩坑：PowerShell 5.1 的 `Set-Content -Encoding UTF8` 写出的是带 BOM 的 UTF-8**，Python 的 `json.load` 直接报 `Unexpected UTF-8 BOM`，等于把配置文件写坏。改成 `[System.IO.File]::WriteAllText($catalog, $text, (New-Object System.Text.UTF8Encoding($false)))` 才干净。已用首字节校验：切完文件以 `123`（`{`）开头，不是 `239,187,191`。

## 17.7 现在的默认

**默认仍是官方 deepseek-chat。**

理由只有一条：中转站的尖刺概率。8 次里 1 次、一轮问答 4–5 次调用，按这个概率接近一半的问答会明显变慢。1000 万 tokens/天 的额度是省钱，不是省时间。

要用额度就 `switch-model.bat minekuai -Restart`，觉得慢就 `switch-model.bat deepseek -Restart`。两个 profile 都在，切来切去不丢配置。

## 17.8 遗留

1. **尖刺没根治。** 20 s 超时只能让失败更快暴露，重试本身还是要花时间。如果中转站长期这样，这条路只适合当备用。
2. **没做自动降级。** 理论上可以在连续两次超时后自动切回官方，但那要改 sidecar 的状态机，且切换后 DeepTutor 的会话上下文会断。没做。
3. **密钥管理。** 现在是一份明文在 `model_catalog.json`。真要长期用，应该改成读环境变量或独立凭据文件，但那需要改 DeepTutor 的 provider 解析，暂缓。
4. **没验证额度计数。** 中转站后台能不能查用量、1000 万是不是按输入+输出合计，都没入口可查，只能估算。
</content>
