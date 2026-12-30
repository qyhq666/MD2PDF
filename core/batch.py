"""Shared discovery and output layout for a folder of notes."""

import re
from pathlib import Path

from .library import directory

MARKDOWN = (".md", ".markdown")


def natural_key(path):
    return [
        int(s) if s.isdecimal() else s
        for s in re.split(r"(\d+)", str(path).casefold())
    ]


def scan_notes(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("请选择普通文件夹，不能使用符号链接")

    def fail(error):
        raise error

    notes = []
    for folder, dirs, files in root.walk(on_error=fail):
        dirs[:] = [
            d for d in dirs if not d.startswith(".") and not (folder / d).is_symlink()
        ]
        for name in files:
            if name.startswith(".") or Path(name).suffix.lower() not in MARKDOWN:
                continue
            path = folder / name
            if not path.is_symlink() and path.is_file():
                notes.append(path)
    if not notes:
        raise ValueError(f"文件夹「{root.name}」及其子目录中没有 Markdown 笔记")
    return sorted(notes, key=lambda p: natural_key(p.relative_to(root)))


def output_dir(dest, path, root, flat):
    if root is None or flat:
        return dest
    return directory(dest, path.parent.relative_to(root))
