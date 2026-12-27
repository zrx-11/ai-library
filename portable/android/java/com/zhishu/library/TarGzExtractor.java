package com.zhishu.library;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.HashMap;
import java.util.Map;
import java.util.zip.GZIPInputStream;

/** 纯 Java 的 tar.gz 释放器：只实现释放 rootfs 所需的普通文件/目录/软硬链接与 PAX 长路径。 */
final class TarGzExtractor {
  private TarGzExtractor() {}

  static void extract(File archive, File destDir) throws IOException {
    if (!destDir.exists() && !destDir.mkdirs()) throw new IOException("无法创建目录: " + destDir);
    String destPath = destDir.getCanonicalPath();
    byte[] header = new byte[512];
    byte[] buf = new byte[64 * 1024];
    String pendingLongName = null;
    String pendingLongLink = null;
    Map<String, String> pax = new HashMap<>();
    try (InputStream raw = new FileInputStream(archive);
         GZIPInputStream gz = new GZIPInputStream(new BufferedInputStream(raw, 1 << 20), 1 << 20);
         BufferedInputStream in = new BufferedInputStream(gz, 1 << 20)) {
      while (true) {
        if (!readFullyOrEof(in, header)) break;
        if (isZeroBlock(header)) break;
        String name = cstr(header, 0, 100);
        int mode = (int) parseOctal(header, 100, 8);
        long size = parseOctal(header, 124, 12);
        char type = (char) (header[156] & 0xff);
        String link = cstr(header, 157, 100);
        String prefix = cstr(header, 345, 155);
        if (prefix.length() > 0 && !name.startsWith("/")) name = prefix + "/" + name;

        if (type == 'x' || type == 'g') {
          byte[] data = readData(in, size);
          if (type == 'x') parsePax(data, pax);
          skipPadding(in, size);
          continue;
        }
        if (type == 'L') {
          pendingLongName = cleanLong(readData(in, size));
          skipPadding(in, size);
          continue;
        }
        if (type == 'K') {
          pendingLongLink = cleanLong(readData(in, size));
          skipPadding(in, size);
          continue;
        }
        if (pendingLongName != null) { name = pendingLongName; pendingLongName = null; }
        if (pendingLongLink != null) { link = pendingLongLink; pendingLongLink = null; }
        if (pax.containsKey("path")) name = pax.get("path");
        if (pax.containsKey("linkpath")) link = pax.get("linkpath");
        if (pax.containsKey("size")) {
          try { size = Long.parseLong(pax.get("size")); } catch (NumberFormatException ignored) {}
        }
        pax.clear();

        name = name.replace('\\', '/');
        while (name.startsWith("./")) name = name.substring(2);
        while (name.startsWith("/")) name = name.substring(1);
        if (name.isEmpty() || name.equals(".")) { skipData(in, size, buf); continue; }
        File target = new File(destDir, name);
        String targetPath = target.getCanonicalPath();
        if (!targetPath.equals(destPath) && !targetPath.startsWith(destPath + File.separator)) {
          skipData(in, size, buf);
          continue;
        }

        if (type == '5') {
          if (!target.isDirectory() && !target.mkdirs() && !target.isDirectory())
            throw new IOException("创建目录失败: " + target);
          setMode(target, mode);
          skipData(in, size, buf);
        } else if (type == '0' || type == 0 || type == '7') {
          File parent = target.getParentFile();
          if (parent != null && !parent.isDirectory() && !parent.mkdirs())
            throw new IOException("创建目录失败: " + parent);
          if (Files.isSymbolicLink(target.toPath())) Files.deleteIfExists(target.toPath());
          else if (target.isDirectory()) { skipData(in, size, buf); continue; }
          try (OutputStream out = new BufferedOutputStream(new FileOutputStream(target, false), 1 << 16)) {
            copyExact(in, out, size, buf);
          }
          setMode(target, mode);
          long mtime = parseOctal(header, 136, 12);
          if (mtime > 0) target.setLastModified(mtime * 1000L);
          skipPadding(in, size);
        } else if (type == '2') {
          File parent = target.getParentFile();
          if (parent != null && !parent.isDirectory()) parent.mkdirs();
          if (target.exists() || Files.isSymbolicLink(target.toPath())) Files.deleteIfExists(target.toPath());
          Files.createSymbolicLink(target.toPath(), new File(link).toPath());
          skipData(in, size, buf);
        } else if (type == '1') {
          File parent = target.getParentFile();
          if (parent != null && !parent.isDirectory()) parent.mkdirs();
          String l = link;
          while (l.startsWith("./")) l = l.substring(2);
          while (l.startsWith("/")) l = l.substring(1);
          File linkTarget = new File(destDir, l);
          if (target.exists() || Files.isSymbolicLink(target.toPath())) Files.deleteIfExists(target.toPath());
          try {
            Files.createLink(target.toPath(), linkTarget.toPath());
          } catch (Exception e) {
            if (linkTarget.isFile()) Files.copy(linkTarget.toPath(), target.toPath(), StandardCopyOption.REPLACE_EXISTING);
          }
          skipData(in, size, buf);
        } else {
          skipData(in, size, buf);
        }
      }
    }
  }

