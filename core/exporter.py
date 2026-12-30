import json
import os
import shutil
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile

import pymupdf
from playwright.sync_api import sync_playwright

from .notes import Note

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "PDF"
MODES = {
    "手机紧凑": (100, 190, 4, 5, 11),
    "手机舒适": (100, 190, 5, 6, 12.5),
    "A4 打印": (210, 297, 15, 14, 11.5),
}


def export(
    src, directory, mode="手机紧凑", progress=lambda msg: None, *, root=None, image_dir=None
):
    src = Path(src)
    if src.suffix.lower() not in (".md", ".markdown"):
        raise ValueError("请选择 Markdown 文件")
    note = Note(src, root, image_dir)
    progress("解析笔记和插图")
    content = note.render()
    w, h, x, y, size = MODES[mode]
    a4 = mode == "A4 打印"
    room = (h - y - (16 if a4 else 7.8)) * 96 / 25.4
    style = f"@page{{size:{w}mm {h}mm;margin:0}}:root{{--w:{w}mm;--h:{h}mm;--x:{x}mm;--y:{y}mm;--size:{size}pt;--room:{room - 16}px}}"
    style += (ROOT / "styles/print.css").read_text()
    if a4:
        style += (ROOT / "styles/a4.css").read_text()
    html = f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{escape(src.stem)}</title><style>{style}</style><body><main id="source">{content}</main></body></html>'
    progress(f"排版 {len(note.formulas)} 个公式和 {len(note.images)} 张图片")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium"),
            args=["--disable-background-networking", "--no-proxy-server"],
        )
        page = browser.new_page(offline=True)
        page.route("**/*", lambda route: route.abort())
        page.emulate_media(media="print")
        page.set_content(html)
        page.evaluate(
            """() => {window.MathJax={startup:{typeset:false},svg:{fontCache:'none'},tex:{packages:{'[-]':['require','autoload','html','configmacros']}}}}"""
        )
        page.add_script_tag(path=str(ROOT / "assets/es5/tex-svg-full.js"))
        page.evaluate("async () => {await MathJax.startup.promise}")
        for script in ("navigation.js", "equations.js", "tables.js"):
            page.add_script_tag(path=str(ROOT / "core" / script))
        if a4:
            page.add_script_tag(path=str(ROOT / "core/a4.js"))
        report = page.evaluate(
            (ROOT / "core/layout.js").read_text(),
            {"math": note.formulas, "title": src.stem, "room": room, "a4": a4},
        )
        progress("生成 PDF 并核对页数和书签")
        raw = page.pdf(print_background=True, prefer_css_page_size=True, tagged=False)
        browser.close()
    report["warnings"] = note.warnings + report["warnings"]
    report["image_dirs"] = sorted({str(Path(p).parent) for p in note.images})
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        if len(doc) != report["pages"]:
            raise ValueError(f"预排版与实际页数不一致 {report['pages']} / {len(doc)}")
        toc = []
        for level, label, number, offset in report["toc"]:
            toc.append(
                [
                    min(level, toc[-1][0] + 1 if toc else 1),
                    label,
                    number,
                    max(0, offset * 0.75 - 6),
                ]
            )
        if toc:
            doc.set_toc(toc)
        # PDF uses points, whereas layout measurements are in CSS pixels.
        # Explicit GoTo actions also work in readers without named destinations.
        links = report.pop("linkRects")
        for page_no, heading, *bounds in links:
            target = toc[heading]
            doc[page_no].insert_link(
                {
                    "kind": pymupdf.LINK_GOTO,
                    "from": pymupdf.Rect(*(v * 0.75 for v in bounds)),
                    "page": target[2] - 1,
                    "to": pymupdf.Point(0, target[3]),
                }
            )
        report["links"] = len(links)
        doc.set_metadata({"title": src.stem, "creator": "MD2PDF", "subject": mode})
        data = doc.tobytes(garbage=4, deflate=True)
    with NamedTemporaryFile(dir=directory, suffix=".part", delete=False) as f:
        f.write(data)
    try:
        index = 1
        while True:
            target = directory / (
                src.stem + ("" if index == 1 else f" ({index})") + ".pdf"
            )
            try:
                os.link(f.name, target)
                break
            except FileExistsError:
                index += 1
    finally:
        os.unlink(f.name)
    report["output"] = str(target)
    return report


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, default=LIBRARY)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--image-dir", type=Path)
    parser.add_argument("--mode", choices=MODES, default=next(iter(MODES)))
    args = parser.parse_args()
    print(
        json.dumps(
            export(
                args.source, args.out, args.mode, root=args.root, image_dir=args.image_dir
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
