#!/usr/bin/env python3
"""Patch Understand Anything 2.10.8 cloud mode so the static GitHub Pages build can open source files."""
from pathlib import Path
import sys


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if old in text:
        return text.replace(old, new, 1)
    if new in text:
        return text
    raise SystemExit(f"patch anchor not found: {label}")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_dashboard.py <understand-anything-checkout>")
    root = Path(sys.argv[1]).resolve()
    dashboard = root / "understand-anything-plugin" / "packages" / "dashboard"
    if not dashboard.exists():
        dashboard = root / "packages" / "dashboard"
    components = dashboard / "src" / "components"
    if not components.exists():
        raise SystemExit(f"dashboard components not found under {dashboard}")

    code_viewer = components / "CodeViewer.tsx"
    text = code_viewer.read_text(encoding="utf-8")
    text = replace_once(
        text,
        '''function fileContentUrl(filePath: string, token: string): string {
  const params = new URLSearchParams({ token, path: filePath });
  return `/file-content.json?${params.toString()}`;
}''',
        '''function fileContentUrl(filePath: string, token: string): string {
  if (CLOUD) {
    const encoded = filePath.split("/").map(encodeURIComponent).join("/");
    return `${CLOUD.dataBase}/files/${encoded}.json`;
  }
  const params = new URLSearchParams({ token, path: filePath });
  return `/file-content.json?${params.toString()}`;
}''',
        "CodeViewer.fileContentUrl",
    )
    text = replace_once(
        text,
        '''    if (CLOUD) {
      setState({ status: "error", source: null, error: CLOUD_TOKEN });
      return;
    }

    const controller = new AbortController();''',
        '''    const controller = new AbortController();''',
        "CodeViewer.cloudGuard",
    )
    code_viewer.write_text(text, encoding="utf-8", newline="\n")

    file_explorer = components / "FileExplorer.tsx"
    text = file_explorer.read_text(encoding="utf-8")
    text = replace_once(
        text,
        'import { useI18n } from "../contexts/I18nContext";\nimport { CLOUD } from "../cloud";',
        'import { useI18n } from "../contexts/I18nContext";',
        "FileExplorer.import",
    )
    text = replace_once(
        text,
        '''  // In the cloud there is no source to show: selecting the file shows its details and the repository link.
  const handleOpenFile = (nodeId: string) => {
    navigateToNode(nodeId);
    if (!CLOUD) openCodeViewer(nodeId);
  };''',
        '''  // Static GitHub Pages build: source JSON is published beside the graph.
  const handleOpenFile = (nodeId: string) => {
    navigateToNode(nodeId);
    openCodeViewer(nodeId);
  };''',
        "FileExplorer.handleOpenFile",
    )
    file_explorer.write_text(text, encoding="utf-8", newline="\n")

    node_info = components / "NodeInfo.tsx"
    text = node_info.read_text(encoding="utf-8")
    text = replace_once(
        text,
        'import { useI18n } from "../contexts/I18nContext";\nimport { CLOUD, cloudSourceUrl } from "../cloud";',
        'import { useI18n } from "../contexts/I18nContext";',
        "NodeInfo.import",
    )
    text = replace_once(
        text,
        '''            {CLOUD ? (
              // Source code is not uploaded to the cloud: open the file on the repository host, at the analyzed
              // commit. A graph published without a repository link has nowhere to send the reader.
              cloudSourceUrl(CLOUD, node.filePath, node.lineRange) && (
                <a
                  href={cloudSourceUrl(CLOUD, node.filePath, node.lineRange)!}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={t.cloud.viewSource}
                  className="shrink-0 text-[10px] font-semibold uppercase tracking-wider px-2.5 py-1 rounded border border-accent/30 text-accent hover:text-accent-bright hover:border-accent/60 transition-colors"
                >
                  {t.common.openCode} ↗
                </a>
              )
            ) : (
              <button
                type="button"
                onClick={() => openCodeViewer(node.id)}
                className="shrink-0 text-[10px] font-semibold uppercase tracking-wider px-2.5 py-1 rounded border border-accent/30 text-accent hover:text-accent-bright hover:border-accent/60 transition-colors"
              >
                {t.common.openCode}
              </button>
            )}''',
        '''            <button
              type="button"
              onClick={() => openCodeViewer(node.id)}
              className="shrink-0 text-[10px] font-semibold uppercase tracking-wider px-2.5 py-1 rounded border border-accent/30 text-accent hover:text-accent-bright hover:border-accent/60 transition-colors"
            >
              {t.common.openCode}
            </button>''',
        "NodeInfo.openCode",
    )
    node_info.write_text(text, encoding="utf-8", newline="\n")
    print("Patched CodeViewer.tsx, FileExplorer.tsx, NodeInfo.tsx")


if __name__ == "__main__":
    main()