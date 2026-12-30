"""Desktop PDF library, local conversion and manual Readio uploads."""

import json
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import pymupdf
from PySide6.QtCore import QLockFile, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QDesktopServices,
    QIcon,
    QImage,
    QKeySequence,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.batch import MARKDOWN, natural_key, output_dir, scan_notes
from core.bookshelf import reader_url, remember, send
from core.exporter import MODES
from core.images import image_directory
from core.library import (
    LIBRARY,
    ROOT,
    STATE,
    catalogue,
    directory,
    safe_file,
    transfer,
    valid_name,
)
from core.merge import merge_target

CONF = STATE / "settings.json"
USER = Qt.ItemDataRole.UserRole


def label(text, style="", wrap=False):
    x = QLabel(str(text))
    x.setTextFormat(Qt.TextFormat.PlainText)
    x.setObjectName(style)
    x.setWordWrap(wrap)
    return x


def button(name, fn, style="", icon=None):
    b = QPushButton(name)
    if icon:
        b.setIcon(QIcon(str(ROOT / "assets" / icon)))
        b.setIconSize(QSize(20, 20))
    b.setObjectName(style)
    b.clicked.connect(lambda checked=False: fn())
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setAutoDefault(False)
    return b


def row(layout, *items):
    line = QHBoxLayout()
    line.setSpacing(9)
    for obj in items:
        if obj is None:
            line.addStretch()
        else:
            line.addWidget(obj)
    layout.addLayout(line)
    return line


def desktop_css():
    css = (ROOT / "styles/desktop.qss").read_text()
    return css.replace("url(assets/", f"url({ROOT}/assets/")


def scaled_css(css, pt):
    def scale_font(match):
        base = float(match.group(1))
        return f"{max(10, round(pt * (base / 10.5)))}pt"

    return re.sub(r"([0-9.]+)pt", scale_font, css)


def dialog(parent, name, w):
    d = QDialog(parent)
    d.setWindowTitle(name)
    pt = min(18, max(13, parent.font_pt))
    d.setMinimumWidth(round(w * 1.12 * pt / 13))
    d.setStyleSheet(scaled_css(parent.base_css, pt))
    box = QVBoxLayout(d)
    box.setContentsMargins(24, 22, 24, 22)
    box.setSpacing(13)
    box.addWidget(label(name, "title"))
    return d, box


def show_path(path):
    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
        raise OSError("系统未找到可用的打开方式")


def cat(d):
    return "未分类" if d == "." else d


def in_category(path, category):
    if category == ".":
        return path.parent == LIBRARY
    return not category or path.is_relative_to(LIBRARY / category)


def combo(dirs, selected):
    x = QComboBox()
    for d in dirs:
        x.addItem(cat(d), d)
    x.setCurrentIndex(max(x.findData(selected), 0))
    return x


def warn(parent, e):
    box = QMessageBox(parent)
    box.setWindowTitle("MD2PDF")
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(str(e)[:1200])
    box.setIcon(QMessageBox.Icon.Warning)
    box.exec()


def confirm(parent, question):
    box = QMessageBox(parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setWindowTitle("请确认")
    box.setText(question)
    box.addButton("继续", QMessageBox.ButtonRole.AcceptRole)
    cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel)
    box.exec()
    return box.clickedButton() is not None and box.clickedButton() != cancel


