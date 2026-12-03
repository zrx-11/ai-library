# 22 · 把 OCR 换成 GLM-OCR

时间：2026-12-03 夜
起因：上一轮修好了 pix2tex 缺 torchvision 的问题，OCR 能跑，但识别质量不行。用户问「新开源的那个 mini 的 OCR 模型能不能用，评价说又快又好，前提是不用自己从头写」。


## 22.1 pix2tex 到底差在哪

先摆事实，再谈换不换。造了一组测试图：4 个公式各出干净版和翻拍劣化版（缩放 55%、高斯模糊、加噪、JPEG q62），另外造一张中文题干夹公式的题目块。

pix2tex 的结果：

1. `\frac{a+b}{c-d}` → `\frac{\partial+b}{C-Q}`：a 认成 ∂，c/d 认成大写 C/Q。
2. 积分式：`\int_0^\infty e^{-x^2}dx=\frac{\sqrt{\pi}}{2}` → 把 `dx` 认成 `Q X`，其余勉强对。
3. 求和式：`\sum_{n=1}^\infty` 的 n 认成 η，`n^2` 的 n 认成 r。
4. 分式函数 `f(x)=\frac{x^2+1}{x-1}`：唯一一张全对的。
5. 中文题目块：整段乱码，一个中文字都出不来。

4 张干净公式只对 1 张，劣化版更差。原因是 pix2tex 只吃纯公式图，训练分布里没有中文、没有排版上下文，对相似字形（a/∂、c/C、n/r）本来就分不清。


## 22.2 选型：GLM-OCR 0.9B

按「新、mini、又快又好」三条筛。PaddleOCR-VL、UniRec、dots.ocr、DeepSeek-OCR 都看过，最后选智谱的 GLM-OCR：

1. 规模：0.9B（CogViT 0.4B 视觉塔 + GLM-0.5B 解码器），bf16 权重 2.53 GB。
2. 许可：模型 MIT，代码 Apache-2.0，商用不卡。
3. 榜单：OmniDocBench V1.5 综合 94.62 排第一；UniMERNet 公式 96.5（PaddleOCR-VL-1.5 是 96.1，dots.ocr 90.0）；OCRBench 文本 94.0。
4. 官方速度（单卡单并发）：图片 0.67 img/s，PDF 1.86 pages/s。
5. 提示词固定三条：`Text Recognition:` / `Formula Recognition:` / `Table Recognition:`，整图进、按提示出文本或 LaTeX。
6. transformers 5.x 原生支持（`AutoProcessor` + `AutoModelForMultimodalLM`），不需要 vLLM、不开服务进程，符合「不要常驻后台」的要求。


## 22.3 权重下载：HF 直连不通，走 ModelScope

第一次用 `snapshot_download` 拉 `zai-org/GLM-OCR`，卡在 0 字节。实测：

1. `huggingface.co` 的 `model.safetensors` 走 CDN，8 秒读超时，实测 0.01 MB/s；hf-mirror 会 302 到 `cas-bridge.xethub.hf.co`，同样读超时。
2. 小文件（config.json、tokenizer.json）能下，说明不是完全断网，是大文件传输被掐。

改从 ModelScope 拉同源镜像 `ZhipuAI/GLM-OCR`（同样 MIT）：实测 32 MB/s，2.53 GB 两分钟下完。


## 22.4 两个性能坑，一个比一个离谱

照官方示例跑通后，第一张图 47 秒才出 119 个 token。查下来是两个独立问题，都跟模型本身无关。

### 22.4.1 patch_embed 的 Conv3d 占了 8.7 秒

分段计时视觉塔：

```
patch_embed: 7058 ms     ← 问题在这
rotary:      0 ms
block0:      3 ms
block0-3:    10 ms
post_ln+downsample+merger: 1 ms
```

`GlmOcrVisionPatchEmbed` 用的是 `Conv3d(3→1024, kernel=(2,14,14), stride 同核)`。在 Windows + cuDNN + sm_120 上这一步走了极慢路径，660 个 patch 要 8.7 秒；而后面 24 个 transformer 块总共只要 10 毫秒。

因为核大小等于步长、窗口互不重叠，这个卷积在数学上就是一次矩阵乘：`(N, 3×2×14×14) @ (588, 1024)`。直接替换 forward：

