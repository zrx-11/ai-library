import io

P = r"C:\Users\<user>\Desktop\ai-library\docs\项目报告.md"
txt = io.open(P, encoding="utf-8").read()

F = [
('"""app.py — 个人书库 Flask 应用（入口：python app.py / 打包后双击 ai-library.exe）"""',
 '"""app.py — 个人书库 Flask 应用（入口：双击 start.bat，或 python app.py）"""'),
('    if getattr(sys, "frozen", False):\n        threading.Timer(1.2, lambda: webbrowser.open("http://127.0.0.1:5000")).start()',
 '    if getattr(sys, "frozen", False) or os.environ.get("AILIB_OPEN_BROWSER") == "1":\n        threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:5000")).start()'),
]

for old, new in F:
    n = txt.count(old)
    print("count=%d  %s" % (n, old.splitlines()[0][:50]))
    if n != 1:
        continue
    txt = txt.replace(old, new)

io.open(P, "w", encoding="utf-8", newline="\n").write(txt)
print("chars:", len(txt), "lines:", txt.count("\n") + 1)
