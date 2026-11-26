import urllib.request

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    r = opener.open("http://127.0.0.1:5000/", timeout=10)
    body = r.read()
    print("HTTP", r.status, "len", len(body))
    print("has_title:", b"<title>" in body)
except Exception as e:
    print("ERR", type(e).__name__, e)
