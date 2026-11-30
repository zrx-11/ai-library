"""links.py — 链接收藏：分两类存档策略
借鉴 ArchiveBox 的「URL → 本地快照」模型 + Karakeep 的「粘贴链接保存」交互：
1. 网页类（公众号文章 / 普通网页）：trafilatura 抓正文 → 存本地 HTML 快照，离线可读
2. 平台类（抖音/小红书/B站/微博等）：只存「标题+来源+URL」卡片，点击跳转原文
   ——不做正文抓取，避免反爬与失效，答辩可讲「内容分层存档策略」"""
import time
import re
from pathlib import Path
from urllib.parse import urlparse

import requests
import trafilatura

# 公众号文章专用解析器（社区开源：wechat-article-parser，未安装时自动回退 trafilatura）
try:
    from wechat_article_parser import parse as wechat_parse
except Exception:
    wechat_parse = None

BASE = Path(__file__).parent
import paths
SNAP_DIR = paths.DATA_ROOT / "snapshots"
IMG_DIR = SNAP_DIR / "imgs"

# 公众号域名（走专用解析器）
WECHAT_HOSTS = ("mp.weixin.qq.com", "weixin.qq.com")

# 真实浏览器 UA：公众号等平台会用 UA 判断是否真实浏览器，伪造 UA 提高抓取成功率
CHROME_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

# 验证页 / 风控页的特征词（命中则判定抓取失败，不存档）
BLOCK_WORDS = ("环境异常", "访问过于频繁", "去验证", "完成验证", "异常访问", "captcha", "验证码")

# 只做「卡片存档」的平台域名（正文抓取不现实/不合规）
CARD_HOSTS = [
    "douyin.com", "iesdouyin.com", "v.douyin.com",
    "xiaohongshu.com", "xhslink.com",
    "bilibili.com", "b23.tv",
    "weibo.com",
    "kuaishou.com",
    "zhihu.com", "zhihu.com/p",
    "weread.qq.com",   # 微信读书：无公开 API，存卡片跳转，离线全文走 EPUB 导入
]


def resolve_url(url):
    """B站短链（b23.tv）：跟随重定向解析出真实 URL，再决定按图文抓取还是卡片"""
    if "b23.tv" not in url:
        return url
    try:
        r = requests.get(url, allow_redirects=True, timeout=15, headers={"User-Agent": CHROME_UA})
        return r.url or url
    except Exception:
        return url


def classify(url):
    host = (urlparse(url).hostname or "").lower()
    path = urlparse(url).path or ""
    # B 站专栏 / 图文动态：正文可抓，走 web（正文含图）
    if "bilibili.com" in host and (path.startswith("/read/") or path.startswith("/opus/")):
        return "web"
    for p in CARD_HOSTS:
        if p in host:
            return "card"
    return "web"


def source_name(url):
    host = (urlparse(url).hostname or "").lower()
    for p in CARD_HOSTS:
        if p in host:
            return p.split(".")[0]
    return host


def is_blocked(title, text):
    """命中验证页/风控页特征 → True"""
    sample = f"{title or ''} {text or ''}"[:800]
    return any(w.lower() in sample.lower() for w in BLOCK_WORDS)


def _platform_cookie(host):
    """读设置里的平台 Cookie（抖音/小红书 web 需登录 Cookie 才有完整数据）
    没有返回空串 → 抓取降级为「标题 + 跳转原文」卡片"""
    try:
        import db as _db
        if "douyin" in host:
            return _db.get_setting("douyin_cookie", "") or ""
        if "xiaohongshu" in host or "xhslink" in host:
            return _db.get_setting("xhs_cookie", "") or ""
    except Exception:
        return ""
    return ""


def fetch_html(url):
    """优先 requests + 真实浏览器 UA 抓取；失败时退回 trafilatura"""
    try:
        r = requests.get(url, timeout=15, headers={
            "User-Agent": CHROME_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        })
        r.raise_for_status()
        return r.text
    except Exception:
        return trafilatura.fetch_url(url)


# 公众号文章底部常见的垃圾提示行（抓取后清理，避免污染正文）
TAIL_WORDS = (
    "微信扫一扫", "轻点两下", "取消允许", "使用小程序", "关注该公众号",
    "知道了", "预览时标签不可点", "分享留言", "收藏听过", "不喜欢",
)


def clean_tail(md):
    """去掉公众号文章常见的底部垃圾提示行"""
    lines = []
    for ln in md.splitlines():
        s = ln.strip()
        if any(w in s for w in TAIL_WORDS):
            continue
        lines.append(ln)
    return "\n".join(lines).strip()


