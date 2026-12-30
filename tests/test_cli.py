"""Exercise the same launcher that agents use, outside the installation folder."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from core.library import ROOT, directory


class AgentCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def invoke(self, code, *args):
        result = subprocess.run(
            [ROOT / "md2pdf", *args, "--json"],
            text=True,
            capture_output=True,
            cwd=self.root,
            timeout=90,
            check=False,
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_batch_from_another_directory(self):
        note = self.root / "测试 A.md"
        note.write_text("# 概览\n\n积分 $x^2$。\n\n![[未附图.png]]")
        before = note.read_bytes()
        data = self.invoke(1, "missing.md", note.name, note.name, "--out", "新分类")
        self.assertFalse(data["ok"])
        failed, one, two = data["results"]
        self.assertIn("error", failed)
        self.assertTrue(one["ok"])
        self.assertEqual(one["math"], 1)
        self.assertEqual(one["bookmarks"], 1)
        self.assertIn("未附图.png", one["warnings"][0])
        self.assertEqual(Path(one["output"]), self.root / "新分类/测试 A.pdf")
        self.assertEqual(Path(two["output"]), self.root / "新分类/测试 A (2).pdf")
        self.assertTrue(Path(two["output"]).read_bytes().startswith(b"%PDF-"))
        self.assertEqual(note.read_bytes(), before)

    def test_bad_arguments_and_unsafe_category(self):
        for args in (
            ["x.md", "--category", "../outside"],
            ["x.md", "--category", "/"],
            ["x.md", "--out", "dir", "--category", "x"],
            ["x.md", "--mode", "unknown"],
            ["x.md", "--image-dir", "找不到"],
            [],
        ):
            with self.subTest(args=args):
                data = self.invoke(2, *args)
                self.assertEqual(data["results"], [])
                self.assertFalse(data["ok"])
                self.assertIn("error", data)
        self.assertEqual(directory(self.root, "笔记/计划"), self.root / "笔记/计划")
        (self.root / "link").symlink_to(self.root.parent, target_is_directory=True)
        with self.assertRaises(ValueError):
            directory(self.root, "link/subdir")

    def test_image_dir_from_calling_directory(self):
        notes = self.root / "笔记"
        notes.mkdir()
        (notes / ".git").mkdir()
        (notes / "记录.md").write_text("![图](../共享/插图.svg)")
        images = self.root / "共享"
        images.mkdir()
        (images / "插图.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="50" height="20">'
            '<rect width="50" height="20" fill="blue"/></svg>'
        )
        data = self.invoke(0, "笔记/记录.md", "--image-dir", "共享", "--out", "输出")
        result = data["results"][0]
        self.assertEqual(result["images"], 1)
        self.assertEqual(result["image_dirs"], [str(images)])
        self.assertFalse(result["warnings"])

    def test_folder_preserves_tree_shared_images_and_flat_option(self):
        src = self.root / "课程"
        for sub in ["章10", "章2", ".obsidian-cache", "img"]:
            (src / sub).mkdir(parents=True)
        (src / "img/示例.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32">'
            '<circle cx="16" cy="16" r="8"/></svg>'
        )
        (src / "章10/摘要.MARKDOWN").write_text("# 练习")
        (src / "章2/摘要.md").write_text("# 讲义\n\n![[../img/示例.svg]]")
        (src / ".obsidian-cache/略.md").touch()
        (src / ".略.md").touch()
        (src / "其他.pdf").touch()
        (src / "链接.md").symlink_to(src / "章2/摘要.md")
        (src / "循环").symlink_to(src, target_is_directory=True)
        data = self.invoke(0, "课程", "--out", "输出")
        first, second = data["results"]
        self.assertEqual(first["images"], 1)
        self.assertEqual(first["warnings"], [])
        self.assertEqual(Path(first["output"]), self.root / "输出/章2/摘要.pdf")
        self.assertEqual(Path(second["output"]), self.root / "输出/章10/摘要.pdf")
        flat = self.invoke(0, "课程", "--flat", "--out", "平铺")
        self.assertEqual(
            [Path(r["output"]).relative_to(self.root).as_posix() for r in flat["results"]],
            ["平铺/摘要.pdf", "平铺/摘要 (2).pdf"],
        )
        self.assertFalse(list(src.rglob("摘要*.pdf")))

    def test_empty_dir_and_unsafe_subfolder(self):
        (self.root / "空目录").mkdir()
        (self.root / "笔记/子目录").mkdir(parents=True)
        (self.root / "笔记/子目录/摘要.md").write_text("# 摘要")
        (self.root / "目标").mkdir()
        (self.root / "目标/子目录").symlink_to(self.root / "空目录", target_is_directory=True)
        data = self.invoke(1, "空目录", "笔记", "--out", "目标")
        self.assertIn("没有 Markdown", data["results"][0]["error"])
        self.assertIn("符号链接", data["results"][1]["error"])
        self.assertEqual(list((self.root / "空目录").iterdir()), [])
