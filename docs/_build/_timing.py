import time
import urllib.request

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for i in range(3):
    t = time.time()
    try:
        r = opener.open("http://127.0.0.1:5000/", timeout=60)
        body = r.read()
        print("req%d  %.3fs  %d bytes" % (i + 1, time.time() - t, len(body)))
    except Exception as e:
        print("req%d  %.3fs  ERR %s" % (i + 1, time.time() - t, e))