def enable_lazy_images(html):
    """懒加载图片还原：data-src / data-original / data-srcset → 真实 src，提取时才能抓到图"""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        changed = 0
        for img in soup.find_all("img"):
            if not img.get("src"):
                for attr in ("data-src", "data-original", "data-lazy-src", "data-url"):
                    if img.get(attr):
                        img["src"] = img[attr]
                        changed += 1
                        break
            if not img.get("src") and img.get("data-srcset"):
                first = img["data-srcset"].split(",")[0].split()[0]
                img["src"] = first
                changed += 1
        for source in soup.find_all("source"):
            ds = source.get("data-srcset")
            if ds and not source.get("srcset"):
                source["srcset"] = ds
                changed += 1
        return str(soup) if changed else html
    except Exception:
        return html


def localize_images(md):
    """把 Markdown 里的远程图片下载到本地并替换为本地路径（离线可看）
    带 Referer 头：微信公众号图片（mmbiz.qpic.cn）有防盗链，不带会 403"""
    def _dl(m):
        alt, url = m.group(1), m.group(2)
        if not url.startswith(("http://", "https://")):
            return m.group(0)
        try:
            r = requests.get(url, timeout=10, headers={
                "User-Agent": CHROME_UA,
                "Referer": "https://mp.weixin.qq.com/",  # 微信防盗链
            })
            r.raise_for_status()
            ct = r.headers.get("content-type", "")
            ext = ".jpg"
            if "png" in ct: ext = ".png"
            elif "webp" in ct: ext = ".webp"
            elif "gif" in ct: ext = ".gif"
            IMG_DIR.mkdir(parents=True, exist_ok=True)
            fn = f"img_{int(time.time() * 1000)}_{abs(hash(url)) % 100000}{ext}"
            (IMG_DIR / fn).write_bytes(r.content)
            return f"![{alt}](/api/local/snapshots/imgs/{fn})"
        except Exception:
            return m.group(0)  # 下载失败保留原链接
    return re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _dl, md)


def is_wechat(url):
    host = (urlparse(url).hostname or "").lower()
    return any(h in host for h in WECHAT_HOSTS)


def extract_wechat(url):
    """公众号文章专用解析（wechat-article-parser）→ (md, title, cover) 或 None"""
    if not wechat_parse:
        return None
    try:
        r = wechat_parse(url, timeout=20, user_agent=CHROME_UA)
        md = (r.article_markdown or "").strip()
        if not md:
            return None
        return md, (r.article_title or ""), (r.article_cover_image or "")
    except Exception:
        return None


def extract_bili_opus(html):
    """B站图文（opus/read）：定位正文容器，保留图片原位转 Markdown
    → md 或 None（找不到正文容器时回退通用提取）"""
    try:
        from bs4 import BeautifulSoup
        import markdownify
        soup = BeautifulSoup(html, "html.parser")
        container = (soup.select_one(".opus-module-content")
                     or soup.select_one(".opus-content")
                     or soup.select_one("article")
                     or soup.select_one(".article-content")
                     or soup.select_one(".text-area"))
        if not container:
            return None
        for img in container.find_all("img"):
            src = img.get("src") or img.get("data-src") or ""
            if not src and img.get("data-srcset"):
                src = img["data-srcset"].split(",")[0].split()[0]
            if src:
                img["src"] = src
        md = markdownify.markdownify(str(container), heading_style="ATX")
        title = ""
        t = soup.select_one(".opus-module-title__content")
        if t:
            title = t.get_text(strip=True)
        return (md.strip() or None), title
    except Exception:
        return None


def bili_cover(html):
    """B站图文封面图：og:image 或标题区首图"""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        m = soup.select_one('meta[property="og:image"]')
        if m and m.get("content"):
            return _abs(m["content"])
        img = soup.select_one(".opus-module-title img") or soup.select_one("img.b-img__inner")
        if img:
            return _abs(img.get("src") or "")
    except Exception:
        pass
    return ""


def _abs(u):
    """协议相对 URL 补全为 https"""
    return "https:" + u if u.startswith("//") else u


def extra_remote_images(html, md):
    """B站图文等深懒加载页面：从原始 HTML 兜底提取正文图链，下载并追加到 md"""
    urls = re.findall(r"//i0\.hdslb\.com/bfs/article/[^\"'<>\s\\]+", html or "")
    imgs = [u for u in urls if any(x in u.lower() for x in (".jpg", ".png", ".webp", ".jpeg", ".gif"))]
    if not imgs:
        return md
    tail = ["\n\n---\n**图片（自动提取）**\n"]
    for u in imgs:
        tail.append(f"![img]({'https:' + u if u.startswith('//') else u})")
    return localize_images(md + "\n".join(tail))


