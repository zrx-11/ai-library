
### 10.4 `links.py`：链接收藏（607 行 / 25 个函数）

这是全项目最"脏"的模块，因为它的对手是六个平台各自的反爬策略。文件内的函数分成六组：分类 → 抓取 → 清洗 → 平台结构化提取 → 存档 → 兜底。

#### 函数索引

| 行 | 定义 | 作用 |
|---|---|---|
| 46 | `resolve_url(url)` | 短链还原（`b23.tv` → 真实 BV 号） |
| 57 | `classify(url)` | 判平台：先判例外路径，再查 `CARD_HOSTS` |
| 69 | `source_name(url)` | 平台显示名 |
| 77 | `is_blocked(html)` | 命中 `BLOCK_WORDS` 判为风控页 |
| 83 | `_platform_cookie(url)` | 取该平台在设置里存的 Cookie |
| 97 | `fetch_html(url, cookie)` | 带 UA 抓 HTML |
| 118 | `clean_tail(text)` | 去尾部推荐位/版权尾巴 |
| 129 | `enable_lazy_images(html)` | 把 `data-src` 等还原成 `src` |
| 156 | `localize_images(md, prefix)` | 正文图下载到本地并改写链接 |
| 183 | `is_wechat(url)` | 是否公众号文章 |
| 188 | `extract_wechat(html)` | 公众号正文抽取 |
| 202 | `extract_bili_opus(html)` | B 站图文动态抽取 |
| 232 | `bili_cover(html)` | B 站封面 |
| 248 | `_abs(base, url)` | 相对链接补全 |
| 253 | `extra_remote_images(md)` | 收集仍需远程的图（用于提示） |
| 265 | `save_web(url, ...)` | 通用网页存档主流程 |
| 329 | `extract_bvid(url)` | 从各种 B 站链接形态取 BV 号 |
| 335 | `_og_meta(html)` | 读 `og:` 系列元标签 |
| 349 | `_localize_images(md, ...)` | `localize_images` 的内部实现 |
| 374 | `_xhs_card(html)` | 小红书卡片解析（`__INITIAL_STATE__`） |
| 442 | `_fetch_with_cookie(url)` | 带 Cookie 的抓取封装 |
| 459 | `_douyin_card(html)` | 抖音卡片解析（`_ROUTER_DATA`） |
| 540 | `save_card(url, ...)` | 平台卡片存档（图文/视频） |
| 568 | `_bili_card_title(html)` | B 站卡片标题回填 |
| 585 | `_kuaishou_card(html)` | 快手卡片解析 |

#### 关键函数导读

**`classify()`（57–69）** — 顺序不能反。先判**例外路径**：B 站的 `/read/`（专栏）和 `/opus/`（图文动态）虽然域名是 bilibili，但内容形态是网页文章，必须走 `web` 分支；如果先查 `CARD_HOSTS`，这两类会被误判成视频卡片，抓回来的只有播放页。之后才查 `CARD_HOSTS`（抖音、小红书、B 站、微博、快手、知乎、微信读书），都不匹配才落到通用网页。

**`is_blocked()`（77–83）** — 命中"环境异常""访问过于频繁""去验证""captcha"这类词，**直接拒绝存档**，而不是把它们当正文存进去。这是整套抓取链里最重要的一个判断：存进去的验证页会成为一条"看起来有内容、实际是垃圾"的书目，污染检索。宁可失败并提示用户换链接。

**`localize_images()`（156–183）** — 把 Markdown 里的图片逐张下载到 `data/snapshots/imgs/`。两个细节：一是必须带 `Referer: https://mp.weixin.qq.com/`，否则微信的 `mmbiz.qpic.cn` 一律 403（防盗链按 Referer 判，不按 UA）；二是文件名用 `<prefix>_<毫秒>_<hash 后 5 位>.<ext>`，既避免重名，也保留一点可追溯性。下载失败保留原链接，不整篇失败。