def merge_dialog(parent, paths):
    folders = {p.parent for p in paths}
    category = (
        paths[0].parent.relative_to(LIBRARY).as_posix()
        if len(folders) == 1
        else parent.current() or "."
    )
    win, box = dialog(parent, "合并 PDF", 540)
    box.addWidget(label(f"已选 {len(paths)} 份，拖动或用按钮调整合并顺序。", "muted"))
    files = QListWidget()
    files.setObjectName("order")
    files.setMinimumHeight(150)
    files.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    files.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
    files.setDefaultDropAction(Qt.DropAction.MoveAction)
    for path in sorted(paths, key=lambda p: natural_key(p.name)):
        text = path.name if len(folders) == 1 else str(path.relative_to(LIBRARY))
        item = QListWidgetItem(QIcon(str(ROOT / "assets/pdf.svg")), text)
        item.setToolTip(str(path))
        item.setData(USER, str(path))
        files.addItem(item)

    def move(step):
        pos = files.currentRow()
        if pos >= 0 and 0 <= pos + step < files.count():
            files.insertItem(pos + step, files.takeItem(pos))
            files.setCurrentRow(pos + step)

    order = QHBoxLayout()
    box.addLayout(order, 1)
    order.addWidget(files, 1)
    controls = QVBoxLayout()
    order.addLayout(controls)
    up = button("上移", lambda: move(-1))
    down = button("下移", lambda: move(1))
    controls.addStretch()
    controls.addWidget(up)
    controls.addWidget(down)
    controls.addStretch()

    def update_order(*_):
        up.setEnabled(files.currentRow() > 0)
        down.setEnabled(0 <= files.currentRow() < files.count() - 1)

    files.currentRowChanged.connect(update_order)
    files.model().rowsMoved.connect(update_order)
    files.setCurrentRow(0)
    name = QLineEdit()
    name.setText((Path(category).name or "文档") + "合集")
    name.setClearButtonEnabled(True)
    name.setPlaceholderText("输入合并后的文件名")
    dest = combo(parent.dirs, category)
    dest.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    row(box, label("文件名称", "muted"), name)
    row(box, label("保存分类", "muted"), dest).setStretch(1, 1)
    keep = QCheckBox("保留原 PDF")
    keep.setChecked(True)
    box.addWidget(keep)

    def accept():
        try:
            merge_target(LIBRARY, dest.currentData(), name.text())
        except (ValueError, OSError) as exc:
            warn(win, exc)
            name.setFocus()
            return
        if not keep.isChecked() and not confirm(
            win, f"合并成功后，将所选的 {files.count()} 份原 PDF 移到电脑回收站？"
        ):
            return
        win.accept()

    row(box, None, button("取消", win.reject), button("开始合并", accept, "primary"))
    name.selectAll()
    name.setFocus()
    if win.exec():
        ordered = [files.item(i).data(USER) for i in range(files.count())]
        return ordered, dest.currentData(), name.text(), keep.isChecked()


class Scan(QThread):
    def __init__(self, root):
        super().__init__()
        self.root = root
        self.error = None

    def run(self):
        try:
            self.paths = scan_notes(self.root)
        except Exception as exc:
            self.error = str(exc)


class Exports(QThread):
    update = Signal(str)

    def __init__(self, paths, dest, mode, root=None, flat=False, image_dir=None):
        super().__init__()
        self.paths = paths
        self.dest = dest
        self.mode = mode
        self.root = root
        self.flat = flat
        self.image_dir = image_dir
        self.reports = []
        self.errors = []

    def run(self):
        for i, path in enumerate(self.paths, 1):
            title = str(path.relative_to(self.root)) if self.root else path.name
            try:
                self.update.emit(
                    f"{i}/{len(self.paths)}  ·  解析图片、公式与分页  ·  {title}"
                )
                dest = output_dir(self.dest, path, self.root, self.flat)
                result = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        "-m",
                        "core.exporter",
                        str(path.resolve()),
                        "--out",
                        str(dest),
                        "--mode",
                        self.mode,
                        *(["--root", str(self.root)] if self.root else []),
                        *(["--image-dir", str(self.image_dir)] if self.image_dir else []),
                    ],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=300,
                )
                if result.returncode:
                    raise ValueError(result.stderr.split("Error: ")[-1][:750])
                report = json.loads(result.stdout)
                self.reports.append(report)
            except Exception as exc:
                self.errors.append(title + "  ·  " + str(exc))


