"""The library is a plain directory. Never follow a link out of it."""

import os
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "PDF"
STATE = ROOT / ".state"


def directory(base, name):
    if base.is_symlink():
        raise ValueError("资料库不能是符号链接")
    path = Path(name)
    if path.is_absolute() or any(p.startswith(".") for p in path.parts):
        raise ValueError("请选择资料库内的普通目录")
    dest = base
    for part in path.parts:
        dest = dest / part
        if dest.is_symlink():
            raise ValueError("不支持符号链接目录")
    return dest


def valid_name(name):
    name = name.strip()
    if not name or name.startswith(".") or any(x in name for x in "/\\\r\n\0"):
        raise ValueError("请输入名称，不含路径分隔符，且不以点开头")
    return name


def catalogue(base=LIBRARY):
    if not base.is_dir() or base.is_symlink():
        raise ValueError("找不到 PDF 资料库")
    dirs, files = [], []

    def fail(error):
        raise error

    for root, children, names in base.walk(on_error=fail):
        children[:] = sorted(
            [
                d
                for d in children
                if not d.startswith(".") and not (root / d).is_symlink()
            ]
        )
        dirs.append(root.relative_to(base).as_posix())
        for name in names:
            p = root / name
            if (
                name.startswith(".")
                or p.suffix.lower() != ".pdf"
                or p.is_symlink()
                or not p.is_file()
            ):
                continue
            files.append(p)
    return dirs, sorted(files, key=lambda f: f.stat().st_mtime_ns, reverse=True)


def safe_file(path, base=LIBRARY):
    if (
        path.suffix.lower() != ".pdf"
        or not path.is_file()
        or path.is_symlink()
        or path.name.startswith(".")
    ):
        raise ValueError("文件已移走或不是 PDF")
    directory(base, path.relative_to(base).parent)
    return path


def transfer(src, dest, move=False):
    if dest.exists() or dest.is_symlink():
        raise ValueError("同名文件已存在，请先重命名")
    if move:
        safe_file(src)
        os.link(src, dest)
        src.unlink()
    else:
        with src.open("rb") as f:
            if b"%PDF-" not in f.read(1024):
                raise ValueError("无法识别 PDF 文件")
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
            temp = Path(f.name)
        try:
            shutil.copyfile(src, temp)
            os.link(temp, dest)
        finally:
            temp.unlink(missing_ok=True)
