package com.zhishu.library;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.ConnectivityManager;
import android.net.LinkProperties;
import android.net.Network;
import android.net.Uri;
import android.os.Bundle;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.webkit.DownloadListener;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * 知枢书库 Android 便携版：单 APK 内嵌 PRoot + Ubuntu 24.04 arm64 rootfs + Python 应用。
 * 首次启动把 rootfs 释放到应用私有目录，之后通过 APK 原生库目录里的 proot 启动本地 HTTP 服务，
 * 再用 WebView 打开 127.0.0.1 页面。不需要 root、不需要 Termux 或其它软件。
 */
public class MainActivity extends Activity {
  private static final int PORT = 5077;
  private static final String ROOTFS_VERSION = "zhishu-ubuntu2404-py312-v2";
  private static final int REQ_FILE_CHOOSER = 1001;

  private WebView webView;
  private FrameLayout rootLayout;
  private LinearLayout overlay;
  private TextView statusText;
  private TextView logText;
  private Button retryButton;
  private ProgressBar spinner;
  private volatile Process serverProcess;
  private volatile int activePort = PORT;
  private final AtomicBoolean starting = new AtomicBoolean(false);
  private volatile boolean destroyed = false;
  private ValueCallback<Uri[]> filePathCallback;

  @Override
  protected void onCreate(Bundle savedInstanceState) {
    super.onCreate(savedInstanceState);
    try {
      getWindow().setStatusBarColor(Color.WHITE);
      getWindow().setNavigationBarColor(Color.WHITE);
      getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
    } catch (Exception ignored) {}

    rootLayout = new FrameLayout(this);
    rootLayout.setBackgroundColor(Color.WHITE);

    webView = new WebView(this);
    webView.setBackgroundColor(Color.WHITE);
    webView.setVisibility(View.INVISIBLE);
    WebSettings ws = webView.getSettings();
    ws.setJavaScriptEnabled(true);
    ws.setDomStorageEnabled(true);
    ws.setDatabaseEnabled(true);
    ws.setAllowFileAccess(false);
    ws.setLoadWithOverviewMode(true);
    ws.setUseWideViewPort(true);
    ws.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
    ws.setUserAgentString(ws.getUserAgentString() + " ZhishuPortable/1.0");
    webView.setWebViewClient(new WebViewClient() {
      @Override
      public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
        return handleUrl(request.getUrl());
      }

      @Override
      public void onPageFinished(WebView view, String url) {
        if (url != null && url.startsWith("http://127.0.0.1:")) showWeb();
      }

      @Override
      public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
        if (request != null && request.isForMainFrame()) {
          showStatus("页面加载失败：" + error.getDescription() + "\n\n" + tailLog(), true, false);
        }
      }
    });
    webView.setWebChromeClient(new WebChromeClient() {
      @Override
      public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
        if (filePathCallback != null) {
          filePathCallback.onReceiveValue(null);
          filePathCallback = null;
        }
        filePathCallback = callback;
        try {
          Intent intent = params.createIntent();
          startActivityForResult(intent, REQ_FILE_CHOOSER);
          return true;
        } catch (Exception e) {
          filePathCallback = null;
          return false;
        }
      }
    });
    webView.setDownloadListener(new DownloadListener() {
      @Override
      public void onDownloadStart(String url, String userAgent, String contentDisposition, String mimetype, long contentLength) {
        try {
          startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception e) {
          Toast.makeText(MainActivity.this, "无法打开下载链接", Toast.LENGTH_SHORT).show();
        }
      }
    });
    rootLayout.addView(webView, new FrameLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

    buildOverlay();
    setContentView(rootLayout);
    startServerIfNeeded();
  }

  private int dp(int v) {
    return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
  }

  private void buildOverlay() {
    overlay = new LinearLayout(this);
    overlay.setOrientation(LinearLayout.VERTICAL);
    overlay.setGravity(Gravity.CENTER);
    overlay.setBackgroundColor(Color.rgb(248, 250, 252));
    overlay.setPadding(dp(28), dp(28), dp(28), dp(28));

    TextView title = new TextView(this);
    title.setText("知枢书库");
    title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 28);
    title.setTextColor(Color.rgb(17, 24, 39));
    title.setTypeface(null, Typeface.BOLD);
    title.setGravity(Gravity.CENTER);
    overlay.addView(title, new LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

    TextView sub = new TextView(this);
    sub.setText("个人书库 · 便携版");
    sub.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
    sub.setTextColor(Color.rgb(107, 114, 128));
    sub.setGravity(Gravity.CENTER);
    LinearLayout.LayoutParams subLp = new LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
    subLp.topMargin = dp(6);
    overlay.addView(sub, subLp);

    spinner = new ProgressBar(this);
    LinearLayout.LayoutParams spLp = new LinearLayout.LayoutParams(dp(44), dp(44));
    spLp.topMargin = dp(28);
    spLp.bottomMargin = dp(18);
    overlay.addView(spinner, spLp);

    statusText = new TextView(this);
    statusText.setText("正在启动知枢书库…");
    statusText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
    statusText.setTextColor(Color.rgb(55, 65, 81));
    statusText.setGravity(Gravity.CENTER);
    statusText.setLineSpacing(dp(4), 1.15f);
    overlay.addView(statusText, new LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

    logText = new TextView(this);
    logText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
    logText.setTextColor(Color.rgb(107, 114, 128));
    logText.setGravity(Gravity.START);
    logText.setTypeface(Typeface.MONOSPACE);
    logText.setVisibility(View.GONE);
    LinearLayout.LayoutParams logLp = new LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT, dp(180));
    logLp.topMargin = dp(16);
    overlay.addView(logText, logLp);

    retryButton = new Button(this);
    retryButton.setText("重试");
    retryButton.setVisibility(View.GONE);
    retryButton.setOnClickListener(new View.OnClickListener() {
      @Override
      public void onClick(View v) {
        if (starting.compareAndSet(false, true)) {
          killServer();
          showStatus("正在重试启动…", false, false);
          startServer(/* alreadyClaimed */ true);
        }
      }
    });
    LinearLayout.LayoutParams btnLp = new LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
    btnLp.topMargin = dp(18);
    overlay.addView(retryButton, btnLp);

    rootLayout.addView(overlay, new FrameLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
  }

  private void showStatus(final String message, final boolean retry, final boolean showLog) {
    runOnUiThread(new Runnable() {
      @Override
      public void run() {
        if (destroyed) return;
        overlay.setVisibility(View.VISIBLE);
        webView.setVisibility(View.INVISIBLE);
        statusText.setText(message);
        spinner.setVisibility(retry ? View.INVISIBLE : View.VISIBLE);
        retryButton.setVisibility(retry ? View.VISIBLE : View.GONE);
        if (showLog) {
          logText.setVisibility(View.VISIBLE);
          logText.setText(tailLog());
        } else {
          logText.setVisibility(View.GONE);
        }
      }
    });
  }

  private void showWeb() {
    runOnUiThread(new Runnable() {
      @Override
      public void run() {
        if (destroyed) return;
        overlay.setVisibility(View.GONE);
        webView.setVisibility(View.VISIBLE);
      }
    });
  }

  private void startServerIfNeeded() {
    if (!starting.compareAndSet(false, true)) return;
    startServer(true);
  }

  private void startServer(final boolean alreadyClaimed) {
    if (!alreadyClaimed) starting.set(true);
    new Thread(new Runnable() {
      @Override
      public void run() {
        try {
          final File filesDir = getFilesDir();
          final File rootfs = new File(filesDir, "rootfs");
          File dataDir = new File(filesDir, "data");
          if (!dataDir.isDirectory()) dataDir.mkdirs();

          if (!isRootfsReady(rootfs)) {
            long free = filesDir.getUsableSpace();
            if (free > 0 && free < 1200L * 1024L * 1024L) {
              throw new IOException("存储空间不足：首次启动至少需要约 1.2GB 可用空间，当前可用 "
                  + (free / 1024L / 1024L) + "MB。");
            }
            showStatus("首次启动：正在释放内置 Linux 运行环境…\n约需 1–3 分钟，请保持屏幕亮起并停留在本页面。", false, false);
            prepareRootfs(rootfs);
          }

          showStatus("正在启动书库服务…\n首次启动可能需要十几秒。", false, false);
          IOException firstError = null;
          try {
            startProotAndWait(rootfs, filesDir, false);
          } catch (IOException e) {
            firstError = e;
            appendLog("\n[启动] 标准模式失败，尝试兼容模式（PROOT_NO_SECCOMP=1）：" + e.getMessage() + "\n");
            killServer();
            try {
              startProotAndWait(rootfs, filesDir, true);
            } catch (IOException e2) {
              throw new IOException(firstError.getMessage() + "\n" + e2.getMessage());
            }
          }

          runOnUiThread(new Runnable() {
            @Override
            public void run() {
              if (!destroyed) {
                statusText.setText("正在打开知枢书库…");
                webView.loadUrl("http://127.0.0.1:" + activePort + "/");
              }
            }
          });
        } catch (Throwable t) {
          appendLog("\n[启动失败] " + t);
          final String msg = "启动失败：" + t.getMessage();
          showStatus(msg, true, true);
        } finally {
          starting.set(false);
        }
      }
    }, "zhishu-startup").start();
  }

  private boolean isRootfsReady(File rootfs) {
    File marker = new File(rootfs, ".zhishu_installed");
    File python = new File(rootfs, "usr/bin/python3.12");
    File app = new File(rootfs, "opt/zhishu/app/portable_server.py");
    if (!marker.isFile() || !python.isFile() || !app.isFile()) return false;
    try {
      byte[] b = Files.readAllBytes(marker.toPath());
      return ROOTFS_VERSION.equals(new String(b, StandardCharsets.UTF_8).trim());
    } catch (Exception e) {
      return false;
    }
  }

  private void prepareRootfs(File rootfs) throws IOException {
    File filesDir = getFilesDir();
    File archive = new File(filesDir, "rootfs.tar.gz");
    File staging = new File(filesDir, "rootfs.new");
    deleteRecursively(staging);
    try {
      showStatus("首次启动（1/2）：正在解压内置运行环境…\n约需 1–3 分钟，请勿退出。", false, false);
      copyAsset("rootfs.tar.gz", archive);
      if (!staging.mkdirs() && !staging.isDirectory()) throw new IOException("无法创建解压目录");
      TarGzExtractor.extract(archive, staging);
      File marker = new File(staging, ".zhishu_installed");
      Files.write(marker.toPath(), ROOTFS_VERSION.getBytes(StandardCharsets.UTF_8));
      // 确保关键入口可执行（部分设备上 Java 权限设置可能被忽略，再补一次）
      new File(staging, "usr/bin/python3.12").setExecutable(true, false);
      new File(staging, "usr/bin/env").setExecutable(true, false);
      new File(staging, "bin/sh").setExecutable(true, false);
      deleteRecursively(rootfs);
      if (!staging.renameTo(rootfs)) {
        throw new IOException("无法落盘运行环境目录（可能存储空间不足）");
      }
      appendLog("[rootfs] 释放完成: " + rootfs.getAbsolutePath());
    } catch (IOException e) {
      deleteRecursively(staging);
      throw e;
    } finally {
      archive.delete();
    }
  }

  private void copyAsset(String name, File dst) throws IOException {
    InputStream in = null;
    OutputStream out = null;
    try {
      in = getAssets().open(name);
      out = new BufferedOutputStream(new FileOutputStream(dst), 1 << 20);
      byte[] buf = new byte[1 << 20];
      int n;
      while ((n = in.read(buf)) >= 0) out.write(buf, 0, n);
      out.flush();
    } finally {
      if (in != null) try { in.close(); } catch (Exception ignored) {}
      if (out != null) try { out.close(); } catch (Exception ignored) {}
    }
  }

  private File findNative(String name) {
    File dir = new File(getApplicationInfo().nativeLibraryDir);
    File direct = new File(dir, name);
    if (direct.isFile()) return direct;
    File parent = dir.getParentFile();
    if (parent != null) {
      File[] subs = parent.listFiles();
      if (subs != null) {
        for (File sub : subs) {
          if (sub.isDirectory()) {
            File f = new File(sub, name);
            if (f.isFile()) return f;
          }
        }
      }
    }
    return direct;
  }

  private void copyNativeDeps(File filesDir) throws IOException {
    File libDir = new File(filesDir, "lib");
    if (!libDir.isDirectory() && !libDir.mkdirs()) throw new IOException("无法创建 lib 目录");
    File talloc = findNative("libtalloc.so");
    File shmem = findNative("libandroidshmem.so");
    if (!talloc.isFile() || !shmem.isFile()) {
      throw new IOException("APK 原生组件缺失（libtalloc.so / libandroidshmem.so）");
    }
    Files.copy(talloc.toPath(), new File(libDir, "libtalloc.so.2").toPath(), StandardCopyOption.REPLACE_EXISTING);
    Files.copy(shmem.toPath(), new File(libDir, "libandroid-shmem.so").toPath(), StandardCopyOption.REPLACE_EXISTING);
  }

  /** 用 Android 当前网络的 DNS 生成 guest 的 /etc/resolv.conf，避免 rootfs 内写死 VM 的 DNS。 */
  private File writeResolvConf(File filesDir) {
    StringBuilder sb = new StringBuilder();
    try {
      ConnectivityManager cm = (ConnectivityManager) getSystemService(CONNECTIVITY_SERVICE);
      if (cm != null) {
        Network net = cm.getActiveNetwork();
        if (net != null) {
          LinkProperties lp = cm.getLinkProperties(net);
          if (lp != null) {
            for (InetAddress dns : lp.getDnsServers()) {
              if (dns != null && !dns.isLoopbackAddress()) {
                String ip = dns.getHostAddress();
                if (ip != null && ip.indexOf(':') < 0 && sb.indexOf("nameserver " + ip) < 0) {
                  sb.append("nameserver ").append(ip).append("\n");
                }
              }
            }
          }
        }
      }
    } catch (Exception ignored) {}
    if (sb.length() == 0) {
      sb.append("nameserver 223.5.5.5\n");
      sb.append("nameserver 119.29.29.29\n");
      sb.append("nameserver 8.8.8.8\n");
    }
    sb.append("options timeout:2 attempts:2\n");
    File f = new File(filesDir, "resolv.conf");
    try {
      Files.write(f.toPath(), sb.toString().getBytes(StandardCharsets.UTF_8));
    } catch (Exception ignored) {}
    return f;
  }

  private void addBind(List<String> cmd, String host, String guest) {
    if (host == null || guest == null) return;
    if (!new File(host).exists()) return;
    cmd.add("-b");
    cmd.add(host.equals(guest) ? host : host + ":" + guest);
  }

  private Process launchProot(File rootfs, File filesDir, boolean noSeccomp) throws IOException {
    String nativeDir = getApplicationInfo().nativeLibraryDir;
    File proot = new File(nativeDir, "libproot.so");
    if (!proot.isFile()) proot = findNative("libproot.so");
    File loader = new File(nativeDir, "libprootloader.so");
    if (!loader.isFile()) loader = findNative("libprootloader.so");
    if (!proot.isFile() || !loader.isFile()) throw new IOException("APK 内置 PRoot 组件缺失");

    copyNativeDeps(filesDir);
    File libDir = new File(filesDir, "lib");
    File tmpDir = new File(filesDir, "tmp");
    if (!tmpDir.isDirectory()) tmpDir.mkdirs();
    File dataDir = new File(filesDir, "data");
    if (!dataDir.isDirectory()) dataDir.mkdirs();

    File resolvFile = writeResolvConf(filesDir);
    File rootfsCanonical = rootfs.getCanonicalFile();
    String rp = rootfsCanonical.getAbsolutePath();
    List<String> cmd = new ArrayList<String>();
    cmd.add(proot.getAbsolutePath());
    cmd.add("-L");
    cmd.add("--kill-on-exit");
    cmd.add("-0");
    cmd.add("--rootfs=" + rp);
    cmd.add("--cwd=/root");
    // 运行根自镜像：guest 内按 /proc/self/maps 的宿主绝对路径回读自身文件依赖。
    addBind(cmd, rp, rp);
    addBind(cmd, resolvFile.getAbsolutePath(), "/etc/resolv.conf");
    addBind(cmd, "/dev", "/dev");
    addBind(cmd, "/dev/urandom", "/dev/random");
    addBind(cmd, "/proc", "/proc");
    addBind(cmd, "/sys", "/sys");
    addBind(cmd, "/system", "/system");
    addBind(cmd, "/apex", "/apex");
    addBind(cmd, "/proc/self/fd", "/dev/fd");
    cmd.add("-b");
    cmd.add(dataDir.getAbsolutePath() + ":/zhishu-data");

    // 宿主机传给 guest 的环境用 env -i 清洗，避免 Android 的 LD_LIBRARY_PATH/临时目录泄漏进 Ubuntu。
    cmd.add("/usr/bin/env");
    cmd.add("-i");
    cmd.add("HOME=/root");
    cmd.add("PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin");
    cmd.add("LANG=C.UTF-8");
    cmd.add("LC_ALL=C.UTF-8");
    cmd.add("TMPDIR=/tmp");
    cmd.add("PYTHONUNBUFFERED=1");
    cmd.add("PYTHONDONTWRITEBYTECODE=1");
    cmd.add("AILIB_DATA=/zhishu-data");
    cmd.add("AILIB_LIGHTWEIGHT=1");
    cmd.add("AILIB_WARMUP=0");
    cmd.add("AILIB_HOST=127.0.0.1");
    cmd.add("AILIB_PORT=" + PORT);
    cmd.add("AILIB_OPEN_BROWSER=0");
    cmd.add("AILIB_REQUIRE_PASSWORD=0");
    cmd.add("AILIB_PORT_FILE=/zhishu-data/port.txt");
    cmd.add("/usr/bin/python3");
    cmd.add("/opt/zhishu/app/portable_server.py");

    // 清掉上次运行残留的端口文件，避免读到旧端口。
    new File(dataDir, "port.txt").delete();

    ProcessBuilder pb = new ProcessBuilder(cmd);
    Map<String, String> env = pb.environment();
    env.put("PROOT_TMP_DIR", tmpDir.getAbsolutePath());
    env.put("PROOT_LOADER", loader.getAbsolutePath());
    File loader32 = new File(nativeDir, "libprootloader32.so");
    if (!loader32.isFile()) loader32 = findNative("libprootloader32.so");
    if (loader32.isFile()) env.put("PROOT_LOADER_32", loader32.getAbsolutePath());
    else env.remove("PROOT_LOADER_32");
    env.put("LD_LIBRARY_PATH", libDir.getAbsolutePath() + ":" + nativeDir);
    if (noSeccomp) env.put("PROOT_NO_SECCOMP", "1");
    else env.remove("PROOT_NO_SECCOMP");
    pb.redirectErrorStream(true);
    return pb.start();
  }

  private void pipeLogs(final Process process) {
    try {
      InputStream in = process.getInputStream();
      ByteArrayOutputStream tail = new ByteArrayOutputStream();
      byte[] buf = new byte[4096];
      int n;
      while ((n = in.read(buf)) >= 0) {
        appendLogBytes(buf, n);
        synchronized (logTail) {
          tail.write(buf, 0, n);
          if (tail.size() > 6000) {
            byte[] all = tail.toByteArray();
            tail.reset();
            tail.write(all, all.length - 4000, 4000);
          }
        }
      }
    } catch (Exception ignored) {}
  }

  private final StringBuilder logTail = new StringBuilder();

  private void appendLog(String s) {
    byte[] b = s.getBytes(StandardCharsets.UTF_8);
    appendLogBytes(b, b.length);
  }

  private void appendLogBytes(byte[] bytes, int n) {
    synchronized (logTail) {
      logTail.append(new String(bytes, 0, n, StandardCharsets.UTF_8));
      if (logTail.length() > 6000) logTail.delete(0, logTail.length() - 4000);
    }
    try {
      File dir = new File(getFilesDir(), "logs");
      if (!dir.isDirectory()) dir.mkdirs();
      FileOutputStream fos = new FileOutputStream(new File(dir, "server.log"), true);
      try { fos.write(bytes, 0, n); } finally { fos.close(); }
    } catch (Exception ignored) {}
  }

  private String tailLog() {
    synchronized (logTail) {
      String s = logTail.toString().trim();
      if (s.length() > 2400) s = s.substring(s.length() - 2400);
      return s;
    }
  }

  private int readPortFile(File filesDir) {
    try {
      File f = new File(filesDir, "data/port.txt");
      if (!f.isFile()) return -1;
      String s = new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8).trim();
      int p = Integer.parseInt(s);
      return (p > 0 && p < 65536) ? p : -1;
    } catch (Exception e) {
      return -1;
    }
  }

  private boolean httpOk(int port) {
    HttpURLConnection c = null;
    try {
      URL u = new URL("http://127.0.0.1:" + port + "/api/health");
      c = (HttpURLConnection) u.openConnection();
      c.setConnectTimeout(700);
      c.setReadTimeout(1000);
      c.setUseCaches(false);
      int code = c.getResponseCode();
      if (code == 200) {
        InputStream is = c.getInputStream();
        byte[] b = new byte[256];
        while (is.read(b) >= 0) { /* drain */ }
        is.close();
        return true;
      }
    } catch (Exception ignored) {
    } finally {
      if (c != null) c.disconnect();
    }
    return false;
  }

  private void startProotAndWait(File rootfs, File filesDir, boolean noSeccomp) throws IOException {
    Process p = launchProot(rootfs, filesDir, noSeccomp);
    serverProcess = p;
    appendLog("\n[proot] 已启动（兼容模式=" + noSeccomp + "），等待 127.0.0.1:" + PORT + " 就绪\n");
    Thread t = new Thread(new Runnable() {
      @Override public void run() { pipeLogs(p); }
    }, "zhishu-log");
    t.setDaemon(true);
    t.start();

    long deadline = System.currentTimeMillis() + 240000L;
    while (System.currentTimeMillis() < deadline) {
      if (!p.isAlive()) {
        int code = -1;
        try { code = p.exitValue(); } catch (Exception ignored) {}
        throw new IOException("服务进程提前退出（退出码 " + code + "）");
      }
      int port = readPortFile(filesDir);
      if (port <= 0) port = PORT;
      if (httpOk(port)) {
        activePort = port;
        return;
      }
      try { Thread.sleep(350L); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
    }
    throw new IOException("等待书库服务启动超时（240 秒）");
  }

  private void killServer() {
    Process p = serverProcess;
    serverProcess = null;
    if (p != null) {
      try { p.destroy(); } catch (Exception ignored) {}
    }
  }

  private boolean handleUrl(Uri uri) {
    if (uri == null) return false;
    String scheme = uri.getScheme();
    String host = uri.getHost();
    if (scheme == null) return false;
    if ("http".equals(scheme) || "https".equals(scheme)) {
      if ("127.0.0.1".equals(host) || "localhost".equals(host)) return false;
      try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); } catch (Exception ignored) {}
      return true;
    }
    if ("about".equals(scheme) || "data".equals(scheme) || "blob".equals(scheme) || "javascript".equals(scheme)) {
      return false;
    }
    try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); } catch (Exception ignored) {}
    return true;
  }

  @Override
  protected void onActivityResult(int requestCode, int resultCode, Intent data) {
    if (requestCode == REQ_FILE_CHOOSER) {
      if (filePathCallback != null) {
        Uri[] results = WebChromeClient.FileChooserParams.parseResult(resultCode, data);
        filePathCallback.onReceiveValue(results);
        filePathCallback = null;
      }
      return;
    }
    super.onActivityResult(requestCode, resultCode, data);
  }

  @Override
  public void onBackPressed() {
    if (webView != null && webView.canGoBack()) {
      webView.goBack();
    } else {
      moveTaskToBack(true);
    }
  }

  @Override
  protected void onDestroy() {
    destroyed = true;
    killServer();
    if (webView != null) {
      try {
        webView.loadUrl("about:blank");
        webView.destroy();
      } catch (Exception ignored) {}
    }
    super.onDestroy();
  }

  private static void deleteRecursively(File f) {
    if (f == null) return;
    try {
      if (Files.isSymbolicLink(f.toPath()) || f.isFile()) {
        Files.deleteIfExists(f.toPath());
        return;
      }
    } catch (Exception ignored) {}
    if (f.isDirectory()) {
      File[] children = f.listFiles();
      if (children != null) {
        for (File c : children) deleteRecursively(c);
      }
    }
    try { f.delete(); } catch (Exception ignored) {}
  }
}
