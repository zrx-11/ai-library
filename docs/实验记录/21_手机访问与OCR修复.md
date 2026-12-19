# 21 手机访问与 OCR 缺件

## 21.1 两个问题先落到根上

截图里那句报错很容易被读成「OCR 没装」。查下来不是。

第一件事，**缺的是 torchvision，不是 pix2tex**：

1. `pip show` 的结果是 `torch 2.9.1+cu128` 在、`pix2tex 0.1.4` 在、`PIL` 在；
2. `torchvision` 那一行根本没有；
3. `pix2tex` 自己的依赖表（`pip show pix2tex` 的 `Requires`）里**没有 torchvision**——所以 pip 认为装完就完事；
4. 可 `pix2tex.cli` 一 import 就要 `torchvision.transforms`，于是拖到真正点识别才炸 `ModuleNotFoundError`。

第二件事，**Flask 这边早就开了局域网**：

1. `app.run(host=os.environ.get("AILIB_HOST", "0.0.0.0"), port=port)`；
2. `Get-NetTCPConnection -LocalPort 5077` 显示监听在 `0.0.0.0:5077`；
3. 启动横幅也打印了 `http://10.150.156.229:5077`。

所以手机连不上，问题不在监听地址，而在防火墙或网络本身。

## 21.2 OCR：先修误报，再补缺件

`problems.py` 原来的 `ocr_available()` 只做了一件事：`import pix2tex`，成功就返回 `True`。它不查 torchvision，也不加载模型，于是页面顶部写着「OCR 可用」，一点就弹「OCR 不可用」。这是误报，不是偶发。

改法有三条：

1. **按真实 import 链查依赖**：`_DEPS = ("pix2tex", "torchvision")`，用 `importlib.util.find_spec` 逐个查，缺哪个都算不可用；
2. **只查 spec，不 import**：`find_spec` 不加载 DLL，页面渲染不会被 torch 拖慢十几秒；
3. **把缺的名字写进 `_ERR`**：弹框直接显示「缺少 torchvision」，而不是让人去猜。

补件这一步按 torch 的版本对：torch 2.9.1 配 torchvision 0.24.1，走 cu128 源装，9.6 MB。

```
pip install torchvision==0.24.1 --index-url https://download.pytorch.org/whl/cu128
```

实测：

| 项目 | 结果 |
| --- | --- |
| `ocr_available()` | `True`，`ocr_missing()` 返回空列表 |
| 模型实例化 | 0.8 s（权重早就在本地，第一次才会等下载） |
| 对 `data/problems/eb8f…png` 实跑 | 42.2 s 返回 LaTeX，无异常 |

42 秒里大头是 `import torchvision` 那一下（24.9 s）加推理。第一次点识别慢，是正常的。

顺带一个结论：那张图返回的 LaTeX 是 `\frac{\mathrm{aR}}{\prod_{n=1}^{n+n}}` 这种乱码。原因是**输入是翻拍的屏幕照**，不是干净公式图。引擎通了，识别质量另说。

## 21.3 局域网：能通的三个前提

手机要进来，三件事得同时成立：

1. **服务监听在对外网卡**——已经是 `0.0.0.0`，这条过；
2. **Windows 防火墙放行入站**——当前网络是「公用」，公用配置默认拦入站；机器上已有的 `python.exe` 入站规则只覆盖 `C:\Users\<user>\AppData\Local\Programs\Python\Python312\python.exe`，而这个进程正好就是这个 exe，所以大概率本来就是通的；
3. **路由器/校园网不隔离设备**——这条最容易被忽略。当前网卡是「以太网」`10.150.156.229/16`，`WLAN` 只有 `169.254.x`（未连）。如果手机走的是校园 WiFi，而电脑插的网线，两边不在一个广播域里，防火墙放行也没用。

为了不让人靠猜，做了两件事。

第一，加一张 `/lan` 页：把局域网地址、二维码、复制按钮摆在一起，手机相机一扫就进。二维码用 `segno` 现生成，SVG 直接内联进 HTML——独立当图片请求时 segno 不写 `xmlns`，浏览器会认成坏图，这个坑绕开了。

