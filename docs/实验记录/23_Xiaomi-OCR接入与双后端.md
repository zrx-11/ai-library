# 23 · 接第二家 OCR：Xiaomi-OCR-0，并做成界面可选

时间：2026-12-03 夜（接 22 号之后）
起因：用户问「和小米的那个 0.8B 的比呢」，随后给的要求是「先都接通，然后比对一下哪一个更符合作业的要求（要求作业进行者写程序相关深度学习的算法），如果都保留然后再 OCR 界面可以选用哪个模型跑」。

这句「作业要求写程序相关深度学习的算法」决定了评测样本：光比公式不够。作业里出现的是代码、缩进、矩阵下标、`__init__` 这种双下划线，OCR 要么整段漏掉，要么把 `idx(i+1, j)` 抄成 `idx(i, j)`——后者在代码里等于换个意思。所以这一轮的评测集在 22 号那 10 张公式/题块图之外，加了库里已有的两张真题图：一张 53 行的 Python 代码截图（深色主题）、一张手机翻拍的训练曲线。


## 23.1 小米这个模型是什么

1. 名字与来源：`xiaomi-research/Xiaomi-OCR-0`，小米 2026-10-30 开源，Apache-2.0。ModelScope 与 HuggingFace 同源，另有第三方转载 `SeerRay-Lab/Xiaomi-OCR-0`。
2. 规模：0.8B，bf16 权重 1.67 GB，比 GLM-OCR 的 2.53 GB 小三分之一。
3. 架构：基座 Qwen3.5-0.8B，`Qwen3_5ForConditionalGeneration`。24 层里 18 层 linear attention（gated delta net）+ 6 层 full attention，hidden 1024，词表 248320；视觉塔是 Qwen3-VL 那套 patch16 + spatial merge 2。
4. 提示词是整句自然语言，不是 GLM 那种短标签：
   1. 文本区域：`Extract the text in the image.`
   2. 整页文档：官方那段 markdown 提示词（表格 OTSL、公式 LaTeX、按阅读顺序）。
   3. 公式：`Identify the formula in the image and represent it using LATEX format.`
   4. 表格：`Parse the table in the image into OTSL.`
5. 榜单（小米模型卡里同一张表，含 PP-DocLayoutV3 版面检测整条管线）：
   1. OmniDocBench v1.6：96.83，总榜第二、1B 以下第一。
   2. Real5（模拟翻拍、弯曲、光照、倾斜）：95.24，同表第一；GLM-OCR 是 90.32。
   3. Wild：87.94；GLM-OCR 85.08。
   4. 公式 UniMER-Test：97.84。
   5. 表格 PubTabNet：92.27。
6. 口径提醒：GLM-OCR 在 22 号引的 94.62 是 OmniDocBench **V1.5**，v1.6 重测是 95.22；两家数字不是同一张表跑出来的，只能当参考，不能当结论。真正的判断放在 23.6 的本机数据。


## 23.2 下载：还是走 ModelScope

HF 直连拉大文件的老问题没变（22.3 节记过：0.01 MB/s、hf-mirror 302 到 xethub 也超时）。直接打 ModelScope：

1. 文件清单：`model.safetensors` 1666 MB、`tokenizer.json` 19.1 MB、`chat_template.jinja`、`config.json`、`processor_config.json`、`tokenizer_config.json`、两份 README 和示例图。
2. 实测 26–27 MB/s，1.67 GB 一分钟出头下完，落到 `models/Xiaomi-OCR-0`。
3. 脚本合并成一个：`scripts/download_ocr_model.py --model glm|xiaomi|all`，`--dest` 可改根目录。断点续传沿用「`.part` + Range」的老写法。原来的 `download_glmocr.py` 删掉，README 三处引用一并改。


## 23.3 接入改造：从「一个后端」到「三个后端可选」

原来的 `problems.py` 只有一条判断链：`AILIB_OCR_BACKEND` 是 `vlm` 就用 `ocr_vlm`，否则 pix2tex。加第二家之后改成注册表：

