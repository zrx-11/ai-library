# -*- coding: utf-8 -*-
import urllib.request
from urllib.parse import quote

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

TARGETS = [
    ("hello-ai-zhishu", "交付说明.md"),
    ("sudoku-zhishu", "交付说明.md"),
]


def fetch(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        return opener.open(req, timeout=20).read().decode("utf-8", "replace")
    except Exception as e:
        return "ERR %s: %s" % (type(e).__name__, e)


for repo, name in TARGETS:
    url = "https://raw.githubusercontent.com/zrx-11/%s/main/%s" % (repo, quote(name))
    text = fetch(url)
    print("=" * 60)
    print(repo, name, "len=", len(text))
    print(text[:2200])
    print()