```python
h = hidden_states.view(-1, 3, 2, 14, 14).flatten(1)
(h @ weight.view(1024, -1).t() + bias)
```

验证：与原 Conv3d 输出余弦相似度 0.999997，最大绝对差 0.03125（bf16 舍入量级）。耗时 8.76 s → 0.2 ms。

### 22.4.2 transformers 的 generate 没接上 KV cache

替换 patch_embed 后还是慢：177 token 的前缀 330 ms/token，1038 token 的全屏图 1893 ms/token，而且耗时跟前缀长度成正比——典型的每步重算全长。

1. `model.generate(use_cache=True)` 和 `use_cache=False` 一样慢（7.91 s vs 8.05 s），说明开关没生效。
2. 手动用 `DynamicCache` 做一次 prefill，cache 里确实有 16 层、K 形状 `(1, 8, 177, 128)`；接着一步一个 token 手动前向，稳定 20 ms/token。
3. 结论：模型支持缓存，是 `generate()` 对 glm_ocr 这个 mrope 架构的接线有问题。

于是自己写贪心解码：prefill 一次，之后每步只喂 1 个 token + 递增的 `position_ids`，命中 cache 就停。20 ms/token。


## 22.5 接进书库

1. 后端模块 `ocr_vlm.py` 整个重写（原来是给 MiniCPM-OCR 留的壳，模型从没落地）。对外接口不变：`available()` / `missing()` / `ocr(path, mode)` / `stats()`，所以 `problems.py` 的 `import ocr_vlm` 一行没动。
2. `problems.py`：只改文案（`ocr_name()` 返回「GLM-OCR 0.9B」），`auto` 分支仍然是「模型在就用 VLM，否则退回 pix2tex」。
3. 图片长边超过 1280 先缩小：patch 数直接决定 prefill 时间，翻拍照动辄 4000px。可用 `AILIB_OCR_MAX_SIDE` 调。
4. 闲置 300 秒自动卸模型还显存（沿用原逻辑，8G 卡上跟 bge-m3 共存需要）。
5. 顺手修了首页一个老 bug：题目卡片原来把整段文本丢给 `katex.render()`，混排文本会直接失败、退回纯文本。现在按 `$…$` / `$$…$$` 切开分别渲染。
6. 还发现首页只加载了 `katex.min.js`，**没加载 katex 的 CSS**，导致 MathML 备用层和正常排版层同时画出来，公式看着像重影（积分式被拆成「2 π √」三行）。补上 CDN 样式表，并兜一层 `.katex-mathml{display:none}`。


## 22.6 实测

同一组图、同一台机器（RTX 5060 Laptop 8G / 8151 MiB）：

| 图 | pix2tex | GLM-OCR |
|---|---|---|
| `(a+b)/(c-d)` | 错（∂ / C / Q） | `\frac{a+b}{c-d}` |
| 积分式（含劣化版） | 错（dx→Q X） | 全对 |
| 求和式（含劣化版） | 错（n→η、r） | 全对 |
| 分式函数 | 对 | 对 |
| 中文题干+公式块 | 乱码 | 中文与公式都对 |
| 单张耗时 | 0.16–0.49 s | 0.5–1.2 s（缓存热） |
| 显存 | ~1 GB | 2.37 GB 峰值 |

接入后端到端（`POST /api/upload_problem`）：

1. 首次调用 8.72 s（含模型加载 7 s）。
2. 第二张 1.32 s。
3. 返回的 `latex` 字段直接进库，题目页 KaTeX 正常渲染。
4. 冷启动最慢一次实测 25.6 s（CUDA 上下文 + 权重冷读），页面提示按「首次 10–30 秒，之后 1–3 秒」写。

结论：换。慢 2 倍换来的是能不能用的问题——pix2tex 的错，错在字形，用户拿到手还得自己改公式；GLM-OCR 出的 LaTeX 能直接用。


## 22.7 遗留

1. 图表类截图（如训练曲线那种）用 `Formula Recognition:` 会陷入 `c c c c…` 重复，用 `Text Recognition:` 正常。默认走 text 模式，暂时不处理。
2. 表格提示词（`Table Recognition:`）没测。
3. 模型权重 2.53 GB 在 `models/GLM-OCR`，不进 git。
4. 8G 显存下与 bge-m3 同进程共存未压测，满载时可能触发 OOM 降级（代码里已写显存不足缩图重试）。
