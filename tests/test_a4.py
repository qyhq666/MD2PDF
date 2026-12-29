"""A4 chapter boundaries, printed navigation and isolation from phone modes."""

import tempfile
import unittest
from pathlib import Path

import pymupdf
from PIL import Image

from core.exporter import export


class PrintLayout(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "学习计划.md"

    def render(self, text, mode="A4 打印"):
        self.source.write_text(text)
        report = export(self.source, self.root, mode)
        self.assertEqual(self.source.read_text(), text)
        self.assertFalse(report["warnings"])
        doc = self.enterContext(pymupdf.open(report["output"]))
        self.assertEqual(len(doc), report["pages"])
        return doc

    def test_print_ranges_follow_actual_chapters_and_not_index_order(self):
        note = (
            "# 学习计划\n\n"
            "| 单元 | 内容 |\n|---|---|\n"
            "| [复盘](#review) | 汇总 |\n| [练习](#练习) | 记录 |\n\n"
            "> 另见 [[#附录|对照表]]。\n\n## 阅读说明\n\n按顺序完成。\n\n"
            "---\n\n## 练习\n\n"
            + "这是练习记录。\n\n" * 65
            + '---\n\n<a id="review"></a>\n\n## 复盘\n\n检查 $n$ 项。\n\n'
            "---\n\n## 附录\n\n记录来源。\n"
        )
        doc = self.render(note)
        overview, intro, practice, review, appendix = doc.get_toc(False)
        self.assertEqual([overview[2], intro[2], practice[2]], [1, 1, 2])
        self.assertGreater(review[2], practice[2] + 1)
        self.assertEqual(appendix[2], review[2] + 1)
        self.assertEqual(appendix[2], len(doc))
        text = doc[0].get_text()
        self.assertIn("本册页码", text)
        self.assertIn(f"2–{review[2] - 1}", text)
        self.assertIn(f"本册第 {appendix[2]} 页", text)
        self.assertEqual(sum(p.get_text().count("这是练习记录") for p in doc), 65)
        links = doc[0].get_links()
        self.assertEqual(len(links), 3)
        for link, item in zip(links, (review, practice, appendix), strict=True):
            self.assertEqual(link["kind"], pymupdf.LINK_GOTO)
            self.assertEqual(link["page"], item[2] - 1)
            self.assertAlmostEqual(link["to"].y, item[3]["to"].y, delta=0.1)
            self.assertAlmostEqual(link["to"].y, 14 * 72 / 25.4 - 6, delta=1)

    def test_navigation_and_pagination_are_a4_only(self):
        note = (
            "# 周计划\n\n## 目录\n\n- [[#计划|开始]]\n- [[#核对]]\n\n"
            "---\n\n## 计划\n\n第一项。\n\n### 小结\n\n记录。\n\n"
            "## 核对\n\n复查。\n"
        )
        for mode in ("A4 打印", "手机紧凑", "手机舒适"):
            with self.subTest(mode=mode):
                doc = self.render(note, mode)
                a4 = mode == "A4 打印"
                self.assertEqual(len(doc), 2 if a4 else 1)
                self.assertEqual(doc[0].get_text().count("本册第 2 页"), 2 if a4 else 0)
                self.assertEqual([l["page"] for l in doc[0].get_links()], [len(doc) - 1] * 2)
                self.assertEqual([t[2] for t in doc.get_toc()][-3:], [len(doc)] * 3)
                self.assertIn("核对", doc[-1].get_text())

    def test_margins_and_regular_tables(self):
        Image.new("RGB", (920, 240), "navy").save(self.root / "进度.png")
        note = (
            "# 简表\n\n---\n\n## 第一节\n\n"
            "| 名称 | 说明 |\n|---|---|\n\n"
            "| 条目 | 数值 |\n|---|---|\n| 甲 | $a$ |\n| 乙 | $b$ |\n\n"
            "![进度](进度.png)\n\n---\n\n### 详情\n\n正文。"
        )
        doc = self.render(note)
        self.assertEqual(len(doc), 1)
        page = doc[0]
        self.assertNotIn("本册页码", page.get_text())
        mm = 25.4 / 72
        self.assertAlmostEqual(page.rect.width * mm, 210, delta=0.3)
        self.assertAlmostEqual(page.rect.height * mm, 297, delta=0.3)
        image = pymupdf.Rect(page.get_image_info()[0]["bbox"])
        self.assertAlmostEqual(image.width * mm, (210 - 30) * 0.88, delta=0.5)
        self.assertAlmostEqual(image.x0 + image.x1, page.rect.width, delta=1)
        footer = page.search_for("1 / 1")[0]
        self.assertGreater((page.rect.height - footer.y1) * mm, 7.5)
        self.assertAlmostEqual((page.rect.width - footer.x1) * mm, 15, delta=0.5)
