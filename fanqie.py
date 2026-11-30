"""fanqie.py — 番茄小说书单接入（demo）
链路：https://fanqienovel.com/page/{bookId} SSR 详情页 → 标题/作者/简介/封面/完整章节目录
说明：番茄搜索接口与正文字节接口（novel.snssdk.com）均有字节滑块风控，裸 requests 不可用；
      需抖音系签名（X-Bogus 等）才能抓正文。demo 采用「抓详情+目录 → 本地存档，阅读跳转番茄阅读页」。
"""
import json
import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

CHROME_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
BASE = Path(__file__).parent
import paths
SNAP_DIR = paths.DATA_ROOT / "snapshots"


def _resolve_changdu(url):
    """长读（番茄短篇）短码链接 t/xxx → 跟随重定向 → 提取 content_id（即 book_id）
    短码会失效：有效期内可从重定向 URL 参数或页面内嵌数据解析出数字书 ID；
    失效后页面只剩 App 引导（无任何书 ID），无法反推——需重新获取链接。"""
    try:
        from urllib.parse import parse_qs, urlparse
        r = requests.get(url, allow_redirects=True, timeout=20,
                         headers={"User-Agent": CHROME_UA})
        fin = r.url
        q = parse_qs(urlparse(fin).query)
        for k in ("content_id", "book_id"):   # content_id 由 content_id_key=book_id 确认
            v = q.get(k)
            if v and v[0].isdigit():
                return v[0]
        # 参数里没有 → 从页面 HTML 内嵌数据找
        m = re.search(r'content_id["\']?\s*[:=]\s*["\']?(\d{15,})', r.text)
        if m:
            return m.group(1)
        m = re.search(r'book_id["\']?\s*[:=]\s*["\']?(\d{15,})', r.text)
        return m.group(1) if m else None
    except Exception:
        return None


def extract_book_id(url_or_id):
    """从番茄/长读链接或数字 ID 中提取 bookId；失败返回 None"""
    s = (url_or_id or "").strip()
    m = re.search(r"fanqienovel\.com/(?:page|reader)/(\d{10,})", s)
    if m:
        return m.group(1)
    if "changdunovel.com" in s:
        return _resolve_changdu(s)
    m = re.search(r"\b(\d{15,})\b", s)
    return m.group(1) if m else None


def _signed_directory(book_id):
    """网页版目录接口（a_bogus + msToken 签名，无需登录）
    → [(itemId, 标题), ...]；被风控返回 None（自动回退 SSR 解析）"""
    try:
        import random
        import string
        import urllib.parse

        from f2.utils.abogus import ABogus
        base_params = f"bookId={book_id}"
        ab = ABogus().generate_abogus(base_params, "")[1]
        mt = "".join(random.choices(string.ascii_letters + string.digits + "-_", k=182))
        url = ("https://fanqienovel.com/api/reader/directory/detail?"
               + base_params + "&msToken=" + mt + "&a_bogus=" + urllib.parse.quote(ab, safe=""))
        r = requests.get(url, headers={"User-Agent": CHROME_UA, "Accept": "application/json"}, timeout=20)
        if r.status_code != 200 or not r.content:
            return None
        j = r.json()
        data = j.get("data") or {}
        chs = []
        for vol in (data.get("chapterListWithVolume") or []):
            for ch in (vol or []):
                iid = str(ch.get("itemId") or ch.get("item_id") or "")
                title = (ch.get("title") or "").strip()
                if iid:
                    chs.append((iid, title))
        return chs or None
    except Exception:
        return None


def extract_book(url_or_id):
    """抓取番茄书籍详情 → (title, md) 或 (None, 错误信息)"""
    bid = extract_book_id(url_or_id)
    if not bid:
        return None, "无法识别番茄书 ID（请粘贴 fanqienovel.com/page/xxx 链接，或直接粘贴数字书 ID）"
    try:
        r = requests.get(f"https://fanqienovel.com/page/{bid}",
                         headers={"User-Agent": CHROME_UA, "Accept-Language": "zh-CN,zh;q=0.9"},
                         timeout=25)
    except Exception as e:
        return None, f"网络请求失败：{e}"
    if r.status_code != 200:
        return None, f"详情页抓取失败（HTTP {r.status_code}）——可能是无效书 ID 或番茄风控"
    soup = BeautifulSoup(r.text, "html.parser")
    h1 = soup.find("h1")
    title = h1.get_text(strip=True) if h1 else f"番茄小说 {bid}"
    author = ""
    a = soup.find("span", class_="author-name-text")
    if a:
        author = a.get_text(strip=True)
    intro = ""
    iel = soup.find("div", class_="page-abstract-content")
    if iel:
        intro = iel.get_text(" ", strip=True)
    cover = ""
    ld = soup.find("script", type="application/ld+json")
    if ld and ld.string:
        try:
            jd = json.loads(ld.string)
            imgs = jd.get("image") or []
            if imgs:
                cover = imgs[0] if isinstance(imgs[0], str) else (imgs[0].get("url") or "")
        except Exception:
            pass
    chapters = _signed_directory(bid)
    if chapters is None:
        chapters = []
        # 回退：SSR 详情页解析（原有方式）
        for div in soup.find_all("div", class_="chapter-item"):
            aa = div.find("a")
            if not aa:
                continue
            m = re.search(r"/reader/(\d+)", aa.get("href", ""))
            if m:
                chapters.append((m.group(1), aa.get_text(strip=True)))
    if not chapters:
        return None, "没解析到章节列表（页面结构可能已变化，可把详情页链接发我复核）"
    md = []
    if cover:
        md.append(f"![封面]({cover})\n")
    md.append(f"**作者**：{author or '未知'}")
    md.append(f"**章节数**：{len(chapters)}（番茄小说免费阅读，demo 跳转原文）")
    if intro:
        md.append("")
        md.append(intro)
    md.append("\n---\n## 章节目录\n")
    md += [f"- [{t}](https://fanqienovel.com/reader/{i})" for i, t in chapters]
    return title, "\n".join(md)


def save_book(url_or_id):
    """抓取并写入本地 md 快照 → (title, path, md) 或 (None, err)"""
    title, err = extract_book(url_or_id)
    if not title:
        return None, err
    _, md = extract_book(url_or_id)
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    fname = f"fanqie_{int(time.time())}_{abs(hash(url_or_id)) % 10000}.md"
    fpath = SNAP_DIR / fname
    fpath.write_text(f"# {title}\n\n{md}\n", encoding="utf-8")
    return title, str(fpath), md
