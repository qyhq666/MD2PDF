"""Resolve local image references without indexing unrelated parent folders."""

import json
import os
import re
import tempfile
from functools import cached_property
from pathlib import Path
from urllib.parse import unquote

IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp", ".avif"}
COMMON_DIRS = ("img", "images", "assets", "attachments", "图片", "附件")


def _broad(folder):
    # A marker at the top of a shared folder must not turn every note below
    # it into a request to index unrelated projects.
    return (
        len(folder.parts) <= 2
        or Path.home().is_relative_to(folder)
        or folder == Path(tempfile.gettempdir()).resolve()
    )


def project_root(note):
    repo = None
    for folder in note.parents:
        if _broad(folder):
            break
        # Keep Obsidian attachment settings for a Git checkout inside a vault.
        if (folder / ".obsidian").is_dir():
            return folder
        git = folder / ".git"
        if repo is None and (git.is_dir() or git.is_file()):
            repo = folder
    return repo


def image_directory(path):
    folder = Path(path).expanduser().resolve()
    if not folder.is_dir():
        raise ValueError(f"找不到图片文件夹 · {path}")
    return folder


class ImageLookup:
    def __init__(self, note, root=None, image_dir=None):
        self.home = note.parent
        selected = Path(root).resolve() if root else None
        if selected and not note.is_relative_to(selected):
            raise ValueError("笔记不在所选文件夹内")
        project = project_root(note)
        self.root = project or selected or self.home
        self.unmarked = project is None
        self.search_root = selected is not None or not _broad(self.root)
        self.extra = image_directory(image_dir) if image_dir else None
        self.dirs = [self.extra, self.root] if self.extra else [self.root]
        config = self.root / ".obsidian/app.json"
        try:
            settings = json.loads(config.read_text()) if config.is_file() else {}
            folder = (
                settings.get("attachmentFolderPath") if isinstance(settings, dict) else None
            )
            if isinstance(folder, str) and folder:
                self.dirs.append(
                    (self.home if folder.startswith("./") else self.root) / folder
                )
        except (OSError, ValueError):
            pass
        self.dirs.extend(self.home / d for d in COMMON_DIRS)

    def _allowed(self, path):
        return path.is_relative_to(self.root) or (
            self.extra is not None and path.is_relative_to(self.extra)
        )

    def _explicit_parent(self, name, path):
        # Unmarked projects may put a figure in a sibling tree. Only allow
        # the exact relative file, never a symlink escape or a parent scan.
        if not self.unmarked or ".." not in name.parts:
            return False
        if path != Path(os.path.abspath(self.home / name)):
            return False
        shared = Path(os.path.commonpath([self.home, path]))
        return not _broad(shared) and not any(
            p.startswith(".") for p in path.relative_to(shared).parts
        )

    @cached_property
    def index(self):
        index = {}
        for base in dict.fromkeys((self.root if self.search_root else None, self.extra)):
            if base is None:
                continue
            for root, dirs, files in base.walk():
                dirs[:] = [
                    d
                    for d in dirs
                    if not d.startswith(".") and not (root / d).is_symlink()
                ]
                for f in files:
                    p = root / f
                    if (
                        not f.startswith(".")
                        and p.suffix.lower() in IMAGES
                        and not p.is_symlink()
                        and p.is_file()
                    ):
                        index.setdefault(f.casefold(), set()).add(p)
        return index

    def find(self, src):
        raw = unquote(src).replace("\\", "/")
        name = Path(raw)
        if re.match(r"^[a-zA-Z][\w+.-]*:", raw) or name.is_absolute():
            raise ValueError("仅支持本地相对图片路径")
        if not raw or "\0" in raw or name.suffix.lower() not in IMAGES:
            raise ValueError("图片路径或格式不受支持")

        direct = (self.home / name).resolve()
        allowed = self._allowed(direct) or self._explicit_parent(name, direct)
        if allowed and direct.suffix.lower() in IMAGES and direct.is_file():
            return direct

        # Interpret ../ only against the source note, never a guessed base.
        if allowed and ".." not in name.parts:
            for base in self.dirs:
                candidate = (base / name).resolve()
                if (
                    self._allowed(candidate)
                    and candidate.suffix.lower() in IMAGES
                    and candidate.is_file()
                ):
                    return candidate

        if not allowed and not self.extra:
            raise ValueError("图片超出查找范围，请在导出时选择图片文件夹")
        matches = self.index.get(name.name.casefold(), set())
        if self.extra:
            manual = {p for p in matches if p.is_relative_to(self.extra)}
            if manual or not allowed:
                matches = manual
        if len(matches) > 1:
            raise ValueError(f"图片重名，找到 {len(matches)} 份，请写明相对路径")
        if not matches:
            raise ValueError("图片不存在，请检查文件名或选择图片文件夹")
        return next(iter(matches))
