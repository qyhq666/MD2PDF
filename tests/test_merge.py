"""PDF assembly and source protection, using only temporary files."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

from core.merge import merge_pdfs


class MergeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.paths = [self.base / "第2节.pdf", self.base / "第10节.pdf"]
        for i, path in enumerate(self.paths):
            with pymupdf.open() as doc:
                for _ in range(2):
                    doc.new_page(width=300 + 20 * i, height=600)
                doc[0].insert_link(
                    {
                        "kind": pymupdf.LINK_GOTO,
                        "from": pymupdf.Rect(0, 0, 100, 20),
                        "to": pymupdf.Point(0, 58),
                        "page": 1,
                    }
                )
                doc.set_toc([[1, path.stem, 1, 0], [2, "例题", 2, 58]])
                doc.save(path)
        self.originals = [p.read_bytes() for p in self.paths]

    def test_order_bookmarks_destinations_and_links(self):
        report = merge_pdfs(self.paths[::-1], ".", "讲义.PDF", base=self.base)
        self.assertEqual(report["pages"], 4)
        self.assertEqual(Path(report["output"]), self.base / "讲义.pdf")
        self.assertEqual(Path(report["output"]).stat().st_mode & 0o777, 0o600)
        with pymupdf.open(report["output"]) as doc:
            self.assertEqual([p.rect.width for p in doc], [320, 320, 300, 300])
            self.assertEqual(doc.get_toc(), [
                [1, "第10节", 1], [2, "例题", 2],
                [1, "第2节", 3], [2, "例题", 4],
            ])
            self.assertAlmostEqual(doc.get_toc(False)[-1][-1]["to"].y, 58)
            self.assertEqual(doc[0].get_links()[0]["page"], 1)
            self.assertEqual(doc[2].get_links()[0]["page"], 3)
        self.assertEqual([p.read_bytes() for p in self.paths], self.originals)

    @patch("core.merge.subprocess.run")
    def test_no_partial_output_or_trash_on_failure(self, trash):
        other = self.base / "损坏.pdf"
        other.write_bytes(b"broken")
        link = self.base / "链接.pdf"
        link.symlink_to(self.paths[0])
        with pymupdf.open() as doc:
            doc.new_page()
            encrypted = self.base / "加密.pdf"
            doc.save(
                encrypted,
                encryption=pymupdf.PDF_ENCRYPT_AES_256,
                user_pw="test",
                owner_pw="owner",
            )
        before = set(self.base.iterdir())
        for paths, category, name in [
            (self.paths, ".", "第2节"),
            (self.paths, ".", "../目录"),
            (self.paths, "../", "文件"),
            (self.paths[:1], ".", "重复"),
            (self.paths[:1] * 2, ".", "重复"),
            (self.paths + [link], ".", "链接"),
            (self.paths + [other], ".", "中断"),
            (self.paths + [encrypted], ".", "加密"),
        ]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                merge_pdfs(paths, category, name, keep=False, base=self.base)
        self.assertEqual(before, set(self.base.iterdir()))
        self.assertEqual([p.read_bytes() for p in self.paths], self.originals)
        trash.assert_not_called()

    def test_trash_only_after_publish_and_report_failure(self):
        def trash(cmd, **kwargs):
            self.assertEqual(cmd[:2], ["gio", "trash"])
            with pymupdf.open(self.base / "合集.pdf") as doc:
                self.assertEqual(len(doc), 4)
            if cmd[2] == str(self.paths[1]):
                raise subprocess.CalledProcessError(1, cmd)

        with patch("core.merge.subprocess.run", side_effect=trash) as run:
            result = merge_pdfs(self.paths, ".", "合集", keep=False, base=self.base)
        self.assertEqual([c.args[0][2] for c in run.call_args_list], list(map(str, self.paths)))
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn(self.paths[1].name, result["warnings"][0])
