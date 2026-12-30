"""Combine library PDFs in order, without rendering their pages again."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

from .library import LIBRARY, directory, safe_file, valid_name


def merge_target(base, category, name):
    name = name.strip()
    if name.lower().endswith(".pdf"):
        name = name[:-4]
    target = directory(base, category) / (valid_name(name) + ".pdf")
    if target.exists() or target.is_symlink():
        raise ValueError("此分类中已存在同名文件，请换一个名称")
    return target


def _stamp(path):
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def _bookmarks(source, title, offset):
    entries = source.get_toc(simple=False)
    # A note's own top-level heading can serve as the chapter bookmark.
    use_heading = (
        entries
        and entries[0][2] == 1
        and (entries[0][1] == title or source.metadata.get("creator") == "MD2PDF")
        and not any(row[0] == 1 for row in entries[1:])
    )
    if not use_heading:
        yield [1, title, offset + 1, 0]
    for level, text, page, dest in entries:
        if page > 0:
            page += offset
            dest["page"] = page - 1
        yield [level if use_heading else level + 1, text, page, dest]


def merge_pdfs(paths, category, name, *, keep=True, base=LIBRARY):
    base = Path(base)
    paths = [safe_file(Path(p), base) for p in paths]
    if len(paths) < 2 or len(set(paths)) != len(paths):
        raise ValueError("请至少选择两份不同的 PDF")
    target = merge_target(base, category, name)
    snapshots = {p: _stamp(p) for p in paths}
    toc = []
    pages = 0
    # PyMuPDF can replace its output inode. Keep work in a private directory
    # and give the published file the same permissions as individual exports.
    with TemporaryDirectory(dir=target.parent, prefix=".merge-") as work:
        temp = Path(work) / "merged.pdf"
        with pymupdf.open() as result:
            for path in paths:
                try:
                    with pymupdf.open(path) as source:
                        if not source.is_pdf or not len(source) or source.needs_pass:
                            raise ValueError("请选择未加密且有内容的 PDF")
                        toc.extend(_bookmarks(source, path.stem, pages))
                        result.insert_pdf(source)
                        pages += len(source)
                except Exception as exc:
                    raise ValueError(f"无法合并「{path.name}」 · {exc}") from exc
            result.set_toc(toc)
            result.set_metadata({"title": target.stem, "creator": "MD2PDF"})
            result.save(temp, garbage=3, deflate=True)
        temp.chmod(0o600)
        with pymupdf.open(temp) as check:
            if len(check) != pages or len(check.get_toc()) != len(toc):
                raise ValueError("合并后页数或书签校验失败，已保留全部原件")
        # Atomic publication also handles a name collision during the merge.
        os.link(temp, target)

    warnings = []
    if keep is False:
        for path in paths:
            try:
                if _stamp(safe_file(path, base)) != snapshots[path]:
                    raise ValueError("合并期间文件已变化")
                subprocess.run(
                    ["gio", "trash", str(path)], check=True, capture_output=True
                )
            except (ValueError, OSError, subprocess.CalledProcessError) as exc:
                warnings.append(f"未移到回收站 · {path.name} · {exc}")
    return {"output": str(target), "pages": pages, "warnings": warnings}


if __name__ == "__main__":
    # Run separately from the desktop preview. PyMuPDF cannot be used by
    # multiple threads in the same process.
    try:
        print(json.dumps(merge_pdfs(**json.load(sys.stdin)), ensure_ascii=False))
    except Exception as exc:
        sys.exit(str(exc))