class Merge(QThread):
    def __init__(self, paths, category, name, keep):
        super().__init__()
        self.params = dict(
            paths=paths, category=category, name=name, keep=keep, base=LIBRARY
        )
        self.error = None

    def run(self):
        try:
            result = subprocess.run(
                [sys.executable, "-B", "-m", "core.merge"],
                input=json.dumps(self.params, default=str),
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            if result.returncode:
                raise ValueError(result.stderr.strip() or "合并进程意外退出")
            self.report = json.loads(result.stdout)
        except Exception as exc:
            self.error = str(exc)


class Transfer(QThread):
    update = Signal(str)

    def __init__(self, address, paths):
        super().__init__()
        self.address = address
        self.paths = paths
        self.sent = 0
        self.error = ""

    def run(self):
        for i, path in enumerate(self.paths, 1):
            self.update.emit(f"传到 Readio  ·  {i}/{len(self.paths)}  ·  {path.name}")
            try:
                send(self.address, path)
                self.sent += 1
            except Exception as exc:
                message = (
                    str(exc)
                    if isinstance(exc, ValueError)
                    else "请保持手机 WiFi 传书页面打开，并检查网络和地址"
                )
                self.error = f"{path.name}  ·  {message}"
                break


class PagePreview(QLabel):
    """Clickable internal PDF links on the centered, high-DPI page bitmap."""

    jump = Signal(int)
    back = Signal()

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.links = []
        self.page_rect = pymupdf.Rect()

    def display(self, pixmap, page):
        self.setPixmap(pixmap)
        self.page_rect = page.rect
        self.links = [
            (link["from"], link["page"])
            for link in page.get_links()
            if link.get("kind") in (pymupdf.LINK_GOTO, pymupdf.LINK_NAMED)
            and 0 <= link.get("page", -1) < len(page.parent)
        ]
        self.unsetCursor()
        self.setToolTip(
            "点击目录跳转。按 Alt+左箭头或单击右键返回。" if self.links else ""
        )

    def target(self, pos):
        if not self.links or self.pixmap().isNull():
            return None
        size = self.pixmap().deviceIndependentSize()
        area = self.contentsRect()
        left = area.left() + (area.width() - size.width()) / 2
        top = area.top() + (area.height() - size.height()) / 2
        point = pymupdf.Point(
            (pos.x() - left) * self.page_rect.width / size.width(),
            (pos.y() - top) * self.page_rect.height / size.height(),
        )
        return next((number for box, number in self.links if point in box), None)

    def mouseMoveEvent(self, event):
        if self.target(event.position()) is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.back.emit()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            page = self.target(event.position())
            if page is not None:
                self.jump.emit(page)
                return
        super().mouseReleaseEvent(event)


class Library(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MD2PDF  ·  阅读资料库")
        self.setWindowIcon(QIcon(str(ROOT / "assets/logo.svg")))
        self.resize(1250, 805)
        self.setMinimumSize(945, 585)
        self.setAcceptDrops(True)
        self.worker = None
        self.delivery = None
        self.last_scan = None
        try:
            self.cfg = json.loads(CONF.read_text())
        except (OSError, ValueError):
            self.cfg = {}
        root = QWidget()
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.base_css = desktop_css()
        self.font_offset = self.cfg.get("font_offset", 0)
        self.font_pt = 0
        self.reflow = QTimer(self)
        self.reflow.setSingleShot(True)
        self.reflow.timeout.connect(self.apply_size)
        self.sidebar = sidebar = QFrame()
        sidebar.setObjectName("side")
        sidebar.setFixedWidth(212)
        layout.addWidget(sidebar)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(17, 25, 17, 20)
        side.setSpacing(10)
        logo = label("")
        logo.setPixmap(self.windowIcon().pixmap(38, 38))
        row(side, logo, label("MD2PDF", "brand"), None)
        side.addSpacing(18)
        row(
            side,
            label("资料分类", "muted"),
            None,
            button("＋ 新建", self.new_category, "flat"),
        )
        self.nav = QListWidget()
        self.nav.currentRowChanged.connect(self.fill)
        side.addWidget(self.nav, 1)
        self.nav.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.nav.customContextMenuRequested.connect(self.category_menu)
        self.size_info = button("自动", lambda: self.adjust_size(0), "flat")
        self.size_info.setToolTip("点击恢复自动字号  Ctrl+0")
        smaller = button("A−", lambda: self.adjust_size(-1))
        larger = button("A＋", lambda: self.adjust_size(1))
        smaller.setToolTip("缩小界面文字  Ctrl+−")
        larger.setToolTip("放大界面文字  Ctrl++")
        row(side, smaller, None, self.size_info, None, larger)
        for key, value in [("Ctrl+=", 1), ("Ctrl++", 1), ("Ctrl+-", -1), ("Ctrl+0", 0)]:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(lambda v=value: self.adjust_size(v))
        side.addWidget(button("打开 PDF 文件夹", lambda: show_path(LIBRARY)))
        main = QWidget()
        main.setObjectName("main")
        layout.addWidget(main, 1)
        body = QVBoxLayout(main)
        body.setContentsMargins(27, 25, 27, 19)
        body.setSpacing(16)
        self.heading = label("全部资料", "title")
        self.count = label("", "tag")
        self.header = QHBoxLayout()
        body.addLayout(self.header)
        row(self.header, self.heading, self.count, None)
        self.import_pdf = button("导入 PDF", self.import_files)
        self.folder = button("导出文件夹", self.choose_folder, icon="folder.svg")
        self.folder.setToolTip("递归导出此文件夹及子文件夹中的 Markdown 笔记")
        self.convert = button("＋ 导出 Markdown", self.choose, "primary")
        self.merge = button("合并 PDF", self.merge_files, "merge", "merge.svg")
        row(self.header, None, self.import_pdf, self.folder, self.convert, self.merge)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索文件名或分类")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.fill)
        row(body, self.search, button("刷新", lambda: self.refresh(True)))
        area = QHBoxLayout()
        area.setSpacing(17)
        body.addLayout(area, 1)
        self.stack = QStackedWidget()
        area.addWidget(self.stack, 1)
        self.panel = QFrame()
        self.panel.setObjectName("card")
        self.panel.setFixedWidth(270)
        preview = QVBoxLayout(self.panel)
        preview.setContentsMargins(12, 10, 12, 10)
        self.page_num = label("", "muted")
        self.prev = button("上一页", lambda: self.show_page(-1), "flat")
        self.next = button("下一页", lambda: self.show_page(1), "flat")
        self.preview_history = []
        self.paper = PagePreview()
        self.paper.jump.connect(self.follow_link)
        self.paper.back.connect(self.back_to_link)
        QShortcut(QKeySequence("Alt+Left"), self).activated.connect(self.back_to_link)
        self.paper.setMinimumSize(1, 1)
        self.paper.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.paper.setScaledContents(False)
        self.paper.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Ignored,
        )
        self.paper.setStyleSheet("background:#fff;border:1px solid #d4e4f7")
        preview.addWidget(self.paper, 1)
        row(preview, self.prev, None, self.page_num, None, self.next)
        area.addWidget(self.panel)
        self.preview_index = 0
        self.preview_path = None
        table = self.table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["文档名称", "分类", "大小", "更新时间"])
        table.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for i, w in enumerate([87, 81, 113], 1):
            table.setColumnWidth(i, w)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.setIconSize(QSize(25, 30))
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(55)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.doubleClicked.connect(lambda _: self.action("打开"))
        table.itemSelectionChanged.connect(self.selected)
        self.stack.addWidget(table)
        self.empty = label("", "empty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.empty)
        self.actions = [
            button(
                t,
                lambda key=t: self.action(key),
                "primary" if t == "传到手机" else "danger" if t == "移到回收站" else "",
            )
            for t in ["传到手机", "打开", "移动分类", "重命名", "移到回收站"]
        ]
        row(body, *self.actions, None)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        self.bar.hide()
        body.addWidget(self.bar)
        self.status = label(
            "拖入笔记、文件夹或 PDF。按 Ctrl 或 Shift 多选后，可在右上角合并。", "status", True
        )
        body.addWidget(self.status)
        self.files = []
        self.dirs = []
        self.apply_size()
        self.refresh(True)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(3500)

    def save(self):
        tmp = CONF.with_suffix(".new")
        tmp.write_text(json.dumps(self.cfg, ensure_ascii=False, indent=2))
        tmp.chmod(0o600)
        tmp.replace(CONF)

    def current(self):
        return self.nav.currentItem().data(USER) if self.nav.currentItem() else ""

    def selected_path(self):
        cell = self.table.item(self.table.currentRow(), 0)
        if cell and cell.isSelected():
            return Path(cell.data(USER))
        return next(iter(self.selected_paths()), None)

    def selected_paths(self):
        return [
            Path(self.table.item(idx.row(), 0).data(USER))
            for idx in sorted(
                self.table.selectionModel().selectedRows(), key=lambda x: x.row()
            )
        ]

    def selected(self):
        count = len(self.selected_paths())
        busy = self.delivery is not None or self.worker is not None
        self.convert.setEnabled(not busy)
        self.folder.setEnabled(not busy)
        self.import_pdf.setEnabled(not busy)
        self.merge.setVisible(count >= 2)
        self.merge.setEnabled(count >= 2 and not busy)
        self.actions[0].setEnabled(count > 0 and not busy)
        self.actions[0].setText(f"传到手机 ({count})" if count > 1 else "传到手机")
        for b in self.actions[1:]:
            b.setEnabled(count == 1 and not busy)
        self.show_page()

    def adjust_size(self, step):
        if step == 0:
            self.font_offset = 0
        else:
            self.font_offset = max(-4, min(6, self.font_offset + step))
        self.cfg["font_offset"] = self.font_offset
        self.save()
        self.apply_size()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "table"):
            self.reflow.start(85)

    def apply_size(self):
        w, h = self.width(), self.height()
        auto = 19 if w >= 2120 else 17 if w >= 1580 else 15 if w >= 1350 else 13
        pt = max(
            11,
            min(auto + self.font_offset, 23 if w >= 1580 else 18 if w >= 1200 else 15),
        )
        if pt != self.font_pt:
            self.font_pt = pt

            self.setStyleSheet(scaled_css(self.base_css, pt))
            self.size_info.setText(f"{pt} pt")
            self.sidebar.setFixedWidth(max(245, round(pt * 17) + 38))
            self.table.verticalHeader().setDefaultSectionSize(round(pt * 4.3))
            self.table.setIconSize(QSize(round(1.9 * pt), round(2.3 * pt)))
            self.table.horizontalHeader().setMinimumHeight(round(3 * pt))
            for i, k in enumerate([8.4, 7.9, 10.65], 1):
                self.table.setColumnWidth(i, round(k * pt))
        self.header.setDirection(
            QBoxLayout.Direction.TopToBottom
            if w - self.sidebar.width() < 55 * pt + 170
            else QBoxLayout.Direction.LeftToRight
        )
        ideal = round((h - 165 - 10 * pt) / 1.9) + 30
        # Let portrait previews grow with the screen. Preserve room for file names.
        panel = min(max(round(15.5 * pt + 40), ideal), round(w * 0.38))
        self.panel.setFixedWidth(panel)
        remain = w - self.sidebar.width() - panel - 82
        self.table.setColumnHidden(3, remain < 46 * pt)
        self.table.setColumnHidden(2, remain < 35 * pt)
        self.table.setColumnHidden(1, remain < 27 * pt)
        QTimer.singleShot(0, self.show_page)

    def follow_link(self, page):
        if page != self.preview_index:
            self.preview_history.append(self.preview_index)
            self.show_page(page - self.preview_index)
            self.paper.setToolTip("按 Alt+左箭头或单击右键回到上次跳转前的页面")

    def back_to_link(self):
        if self.preview_history:
            self.show_page(self.preview_history.pop() - self.preview_index)

    def show_page(self, delta=0):
        path = self.selected_path()
        if not path:
            self.panel.hide()
            self.preview_history.clear()
            self.preview_path = None
            return
        self.panel.show()
        try:
            if self.preview_path != path:
                self.preview_history.clear()
                self.preview_index = 0
                self.preview_path = path
            with pymupdf.open(safe_file(path)) as pdf:
                self.preview_index = max(
                    0, min(len(pdf) - 1, self.preview_index + delta)
                )
                page = pdf[self.preview_index]
                scale = min(
                    (self.paper.width() - 2) / page.rect.width,
                    (self.paper.height() - 2) / page.rect.height,
                )
                if scale <= 0:
                    return
                pix = page.get_pixmap(
                    matrix=pymupdf.Matrix(scale * 2, scale * 2), alpha=False
                )
                image = QImage(
                    pix.samples,
                    pix.width,
                    pix.height,
                    pix.stride,
                    QImage.Format.Format_RGB888,
                ).copy()
                pm = QPixmap.fromImage(image)
                pm.setDevicePixelRatio(2)
                self.paper.display(pm, page)
                self.page_num.setText(f"{self.preview_index + 1} / {len(pdf)}")
                self.prev.setEnabled(self.preview_index > 0)
                self.next.setEnabled(self.preview_index < len(pdf) - 1)
        except Exception:
            self.paper.links = []
            self.paper.setText("无法预览，请用阅读器打开")
            self.page_num.clear()
            self.prev.setEnabled(False)
            self.next.setEnabled(False)

    def refresh(self, force=False, category=None, path=None):
        if not force and self.worker:
            return
        try:
            dirs, files = catalogue()
            stamp = (dirs, [(f, f.stat().st_mtime_ns, f.stat().st_size) for f in files])
        except (OSError, ValueError) as e:
            self.status.setText(str(e))
            return
        if not force and self.last_scan == stamp:
            return
        self.dirs, self.files, self.last_scan = dirs, files, stamp
        active = category if category is not None else self.current()
        self.nav.blockSignals(True)
        self.nav.clear()
        counts = Counter()
        counts[""] = len(files)
        for f in files:
            relative = f.relative_to(LIBRARY)
            if relative.parent == Path("."):
                counts["."] += 1
            else:
                for parent in relative.parents:
                    if parent.parts:
                        counts[parent.as_posix()] += 1
        for d in ["", *dirs]:
            it = QListWidgetItem(f"{cat(d) if d else '全部资料'}   {counts[d]}")
            it.setData(USER, d)
            it.setToolTip(cat(d) if d else "全部资料")
            self.nav.addItem(it)
            if d == active:
                self.nav.setCurrentItem(it)
        if not self.nav.currentItem():
            self.nav.setCurrentRow(0)
        self.nav.blockSignals(False)
        self.fill(preferred=path)

    def fill(self, *_, preferred=None):
        d = self.current()
        text = self.search.text().casefold()
        self.heading.setText(
            self.heading.fontMetrics().elidedText(
                cat(d) if d else "全部资料", Qt.TextElideMode.ElideMiddle, 226
            )
        )
        chosen = preferred or self.selected_path()
        self.table.setRowCount(0)
        index = 0
        for f in self.files:
            if not in_category(f, d):
                continue
            if text not in str(f.relative_to(LIBRARY)).casefold():
                continue
            try:
                st = f.stat()
            except FileNotFoundError:
                continue
            i = self.table.rowCount()
            self.table.insertRow(i)
            if f == chosen:
                index = i
            size = st.st_size / 1024
            for j, value in enumerate(
                [
                    f.stem,
                    cat(f.parent.relative_to(LIBRARY).as_posix()),
                    f"{size / 1024:.1f} MB" if size > 1024 else f"{size:.0f} KB",
                    datetime.fromtimestamp(st.st_mtime).strftime("%m-%d  %H:%M"),
                ]
            ):
                it = QTableWidgetItem(value)
                it.setToolTip(str(f))
                it.setData(USER, str(f))
                if j == 0:
                    it.setIcon(QIcon(str(ROOT / "assets/pdf.svg")))
                self.table.setItem(i, j, it)
        n = self.table.rowCount()
        self.count.setText(f"{n} 份")
        self.stack.setCurrentIndex(0 if n else 1)
        self.empty.setText(
            "没有匹配的文档" if text else "还没有 PDF，拖入笔记或点击右上角导出"
        )
        if n:
            self.table.selectRow(index)
            QTimer.singleShot(0, self.show_page)
        self.selected()

    def category_menu(self, pos):
        if self.delivery or self.worker:
            return
        it = self.nav.itemAt(pos)
        if not it or it.data(USER) in ("", "."):
            return
        self.nav.setCurrentItem(it)
        menu = QMenu(self)
        menu.addAction("打开分类文件夹", lambda: show_path(LIBRARY / self.current()))
        menu.addAction("重命名分类", lambda: self.new_category(True))
        menu.exec(self.nav.mapToGlobal(pos))

    def new_category(self, rename=False):
        old = self.current()
        name, ok = QInputDialog.getText(
            self,
            "重命名分类" if rename else "新建分类",
            "分类名称",
            text=Path(old).name if rename else "",
        )
        if not ok:
            return
        try:
            path = (Path(old).parent if rename else Path(".")) / valid_name(name)
            dest = directory(LIBRARY, path)
            if dest.exists():
                raise ValueError("该分类已存在")
            if rename:
                if not confirm(
                    self, "分类及其子目录将一起改名。Readio 书架分类保持不变。"
                ):
                    return
                directory(LIBRARY, old).rename(dest)
            else:
                dest.mkdir()
            self.search.clear()
            self.refresh(True, str(path))
        except Exception as e:
            warn(self, e)

    def action(self, key):
        try:
            path = self.selected_path()
            if not path:
                return
            safe_file(path)
            if key == "打开":
                return show_path(path)
            if key == "传到手机":
                return self.transmit(self.selected_paths())
            if key == "移到回收站":
                if not confirm(
                    self,
                    "将「" + path.name + "」移到电脑回收站？Readio 副本会保留。",
                ):
                    return
                subprocess.run(["gio", "trash", str(path)], check=True)
                self.refresh(True)
                return
            if key == "重命名":
                name, ok = QInputDialog.getText(self, key, "文件名", text=path.stem)
                if not ok:
                    return
                target = path.with_name(valid_name(name.removesuffix(".pdf")) + ".pdf")
            else:
                win, b = dialog(self, key, 400)
                c = combo(self.dirs, str(path.parent.relative_to(LIBRARY)))
                b.addWidget(c)
                row(
                    b,
                    None,
                    button("取消", win.reject),
                    button("移动", win.accept, "primary"),
                )
                if not win.exec():
                    return
                target = directory(LIBRARY, c.currentData()) / path.name
            if path == target:
                return
            transfer(path, target, True)
            self.search.clear()
            self.refresh(True, str(target.parent.relative_to(LIBRARY)), target)
        except Exception as e:
            warn(self, e)

    def choose(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "选择 Markdown 笔记",
            self.cfg.get("last", str(Path.home() / "Documents")),
            "Markdown (*.md *.MD *.markdown *.MARKDOWN)",
        )
        if paths:
            self.export_files(list(map(Path, paths)))

    def choose_folder(self):
        root = QFileDialog.getExistingDirectory(
            self, "选择笔记文件夹", self.cfg.get("last", str(Path.home() / "Documents"))
        )
        if root:
            self.scan_folder(Path(root))

    def scan_folder(self, root):
        if self.worker or self.delivery:
            return
        self.worker = Scan(root.absolute())
        self.worker.finished.connect(self.scanned)
        self.status.setText(f"正在查找「{root.name}」及子目录中的 Markdown 笔记…")
        self.bar.show()
        self.selected()
        self.worker.start()

    def scanned(self):
        job = self.worker
        self.worker = None
        self.bar.hide()
        self.selected()
        job.deleteLater()
        if job.error:
            self.status.setText(job.error)
            return
        self.status.setText(f"在「{job.root.name}」中找到 {len(job.paths)} 份笔记")
        self.export_files(job.paths, job.root)

    def merge_files(self):
        paths = self.selected_paths()
        if len(paths) < 2 or self.worker or self.delivery:
            return
        options = merge_dialog(self, paths)
        if not options:
            return
        self.worker = Merge(*options)
        self.worker.finished.connect(self.merged)
        self.status.setText(f"正在合并 {len(paths)} 份 PDF…")
        self.bar.show()
        self.selected()
        self.worker.start()

    def merged(self):
        job = self.worker
        self.worker = None
        self.bar.hide()
        self.selected()
        job.deleteLater()
        if job.error:
            self.status.setText("合并未完成")
            warn(self, job.error)
            return
        report = job.report
        path = Path(report["output"])
        self.search.clear()
        self.refresh(True, str(path.parent.relative_to(LIBRARY)), path)
        self.status.setText(f"已合并为「{path.name}」 · 共 {report['pages']} 页")
        if report["warnings"]:
            warn(self, "\n".join(report["warnings"]))

    def import_files(self, paths=None):
        if not paths:
            names, _ = QFileDialog.getOpenFileNames(
                self, "导入已有 PDF", str(Path.home()), "PDF (*.pdf *.PDF)"
            )
            paths = list(map(Path, names))
        if not paths:
            return
        dest = directory(LIBRARY, self.current() or ".")
        errors = []
        for p in paths:
            try:
                transfer(p, dest / p.name)
            except Exception as e:
                errors.append(p.name + " · " + str(e))
        self.refresh(True)
        self.status.setText(f"已导入 {len(paths) - len(errors)} 份 PDF")
        if errors:
            warn(self, "\n".join(errors))

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.worker or self.delivery:
            return
        files = [
            Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()
        ]
        if any(f.is_dir() for f in files):
            if len(files) == 1:
                self.scan_folder(files[0])
            else:
                warn(self, "递归导出请一次拖入一个文件夹")
            return
        pdf = [f for f in files if f.suffix.lower() == ".pdf"]
        md = [f for f in files if f.suffix.lower() in MARKDOWN]
        if pdf:
            self.import_files(pdf)
        if md:
            self.export_files(md)

    def export_files(self, paths, root=None):
        if self.worker or self.delivery:
            warn(self, "请等当前任务完成后再导出")
            return
        d, b = dialog(self, "导出文件夹" if root else "导出 Markdown", 460)
        b.addWidget(
            label(
                f"{root.name}  ·  含子目录共 {len(paths)} 份笔记"
                if root
                else paths[0].name + (f" 等 {len(paths)} 份笔记" if len(paths) > 1 else ""),
                "h2",
                True,
            )
        )
        default = self.current() or next(
            (
                x
                for x in self.dirs
                if x != "."
                and (root or paths[0]).stem.casefold().startswith(x.casefold())
            ),
            self.cfg.get("category", "."),
        )
        c = combo(self.dirs, default)
        m = QComboBox()
        m.addItems(MODES)
        m.setCurrentText(self.cfg.get("mode", "手机紧凑"))
        b.addWidget(label("存放分类", "muted"))
        b.addWidget(c)
        b.addWidget(label("阅读版式", "muted"))
        b.addWidget(m)
        images = QLineEdit()
        images.setObjectName("imageDir")
        images.setClearButtonEnabled(True)
        images.setPlaceholderText("自动查找，或选择额外图片目录")
        images.setToolTip("优先读取笔记里的相对路径。图片在项目外时，可另选文件夹。")

        def choose_images():
            folder = QFileDialog.getExistingDirectory(
                d, "选择图片文件夹", images.text() or str(root or paths[0].parent)
            )
            if folder:
                images.setText(folder)
                images.setCursorPosition(0)

        def accept():
            try:
                value = images.text().strip()
                d.image_dir = image_directory(value) if value else None
            except (OSError, RuntimeError, ValueError) as exc:
                warn(d, exc)
                return
            d.accept()

        row(b, images, button("图片文件夹", choose_images, icon="folder.svg"))
        tree = QCheckBox("在所选分类下保留子文件夹结构")
        tree.setChecked(self.cfg.get("tree", True))
        if root:
            b.addWidget(tree)
        auto = QCheckBox("完成后打开所在文件夹")
        auto.setChecked(self.cfg.get("open", True))
        b.addWidget(auto)
        row(b, None, button("取消", d.reject), button("开始导出", accept, "primary"))
        if not d.exec():
            return
        self.cfg.update(
            last=str(root or paths[0].parent),
            tree=tree.isChecked(),
            mode=m.currentText(),
            category=c.currentData(),
            open=auto.isChecked(),
        )
        self.save()
        self.worker = Exports(
            paths,
            directory(LIBRARY, c.currentData()),
            m.currentText(),
            root,
            not tree.isChecked(),
            image_dir=d.image_dir,
        )
        self.worker.update.connect(self.status.setText)
        self.worker.finished.connect(self.finished)
        self.selected()
        self.bar.show()
        self.worker.start()

    def finished(self):
        job = self.worker
        self.worker = None
        self.selected()
        self.bar.hide()
        reports = job.reports
        if reports:
            last = reports[-1]
            path = Path(last["output"])
            self.search.clear()
            category = self.cfg["category"]
            self.refresh(True, category if in_category(path, category) else "", path)
            self.status.setText(
                f"已导出 {len(reports)} 份  ·  合计 {sum(r['pages'] for r in reports)} 页，{sum(r['images'] for r in reports)} 张图片，{sum(r['math'] for r in reports)} 个公式"
            )
            if self.cfg["open"]:
                show_path(job.dest)
        else:
            self.status.setText("导出未完成")
        info = job.errors + [
            Path(r["output"]).name + " · " + s for r in reports for s in r["warnings"]
        ]
        if info:
            warn(self, "\n".join(info))
        job.deleteLater()

    def transmit(self, paths):
        if self.delivery or self.worker or not paths:
            return
        win, box = dialog(self, "传到手机", 500)
        box.addWidget(
            label(
                paths[0].name if len(paths) == 1 else f"已选择 {len(paths)} 份 PDF",
                "h2",
                True,
            )
        )
        box.addWidget(
            label(
                "打开 Readio 的「WiFi 传书」，输入当前地址或从历史记录选择。",
                "muted",
                True,
            )
        )
        addresses = QComboBox()
        addresses.setEditable(True)
        addresses.setCompleter(None)
        addresses.setMinimumContentsLength(24)
        addresses.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        addresses.addItems(self.cfg.get("addresses", []))
        addresses.setCurrentIndex(-1)
        addresses.lineEdit().setPlaceholderText("例如 192.168.1.20:17889")
        addresses.lineEdit().setClearButtonEnabled(True)
        box.addWidget(addresses)

        def clear():
            self.cfg["addresses"] = []
            self.save()
            addresses.clear()
            clear_button.setEnabled(False)

        clear_button = button("清空历史", clear, "flat")
        clear_button.setEnabled(addresses.count() > 0)

        def accept():
            try:
                win.address = reader_url(addresses.currentText())
            except ValueError as exc:
                warn(win, exc)
                return
            win.accept()

        row(
            box,
            clear_button,
            None,
            button("取消", win.reject),
            button("发送", accept, "primary"),
        )
        addresses.setFocus()
        if not win.exec():
            return
        self.delivery = Transfer(win.address, paths)
        self.delivery.update.connect(self.status.setText)
        self.delivery.finished.connect(self.transfer_finished)
        self.selected()
        self.bar.show()
        self.delivery.start()

    def transfer_finished(self):
        job = self.delivery
        self.delivery = None
        if job.sent:
            self.cfg["addresses"] = remember(self.cfg.get("addresses", []), job.address)
            self.save()
        self.bar.hide()
        self.status.setText(f"已发送 {job.sent}/{len(job.paths)} 份到 Readio")
        self.selected()
        if job.error:
            warn(self, job.error + "。未发送的文件可重新选择。")
        job.deleteLater()

    def closeEvent(self, event):
        if self.worker or self.delivery:
            self.status.setText("请等待当前任务完成后退出")
            event.ignore()
            return
        self.timer.stop()
        event.accept()


def main():
    STATE.mkdir(exist_ok=True, mode=0o700)
    LIBRARY.mkdir(exist_ok=True)
    lock = QLockFile(str(STATE / "desktop.lock"))
    app = QApplication(sys.argv)
    app.setApplicationName("MD2PDF")
    app.setDesktopFileName("md2pdf")
    app.setStyle("Fusion")
    app.setStyleSheet(desktop_css())
    if not lock.tryLock(100):
        QMessageBox.information(
            None, "MD2PDF", "资料库已经打开，请切换至已运行的窗口。"
        )
        return
    win = Library()
    win.show()
    paths = [
        Path(x) for x in sys.argv[1:] if Path(x).suffix.lower() in (".md", ".markdown")
    ]
    if paths:
        QTimer.singleShot(0, lambda: win.export_files(paths))
    app.exec()


if __name__ == "__main__":
    main()
