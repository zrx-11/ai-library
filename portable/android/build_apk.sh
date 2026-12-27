#!/bin/bash
set -euo pipefail

# 知枢书库 · Android 便携版构建脚本（依据 v1.1.0 构建流程整理）
# 依赖：Linux 宿主上的 Android build-tools（aapt2 / d8 / zipalign / apksigner）、
#       JDK（javac / keytool）、Android SDK platform jar、PRoot + qemu arm64 native 库，
#       以及已准备好的 Ubuntu 24.04 arm64 rootfs（Python 3.12 与依赖已装好）。
# 可用环境变量覆盖路径与签名信息；不要把 keystore 或口令提交到仓库。

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
WORK="${ZHISHU_BUILD_WORK:-/home/user/work}"
PROJ="${ZHISHU_ANDROID_PROJ:-$SCRIPT_DIR}"
BT="${ANDROID_BUILD_TOOLS:-$WORK/android/android-14}"
JAR="${ANDROID_JAR:-$WORK/android/android-34/android.jar}"
ROOT="${ZHISHU_ROOTFS_ROOT:-$WORK/rootfs_build/rootfs}"
JNI_DIR="${ZHISHU_JNI_DIR:-$WORK/apk/jniLibs/arm64-v8a}"
KS="${ZHISHU_KEYSTORE:-$PROJ/zhishu-release.jks}"
KS_ALIAS="${ZHISHU_KEYSTORE_ALIAS:-zhishu}"
KS_PASS="${ZHISHU_KEYSTORE_PASS:?请设置 ZHISHU_KEYSTORE_PASS（签名库口令，勿提交到仓库）}"
ROOTFS_ARCHIVE="$(dirname "$ROOT")/rootfs.tar.gz"

echo "== 1. 清理 rootfs =="
if command -v sudo >/dev/null 2>&1; then
  sudo rm -rf "$ROOT/host-rootfs" 2>/dev/null || true
fi
rm -rf "$ROOT/host-rootfs" 2>/dev/null || true
rm -f "$ROOT/etc/resolv.conf" "$ROOT/etc/ld.so.preload" "$ROOT/usr/bin/qemu-aarch64-static"
rm -rf "$ROOT/var/cache/apt/archives/"*.deb "$ROOT/var/cache/apt/archives/partial/"* 2>/dev/null || true
rm -rf "$ROOT/var/lib/apt/lists/"* 2>/dev/null || true
rm -rf "$ROOT/root/.cache/"* "$ROOT/tmp/"* "$ROOT/var/tmp/"* 2>/dev/null || true
rm -rf "$ROOT/opt/zhishu/data" 2>/dev/null || true
rm -rf "$ROOT/opt/zhishu/data/"* "$ROOT/opt/zhishu/data"/.[!.]* "$ROOT/opt/zhishu/data"/..?* 2>/dev/null || true
find "$ROOT" -type d -name '__pycache__' -prune -exec rm -rf {} + 2>/dev/null || true
rm -rf "$ROOT/usr/share/doc/"* "$ROOT/usr/share/man/"* 2>/dev/null || true
mkdir -p "$ROOT/opt/zhishu/data" "$ROOT/tmp" "$ROOT/root"
chmod 1777 "$ROOT/tmp"
chmod 700 "$ROOT/root"

if [ "$(id -u)" -eq 0 ]; then
  chown -R "$(id -u):$(id -g)" "$ROOT"
fi
echo "== rootfs 大小 =="
du -sh "$ROOT"
echo "== 打包 rootfs.tar.gz =="
cd "$(dirname "$ROOT")"
rm -f rootfs.tar.gz
tar --numeric-owner -czf rootfs.tar.gz -C "$ROOT" .
ls -lh rootfs.tar.gz

echo "== 2. 准备 assets =="
mkdir -p "$PROJ/assets"
cp -f "$ROOTFS_ARCHIVE" "$PROJ/assets/rootfs.tar.gz"

echo "== 3. 编译资源与链接 APK =="
cd "$PROJ"
rm -rf build_tmp
mkdir -p build_tmp/classes build_tmp/dex build_tmp/apk_add/lib/arm64-v8a
"$BT/aapt2" compile --dir res -o build_tmp/res.zip
"$BT/aapt2" link -o build_tmp/zhishu-unsigned.apk -I "$JAR" \
  --manifest AndroidManifest.xml -A assets -0 gz \
  --min-sdk-version 30 --target-sdk-version 34 build_tmp/res.zip

echo "== 4. 编译 Java 并 dex =="
javac -encoding UTF-8 -source 8 -target 8 -Xlint:-options -classpath "$JAR" \
  -d build_tmp/classes java/com/zhishu/library/*.java
"$BT/d8" --min-api 30 --lib "$JAR" --output build_tmp/dex $(find build_tmp/classes -name '*.class')

echo "== 5. 加入 dex 与 native 库 =="
cp build_tmp/dex/classes.dex build_tmp/apk_add/
cp "$JNI_DIR/"*.so build_tmp/apk_add/lib/arm64-v8a/
cd build_tmp/apk_add
zip -q -0 ../zhishu-unsigned.apk classes.dex lib/arm64-v8a/*.so
cd "$PROJ"

echo "== 6. 对齐并签名 =="
"$BT/zipalign" -f -p 4 build_tmp/zhishu-unsigned.apk build_tmp/zhishu-aligned.apk
if [ ! -f "$KS" ]; then
  keytool -genkeypair -v -keystore "$KS" -storepass "$KS_PASS" -keypass "$KS_PASS" \
    -alias "$KS_ALIAS" -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Zhishu Library, OU=Personal, O=Zhishu, L=Hangzhou, ST=Zhejiang, C=CN" >/dev/null 2>&1
fi
"$BT/apksigner" sign --ks "$KS" --ks-key-alias "$KS_ALIAS" \
  --ks-pass "pass:$KS_PASS" --key-pass "pass:$KS_PASS" \
  --out build_tmp/zhishu-release.apk build_tmp/zhishu-aligned.apk
"$BT/apksigner" verify --verbose build_tmp/zhishu-release.apk | head -8
echo "== 7. 产物信息 =="
ls -lh build_tmp/zhishu-release.apk
sha256sum build_tmp/zhishu-release.apk