import re
import tempfile
import unittest
from pathlib import Path

import pymupdf
from PIL import Image

from core.exporter import MODES, export
from core.notes import Note


class Export(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.note = self.root / "中文笔记.md"
        img = self.root / "图片"
        img.mkdir()
        Image.new("RGB", (148, 55), "coral").save(img / "图 一.png")

    def test_parser(self):
        self.note.write_text(
            "![[图 一.png|80]]\n![试图](图片/图%20一.png)\n![[missing.png]]\n\n```cpp\n![[图 一.png]]\n$$\n```\n\n推理$$\nx\n$$$$\ny\n$$\n这是 $q_d$。\n"
        )
        n = Note(self.note)
        text = n.render()
        self.assertEqual(len(n.formulas), 3)
        self.assertEqual(len(n.images), 2)
        self.assertEqual(len(n.warnings), 1)
        self.assertIn("missing.png", text)
        self.assertIn("![[图 一.png]]", re.sub("<[^>]*>", "", text))

    def test_formats(self):
        self.note.write_text(
            "# 概述\n\n**中文** 和 $a_1$ 正文\n![[图 一.png]]\n\n## 方程\n$$\\frac{a}{b}$$\n\n"
            + "测试长文本。" * 360
        )
        orig = self.note.read_bytes()
        for mode in MODES:
            r = export(self.note, self.root / "out", mode)
            self.assertEqual(r["math"], 2)
            self.assertFalse(r["warnings"])
            with pymupdf.open(r["output"]) as pdf:
                self.assertEqual(len(pdf.get_toc()), 2)
                self.assertEqual(sum(len(p.get_image_info()) for p in pdf), 1)
                self.assertEqual("".join(p.get_text() for p in pdf).count("测"), 360)
        self.assertEqual(len(list((self.root / "out").glob("*.pdf"))), 3)
        self.assertEqual(orig, self.note.read_bytes())
