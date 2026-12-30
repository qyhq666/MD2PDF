"""Local Markdown ingestion. Never writes into a note or its vault."""

import base64
import json
import mimetypes
import re
import secrets
from html import escape
from pathlib import Path
from urllib.parse import unquote

from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp", ".avif"}
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
# Protect code from all the Obsidian-specific substitutions.
PARTS = re.compile(
    r"(?P<code>(?P<ticks>`+)[^\n]*?(?P=ticks))|"
    r"(?P<wiki>!\[\[([^\]\n]+)\]\])|"
    # Only empty, quoted ID/name markers on their own lines are meaningful.
    # Markdown HTML stays disabled and the value becomes data, never markup.
    r"""(?P<anchor>(?im:^ {0,3}<a[ \t]+(?:id|name)[ \t]*=[ \t]*(?P<quote>["'])"""
    r"""(?P<anchor_id>[^<>"'\s]+)(?P=quote)[ \t]*>[ \t]*</a>[ \t]*$))|"""
    r"(?P<section>(?<![!\\])\[\[#[^\]\n]+\]\])|"
    r"(?P<spaced>!\[[^\]\n]*\]\((?P<dest>[^()<>\n]+ [^()<>\n]+\.(?i:png|jpe?g|gif|webp|svg|bmp|avif))\))|"
    r"(?P<block>(?<!\\)\$\$((?:(?!\n[ \t]*(?:#{1,6} |!\[|\|[^|]+\||\n)|(?<!\\)\$\$).)+?)(?<!\\)\$\$)|"
    r"(?P<inline>(?<![\\$])\$(?![\s$])[^\n$]+?(?<![\\\s])\$(?!\$))",
    re.S,
)


