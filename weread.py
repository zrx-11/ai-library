"""weread.py — 微信读书书架同步（腾讯官方 Agent 网关）
官方方案：WeChatReading Skill（Tencent/WeChatReading）
POST https://i.weread.qq.com/api/agent/gateway
鉴权：Authorization: Bearer <用户自行配置的密钥>（用户在 weread.qq.com/r/weread-skills 登录获取 API Key）
功能：查本人书架（书名/作者/封面/直达阅读链接）"""
import requests

GATEWAY = "https://i.weread.qq.com/api/agent/gateway"
SKILL_VERSION = "1.0.5"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")


def _call(api_key, api_name, **params):
    body = {"api_name": api_name, "skill_version": SKILL_VERSION, **params}
    r = requests.post(GATEWAY, json=body, headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": UA,
    }, timeout=20)
    r.raise_for_status()
    data = r.json()
    if data.get("errcode") not in (0, None):
        raise RuntimeError(data.get("errmsg") or f"错误码 {data.get('errcode')}")
    return data


def sync_shelf(api_key):
    """同步书架 → (books, error)
    books: [{title, author, cover, url, status, progress, notes, rating}]"""
    if not api_key:
        return [], "还没有微信读书 API Key：到「设置」页填写（wrk- 开头）"
    if not api_key.startswith("wrk"):
        return [], "API Key 格式不对：应以 wrk- 开头（在 weread.qq.com/r/weread-skills 登录获取）"
    try:
        data = _call(api_key, "/shelf/sync")
    except Exception as e:
        return [], f"同步失败：{e}"
    books = []
    status_map = {1: "在读", 2: "读过", 3: "想读"}
    for b in (data.get("books") or []):
        book = b.get("book") or b
        title = book.get("title") or "未命名"
        author = book.get("author") or ""
        cover = book.get("cover") or ""
        reader_link = book.get("readerLink") or book.get("deepLink") or ""
        if not reader_link and book.get("bookId"):
            reader_link = f"https://weread.qq.com/web/bookDetail/{book['bookId']}"
        rs = b.get("readingStatus")
        books.append({
            "title": title, "author": author, "cover": cover,
            "url": reader_link,
            "status": status_map.get(rs, ""),
            "progress": b.get("readingProgress") or "",
            "notes": b.get("noteCount") or b.get("reviewCount") or 0,
            "rating": book.get("rating") or b.get("rating") or "",
        })
    return books, None


def _fmt_sec(sec):
    sec = int(sec or 0)
    h, m = divmod(sec // 60, 60)
    return f"{h} 小时 {m} 分钟" if h else f"{m} 分钟"


def read_stats(api_key):
    """阅读统计（总计 + 本月）→ (stats, error)"""
    if not api_key or not api_key.startswith("wrk"):
        return None, "微信读书 API Key 缺失或格式不对（wrk- 开头）"
    try:
        overall = _call(api_key, "/readdata/detail", mode="overall")
        monthly = _call(api_key, "/readdata/detail", mode="monthly")
    except Exception as e:
        return None, f"获取阅读统计失败：{e}"
    stats = {
        "total_days": overall.get("readDays") or 0,
        "total_time": _fmt_sec(overall.get("totalReadTime")),
        "day_avg": _fmt_sec(overall.get("dayAverageReadTime")),
        "monthly_time": _fmt_sec(monthly.get("totalReadTime")),
        "monthly_days": monthly.get("readDays") or 0,
        "compare": monthly.get("compare"),
        "read_stat": [{"stat": s.get("stat"), "counts": s.get("counts")}
                      for s in (overall.get("readStat") or [])],
        "longest": [{"title": (x.get("book") or {}).get("title", "有声内容"),
                     "time": _fmt_sec(x.get("readTime"))}
                    for x in (overall.get("readLongest") or [])[:5]],
        "prefer_category": overall.get("preferCategoryWord") or "",
        "prefer_time": overall.get("preferTimeWord") or "",
        "read_rate": overall.get("readRate"),
        "wr_read": _fmt_sec(overall.get("wrReadTime")),
        "wr_listen": _fmt_sec(overall.get("wrListenTime")),
    }
    return stats, None


def notebooks(api_key, limit=100):
    """我的笔记本概览（有笔记的书）→ (notes, error)
    notes: [{bookId, title, author, cover, note_count, review_count,
             bookmark_count, total, url}]"""
    if not api_key or not api_key.startswith("wrk"):
        return [], "微信读书 API Key 缺失或格式不对（wrk- 开头）"
    try:
        items, last_sort = [], 0
        while True:
            params = {"count": limit}
            if last_sort:
                params["lastSort"] = last_sort
            data = _call(api_key, "/user/notebooks", **params)
            books = data.get("books") or []
            for b in books:
                book = b.get("book") or {}
                book_id = b.get("bookId") or book.get("bookId") or ""
                review_count = int(b.get("reviewCount") or 0)
                note_count = int(b.get("noteCount") or 0)
                bookmark_count = int(b.get("bookmarkCount") or 0)
                items.append({
                    "bookId": book_id,
                    "title": book.get("title") or "未命名",
                    "author": book.get("author") or "",
                    "cover": book.get("cover") or "",
                    "note_count": note_count,          # 划线数
                    "review_count": review_count,      # 想法/点评数
                    "bookmark_count": bookmark_count,  # 书签数
                    "total": review_count + note_count + bookmark_count,
                    "url": f"https://weread.qq.com/web/bookDetail/{book_id}" if book_id else "",
                })
            if data.get("hasMore") != 1 or not books:
                break
            last_sort = books[-1].get("sort")
        items.sort(key=lambda x: x["total"], reverse=True)
        return items, None
    except Exception as e:
        return [], f"获取笔记概览失败：{e}"


def book_notes(api_key, book_id):
    """单本书的笔记内容（划线 + 想法/点评）→ (notes, error)
    notes: [{type: line|review, text, review, chapter, time}]"""
    if not api_key or not api_key.startswith("wrk"):
        return [], "微信读书 API Key 缺失或格式不对（wrk- 开头）"
    out = []
    try:
        data = _call(api_key, "/book/bookmarklist", bookId=book_id)
        chapters = {c.get("chapterUid"): c.get("title", "") for c in (data.get("chapters") or [])}
        for u in (data.get("updated") or []):
            out.append({
                "type": "line",
                "text": u.get("markText", ""),
                "review": "",
                "chapter": chapters.get(u.get("chapterUid"), ""),
                "time": u.get("createTime", ""),
            })
    except Exception:
        pass
    try:
        data = _call(api_key, "/review/list/mine", bookid=book_id, count=100)
        for r in (data.get("reviews") or []):
            rv = r.get("review") or {}
            out.append({
                "type": "review",
                "text": rv.get("abstract", "") or "",
                "review": rv.get("content", ""),
                "chapter": rv.get("chapterName", "") or "",
                "time": rv.get("createTime", ""),
            })
    except Exception:
        pass
    return out, None