第二，加一个提权脚本，只在需要时跑：

1. `allow-lan.ps1`：`New-NetFirewallRule` 放行 TCP 5077，域/专用/公用三种配置都放行；
2. `开放局域网.bat`：双击后弹 UAC，点「是」即可，不用自己去开防火墙面板。

## 21.4 手机端：三套模板的断点

原来的断点只有 `rag_search.html` 有（760 / 520），`index.html` 有一个 820 的侧栏收窄，`reader.html` 一个都没有。手机上打开首页，228px 的侧栏先吃掉六成宽。

改动按页面分：

### 21.4.1 公共部分

1. 三个模板的 `viewport` 都补 `viewport-fit=cover`，刘海屏不再压字；
2. 加 `-webkit-text-size-adjust: 100%`，横屏转竖屏不跳字号；
3. 输入框在窄屏统一 16px——iOS 上小于 16px，一点输入框就整页放大，这条最影响手感；
4. 按钮给最小高度：主按钮 42px，`ghost` 38px，`mini` 32px。

### 21.4.2 首页

1. ≤620px 时侧栏直接 `display: none`，改成底部标签栏（书架/链接/读书/题目/Agent/设置），拇指够得着；
2. 底部栏高度固定、`top: auto`——第一版忘了清掉全局 `nav` 的 `top: 63px`，`fixed` 加 `bottom: 0` 直接撑成一整屏黑块；
3. 书架网格从 `minmax(170px)` 降到 `minmax(108px)`，390 宽能排三列；
4. 导入区改成上下两行：图标 + 文案一行，两个按钮一行；
5. DeepTutor 那一排（下拉 + 输入 + 勾选 + 求解）在窄屏竖排。

### 21.4.3 检索页

1. 搜索条 `position: sticky` 常驻顶部，翻到第十条还能直接改词重搜；
2. 检索按钮独占一行，不被下拉框挤出屏幕；
3. 「限定书名」和「清除」并排，省掉一行；
4. 书页浮层在手机上铺满整屏（去掉 24px 外框和圆角），高度用 `100dvh` 避开地址栏回弹；
5. 浮层头部按钮换行显示，标题独占一行。

### 21.4.4 阅读页

1. 正文边距从 38/46 收到 20/18；
2. 表格横滑，不撑破页面；
3. 阅读区高度跟 `dvh` 走。

## 21.5 实测

统一用 Edge headless + CDP `Emulation.setDeviceMetricsOverride`，390×844、`mobile=true`、2 倍图。

| 页面 | 视口 | `scrollWidth` | 横向溢出元素 |
| --- | --- | --- | --- |
| `/lan` | 390 | 390 | 无 |
| `/` | 390 | 390 | 无 |
| `/rag`（空态） | 390 | 390 | 无 |
| `/rag`（带结果，8 条） | 390 | 390 | 无 |

桌面回归：1280 宽下首页 `scrollWidth=1265`（有滚动条，正常），检索页 1280，布局与改动前一致。

局域网可达性：从本机用内网 IP 请求 `/`、`/rag`、`/lan`，三个都是 200。

## 21.6 没解决的和要注意的

1. **手机第一次进要等索引预热**：重启后必须 `POST /api/rag_warmup`，等 `/api/rag_status` 变 `ready`，实测 110 秒；不预热页面会一直显示「正在加载索引」。
2. **校园网可能是设备隔离**：这个在电脑这侧查不出来，只能手机连上试。试不通就跑 `开放局域网.bat`，再不通基本就是 AP 隔离。
3. **OCR 对翻拍屏幕的图识别率低**：引擎修好了，但输入质量决定上限。想要可用的 LaTeX，得截干净的公式图，别拍屏幕。
4. **手机上「看原书页」还是吃流量**：一页 110 dpi 的 PNG 一百多 KB，翻十几页就是几 MB。真要在手机上读整本书，得另做按需加载。