**`_xhs_card()`（374–442）** — 小红书把笔记数据塞在 `window.__INITIAL_STATE__` 的 JSON 里。做法是正则截出这段 JSON 再 `json.loads`，然后**递归遍历**整个对象找 `images[].infoList[].url`，而不是写死某条路径——页面改版时路径会变，但"图片 URL 一定挂在某个 `infoList` 下"这个结构特征相对稳定。没有 JSON 时退回正则扫 `sns-webpic|sns-img|ci.xiaohongshu`。

**`_douyin_card()`（459–540）** — 抖音把数据放在 `window._ROUTER_DATA`，而且字符串里的斜杠被转义成 `\u002F` 或 `\/`，必须先反转义再解析。图取 `images[].url_list` 中含 `douyinpic` 的项，视频取 `"play_addr":{"url_list":["..."` 或含 `.mp4` 的项。

**壳页过滤** — 未登录时小红书和抖音返回的是"邀请你下载 App"的壳页。判断规则很土但有效：小红书标题不超过 20 字且含"生活兴趣社区"、正文含 `SHELL_MARKS`（"行吟信息科技""上海市黄浦区马当路388号""下载小红书"等）就清空；抖音标题不超过 12 字且含"抖音""登录"就判壳页。**这类判别式是我自己加的**，没有任何开源库提供。

#### 全文代码

[[CODE:links.py:1:607]]

### 10.5 `agent.py`：检索与生成（271 行 / 13 个函数）

#### 函数索引

| 行 | 定义 | 作用 |
|---|---|---|
| 31 | `set_vec_dir(path)` | 指定向量库目录（打包后指向可写目录） |
| 36 | `_get_embed()` | 懒加载 fastembed 模型 |
| 43 | `_get_collection()` | 懒加载 Chroma collection |
| 56 | `index_all(items)` | 全量建索引（幂等、64 条一批） |
| 103 | `_vector_retrieve(q, top_k)` | L2 向量检索 |
| 129 | `_keywords(text)` | 分词 + 停用词 + 中文 bigram |
| 145 | `_rule_retrieve(q, top_n)` | L1 规则检索（3-2-1 打分） |
| 180 | `build_context(q, top_k)` | 融合两路召回，返回上下文与证据 |
| 213 | `_client()` | OpenAI 兼容客户端（读设置里的 base_url/key） |
| 220 | `configured()` | 是否已配置模型 |
| 224 | `chat_stream(msgs)` | 流式对话 |
| 234 | `chat(msgs)` | 非流式对话 |
| 242 | `context_prompt(ctx, q)` | 拼 system prompt |

#### 关键函数导读

**`_get_embed()` / `_get_collection()`（36–43）** — 都用"首次调用才加载"的模式，且失败一次就不再重试。原因很实际：fastembed 首次使用要下载或加载模型权重（几十 MB），放在 import 阶段会让 Flask 启动多等十几秒；而在 exe 打包环境里这两个依赖本身不可用，捕获 `ImportError` 后把 `_VEC_OK` 置假，整条 L2 自动降级到 L1。

**`index_all()`（56–103）** — 文档一律是 `f"{title}\n{tags}\n{body[:400]}"`。截断 400 字是权衡：全书正文动辄几十万字，embedding 模型输入上限 512 token，多余的部分不会提升语义质量，反而拖慢建库。按 `id` 幂等去重，每 64 条 `upsert` 一次——一次提交几千条会让 Chroma 内存暴涨。

**`_vector_retrieve()`（103–129）** — `n_results=min(top_k*2, 50)` 先多取一倍再截断，是为了给后面的融合留候选。相似度用 `max(0, 1 - distance)`：Chroma 在 cosine 空间返回的是**距离**（0 最相似、2 最远），转成 0–1 的相似度才能和其他信号比较；`max(0, ...)` 是防止数值误差出现负数。