class Note:
    def __init__(self, path, root=None):
        self.path = Path(path).resolve()
        self.home = self.path.parent
        # A selected folder can provide shared images to notes in its subfolders.
        fallback = Path(root).resolve() if root else self.home
        if not self.path.is_relative_to(fallback):
            raise ValueError("笔记不在所选文件夹内")
        self.vault = next(
            (p for p in self.path.parents if (p / ".obsidian").is_dir()), fallback
        )
        self.prefix = "MD" + secrets.token_hex(10) + "X"
        self.tokens = []
        self.warnings = []
        self.images = []
        self.formulas = []
        self.index = None
        self.dirs = [
            self.home / d
            for d in ("img", "images", "assets", "attachments", "图片", "附件")
        ]
        try:
            folder = json.loads((self.vault / ".obsidian/app.json").read_text()).get(
                "attachmentFolderPath", ""
            )
            if folder:
                self.dirs.insert(
                    0, (self.home if folder.startswith("./") else self.vault) / folder
                )
        except (OSError, ValueError):
            pass

    def locate(self, src):
        name = unquote(src).replace("\\", "/")
        if "://" in name or Path(name).is_absolute() or not name:
            return None
        for base in (self.home, self.vault, *self.dirs):
            p = (base / name).resolve()
            if (
                p.is_relative_to(self.vault)
                and p.suffix.lower() in IMAGES
                and p.is_file()
            ):
                return p
        if self.index is None:
            self.index = {}
            for root, dirs, files in self.vault.walk():
                dirs[:] = [
                    d
                    for d in dirs
                    if not d.startswith(".") and not (root / d).is_symlink()
                ]
                for f in files:
                    if Path(f).suffix.lower() in IMAGES and not (root / f).is_symlink():
                        self.index.setdefault(f.casefold(), []).append(root / f)
        choices = self.index.get(Path(name).name.casefold(), [])
        return choices[0] if len(choices) == 1 else None

    def image(self, ref):
        name, _, size = ref.partition("|")
        p = self.locate(name.strip())
        if not p:
            self.warnings.append("图片不存在、重名或超出笔记库范围：" + name)
            return '<span class="error">图片待检查 · ' + escape(name) + "</span>"
        self.images.append(str(p))
        uri = (
            "data:"
            + mimetypes.guess_type(p.name)[0]
            + ";base64,"
            + base64.b64encode(p.read_bytes()).decode()
        )
        width = size.split("x")[0]
        style = (
            f' style="width:{int(width)}px"'
            if re.fullmatch(r"[1-9]\d{0,4}", width)
            else ""
        )
        return f'<img src="{uri}" alt="{escape(name)}"{style}>'

    def stash(self, html):
        self.tokens.append(html)
        return f"{self.prefix}{len(self.tokens)}Z"

    def prepare(self, s, first):
        def transform(m):
            if m["code"]:
                return m[0]
            if m["wiki"]:
                return self.stash(self.image(m["wiki"][3:-2]))
            if m["anchor"]:
                return self.stash(
                    f'<span data-anchor="{escape(m["anchor_id"])}"></span>'
                )
            if m["section"]:
                raw = m["section"][3:-2].replace(r"\|", "|")
                heading, _, label = raw.partition("|")
                return self.stash(
                    f'<a data-section="{escape(heading.strip())}">'
                    f"{escape(label.strip() or heading.strip())}</a>"
                )
            if m["spaced"]:
                return self.stash(self.image(m["dest"]))
            block = bool(m["block"])
            tex = (m[0][2:-2] if block else m[0][1:-1]).strip()
            line = first + s.count("\n", 0, m.start())
            # A punctuation mark accidentally typed between a display delimiter and group.
            if tex.startswith("、{"):
                tex = tex[1:]
                self.warnings.append(f"第 {line} 行：排版时略过公式开头的顿号")
            # A leading [polynomial] in aligned would be consumed as an optional position.
            tex = re.sub(r"(\\begin\{aligned\}\s*)(?=\[(?![tcb]\]))", r"\1{}", tex)
            self.formulas.append((line, tex, block))
            marker = self.stash(
                f'<span class="{"equation" if block else "inline"}" data-math="{len(self.formulas) - 1}"></span>'
            )
            # A blank line inside a pipe table would end the table. Keep
            # display math inside its original cell, list item or quotation.
            if block:
                before = s[s.rfind("\n", 0, m.start()) + 1 : m.start()]
                if "|" in before or re.match(r"^\s*(?:>|[-+*] |\d+[.)] )", before):
                    return marker
                return "\n\n" + marker + "\n\n"
            return marker

        s = PARTS.sub(transform, s)
        if re.search(r"(?<!\\)\$\$", re.sub(r"`[^`\n]*`", "", s)):
            self.warnings.append(f"从第 {first} 行起有未配对的 $$，请检查原文")
        s = re.sub(r"^\*\*\*\*([^*\n]+)\*\*$", r"**\1**", s, flags=re.M)
        s = re.sub(r"^`([A-Z][A-Z0-9_]+)$", r"`\1`", s, flags=re.M)
        # Recognise pasted two-column tabular text, without touching indented code.
        s = re.sub(r"`([A-Z0-9_]+)\t`", r"`\1`\t", s)
        lines = s.split("\n")
        for i in range(len(lines)):
            if not re.match(r"^[^\t |]+[^\t|]*\t[^\t|]+$", lines[i]):
                continue
            j = i
            while j < len(lines) and re.match(r"^[^\t |]+[^\t|]*\t[^\t|]+$", lines[j]):
                j += 1
            if j - i >= 3:
                rows = ["|" + x.replace("\t", "|") + "|" for x in lines[i:j]]
                rows[0] = "\n" + rows[0] + "\n|---|---|"
                rows[-1] += "\n"
                lines[i:j] = rows
        # Obsidian ends a pipe table at the first plain-text line.
        return re.sub(
            r"(?m)^(\|[^\n]+\|[ \t]*)\n(?=[^\n|])", r"\1\n\n", "\n".join(lines)
        )

    def render(self):
        source = self.path.read_text(encoding="utf-8-sig")
        chunks = []
        lines = source.splitlines(keepends=True)
        first = 0
        fence = None
        for i, line in enumerate(lines):
            m = FENCE.match(line)
            if not fence and m:
                chunks.append(self.prepare("".join(lines[first:i]), first + 1))
                first = i
                fence = m[1]
            elif fence and re.fullmatch(
                re.escape(fence[0]) + "{" + str(len(fence)) + r",}", line.strip()
            ):
                chunks.append("".join(lines[first : i + 1]))
                first = i + 1
                fence = None
        rest = "".join(lines[first:])
        chunks.append(rest if fence else self.prepare(rest, first + 1))

        def color(code, lang, *_):
            try:
                return highlight(
                    code.strip("\n"),
                    get_lexer_by_name(lang),
                    HtmlFormatter(nowrap=True),
                )
            except ClassNotFound:
                return escape(code)

        md = MarkdownIt(
            "commonmark", {"breaks": True, "html": False, "highlight": color}
        ).enable(["table", "strikethrough"])
        md.renderer.rules["image"] = lambda tokens, i, *_: self.image(
            tokens[i].attrGet("src")
        )
        content = md.render("".join(chunks))
        content = re.sub(
            self.prefix + r"(\d+)Z", lambda m: self.tokens[int(m[1]) - 1], content
        )
        if not content.strip():
            raise ValueError("笔记没有可导出的内容")
        return content
