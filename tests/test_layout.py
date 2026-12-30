"""Regression cases for nested math, table reflow and PDF destinations."""

import tempfile
import unittest
from pathlib import Path

import pymupdf

from core.exporter import export
from core.notes import Note


EVALUATIONS = (
    r"A=\left.\frac{\partial f}{\partial x}\right\vert_{x_0},\qquad "
    r"B=\left.\frac{\partial g}{\partial y}\right\vert_{y_0},\qquad "
    r"C=\left.\frac{\partial h}{\partial z}\right\vert_{z_0},\qquad S=A+B+C."
)


class MobileLayout(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "复习试题.md"

    def render(self, text, mode="手机紧凑"):
        self.source.write_text(text)
        report = export(self.source, self.root / "PDF", mode)
        self.assertEqual(text, self.source.read_text())
        return report

    def test_anchors_are_local_and_resolve_after_pagination(self):
        text = (
            "# 笔记标题\n\n- [[#第二章 复习|直达]]\n- [复习题](#第二章-复习)\n"
            "- [[#下划线_a_b]]\n- [[#缺少的章节]]\n\n"
            "`[[#第二章 复习]]`\n\n```md\n[[#下划线_a_b]]\n```\n\n"
            + "正常段落。" * 260
            + "\n\n## 第二章 复习\n\n正文。\n\n### 下划线_a_b\n\n更多。"
        )
        result = self.render(text)
        self.assertEqual(result["links"], 3)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("缺少的章节", result["warnings"][0])
        with pymupdf.open(result["output"]) as doc:
            links = [link for page in doc for link in page.get_links()]
            self.assertEqual(len(links), 3)
            self.assertIn("直达", doc[0].get_text())
            self.assertNotIn(self.source.stem, doc[0].get_text())
            for link, idx in zip(links, (1, 1, 2), strict=True):
                heading = result["toc"][idx]
                self.assertEqual(link["kind"], pymupdf.LINK_GOTO)
                self.assertEqual(link["page"], heading[2] - 1)
                self.assertGreater(link["page"], 0)
                self.assertAlmostEqual(
                    link["to"].y, max(heading[3] * 0.75 - 6, 0), delta=0.1
                )
            self.assertIn("[[#第二章 复习]]", doc[0].get_text())

    def test_table_and_nested_list_math_stay_readable(self):
        expression = (
            r"\Delta\alpha=\arctan(0.125/2.5)=0.049958\ \mathrm{rad}=2.862^\circ"
        )
        note = (
            f"# 几何\n\n- 条目\n  - 增量 ${expression}$。\n\n"
            f"> 引用 ${expression}$。\n\n"
            "| 定义 | 求解过程 | 说明 |\n|---|---|---|\n"
            f"| A | ${expression}$ | 条件甲 |\n"
            f"| B | $$x={expression}$$ | 条件乙 |\n"
        )
        result = self.render(note)
        self.assertEqual(result["math"], 4)
        self.assertFalse(result["warnings"])
        self.assertEqual(result["stackedTables"], 1)
        self.assertGreaterEqual(result["wrapped"], 2)
        self.assertGreaterEqual(result["minTablePt"], 9)
        with pymupdf.open(result["output"]) as doc:
            text = "".join(page.get_text() for page in doc)
            for label in ("求解过程", "条件甲", "条件乙"):
                self.assertIn(label, text)
            for page in doc:
                for op, box in page.get_bboxlog():
                    if op == "fill-path":
                        self.assertGreaterEqual(box[0], 9)
                        self.assertLessEqual(box[2], page.rect.width - 9)

    def test_normal_grid_repeats_header_and_keeps_all_rows(self):
        note = "# 表格\n\n| 编号 | 系数 | 条件 |\n|---|---|---|\n"
        note += "".join(f"| {i:03d} | $a_{{{i}}}$ | 测试条件 |\n" for i in range(80))
        result = self.render(note)
        self.assertEqual(result["math"], 80)
        self.assertEqual(result["stackedTables"], 0)
        self.assertGreater(result["pages"], 1)
        with pymupdf.open(result["output"]) as doc:
            for page in doc:
                self.assertEqual(page.get_text().count("编号"), 1)
            self.assertEqual(sum(p.get_text().count("测试条件") for p in doc), 80)

    def test_wrapped_stretchy_bars_and_scripted_fences_preserve_ink(self):
        # Each evaluation bar contains a nested SVG. The transposed vectors
        # should break at the comma between them, not after a lone variable.
        note = (
            "# 示例\n\n$$\n" + EVALUATIONS.replace(r"\vert", "|") + "\n$$\n\n"
            r"$$" "\n"
            r"u=(a_1+b_1,a_2+b_2,a_3+b_3)^T,\qquad "
            r"v=(c_1+d_1,c_2+d_2,c_3+d_3)^T ."
            "\n$$\n"
        )
        marks = []
        for mode, wraps in [("手机紧凑", 2), ("A4 打印", 0)]:
            result = self.render(note, mode)
            self.assertFalse(result["warnings"])
            self.assertFalse(result["small"])
            self.assertEqual((result["math"], result["wrapped"]), (2, wraps))
            with pymupdf.open(result["output"]) as doc:
                self.assertEqual(len(doc), 1)
                ink = [box for op, box in doc[0].get_bboxlog() if op == "fill-path"]
                self.assertGreater(len(ink), 40)
                self.assertTrue(all(9 <= b[0] < b[2] <= doc[0].rect.width - 9 for b in ink))
                marks.append(len(ink))
        self.assertEqual(marks[0], marks[1])

    def test_displaystyle_inside_table_wraps_without_tiny_text(self):
        result = self.render(
            "| 名称 | 公式 |\n| --- | --- |\n"
            "| 计算记录 | $\\displaystyle " + EVALUATIONS + "$ |\n",
            "手机舒适",
        )
        self.assertFalse(result["warnings"])
        self.assertEqual(result["wrapped"], 1)
        self.assertGreaterEqual(result["minTablePt"], 10)

    def test_decimal_values_stay_together_in_narrow_columns(self):
        result = self.render(
            "| 检查方法 | 测量值 | 第一轮结果 | 第二轮结果 | 差异 |\n"
            "| --- | ---: | ---: | ---: | ---: |\n"
            "| 第一组记录 | +0.76543° | +0.1234567 | −0.2345678 | −0.1111111 |\n"
            "| 第二组记录 | +1.65432° | +0.2345678 | −0.3456789 | −0.1111111 |\n",
            "手机舒适",
        )
        self.assertEqual(result["stackedTables"], 0)
        with pymupdf.open(result["output"]) as doc:
            text = doc[0].get_text()
            for value in ("+0.76543°", "+0.1234567", "−0.2345678", "−0.3456789"):
                self.assertIn(value, text)
            self.assertEqual(text.count("−0.1111111"), 2)

    def test_code_does_not_create_destinations(self):
        self.source.write_text("`[[#x]]`\n\n```\n[[#y]]\n```\n\n[[#z|阅读]]")
        text = Note(self.source).render()
        self.assertEqual(text.count("data-section="), 1)
        self.assertIn('data-section="z">阅读', text)

    def test_explicit_targets_before_repeated_titles_and_in_table(self):
        note = (
            "# 试卷\n\n"
            "| 甲卷 | 乙卷 |\n|---|---|\n"
            "| [第一题](#a1) | [第二题](#b1) |\n\n"
            "复习 [[#别名|第二套]]。参考[原题](../卷子.pdf#page=5)。\n\n"
            '<a id="a1"></a>\n\n## 简答题\n\n'
            + "这里是正文。" * 220
            + "\n\n<a name='b1'></a>\n<a id=\"别名\"></a>\n\n## 简答题\n\n"
            + "### 转角 $\\alpha=3^\\circ$ 与 $M_\\infty$\n\n**验证。** 检查角度。\n"
        )
        result = self.render(note)
        self.assertFalse(result["warnings"])
        self.assertEqual(result["internalLinks"], 3)
        self.assertEqual([h[0] for h in result["toc"]], [1, 2, 2, 3])
        self.assertEqual(result["toc"][-1][1], "转角 α=3° 与 M∞")
        with pymupdf.open(result["output"]) as doc:
            text = "".join(p.get_text() for p in doc)
            self.assertNotIn("<a ", text)
            self.assertIn("第 5 页", text)
            targets = [item["page"] for p in doc for item in p.get_links()]
            self.assertEqual(targets, [result["toc"][i][2] - 1 for i in (1, 2, 2)])
            self.assertGreater(targets[1], targets[0])

    def test_anchor_parser_does_not_enable_html(self):
        self.source.write_text(
            '<a id="safe"></a>\n\n## 正文\n\n'
            '<a id="other" title="not an anchor"></a>\n\n'
            '<script>example</script>\n\n'
            + chr(96)*3 + 'md\n<a id="code"></a>\n' + chr(96)*3
        )
        html = Note(self.source).render()
        self.assertEqual(html.count("data-anchor="), 1)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;a id=", html)

    def test_wide_aligned_math_splits_on_safe_equalities(self):
        result = self.render(
            r"""# 计算
$$
\begin{aligned}
h&=125\ \mathrm{mm}=0.125\ \mathrm m,\\
\delta&=\arctan\frac{h}{2.5}=\arctan\frac1{20}
=0.0499584\ \mathrm{rad}=2.86241^\circ,\\
s_{\text{合计}}&\approx 5\left[(8-(-4))\frac{\pi}{180}+0.0499584\right]
=\boxed{1.2970}.
\end{aligned}
$$
"""
        )
        self.assertFalse(result["warnings"])
        self.assertEqual(result["math"], 1)
        self.assertEqual(result["wrapped"], 1)
        self.assertFalse(result["small"])
        with pymupdf.open(result["output"]) as doc:
            self.assertEqual(len(doc), 1)
            for op, box in doc[0].get_bboxlog():
                if op == "fill-path":
                    self.assertGreaterEqual(box[0], 9)
                    self.assertLessEqual(box[2], doc[0].rect.width - 9)
