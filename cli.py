"""Headless Markdown conversion for shell users and local agents."""

import argparse
import json
import sys
from pathlib import Path

from core.batch import output_dir, scan_notes
from core.exporter import export
from core.images import image_directory
from core.library import LIBRARY, directory

PRESETS = {"compact": "手机紧凑", "comfortable": "手机舒适", "a4": "A4 打印"}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def parse_args(argv):
    parser = Parser(
        prog="md2pdf",
        description="将一份或多份 Markdown 离线导出为 PDF。保留原文件，同名 PDF 自动编号。",
        allow_abbrev=False,
    )
    parser.add_argument("sources", nargs="+", type=Path, metavar="笔记或文件夹")
    parser.add_argument(
        "--image-dir", type=Path, metavar="目录", help="为本次导出额外指定图片文件夹"
    )
    parser.add_argument(
        "--flat", action="store_true", help="递归导出时将所有 PDF 放在同一目录"
    )
    dest = parser.add_mutually_exclusive_group()
    dest.add_argument(
        "--category", default=".", metavar="分类", help="资料库内的分类，默认为未分类"
    )
    dest.add_argument(
        "--out", type=Path, metavar="目录", help="指定输出文件夹，支持相对路径"
    )
    parser.add_argument(
        "--mode",
        choices=PRESETS,
        default="compact",
        help="手机紧凑（默认）、手机舒适、A4 打印",
    )
    parser.add_argument(
        "--json", action="store_true", help="向标准输出写入一份 JSON 结果"
    )
    return parser.parse_args(argv)


def convert(source, dest, mode, root=None, image_dir=None):
    if not source.is_file():
        raise ValueError(f"找不到笔记或路径不是普通文件 {source}")
    report = export(source, dest, PRESETS[mode], root=root, image_dir=image_dir)
    return {
        "ok": True,
        "source": str(source),
        "output": report["output"],
        "pages": report["pages"],
        "images": report["images"],
        "math": report["math"],
        "bookmarks": len(report["toc"]),
        "links": report["links"],
        "internal_links": report["internalLinks"],
        "wrapped_math": report["wrapped"],
        "stacked_tables": report["stackedTables"],
        "min_table_pt": round(report["minTablePt"], 2)
        if report["minTablePt"]
        else None,
        "image_dirs": report["image_dirs"],
        "warnings": report["warnings"],
    }


def main(argv):
    try:
        args = parse_args(argv)
        if args.image_dir:
            args.image_dir = image_directory(args.image_dir)
        dest = (
            args.out.expanduser().resolve()
            if args.out
            else directory(LIBRARY, args.category)
        )
        if dest.exists() and not dest.is_dir():
            raise ValueError(f"输出路径不是目录 {dest}")
    except (ValueError, OSError, RuntimeError) as exc:
        if "--json" in argv:
            print(
                json.dumps(
                    {"ok": False, "error": str(exc), "results": []}, ensure_ascii=False
                )
            )
        else:
            print(f"参数错误  {exc}\n运行 md2pdf --help 查看用法", file=sys.stderr)
        return 2

    results = []

    def record(item):
        results.append(item)
        if not args.json:
            if item["ok"]:
                print(
                    f"{item['output']}  ·  {item['pages']} 页  ·  {item['images']} 张图片  ·  {item['math']} 个公式"
                )
                for message in item["warnings"]:
                    print(f"请检查  {message}", file=sys.stderr)
            else:
                print(f"{item['source']}  ·  {item['error']}", file=sys.stderr)

    for arg in args.sources:
        try:
            source = arg.expanduser().absolute()
            root = source if source.is_dir() else None
            notes = scan_notes(root) if root else [source]
        except (OSError, ValueError, RuntimeError) as exc:
            record({"ok": False, "source": str(arg), "error": str(exc)})
            continue
        for src in notes:
            try:
                folder = output_dir(dest, src, root, args.flat)
                record(convert(src, folder, args.mode, root, args.image_dir))
            except Exception as exc:
                record({"ok": False, "source": str(src), "error": str(exc)})

    ok = all(item["ok"] for item in results)
    if args.json:
        print(
            json.dumps(
                {"ok": ok, "mode": args.mode, "results": results}, ensure_ascii=False
            )
        )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