  private static void setMode(File f, int mode) {
    try { f.setReadable(true, false); } catch (Exception ignored) {}
    try { if ((mode & 0200) != 0) f.setWritable(true, true); } catch (Exception ignored) {}
    try { if ((mode & 0111) != 0) f.setExecutable(true, false); } catch (Exception ignored) {}
  }

  private static String cleanLong(byte[] data) {
    int end = data.length;
    while (end > 0 && (data[end - 1] == 0 || data[end - 1] == '\n')) end--;
    return new String(data, 0, end, StandardCharsets.UTF_8);
  }

  private static boolean isZeroBlock(byte[] b) {
    for (byte x : b) if (x != 0) return false;
    return true;
  }

  private static String cstr(byte[] b, int off, int len) {
    int n = 0;
    while (n < len && b[off + n] != 0) n++;
    return new String(b, off, n, StandardCharsets.UTF_8);
  }

  private static long parseOctal(byte[] b, int off, int len) {
    long v = 0;
    boolean seen = false;
    for (int i = 0; i < len; i++) {
      int c = b[off + i] & 0xff;
      if (c == 0 || c == ' ') { if (seen) break; else continue; }
      if (c < '0' || c > '7') break;
      seen = true;
      v = (v << 3) + (c - '0');
    }
    return v;
  }

  private static boolean readFullyOrEof(InputStream in, byte[] b) throws IOException {
    int n = 0;
    while (n < b.length) {
      int r = in.read(b, n, b.length - n);
      if (r < 0) {
        if (n > 0) throw new IOException("tar 头部意外结束");
        return false;
      }
      n += r;
    }
    return true;
  }

  private static byte[] readData(InputStream in, long size) throws IOException {
    if (size < 0 || size > 512L * 1024 * 1024) throw new IOException("非法 tar 大小: " + size);
    byte[] data = new byte[(int) size];
    int n = 0;
    while (n < data.length) {
      int r = in.read(data, n, data.length - n);
      if (r < 0) throw new IOException("tar 数据意外结束");
      n += r;
    }
    return data;
  }

  private static void copyExact(InputStream in, OutputStream out, long size, byte[] buf) throws IOException {
    long left = size;
    while (left > 0) {
      int want = (int) Math.min(buf.length, left);
      int r = in.read(buf, 0, want);
      if (r < 0) throw new IOException("tar 数据意外结束");
      out.write(buf, 0, r);
      left -= r;
    }
  }

  private static void skipData(InputStream in, long size, byte[] buf) throws IOException {
    long left = size;
    while (left > 0) {
      int r = in.read(buf, 0, (int) Math.min(buf.length, left));
      if (r < 0) throw new IOException("tar 数据意外结束");
      left -= r;
    }
    skipPadding(in, size);
  }

  private static void skipPadding(InputStream in, long size) throws IOException {
    long pad = (512 - (size % 512)) % 512;
    while (pad > 0) {
      long r = in.skip(pad);
      if (r <= 0) {
        if (in.read() < 0) throw new IOException("tar 填充意外结束");
        r = 1;
      }
      pad -= r;
    }
  }

  private static void parsePax(byte[] data, Map<String, String> out) {
    int pos = 0;
    while (pos < data.length) {
      int sp = pos;
      while (sp < data.length && data[sp] != ' ') sp++;
      if (sp >= data.length) break;
      int len;
      try { len = Integer.parseInt(new String(data, pos, sp - pos, StandardCharsets.US_ASCII)); }
      catch (NumberFormatException e) { break; }
      if (len <= 0 || pos + len > data.length) break;
      int end = pos + len;
      if (end > 0 && data[end - 1] == '\n') end--;
      String rec = new String(data, sp + 1, end - (sp + 1), StandardCharsets.UTF_8);
      int eq = rec.indexOf('=');
      if (eq > 0) out.put(rec.substring(0, eq), rec.substring(eq + 1));
      pos += len;
    }
  }
}