def save_web(url):
    """抓取正文 → 转 Markdown（含图片本地化）→ 存本地 .md 快照
    → (title, path, md_text, source_url) 或 None
    阅读页直接渲染 Markdown，末尾提供「跳转原文」按钮（对应 source_url）。
    warn 非空表示抓到的是验证页/风控页，未存档。"""
    html = None
    md = None
    title = ""
    # 公众号文章 → 专用解析器（图文保真 + 封面 + 元数据）
    if is_wechat(url):
        got = extract_wechat(url)
        if got:
            md, title, cover = got
            if cover:
                md = f"![封面]({cover})\n\n{md}"
    # 其余网页 / 公众号解析失败 → trafilatura
    if md is None:
        html = fetch_html(url)
        if not html:
            return None, "抓取失败：可能不是可直接访问的网页"
        html = enable_lazy_images(html)
        meta = None
        opus_ok = False
        # B站图文：优先按正文容器原位提取（图片位置正确 + 真实标题）
        if "bilibili.com" in url:
            got = extract_bili_opus(html)
            if got and got[0]:
                md, btitle = got
                opus_ok = True
                cover = bili_cover(html)
                if cover:
                    md = f"![封面]({cover})\n\n{md}"
                meta = trafilatura.extract_metadata(html)
                if btitle:
                    title = btitle[:120]
                else:
                    title = (meta.title if meta and meta.title else url)[:120]
        if md is None:
            md = trafilatura.extract(html, include_comments=False, include_tables=False,
                                     include_images=True, output_format="markdown")
            if not title:
                meta = trafilatura.extract_metadata(html)
                title = (meta.title if meta and meta.title else url)[:120]
        elif "bilibili.com" not in url:
            meta = trafilatura.extract_metadata(html)
            if not title:
                title = (meta.title if meta and meta.title else url)[:120]
    if is_blocked(title, md):
        return None, ("该链接返回的是微信/平台验证页（反爬风控）。改用：手机微信打开文章 → 右上角… → "
                      "「在浏览器打开」复制新链接再试；或直接在书库里新建笔记粘贴正文。")
    if not md:
        return None, "抓取失败：页面没有可提取的正文"
    md = clean_tail(md)
    md = localize_images(md)
    # 兜底：仅通用提取没带出图时，才从原始 HTML 补图（追加末尾）
    if ("bilibili.com" in url or "b23.tv" in url) and not opus_ok and "/api/local/" not in md:
        md = extra_remote_images(html, md)
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    fname = f"snap_{int(time.time())}_{abs(hash(url)) % 10000}.md"
    fpath = SNAP_DIR / fname
    fpath.write_text(f"# {title}\n\n{md}", encoding="utf-8")
    return (title, str(fpath), md[:50000], url), None


def extract_bvid(url):
    """从 B 站链接提取 BV 号（官方嵌入播放器用）"""
    m = re.search(r"(BV[0-9A-Za-z]{10})", url)
    return m.group(1) if m else ""


def _og_meta(html):
    """提取 og:title / og:image / og:description（小红书等平台封面图）"""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")

        def get(prop):
            m = soup.select_one(f'meta[property="{prop}"]') or soup.select_one(f'meta[name="{prop}"]')
            return (m.get("content") or "").strip() if m else ""
        return get("og:title"), get("og:image"), get("og:description")
    except Exception:
        return "", "", ""


def _localize_images(urls, prefix, referer):
    """下载图片列表到本地 IMG_DIR，返回 ['/api/local/snapshots/imgs/fn', ...]
    urls: 图片 URL 列表；referer: 防盗链来源"""
    out = []
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    for img in urls:
        img = _abs(img)
        if not img:
            continue
        try:
            r = requests.get(img, timeout=12, headers={
                "User-Agent": CHROME_UA, "Referer": referer,
            })
            if r.status_code != 200 or not r.content:
                continue
            ct = r.headers.get("content-type", "")
            ext = ".png" if "png" in ct else (".webp" if "webp" in ct else ".jpg")
            fn = f"{prefix}_{int(time.time() * 1000)}_{abs(hash(img)) % 100000}{ext}"
            (IMG_DIR / fn).write_bytes(r.content)
            out.append(f"/api/local/snapshots/imgs/{fn}")
        except Exception:
            continue
    return out


