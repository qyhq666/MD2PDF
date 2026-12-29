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