**`_keywords()`（129–145）** — 按 `[\s,，。；;、.!！?？:：'"“”《》]` 切分，再过滤两批停用词：一批是虚词，一批是**提问套话**（"请问/帮我/关于/什么/怎么/为什么/如何/哪些/介绍一下/总结/解释/分析/谈谈/你觉得/可以"）。这一步针对的是真实提问——用户问"请问有哪些关于傅里叶变换的资料"，去掉套话后剩下的"傅里叶变换""资料"才是有检索价值的词。中文词还要**追加所有连续二元组**（"傅里叶"→"傅里""里叶"），因为中文没有空格，二元组是成本最低的伪分词。

**`_rule_retrieve()`（145–180）** — 打分 `score = 3·title + 2·tags + 1·body`，`fmt == "problem"` 额外 +1。权重是**人工设定**的，不是训练出来的：标题命中通常意味着整条内容就是这个主题，权重最高；正文命中可能只是顺带提了一句，权重最低。这个形式和线性回归同构，但它没有参数学习过程，报告 6.2 节专门标注了这一点，避免答辩时被追问"你这是不是线性回归"。

**`build_context()`（180–213）** — 融合策略是 `for src in (vec, rule)`：向量优先、规则补位，按 `id` 去重，凑满 8 条就 `break`。**没有做分数加权融合**，因为 L1 的分数（3/2/1 累加）和 L2 的相似度（0–1）量纲完全不同，加权需要先归一化，而归一化本身会引入新的不确定性。优先级策略更简单、可解释，且出问题时容易定位是哪一路的锅。返回的 `meta` 带 id/title/tags/score/kind/snippet，前端据此渲染"命中哪几本书"——这是可演示的证据链。

**`chat_stream()`（224–234）** — `temperature=0.3`，低温度是为了让回答贴着检索内容走，减少发挥。SSE 每条 `data: {"chunk": ...}`，结束时 `data: {"done": true, "meta": ...}`。前端用 `EventSource`/`fetch` 的流读取逐块追加，用户看到字一个个出来。

#### 全文代码

[[CODE:agent.py:1:271]]

### 10.6 `weread.py`：微信读书同步（170 行 / 6 个函数）

#### 函数索引

| 行 | 定义 | 作用 |
|---|---|---|
| 15 | `_call(api_name, **params)` | 统一调用官方 Agent 网关 |
| 29 | `sync_shelf()` | 书架同步（在读/读过/想读） |
| 62 | `_fmt_sec(sec)` | 秒 → "h 小时 m 分钟" |
| 68 | `read_stats()` | 阅读统计（总计 + 本月） |
| 98 | `notebooks()` | 笔记本概览（含分页） |
| 138 | `book_notes(book_id)` | 单本划线 + 想法 |

#### 关键函数导读

**`_call()`（15–29）** — 走 `POST https://i.weread.qq.com/api/agent/gateway`，body 是 `{api_name, skill_version: "1.0.5", ...params}`，头里带 `Authorization: Bearer wrk-xxx`。`errcode` 非 0 就抛错。这是官方给 Agent 用的网关，不是逆向的私有接口——所以它不是"爬虫"，是"用官方通道取自己的数据"，这条边界很重要（报告 1.4 节讲过）。

**`notebooks()`（98–138）** — 唯一需要分页的接口。`hasMore` 为真就继续，游标是返回里的 `lastSort`。用 `while` 循环加游标而不是 `page=1,2,3`，因为书城类接口的分页常常不稳定（中间有删改会导致漏条）。最后按 `reviewCount + noteCount + bookmarkCount` 聚合排序，让"笔记最多的书"排在前面。

**`_fmt_sec()`（62–68）** — 阅读时长接口给的是秒，直接显示"3600 秒"没人看得懂。转成"1 小时 0 分钟"，并且对 0 值单独处理（避免"0 小时 0 分钟"这种别扭输出）。

#### 全文代码

[[CODE:weread.py:1:170]]