def _xhs_card(url):
    """小红书：抓 og 元数据 + 正文多图 → (title, md)
    有登录 Cookie 时提取图文帖全部正文图（本地化）；无 Cookie 降级为标题+跳转"""
    cookie = _platform_cookie(url)
    html = _fetch_with_cookie(url, cookie)
    if not html:
        return "", ""
    title, img, desc = _og_meta(html)
    if not title:
        m = re.search(r"<title>([^<]+)</title>", html)
        title = m.group(1).strip()[:120] if m else ""
    if title and "小红书" in title and len(title) <= 20 and "生活兴趣社区" in title:
        title = ""  # 登录墙页的默认标题，不算真标题
    if not title:
        m = re.search(r"noteId[\"']?\s*[:=]\s*[\"'](\w+)", html)
        if m:
            title = f"小红书笔记（{m.group(1)[:8]}…）"
    md = ""
    if desc and "在小红书，分享照片" not in desc:
        md += desc[:500]

    # 正文多图：__INITIAL_STATE__ JSON 里 note.images[].infoList[].url
    imgs = []
    try:
        m = re.search(r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\})\s*</script>", html, re.S)
        if m:
            import json
            state = json.loads(m.group(1))
            def walk(o):
                if isinstance(o, dict):
                    if o.get("images") and isinstance(o["images"], list):
                        for im in o["images"]:
                            if not isinstance(im, dict):
                                continue
                            info = im.get("infoList") or []
                            for u in info:
                                if isinstance(u, dict) and u.get("url"):
                                    imgs.append(u["url"])
                                    break
                    for v in o.values():
                        walk(v)
                elif isinstance(o, list):
                    for v in o:
                        walk(v)
            walk(state)
    except Exception:
        pass
    if not imgs:  # fallback：正则扫正文图 URL
        for u in re.findall(r'"url"\s*:\s*"(https?://[^"]*(?:sns-webpic|sns-img|ci\.xiaohongshu)[^"]*)"', html):
            u = u.replace("\\u002F", "/").replace("\\/", "/")
            if u not in imgs:
                imgs.append(u)
    if not imgs and img and "生活兴趣社区" not in img:
        imgs = [img]
    imgs = imgs[:20]
    # 壳页/风控页过滤：正文若只是版权页脚（无登录时的默认页），丢弃正文不存垃圾
    SHELL_MARKS = ["行吟信息科技", "电话：9501-3888", "上海市黄浦区马当路388号", "© 2014-2026", "下载小红书"]
    if any(m in md for m in SHELL_MARKS):
        md = ""
    if imgs:
        local = _localize_images(imgs, "xhs", "https://www.xiaohongshu.com/")
        if local:
            md = "\n\n".join([f"![{title or '小红书'}]({p})" for p in local]) + "\n\n" + md
        else:
            md = "\n\n".join([f"![{title or '小红书'}]({u})" for u in imgs]) + "\n\n" + md
    return (title or "小红书笔记（图文）"), md


def _fetch_with_cookie(url, cookie):
    """带 Cookie 抓页面（Cookie 用于抖音/小红书等登录墙平台）"""
    if not cookie:
        return fetch_html(url)
    try:
        r = requests.get(url, timeout=20, headers={
            "User-Agent": CHROME_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Cookie": cookie,
        })
        r.raise_for_status()
        return r.text
    except Exception:
        return fetch_html(url)


