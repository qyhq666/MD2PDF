"""Exercise the Qt selection and explicit confirmation with an isolated library."""

import ipaddress
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

import pymupdf
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest

import main as ui
from core.library import catalogue, safe_file


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        cls.app = ui.QApplication.instance() or ui.QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.conf = root / "settings.json"
        self.old = "http://192.168.1.22:17889/"
        self.conf.write_text(json.dumps({"addresses": [self.old]}))
        with pymupdf.open() as doc:
            doc.new_page(width=300, height=500)
            doc.new_page(width=300, height=500)
            doc[0].insert_link(
                {
                    "kind": pymupdf.LINK_GOTO,
                    "from": pymupdf.Rect(50, 60, 250, 120),
                    "page": 1,
                    "to": pymupdf.Point(0, 0),
                }
            )
            for i in range(3):
                doc.save(root / f"资料{i}.pdf")
        self.enterContext(
            patch.multiple(
                ui,
                CONF=self.conf,
                LIBRARY=root,
                catalogue=lambda: catalogue(root),
                safe_file=lambda p: safe_file(p, root),
            )
        )
        self.enterContext(
            patch(
                "core.bookshelf.networks",
                return_value=[("test", ipaddress.ip_interface("192.168.1.20/24"))],
            )
        )
        self.send = self.enterContext(patch.object(ui, "send"))
        self.window = ui.Library()
        self.addCleanup(self.window.close)
        self.window.show()
        self.app.processEvents()

    def test_click_preview_and_return(self):
        w = self.window
        for width, height in [(1050, 690), (2450, 1500)]:
            w.resize(width, height)
            QTest.qWait(170)
            paper = w.paper
            self.assertEqual(len(paper.links), 1)
            size = paper.pixmap().deviceIndependentSize()
            point = QPoint(
                round(paper.width() / 2),
                round(paper.height() / 2 + size.height() * (90 / 500 - 0.5)),
            )
            QTest.mouseClick(paper, Qt.MouseButton.LeftButton, pos=point)
            self.assertEqual(w.preview_index, 1)
            QTest.mouseClick(paper, Qt.MouseButton.RightButton, pos=point)
            self.assertEqual(w.preview_index, 0)
            self.assertEqual(w.preview_history, [])
            QTest.mouseClick(paper, Qt.MouseButton.LeftButton, pos=point)
            w.table.selectRow(1)
            self.assertEqual(w.preview_history, [])
            self.assertEqual(w.preview_index, 0)
            w.table.selectRow(0)

    def interact(self, fn):
        errors = []

        def on_open():
            dialog = self.app.activeModalWidget()
            try:
                box = dialog.findChild(ui.QComboBox)
                self.assertEqual(box.currentText(), "")
                buttons = {b.text(): b for b in dialog.findChildren(ui.QPushButton)}
                fn(box, buttons)
            except Exception as exc:
                errors.append(exc)
            finally:
                if dialog.isVisible():
                    dialog.reject()

        QTimer.singleShot(0, on_open)
        self.window.actions[0].click()
        for _ in range(150):
            if self.window.delivery is None:
                break
            QTest.qWait(10)
        self.assertIsNone(self.window.delivery)
        if errors:
            raise errors[0]

    def test_explicit_send_history_and_cancel(self):
        self.window.resize(2300, 1300)
        QTest.qWait(160)
        self.assertGreaterEqual(self.window.table.font().pointSizeF(), 19)

        def cancel(box, buttons):
            box.setCurrentIndex(0)
            self.assertEqual(box.currentText(), self.old)
            buttons["取消"].click()

        self.interact(cancel)
        self.window.refresh(True)
        self.send.assert_not_called()
        self.window.table.selectAll()
        paths = self.window.selected_paths()
        self.assertEqual(len(paths), 3)

        def type_address(box, buttons):
            box.setEditText("192.168.1.30:17889")
            buttons["发送"].click()

        self.interact(type_address)
        new = "http://192.168.1.30:17889/"
        self.assertEqual(self.send.call_args_list, [call(new, p) for p in paths])
        self.assertEqual(
            json.loads(self.conf.read_text())["addresses"], [new, self.old]
        )
        self.window.table.clearSelection()
        self.window.table.selectRow(1)

        def select_old(box, buttons):
            box.setCurrentIndex(1)
            buttons["发送"].click()

        self.interact(select_old)
        self.assertEqual(self.send.call_args_list[-1], call(self.old, paths[1]))

        def clear(box, buttons):
            buttons["清空历史"].click()
            self.assertEqual(box.count(), 0)
            buttons["取消"].click()

        self.interact(clear)
        self.assertEqual(json.loads(self.conf.read_text())["addresses"], [])
        self.assertEqual(self.send.call_count, 4)

    def wait_for_job(self):
        for _ in range(900):
            if self.window.worker is None:
                return
            QTest.qWait(30)
        self.fail("任务未在规定时间内完成")

    def test_merge_reorder_and_keep_in_same_folder(self):
        w = self.window
        self.assertFalse(w.merge.isVisible())
        target = ui.LIBRARY / "课程/阅读"
        target.mkdir(parents=True)
        for i, n in enumerate((1, 10, 2)):
            (ui.LIBRARY / f"资料{i}.pdf").rename(target / f"笔记{n}.pdf")
        w.refresh(True, "课程")
        self.assertEqual(w.table.rowCount(), 3)
        self.assertIn("3", w.nav.currentItem().text())
        w.table.selectAll()
        self.assertTrue(w.merge.isVisible())
        errors = []

        def configure():
            d = self.app.activeModalWidget()
            try:
                files = d.findChild(ui.QListWidget)
                self.assertEqual(
                    [files.item(i).text() for i in range(3)],
                    ["笔记1.pdf", "笔记2.pdf", "笔记10.pdf"],
                )
                self.assertTrue(d.findChild(ui.QCheckBox).isChecked())
                self.assertEqual(d.findChild(ui.QComboBox).currentData(), "课程/阅读")
                d.findChild(ui.QLineEdit).setText("整本.PDF")
                buttons = {b.text(): b for b in d.findChildren(ui.QPushButton)}
                buttons["下移"].click()
                self.assertEqual(files.item(0).text(), "笔记2.pdf")
                buttons["开始合并"].click()
            except Exception as exc:
                errors.append(exc)
            finally:
                if d.isVisible():
                    d.reject()

        with patch.object(ui, "warn") as warn:
            QTimer.singleShot(0, configure)
            w.merge.click()
            self.wait_for_job()
            warn.assert_not_called()
        if errors:
            raise errors[0]
        self.assertEqual(w.selected_path(), target / "整本.pdf")
        self.assertEqual(len(list(target.glob("*.pdf"))), 4)
        with pymupdf.open(w.selected_path()) as doc:
            self.assertEqual(doc.get_toc(), [
                [1, "笔记2", 1], [1, "笔记1", 3], [1, "笔记10", 5]
            ])
        self.assertFalse(w.merge.isVisible())

    def test_confirm_before_discarding_originals(self):
        w = self.window
        w.table.selectAll()

        def cancel():
            d = self.app.activeModalWidget()
            d.findChild(ui.QCheckBox).setChecked(False)
            buttons = {b.text(): b for b in d.findChildren(ui.QPushButton)}
            buttons["开始合并"].click()
            buttons["取消"].click()

        with patch.object(ui, "confirm", return_value=False) as confirm:
            QTimer.singleShot(0, cancel)
            w.merge.click()
            confirm.assert_called_once()
        self.assertIsNone(w.worker)
        self.assertEqual(len(list(ui.LIBRARY.glob("*.pdf"))), 3)

    def test_recursive_export_button(self):
        w = self.window
        src = ui.LIBRARY / "来源"
        (src / "资料").mkdir(parents=True)
        (src / ".git").mkdir()
        images = ui.LIBRARY / "共享"
        images.mkdir()
        (images / "图.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="60" height="40">'
            '<circle r="10" cx="20" cy="20"/></svg>'
        )
        (src / "资料/第一节.md").write_text("# 第一节\n\n![[../../共享/图.svg]]")
        (ui.LIBRARY / "输出").mkdir()
        w.refresh(True, "输出")
        errors = []

        def configure():
            d = self.app.activeModalWidget()
            if not d:
                if w.worker:
                    QTimer.singleShot(10, configure)
                return
            try:
                tree, auto = d.findChildren(ui.QCheckBox)
                self.assertTrue(tree.isChecked())
                auto.setChecked(False)
                buttons = {b.text(): b for b in d.findChildren(ui.QPushButton)}
                field = d.findChild(ui.QLineEdit, "imageDir")
                self.assertEqual(field.text(), "")
                buttons["图片文件夹"].click()
                self.assertEqual(field.text(), str(images))
                buttons["开始导出"].click()
            except Exception as exc:
                errors.append(exc)
            finally:
                if d.isVisible():
                    d.reject()

        with (
            patch.object(
                ui.QFileDialog, "getExistingDirectory", side_effect=[str(src), str(images)]
            ),
            patch.object(ui, "warn") as warn,
        ):
            QTimer.singleShot(0, configure)
            w.folder.click()
            self.wait_for_job()
            warn.assert_not_called()
        if errors:
            raise errors[0]
        self.assertEqual(w.current(), "输出")
        self.assertEqual(w.selected_path(), ui.LIBRARY / "输出/资料/第一节.pdf")
        self.assertTrue(w.selected_path().is_file())
        self.assertIn("1 张图片", w.status.text())
        self.assertNotIn(str(images), self.conf.read_text())
