"""Check scope, precedence and diagnostics without accessing personal notes."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from core.notes import Note


class LocalImages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "项目"
        self.note = self.root / "资料/笔记/记录.md"
        self.note.parent.mkdir(parents=True)
        self.note.write_text("![图](../../输出/图表/结果%20一.png)")

    def picture(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (30, 20), "blue").save(path)
        return path

    def test_unmarked_explicit_path_avoids_parent_scan(self):
        target = self.picture("输出/图表/结果 一.png")
        self.picture("资料/笔记/img/结果 一.png")
        for selected in (None, self.note.parent):
            with self.subTest(selected=selected), patch.object(
                Path, "walk", side_effect=AssertionError("不应递归扫描")
            ):
                n = Note(self.note, root=selected)
                self.assertIn("data:image/png;base64,", n.render())
                self.assertEqual(n.images, [str(target)])
                self.assertFalse(n.warnings)
        self.picture("输出/其他.png")
        self.assertIsNone(Note(self.note).locate("其他.png"))

    def test_git_worktree_and_obsidian_attachments(self):
        target = self.picture("输出/图表/结果 一.png")
        marker = self.root / ".git"
        marker.mkdir()
        self.assertEqual(Note(self.note).locate("无效目录/结果 一.png"), target)
        marker.rmdir()
        marker.write_text("gitdir: ../worktrees/example")
        self.assertEqual(Note(self.note).locate("结果 一.png"), target)
        vault = self.root / ".obsidian"
        vault.mkdir()
        (vault / "app.json").write_text(json.dumps({"attachmentFolderPath": "附件"}))
        (self.note.parent / ".git").mkdir()
        other = self.picture("附件/结果 一.png")
        n = Note(self.note)
        self.assertEqual(n.locate("结果 一.png"), other)
        self.assertEqual(n.locate("../../输出/图表/结果 一.png"), target)

    def test_warnings_and_manual_dir(self):
        (self.root / ".git").mkdir()
        self.picture("甲/示意.png")
        match = self.picture("乙/示意.png")
        external = self.picture("../共享/外部.png")
        (self.note.parent / "别名.png").symlink_to(external)
        self.note.write_text(
            "![[缺少.png]]\n![[示意.png]]\n![[../../../共享/外部.png]]\n![[别名.png]]"
        )
        n = Note(self.note)
        n.render()
        self.assertEqual(n.images, [])
        self.assertEqual(len(n.warnings), 4)
        for message, part in zip(n.warnings, ("不存在", "重名", "超出", "超出")):
            self.assertIn(part, message)
        n = Note(self.note, image_dir=external.parent)
        self.assertEqual(n.locate("../../../共享/外部.png"), external.resolve())
        self.assertEqual(n.locate("原位置/外部.png"), external.resolve())
        self.assertEqual(Note(self.note, image_dir=match.parent).locate("示意.png"), match)

    def test_stay_within_scope_for_untrusted_references(self):
        target = self.picture("图/本地.png")
        (self.note.parent / "链接.png").symlink_to(target)
        self.picture(".私有/隐藏.png")
        n = Note(self.note)
        for name in (
            "链接.png", "../../.私有/隐藏.png", "https://example.invalid/本地.png",
            str(target), "隐藏.png", "../../../..//outside.png",
        ):
            with self.subTest(name=name):
                self.assertIsNone(n.locate(name))

    def test_do_not_index_a_shared_temp_directory_as_a_project(self):
        (self.root.parent / ".git").mkdir()
        self.picture("../另一项目/其他.png")
        with patch("core.images.tempfile.gettempdir", return_value=str(self.root.parent)):
            n = Note(self.note)
            self.assertIsNone(n.locate("其他.png"))
            self.assertIsNone(n.locate("../../../另一项目/其他.png"))
            self.assertIn("超出", n.warnings[-1])
