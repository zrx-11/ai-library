#!/usr/bin/env python3
"""Assemble the static Understand Anything viewer for GitHub Pages from .ua data and repo sources."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

LANG_BY_EXT = {
    "bash": "bash", "c": "c", "cc": "cpp", "cpp": "cpp", "cs": "csharp",
    "css": "css", "go": "go", "h": "c", "hpp": "cpp", "html": "markup",
    "java": "java", "js": "javascript", "jsx": "jsx", "json": "json",
    "md": "markdown", "mjs": "javascript", "py": "python", "rb": "ruby",
    "rs": "rust", "sh": "bash", "ts": "typescript", "tsx": "tsx",
    "txt": "text", "yaml": "yaml", "yml": "yaml",
}
MAX_SOURCE_BYTES = 1024 * 1024
DATA_FILES = (
    "knowledge-graph.json",
    "code-lessons.json",
    "meta.json",
    "config.json",
    "domain-graph.json",
    "diff-overlay.json",
    "staleness.json",
)


def normalize_graph_path(raw: str, repo_root: Path) -> str:
    value = raw.replace("\\", "/").strip()
    while value.startswith("./"):
        value = value[2:]
    if not value or value.startswith("/") or re.match(r"^[A-Za-z]:/", value):
        raise SystemExit(f"knowledge graph has a non-relative file path: {raw!r}")
    if ".." in value.split("/"):
        raise SystemExit(f"knowledge graph path escapes repository: {raw!r}")
    resolved = (repo_root / value).resolve()
    try:
        resolved.relative_to(repo_root.resolve())
    except ValueError as exc:
        raise SystemExit(f"knowledge graph path escapes repository: {raw!r}") from exc
    return value


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--dist-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve()
    dist_dir = Path(args.dist_dir).resolve()
    out_dir = Path(args.out_dir).resolve()
    ua_dir = repo_root / ".ua"
    if not (dist_dir / "index.html").is_file():
        raise SystemExit(f"dashboard build not found: {dist_dir}")
    if not (ua_dir / "knowledge-graph.json").is_file():
        raise SystemExit(f"knowledge graph not found under {ua_dir}")

    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(dist_dir, out_dir)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    data_dir = out_dir / "data"
    files_dir = data_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    for name in DATA_FILES:
        source = ua_dir / name
        if source.is_file():
            shutil.copy2(source, data_dir / name)

    graph = json.loads((ua_dir / "knowledge-graph.json").read_text(encoding="utf-8"))
    project_name = ((graph.get("project") or {}).get("name") or "AI-Library").strip()
    graph_paths = sorted(
        {
            normalize_graph_path(node["filePath"], repo_root)
            for node in graph.get("nodes", [])
            if isinstance(node.get("filePath"), str) and node["filePath"].strip()
        }
    )

    total_bytes = 0
    for rel_path in graph_paths:
        full_path = repo_root / rel_path
        if not full_path.is_file():
            raise SystemExit(f"graph-listed source file missing from checkout: {rel_path}")
        raw = full_path.read_bytes()
        if len(raw) > MAX_SOURCE_BYTES:
            print(f"skip >1MB: {rel_path}", file=sys.stderr)
            continue
        if b"\x00" in raw:
            print(f"skip binary: {rel_path}", file=sys.stderr)
            continue
        content = raw.decode("utf-8")
        ext = full_path.suffix.lstrip(".").lower()
        payload = {
            "path": rel_path,
            "language": LANG_BY_EXT.get(ext, "text"),
            "content": content,
            "sizeBytes": len(raw),
            "lineCount": 0 if content == "" else len(re.split(r"\r\n|\n|\r", content)),
        }
        target = files_dir / (rel_path + ".json")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
            newline="\n",
        )
        total_bytes += len(raw)

    index_path = out_dir / "index.html"
    html = index_path.read_text(encoding="utf-8")
    cloud = {
        "dataBase": "./data",
        "dataQuery": "",
        "projectName": project_name,
        "workspace": "zrx-11/ai-library",
        "repoUrl": "https://github.com/zrx-11/ai-library",
        "commit": "main",
        "isPublic": True,
        "manageUrl": None,
        "homeUrl": "https://zrx-11.github.io/ai-library/",
    }
    html = html.replace("<html lang=\"en\">", "<html lang=\"zh-CN\">", 1)
    html = html.replace(
        "<title>Understand Anything</title>",
        f"<title>{project_name} · 代码知识图谱</title>",
        1,
    )
    if "window.__UA_CLOUD__" not in html:
        marker = '<script type="module"'
        if marker not in html:
            raise SystemExit("cannot find module script tag in built index.html")
        inject = (
            "<script>\nwindow.__UA_CLOUD__ = "
            + json.dumps(cloud, ensure_ascii=False, separators=(",", ":"))
            + ";\n</script>\n    "
        )
        html = html.replace(marker, inject + marker, 1)
    index_path.write_text(html, encoding="utf-8", newline="\n")

    site_files = [p for p in out_dir.rglob("*") if p.is_file()]
    print(
        f"Built {out_dir}: {len(site_files)} files, "
        f"{len(graph_paths)} source files ({total_bytes} raw bytes)"
    )


if __name__ == "__main__":
    main()