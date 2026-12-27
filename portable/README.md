# 知枢书库 · 便携版源码与构建说明（Windows / Android）

本目录开源的是 v1.1.1 便携版的**运行源码与构建工程**（Python/Java/manifest/spec/脚本）。  
可直接下载的成品包在 GitHub Release：

- [v1.1.1 Release](https://github.com/zrx-11/ai-library/releases/tag/v1.1.1)
  - `zhishu-windows-portable-v1.1.1.zip`（Windows x64，约 63.4 MB）
  - `zhishu-android-arm64-v1.1.1.apk`（Android 11+ arm64，约 82.9 MB，versionCode 3）
  - `android-usage-zh-v1.1.1.txt`、`SHA256SUMS.txt`
- 历史版本：[v1.1.0 Release](https://github.com/zrx-11/ai-library/releases/tag/v1.1.0)

> 仅仓库内源码不包含 86 MB 的 `rootfs.tar.gz` 与签名 keystore。签名 keystore 属于本机发布凭据，不应提交；要覆盖升级已安装的 v1.1.0，必须继续使用构建该 APK 时的同一把本机 keystore。v1.1.1 的 `ROOTFS_VERSION` 升为 `zhishu-ubuntu2404-py312-v3`，升级后会重新释放内置运行环境（约 1–3 分钟），数据目录保留。

## 版本定位

- **Windows 便携版**：PyInstaller `onedir`，免安装 Python，解压后双击 `知枢书库.exe`，数据写入 exe 同级 `data/`（不可写时回退 `%LOCALAPPDATA%\ZhishuLibrary\data`）。
- **Android 便携版**：单 APK 内嵌 PRoot + Ubuntu 24.04 arm64 rootfs（Python 3.12 + 书库源码），免 root、免 Termux，数据在应用私有目录。
- 两个便携版都使用**内置 API 直连模式**：
  - 没有本机 DeepTutor 解释器时，DeepTutor 模式走 OpenAI 兼容 API（`agent_dt.py` 的 `dt_run_api` / 流式 `dt_run_api_stream`），支持 Chat 问答、Deep Solve 深度解题、出题、学习路径、课程研习；答案自动保存为书架笔记。2026-12-27 起问答走 SSE 流式输出并复用 OpenAI 客户端。
  - LearnHarness 走应用内 `/learnharness` 轻量 API 工作台（`learnharness_builtin.py` + `templates/learnharness.html`），不需要 Node / 3000 端口。
  - 不含完整 DeepTutor Python 依赖树（约 724 MB）、完整 LearnHarness Next.js（约 2.9 GB）、OCR 与本地向量检索（bge-m3）；这些仍在完整版配置中。

详细功能边界与操作步骤见 `../便携包` 的本地交付文档（未入仓库）及本目录 `验证记录.md`、`方案调研与避坑记录.md`。

## 目录结构

```text
portable/
├── README.md                  # 本文件
├── 验证记录.md                # v1.1.0 构建/验证 + v1.1.1 流式优化与重建记录
├── 方案调研与避坑记录.md      # 方案取舍与踩坑记录
├── icon/
│   ├── _make_icon.py          # 重新生成应用图标（需 Pillow 与中文字体）
│   ├── zhishu.ico
│   └── zhishu_icon.png
├── windows/
│   └── zhishu_portable.spec   # PyInstaller onedir 规格
└── android/
    ├── AndroidManifest.xml
    ├── build_apk.sh           # aapt2 → javac → d8 → zipalign → apksigner
    ├── java/com/zhishu/library/
    │   ├── MainActivity.java  # WebView、PRoot 启动、进程与端口管理
    │   └── TarGzExtractor.java
    └── res/mipmap-xxxhdpi/ic_launcher.png
```

## 重新构建

### Windows（本机 PowerShell，Python 3.12）

依赖：`requirements-library.txt`、`openai`、`PyInstaller 6.22.3`、`PyMuPDF 1.28.2`。

```powershell
python -m venv .venv-build
.\.venv-build\Scripts\python.exe -m pip install -r requirements-library.txt openai pyinstaller==6.22.3 pymupdf==1.28.2
.\.venv-build\Scripts\python.exe -m PyInstaller portable\windows\zhishu_portable.spec --noconfirm --clean
# 产物：dist\知枢书库\（含 知枢书库.exe 与 _internal\）
```

`zhishu_portable.spec` 会自动读取仓库根下的 `templates/`、`static/`、`classics/`、`arXiv_ids.csv` 与 `portable/icon/zhishu.ico`；打包前确认 `portable_server.py` 与这些资源为当前版本。

### Android（Linux 构建宿主）

需要：

- Android build-tools（`aapt2`、`d8`、`zipalign`、`apksigner`）与 API 34 的 `android.jar`；
- JDK（`javac`、`keytool`）；
- PRoot 与 qemu 相关 arm64 `.so`（原构建在 `$WORK/apk/jniLibs/arm64-v8a/`）；
- 已准备好的 Ubuntu 24.04 arm64 rootfs：Python 3.12 + 便携版依赖，应用源码在 `/opt/zhishu/app`，数据目录运行时绑定到 `/zhishu-data`（rootfs 原目录 `$WORK/rootfs_build/rootfs`，脚本会清理缓存并打包成 `rootfs.tar.gz` 注入 APK assets）。

```bash
export ZHISHU_BUILD_WORK=/home/user/work
export ZHISHU_KEYSTORE_PASS='你的本地签名库口令'
# 可选：ANDROID_BUILD_TOOLS / ANDROID_JAR / ZHISHU_ROOTFS_ROOT / ZHISHU_JNI_DIR / ZHISHU_KEYSTORE
bash portable/android/build_apk.sh
# 产物：portable/android/build_tmp/zhishu-release.apk
```

如果本机没有现成 keystore，脚本会用 `keytool` 生成自签名 keystore（RSA 2048，alias `zhishu`）；**已有 v1.1.0 安装要覆盖升级到 v1.1.1 时必须指定原 keystore**，否则 Android 会拒绝安装。

## 已知限制

- Android 仅支持 `arm64-v8a`、Android 11（API 30）及以上；没有 x86 模拟器包。
- v1.1.0 的自动化验证是 APK 结构/签名校验 + x86 PRoot/qemu-aarch64 等价实跑；**2026-12-27 用户已在 Android 真机安装 v1.1.0 并实测可正常使用**（反馈问答响应偏慢；未记录具体机型和耗时数据）。
- 2026-12-27 v1.1.1 针对问答慢做优化：`/api/deeptutor` 支持 SSE 流式输出（前端逐块渲染并显示「正在检索书库 / 正在连接模型」状态）、`agent._client()` 复用 OpenAI 客户端连接池、便携启动和保存设置后后台预热 `openai` SDK。Windows EXE 已实跑验证流式首包；Android APK 已重建并做结构/签名/rootfs 校验，**尚未在真机复测 v1.1.1**。
- 问答总耗时仍取决于模型服务商的生成速度与输出长度；本优化解决的是“页面要等整段生成完才显示”和客户端重复建连/冷启动开销，不会改变模型本身的推理速度。PRoot 主要影响启动和 Python 导入（已由后台预热缓解），不是 API 生成阶段的主因。
- Windows 版未做代码签名，SmartScreen 可能提示“更多信息 → 仍要运行”。
- AI 问答需要联网并填写自己的 OpenAI 兼容 API Base URL / Key / 模型名；不填不影响本地阅读、笔记和搜索。