1. `_BACKENDS = {glm, xiaomi, pix2tex}`，每项带模块名与显示名；`_ORDER` 决定 `auto` 时的优先级（glm → xiaomi → pix2tex）。
2. 对外接口全部带可选 `backend` 参数：`ocr_available(backend=None)`、`ocr_missing(backend=None)`、`ocr_latex(path, mode=None, backend=None)`、`ocr_name(backend=None)`、`list_backends()`。不传就按环境变量/优先级走，老调用点不用改。
3. `ocr_xiaomi.py` 与 `ocr_vlm.py`（GLM）接口对齐：`available / missing / ocr / stats`。import 不加载模型，第一次真识别才 `from_pretrained`，闲置 300 秒卸掉。
4. `app.py`：`/api/upload_problem` 读表单里的 `engine` 字段（`glm`/`xiaomi`/`pix2tex`，非法值忽略）；`/api/ocr_status` 返回 `engines` 列表和两家各自的 `stats()`；首页把 `ocr_engines`、`ocr_default` 传给模板。
5. 前端：题目页签加一个下拉框，选项带「未就绪」标记，选中的后端写进 `localStorage`，上传时随 `FormData` 发 `engine`；提示行按选中的模型显示各自的耗时预期，选到不可用的后端会把上传按钮置灰。
6. 默认仍是 `auto`（glm 优先）：GLM 快 5–8 倍，日常整题够用；代码长图这种要完整的场景手动切小米。


## 23.4 顺手修掉 GLM 后端的三个坑

接第二家的时候回头压测 GLM，压出三个问题，都不是模型本身，是接入层的。

### 23.4.1 自写解码循环没套 inference_mode，长图直接爆显存

1. 现象：235×192 的小公式图正常；1456×1500 的代码截图报 `CUDA out of memory`，提示 `14.40 GiB is allocated by PyTorch`——8 GB 的卡，靠 Windows 共享显存硬撑到 14 GB 才崩，前面还伴随「识别出个 `$` 就结束」的怪结果。
2. 定位：`_generate()` 里 `_model(**inputs, cache=..., use_cache=True)` 没套 `torch.inference_mode()`，autograd 把 24 层、2036 个 token 的中间激活全留在计算图里；短图看不出来，长图必崩。
3. 修法：prefill 和整个解码循环包进一个 `with torch.inference_mode():`。同一张图：峰值显存 14.41 GB → 2.93 GB，耗时 22 s（报错重试后截断）→ 15.8 s 出完整 553 字符。

### 23.4.2 小图不放大，模型只吐一个 `$`

1. 现象：`f1_frac_clean.png`（235×192）和 `f2_int_clean.png`（627×226 的宽条）识别结果都是一个 `$`。
2. 定位：视觉侧按 28×28 一格，235×192 只分到 8×6 个 token，模型读不出内容。放大到 470×384 立刻正确（`\frac{a+b}{c-d}`）。
3. 修法：加 `MIN_SIDE`（默认 480，`AILIB_OCR_MIN_SIDE` 可调），长边小于它就等比放大。

### 23.4.3 纯公式条用 Text Recognition: 会失败，换 Formula Recognition: 才对

1. 现象：修完上一条，`f2_int_clean` 放大到 1024 长边仍然只出 `$`；同一张图换 `Formula Recognition:` 直接出对的积分式。
2. 修法：`ocr()` 里加兜底——按 text 模式清理后内容不足 4 个字符，就再用 formula 提示词跑一遍，有内容就用它。代价只在失败时多一次 0.2–0.3 秒。


## 23.5 小米后端的两处适配

1. 输出分隔符：模型习惯用 `\(...\)` / `\[...\]`，前端 KaTeX 只认 `$...$` / `$$...$$`，在 `_clean()` 里统一换掉；`\[2pt]` 这种换行间距前头还有一个反斜杠，用负向后视避开。顺手清掉模型偶尔补的 `\tag{1}`。
2. 分辨率：沿用同一套 `MAX_SIDE=1280` / `MIN_SIDE=480` / 闲置卸载，小米自己的 processor 还会再做一次 smart_resize。


## 23.6 本机 A/B

机器：RTX 5060 Laptop 8G（8151 MiB），torch 2.9.1+cu128，transformers 5.24.1。样本 12 张：8 张公式（4 式 × 干净/劣化）、2 张中文题块（干净/劣化）、2 张真图（代码截图、训练曲线）。

