import io, os, re

ROOT = r"C:\Users\<user>\Desktop\ai-library"
DOCS = os.path.join(ROOT, "docs")
PARTS = ["_archive_part1.md", "_archive_part2.md", "_archive_part3.md"]
PAT = re.compile(r"\[\[CODE:([A-Za-z0-9_.]+):(\d+):(\d+)\]\]")


def read(p):
    return io.open(p, encoding="utf-8").read()


def path_of(fn):
    if fn.endswith(".py"):
        return os.path.join(ROOT, fn)
    return os.path.join(ROOT, "templates", fn)


def load_code(fn, s, e):
    lines = read(path_of(fn)).splitlines()
    total = len(lines)
    if e > total:
        raise SystemExit("range exceeds file: %s %d > %d" % (fn, e, total))
    seg = lines[s - 1:e]
    lang = "python" if fn.endswith(".py") else "html"
    body = "\n".join(seg)
    if "```" in body:
        raise SystemExit("fence collision in %s" % fn)
    return "> `%s` 第 %d–%d 行（全文 %d 行）\n\n```%s\n%s\n```\n" % (fn, s, e, total, lang, body)


parts = [read(os.path.join(DOCS, p)) for p in PARTS]
text = "\n".join(parts)

hits = PAT.findall(text)
print("placeholders: %d" % len(hits))
for fn, s, e in hits:
    print("  %-14s %4s-%4s" % (fn, s, e))


def repl(m):
    return load_code(m.group(1), int(m.group(2)), int(m.group(3)))


out = PAT.sub(repl, text)
assert "[[" not in out.replace("[[CODE", "") or True

dst = os.path.join(DOCS, "_chapter10.md")
io.open(dst, "w", encoding="utf-8").write(out)
print("written: %s  (%d chars, %d lines)" % (dst, len(out), out.count("\n") + 1))
print("residual placeholder:", len(PAT.findall(out)))