def _douyin_card(url):
    """抖音：短链解析 → 视频页（视频或图文帖）
    有登录 Cookie：提取视频直链 / 图文图集（本地化）→ 阅读页内嵌预览
    无 Cookie：抖音 web 是登录墙 → 降级为标题 + 跳转原文"""
    final = url
    cookie = _platform_cookie(url)
    try:
        if "douyin.com" in url and (url.count("/") < 4 or "/video/" not in url):
            r = requests.get(url, allow_redirects=True, timeout=15,
                             headers={"User-Agent": CHROME_UA, "Accept-Language": "zh-CN,zh;q=0.9",
                                      "Cookie": cookie} if cookie else
                             {"User-Agent": CHROME_UA, "Accept-Language": "zh-CN,zh;q=0.9"})
            final = r.url or url
    except Exception:
        pass
    html = _fetch_with_cookie(final, cookie)
    if not html:
        return "", ""
    title, img, video = _og_meta(html)
    video = video or ""
    if not video and "play_addr" in html:
        m = re.search(r'"play_addr":\{[^}]*?"url_list":\["([^"]+)"', html)
        if m:
            video = m.group(1).replace("\\u002F", "/").replace("\\/", "/")
    if not video:
        for m in re.finditer(r'"url_list":\["([^"]+)"', html):
            u = m.group(1).replace("\\u002F", "/").replace("\\/", "/")
            if "video" in u.lower() or ".mp4" in u.lower():
                video = u
                break
    if not title:
        m = re.search(r"<title>([^<]+)</title>", html)
        title = m.group(1).strip()[:120] if m else ""
    title = re.sub(r"\s*-\s*抖音$", "", title)
    if title and len(title) <= 12 and ("抖音" in title or "登录" in title):
        title = ""  # 登录墙/壳页标题，不算真标题

    # 图集：无视频 → 提取正文图片并本地化（有 Cookie 时页面才有图集数据）
    if not video:
        imgs = []
        try:
            m = re.search(r"window\._ROUTER_DATA\s*=\s*(\{.*?\})\s*</script>", html, re.S)
            if m:
                import json
                j = json.loads(m.group(1))
                def walk(o):
                    if isinstance(o, dict):
                        if isinstance(o.get("images"), list):
                            for im in o["images"]:
                                if isinstance(im, dict) and im.get("url_list"):
                                    for u in im["url_list"]:
                                        if "douyinpic" in u:
                                            imgs.append(u)
                                            break
                        for v in o.values():
                            walk(v)
                    elif isinstance(o, list):
                        for v in o:
                            walk(v)
                walk(j)
        except Exception:
            pass
        if not imgs:
            for u in re.findall(r'"url_list"\s*:\s*\["([^"]*douyinpic[^"]*)"', html):
                u = u.replace("\\u002F", "/").replace("\\/", "/")
                if u not in imgs:
                    imgs.append(u)
        imgs = imgs[:20]
        if imgs:
            local = _localize_images(imgs, "dy", "https://www.douyin.com/")
            if local:
                return title or "来自 抖音", "imgs:" + "|".join(local)
    if video:
        return title or "来自 抖音", f"vurl:{video}\ncover:{img}"
    # 全拿不到（无 Cookie 登录墙）：只保留标题（尽量语义化）
    if not title:
        m = re.search(r"/video/(\d+)", final)
        title = f"抖音视频（{m.group(1)[-8:]}）" if m else "来自 抖音"
    return title, ""


def save_card(url):
    """平台链接 → 卡片存档（只存元信息，正文留在原文平台）
    返回 (标题, url, 附加内容)；B 站附加 bvid 用于在线预览，小红书附加封面+简介，抖音附加视频地址。"""
    host = (urlparse(url).hostname or "").lower()
    extra = ""
    if "xiaohongshu" in host or "xhslink" in host:
        t, md = _xhs_card(url)
        if t:
            return t, url, md
    if "douyin.com" in host or "iesdouyin.com" in host:
        t, extra = _douyin_card(url)
        if t:
            return t, url, extra
    if "bilibili" in host or "b23" in host:
        bvid = extract_bvid(url)
        if bvid:
            extra = f"bvid:{bvid}"
        # B 站卡片也提取真实标题（og:title），而不是“来自 bilibili”
        title = _bili_card_title(url)
        if title:
            return title, url, extra
    if "kuaishou.com" in host or "v.kuaishou.com" in host:
        t, real, md = _kuaishou_card(url)
        if t:
            return t, real, md
    return f"来自 {host}", url, extra


def _bili_card_title(url):
    try:
        html = fetch_html(url)
        if not html:
            return ""
        import re as _re
        m = _re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', html)
        if m:
            return m.group(1).strip()[:120]
        m = _re.search(r"<title>([^<]+)</title>", html)
        if m:
            return m.group(1).strip()[:120]
    except Exception:
        pass
    return ""


def _kuaishou_card(url):
    """快手短视频 → 卡片：短链重定向 → og 元数据（标题/封面/简介）
    无登录时详情页是壳，只提取元信息 + 跳转原文（方案 A 降级路径）"""
    try:
        real = url
        if "v.kuaishou.com" in (urlparse(url).hostname or ""):
            r = requests.get(url, allow_redirects=True, timeout=15,
                             headers={"User-Agent": CHROME_UA})
            real = r.url or url
        html = fetch_html(real)
        if not html or is_blocked("", html):
            return "", ""
        t, img, desc = _og_meta(html)
        title = t or f"来自 kuaishou.com"
        md = ""
        if img:
            md = f"![封面]({img})\n\n"
        if desc:
            md += f"{desc}\n\n"
        md += f"> 快手短视频：正文需打开原文观看（无登录仅能存档标题与封面）\n\n[→ 打开快手原文]({real})\n\n"
        return title[:120], real, md
    except Exception:
        return "", ""
