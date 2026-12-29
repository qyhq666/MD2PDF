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