| 样本 | GLM-OCR 0.9B | Xiaomi-OCR-0 0.8B |
|---|---|---|
| `\frac{a+b}{c-d}`（干净/劣化） | 对，0.41–5.96 s | 对，3.44–10.00 s |
| 积分式（干净/劣化） | 对，0.71–0.89 s | 对，3.76–6.38 s |
| 求和式（干净/劣化） | 对，0.76–1.13 s | 对，4.52–6.21 s |
| 分式函数（干净/劣化） | 对，0.55–0.56 s | 对，3.53–4.60 s |
| 中文题干+公式（干净/劣化） | 对，1.32–1.37 s | 对，7.79–11.68 s |
| 代码截图 53 行 | **漏 35 行**，553 字符，7.37 s | **完整**，1562 字符，82.60 s |
| 训练曲线翻拍 | 3 个标签，50 字符，1.16 s | 1 个标签，22 字符，32.75 s |
| 峰值显存 | 2.93 GB | 1.94 GB |
| 冷启动加载 | 约 5 s | 约 2–5 s |

准确率上的实话：

1. 公式这一档两家打平，8 张全对，LaTeX 只是括号写法不同（GLM 爱写 `e^{-x^{2}}`，小米写 `e^{-x^2}`），渲染结果一样。
2. 中文题块都完整；小米的 `$[0, 2\pi]$` 把区间整体包进公式更规范，GLM 写成 `[0，2 $ \pi $]`，逗号还是全角。
3. 代码截图是分水岭。GLM 从第 10 行开始出，前面 `import`、`class PoissonSolver`、`_build_base_matrix` 全丢，还把 `A[idx(i, j), idx(i+1, j)]`、`idx(i-1, j)` 抄成同一个 `idx(i, j)`——矩阵下标一错，这段代码就不是原意了。小米从第一行出到最后一节，`__init__` 的双下划线、docstring、三类边界条件都在，唯一毛病是每行之间插了空行（markdown 段落习惯），不影响读。
4. 曲线图两家都弱：GLM 多认了 `Test Accuracy` / `Train Epochs` 两个轴标签，小米只出标题。图表本来就不是这两家的训练目标。

速度上的实话：

1. 小图 GLM 0.4–1.4 秒，小米 3.4–11.7 秒，差 5–8 倍。
2. 全屏代码图 GLM 7.4 秒，小米 82.6 秒。小米慢在 decode：transformers 找不到 `causal_conv1d` 和 `flash-linear-attention`，18 层 linear attention 全走参考实现，实测约 150 ms/token（GLM 是 20 ms/token）。
3. 试过补这两个核：`triton-windows 3.5.1` 装上了，`flash-linear-attention` 0.6.0 和 0.3.2 的 wheel 里都没有 `fla.ops`（`ModuleNotFoundError: No module named 'fla.ops'`），transformers 的 `is_flash_linear_attention_available()` 仍返回 False。为免留个半残的包影响判断，两个都卸了，环境回到装之前。


## 23.7 结论：谁更符合作业要求

用户的作业要求是「自己写程序实现深度学习算法」，题面里必然夹代码、下标、函数名。按这个口径：

1. **代码/长文本截图选 Xiaomi-OCR-0**。它把 53 行抄全，GLM 漏了 35 行还把矩阵下标抄错。抄错下标比漏行更麻烦——漏行一眼能看出来，下标错了要对着原图逐字核。
2. **纯公式、整题快查选 GLM-OCR**。8 张公式全对，0.4–1.4 秒出结果，是日常刷题的速度；小米要等 3–12 秒。
3. **显存紧的时候选小米**。1.94 GB vs 2.93 GB，8 GB 卡上跟 bge-m3 共存更宽松。
4. 两个都留，界面上选。默认给 GLM（快），要做代码类作业的 OCR 就切小米。这也是用户原话里「如果都保留，界面可以选用哪个模型跑」的落地方式。


## 23.8 遗留

1. 小米的 decode 速度没解决。要提速得让 `fla.ops` / `causal_conv1d` 在 Windows + sm_120 上真跑起来，目前没找到可用 wheel；退路是换 GGUF（Ollama 上有 `richardyoung/xiaomi-ocr-0` 的 Q4_K_M 0.54 GB），但那是常驻服务 + 量化掉精度，跟「不要常驻后台」的既有偏好冲突，暂不做。
2. 小米对图表类截图只出标题，比 GLM 还少；这类图本来就该走别的路子（多模态问答），不指望 OCR。
3. 代码截图里小米每行之间插空行，直接粘进 Markdown 会显得松散；要不要在 `_clean()` 里按「连续短行 + 空行」判定压缩，等真用出问题再说。
4. 两家的 `table` 模式都没测，库里暂时没有表格题图。
5. 权重 `models/Xiaomi-OCR-0`（1.67 GB）不入 git，`.gitignore` 已补。
