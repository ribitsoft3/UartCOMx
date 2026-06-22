import json
import os
import sys
import random
import string

from PySide6.QtCore import Qt, QMimeData, QTimer, QPoint, Signal
from PySide6.QtGui import QDrag, QPixmap, QPainter, QColor, QFont
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QFrame, QSizePolicy,
    QApplication, QComboBox, QFileDialog, QMessageBox, QLineEdit,
    QSplitter,
)

from log_window import (
    LogWindowWidget, BAUD_RATES, PARITY_OPTIONS,
    DATA_BITS_OPTIONS, STOP_BITS_OPTIONS, SnapOverlay,
)
from serial_worker import SerialWorker, list_serial_ports, get_port_color


def _gen_id() -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=9))


if getattr(sys, 'frozen', False):
    _APP_DIR = os.path.dirname(sys.executable)
else:
    _APP_DIR = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_CFG = os.path.join(_APP_DIR, "uart_config.json")


_MIME_PORT_PREFIX = "port:"


class DraggablePortEntry(QFrame):
    def __init__(self, port_name: str, parent=None):
        super().__init__(parent)
        self._port_name = port_name
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._drag_origin = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_origin is None or not (event.buttons() & Qt.MouseButton.LeftButton):
            super().mouseMoveEvent(event)
            return
        delta = event.globalPosition().toPoint() - self._drag_origin
        if delta.manhattanLength() < QApplication.startDragDistance():
            super().mouseMoveEvent(event)
            return

        drag = QDrag(self)
        mime = QMimeData()
        mime.setText(f"{_MIME_PORT_PREFIX}{self._port_name}")
        drag.setMimeData(mime)

        color = get_port_color(self._port_name)
        px = QPixmap(160, 32)
        px.fill(QColor(color))
        p = QPainter(px)
        p.setPen(QColor("white"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        p.drawText(px.rect(), Qt.AlignmentFlag.AlignCenter, self._port_name)
        p.end()
        drag.setPixmap(px)

        drag.exec(Qt.DropAction.CopyAction)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._drag_origin = None

    def mouseReleaseEvent(self, event):
        self._drag_origin = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)


_SIDEBAR_COMBO_SS = (
    "QComboBox { background-color: #21262d; color: #c9d1d9;"
    "border: 1px solid #30363d; border-radius: 4px;"
    "padding: 2px 4px; font-size: 11px; }"
    "QComboBox::drop-down { border: none; width: 0px; }"
    "QComboBox QAbstractItemView {"
    "background-color: #161b22; color: #c9d1d9;"
    "selection-background-color: #1f6feb;"
    "border: 1px solid #30363d; }"
)

_SIDEBAR_BAUD_COMBO_SS = (
    "QComboBox { background-color: #21262d; color: #c9d1d9;"
    "border: 1px solid #30363d; border-radius: 4px;"
    "padding: 2px 4px; padding-right: 16px; font-size: 11px; }"
    "QComboBox::drop-down { border: none; width: 16px;"
    "subcontrol-position: top right; subcontrol-origin: padding; }"
    "QComboBox::down-arrow {"
    "image: url(data:image/svg+xml;base64,PHN2ZyB4bWxucz0naHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmcnIHdpZHRoPSc4JyBoZWlnaHQ9JzUnIHZpZXdCb3g9JzAgMCA4IDUnPjxwYXRoIGQ9J00wLDAgTDQsNSBMOCwwJyBmaWxsPSdub25lJyBzdHJva2U9JyM3ZDg1OTAnIHN0cm9rZS13aWR0aD0nMS41Jy8+PC9zdmc+);"
    "width: 8px; height: 5px; }"
    "QComboBox QAbstractItemView {"
    "background-color: #161b22; color: #c9d1d9;"
    "selection-background-color: #1f6feb;"
    "border: 1px solid #30363d; }"
)


class NoScrollComboBox(QComboBox):
    def wheelEvent(self, event):
        event.ignore()


class ToolBoxEntry(QFrame):
    def __init__(self, main_win, parent=None):
        super().__init__(parent)
        self._main_win = main_win
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setStyleSheet(
            "ToolBoxEntry { background-color: #0d1117; border: 1px solid #30363d;"
            "border-radius: 8px; }"
            "ToolBoxEntry:hover { border-color: #484f58; }"
        )
        self.setFixedHeight(68)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(6, 6, 10, 6)
        outer.setSpacing(10)

        self._btn = QPushButton("新建\n监听窗")
        self._btn.setFixedWidth(56)
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.setStyleSheet(
            "QPushButton { background-color: #1f6feb; color: white;"
            "border: none; border-radius: 6px;"
            "font-size: 12px; font-weight: 700; }"
            "QPushButton:hover { background-color: #388bfd; }"
        )
        self._btn.clicked.connect(self._on_create)
        outer.addWidget(self._btn)

        right = QVBoxLayout()
        right.setSpacing(4)

        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("日志窗口名称（可选）")
        self._name_edit.setCursor(Qt.CursorShape.IBeamCursor)
        self._name_edit.setStyleSheet(
            "QLineEdit { background: #21262d; color: #e6edf3;"
            "border: 1px solid #30363d; border-radius: 4px;"
            "padding: 4px 8px; font-size: 12px; }"
            "QLineEdit:focus { border-color: #1f6feb; }"
        )
        right.addWidget(self._name_edit)

        hint = QLabel("\u2b07 按住此处拖动到监控台")
        hint.setCursor(Qt.CursorShape.OpenHandCursor)
        hint.setStyleSheet(
            "color: #58a6ff; font-size: 12px; font-weight: 600;"
        )
        right.addWidget(hint)

        outer.addLayout(right, 1)

        self._drag_origin = None

    def _on_create(self):
        name = self._name_edit.text().strip()
        w = self._main_win.create_log_window()
        if name:
            w._title = name
            w._title_edit.setText(name)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self._btn.underMouse() or self._name_edit.underMouse():
                super().mousePressEvent(event)
                return
            self._drag_origin = event.globalPosition().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_origin is None or not (event.buttons() & Qt.MouseButton.LeftButton):
            super().mouseMoveEvent(event)
            return
        delta = event.globalPosition().toPoint() - self._drag_origin
        if delta.manhattanLength() < QApplication.startDragDistance():
            super().mouseMoveEvent(event)
            return

        name = self._name_edit.text().strip()
        drag = QDrag(self)
        mime = QMimeData()
        mime.setText(f"new_log_window:{name}")
        drag.setMimeData(mime)

        px = QPixmap(180, 36)
        px.fill(QColor("#1f6feb"))
        p = QPainter(px)
        p.setPen(QColor("white"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        label = name if name else "新建日志窗"
        p.drawText(px.rect(), Qt.AlignmentFlag.AlignCenter, label)
        p.end()
        drag.setPixmap(px)

        drag.exec(Qt.DropAction.CopyAction)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._drag_origin = None

    def mouseReleaseEvent(self, event):
        self._drag_origin = None
        super().mouseReleaseEvent(event)


class Workspace(QScrollArea):
    def __init__(self, main_win, parent=None):
        super().__init__(parent)
        self._main_win = main_win
        self.setAcceptDrops(True)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(
            "QScrollArea { background-color: #0a0c10; border: none; }"
            "QScrollBar:vertical { background: #0a0c10; width: 8px; }"
            "QScrollBar::handle:vertical { background: #30363d;"
            "min-height: 24px; border-radius: 4px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical"
            "{ height: 0; }"
        )

        self._container = QWidget()
        self._container.setStyleSheet("background-color: #0a0c10;")
        self._container._update_size = self._update_size
        self.setWidget(self._container)

        self._empty_hint = QLabel(self._container)
        self._empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_hint.setStyleSheet(
            "color: #484f58; font-size: 14px; border: 2px dashed #30363d;"
            "border-radius: 12px; padding: 40px;"
        )
        self._empty_hint.setText(
            "\U0001f4c2  工作区为空\n\n请从左侧工具箱拖拽「新建日志窗」到此处"
        )
        self._empty_hint.setMinimumSize(300, 200)
        self._empty_hint.move(16, 16)

        self._snap_overlay = SnapOverlay(self.viewport())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_snapped()

    def add_widget(self, w: LogWindowWidget, pos=None):
        if self._empty_hint.isVisible():
            self._empty_hint.hide()
        w.setParent(self._container)
        if pos is None:
            embedded = [x for x in self._main_win.windows_list()
                        if not x._is_floating and x is not w]
            idx = len(embedded)
            row, col = divmod(idx, 2)
            x = 16 + col * 472
            y = 16 + row * 412
            pos = QPoint(x, y)
        w.move(pos)
        w.show()
        self._update_size()

    def rebuild(self):
        embedded = [w for w in self._main_win.windows_list() if not w._is_floating]
        if not embedded:
            self._empty_hint.show()
        else:
            self._empty_hint.hide()
        self._update_snapped()
        self._update_size()

    def _update_snapped(self):
        for w in self._main_win.windows_list():
            if w._snapped_zone and not w._is_floating:
                geo = self._snap_overlay.zone_geometry(w._snapped_zone)
                if geo:
                    w.setGeometry(geo)

    def snap_window(self, w, zone):
        geo = self._snap_overlay.zone_geometry(zone)
        if not geo:
            return
        for other in self._main_win.windows_list():
            if other is not w and not other._is_floating and other._snapped_zone == zone:
                other._snapped_zone = None
                other.setMinimumSize(420, 200)
                other._resize_grip.show()
                other._resize_grip.setEnabled(True)
                break
        if self._empty_hint.isVisible():
            self._empty_hint.hide()
        w._snapped_zone = zone
        w.setMinimumSize(0, 0)
        w._resize_grip.hide()
        w._resize_grip.setEnabled(False)
        w.setGeometry(geo)
        w.show()
        self._update_size()

    def _update_size(self):
        max_x = self.viewport().width()
        max_y = self.viewport().height()
        for w in self._main_win.windows_list():
            if not w._is_floating and not w._snapped_zone:
                r = w.geometry()
                max_x = max(max_x, r.right() + 16)
                max_y = max(max_y, r.bottom() + 16)
        self._container.resize(max_x, max_y)
        if self._empty_hint.isVisible():
            self._empty_hint.move(
                (max_x - self._empty_hint.width()) // 2,
                max(16, (max_y - self._empty_hint.height()) // 2),
            )

    def detach_widget(self, w: LogWindowWidget):
        self._main_win._detach_window(w)

    def dragEnterEvent(self, event):
        md = event.mimeData()
        t = md.text() if md.hasText() else ""
        if t.startswith(_MIME_PORT_PREFIX) or t.startswith("new_log_window"):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        md = event.mimeData()
        t = md.text() if md.hasText() else ""
        if t.startswith(_MIME_PORT_PREFIX) or t.startswith("new_log_window"):
            event.acceptProposedAction()

    def dropEvent(self, event):
        md = event.mimeData()
        if not md.hasText():
            return
        text = md.text()
        drop_pos = self._container.mapFrom(self.viewport(), event.position().toPoint())
        if text.startswith(_MIME_PORT_PREFIX):
            event.acceptProposedAction()
            port_name = text[len(_MIME_PORT_PREFIX):]
            w = self._main_win.create_log_window(drop_pos)
            w._bind_port(port_name)
        elif text.startswith("new_log_window"):
            event.acceptProposedAction()
            name = text.split(":", 1)[1] if ":" in text else ""
            w = self._main_win.create_log_window(drop_pos)
            if name:
                w._title = name
                w._title_edit.setText(name)


class FloatingWindow(QWidget):
    closed_signal = Signal(str)

    def __init__(self, log_widget: LogWindowWidget, main_win):
        super().__init__()
        self._log_widget = log_widget
        self._main_win = main_win
        self._docked = False

        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowCloseButtonHint
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
        )
        self.setWindowTitle(log_widget._title)
        self.setMinimumSize(460, 300)
        self.resize(max(500, log_widget.width()), max(450, log_widget.height()))
        self.setStyleSheet("background-color: #0a0c10;")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame()
        header.setFixedHeight(32)
        header.setStyleSheet("QFrame { background-color: #1f6feb; }")
        hlay = QHBoxLayout(header)
        hlay.setContentsMargins(10, 0, 10, 0)

        title = QLabel(log_widget._title)
        title.setStyleSheet("color: white; font-size: 12px; font-weight: 600;")
        hlay.addWidget(title)
        hlay.addStretch()

        dock_btn = QPushButton("\u21a9 \u5d4c\u56de\u76d1\u63a7\u53f0")
        dock_btn.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.2); color: white;"
            "border: none; border-radius: 4px; padding: 2px 8px; font-size: 11px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.35); }"
        )
        dock_btn.clicked.connect(self._dock_back)
        hlay.addWidget(dock_btn)

        root.addWidget(header)
        root.addWidget(log_widget, 1)

        log_widget._is_floating = True
        log_widget._resize_grip.set_resize_target(self)

    def _dock_back(self):
        if self._docked:
            return
        self._docked = True
        self._log_widget._is_floating = False
        self._log_widget._resize_grip.set_resize_target(self._log_widget)
        self.closed_signal.emit(self._log_widget.window_id)

    def closeEvent(self, event):
        self._dock_back()
        super().closeEvent(event)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self._log_windows: list[LogWindowWidget] = []
        self._floating_windows: list[FloatingWindow] = []
        self._win_counter = 0
        self._port_settings: dict[str, dict] = {}
        self._port_combos: dict[str, dict[str, QComboBox]] = {}
        self._baud_edit_timers: dict[str, QTimer] = {}
        self._shared_workers: dict[str, SerialWorker] = {}
        self._subscribers: dict[str, set[str]] = {}
        self._prev_port_names: list[str] = []
        self.setWindowTitle("多路串口监控台")
        self.setMinimumSize(900, 600)
        self.resize(1200, 750)
        self._build_ui()
        self._refresh_port_list()
        self._auto_load_settings()

        self._port_timer = QTimer(self)
        self._port_timer.timeout.connect(self._refresh_port_list)
        self._port_timer.start(3000)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QFrame()
        sidebar.setMinimumWidth(200)
        sidebar.setStyleSheet(
            "QFrame { background-color: #161b22;"
            "border-right: 1px solid #30363d; }"
        )
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(0, 0, 0, 0)
        sb_lay.setSpacing(0)

        header = QFrame()
        header.setStyleSheet(
            "QFrame { background-color: #161b22;"
            "border-bottom: 1px solid #30363d; }"
        )
        hl = QVBoxLayout(header)
        hl.setContentsMargins(16, 8, 16, 8)
        hl.setSpacing(6)

        title_row = QHBoxLayout()
        t_icon = QLabel("\u25b8")
        t_icon.setStyleSheet("color: #58a6ff; font-size: 16px; font-weight: bold;")
        title_row.addWidget(t_icon)
        t_title = QLabel("多路串口监控台")
        t_title.setStyleSheet(
            "color: #e6edf3; font-size: 16px; font-weight: 700;"
        )
        title_row.addWidget(t_title)
        title_row.addStretch()

        t_ver = QLabel("v1.0.0")
        t_ver.setStyleSheet("color: #484f58; font-size: 11px;")
        title_row.addWidget(t_ver)
        hl.addLayout(title_row)

        _CFG_BTN_SS = (
            "QPushButton { background-color: #21262d; color: #c9d1d9;"
            "border: 1px solid #30363d; border-radius: 6px;"
            "padding: 4px 0; font-size: 11px; }"
            "QPushButton:hover { background-color: #30363d; color: #e6edf3; }"
        )

        cfg_row1 = QHBoxLayout()
        cfg_row1.setSpacing(6)
        btn_save_cfg = QPushButton("\U0001f4be 保存设置")
        btn_save_cfg.setStyleSheet(_CFG_BTN_SS)
        btn_save_cfg.clicked.connect(self._save_settings)
        cfg_row1.addWidget(btn_save_cfg)

        btn_export_cfg = QPushButton("\U0001f4e4 导出设置")
        btn_export_cfg.setStyleSheet(_CFG_BTN_SS)
        btn_export_cfg.clicked.connect(self._export_settings)
        cfg_row1.addWidget(btn_export_cfg)

        btn_load_cfg = QPushButton("\U0001f4c2 加载设置")
        btn_load_cfg.setStyleSheet(_CFG_BTN_SS)
        btn_load_cfg.clicked.connect(self._load_settings)
        cfg_row1.addWidget(btn_load_cfg)

        hl.addLayout(cfg_row1)
        sb_lay.addWidget(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea { background-color: #161b22; border: none; }"
            "QScrollBar:vertical { background: #161b22; width: 8px; }"
            "QScrollBar::handle:vertical { background: #30363d;"
            "min-height: 24px; border-radius: 4px; }"
        )

        body = QWidget()
        body.setStyleSheet("background-color: #161b22;")
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(16, 16, 16, 16)
        body_lay.setSpacing(20)

        tool_title = QLabel("\U0001f6e0\ufe0f  工具箱")
        tool_title.setStyleSheet(
            "color: #7d8590; font-size: 11px; font-weight: bold;"
        )
        body_lay.addWidget(tool_title)

        self._toolbox_entry = ToolBoxEntry(self)
        body_lay.addWidget(self._toolbox_entry)

        port_title_row = QHBoxLayout()
        port_title = QLabel("\U0001f50c  识别到的串口")
        port_title.setStyleSheet(
            "color: #7d8590; font-size: 11px; font-weight: bold;"
        )
        port_title_row.addWidget(port_title)
        port_title_row.addStretch()

        btn_refresh = QPushButton("刷新")
        btn_refresh.setStyleSheet(
            "QPushButton { background-color: #21262d; color: #c9d1d9;"
            "border: 1px solid #30363d; border-radius: 4px;"
            "padding: 2px 8px; font-size: 10px; }"
            "QPushButton:hover { background-color: #30363d; color: #e6edf3; }"
        )
        btn_refresh.clicked.connect(self._force_refresh_ports)
        port_title_row.addWidget(btn_refresh)
        body_lay.addLayout(port_title_row)

        self._port_list_widget = QWidget()
        self._port_list_lay = QVBoxLayout(self._port_list_widget)
        self._port_list_lay.setContentsMargins(0, 0, 0, 0)
        self._port_list_lay.setSpacing(8)
        body_lay.addWidget(self._port_list_widget)

        body_lay.addStretch()

        scroll.setWidget(body)
        sb_lay.addWidget(scroll, 1)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(3)
        splitter.setStyleSheet(
            "QSplitter::handle { background-color: #30363d; }"
            "QSplitter::handle:hover { background-color: #58a6ff; }"
        )
        splitter.addWidget(sidebar)
        self._workspace = Workspace(self)
        splitter.addWidget(self._workspace)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 900])

        root.addWidget(splitter)

    def _refresh_port_list(self):
        ports = list_serial_ports()
        current_names = [p.device for p in ports]
        current_set = set(current_names)

        for port_name in list(self._shared_workers.keys()):
            if port_name not in current_set:
                subs = list(self._subscribers.get(port_name, set()))
                self._stop_port_worker(port_name)
                self._subscribers.pop(port_name, None)
                for win_id in subs:
                    win = self._find_window_by_id(win_id)
                    if win:
                        win.on_port_error(port_name, "串口已断开")

        if current_names == self._prev_port_names:
            return
        self._prev_port_names = current_names

        for name in list(self._port_combos.keys()):
            if name not in current_set:
                del self._port_combos[name]
                timer = self._baud_edit_timers.pop(name, None)
                if timer:
                    timer.stop()

        while self._port_list_lay.count():
            item = self._port_list_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        if not ports:
            lbl = QLabel("未检测到串口设备")
            lbl.setStyleSheet("color: #484f58; font-size: 12px; padding: 4px 0;")
            self._port_list_lay.addWidget(lbl)
        else:
            for p in ports:
                self._add_port_entry(p)

        self._port_list_lay.addStretch()

    def _add_port_entry(self, p):
        color = get_port_color(p.device)
        settings = self._port_settings.get(p.device, {
            "baudrate": 115200, "bytesize": 8, "parity": "N", "stopbits": 1,
        })
        self._port_settings[p.device] = settings

        entry = DraggablePortEntry(p.device)
        entry.setStyleSheet(
            "DraggablePortEntry { background-color: #0d1117; border: 1px solid #30363d;"
            "border-radius: 6px; }"
            "DraggablePortEntry:hover { border-color: #1f6feb; }"
        )
        el = QVBoxLayout(entry)
        el.setContentsMargins(10, 6, 10, 6)
        el.setSpacing(4)

        row1 = QHBoxLayout()
        row1.setSpacing(6)

        dot = QLabel("\u25cf")
        dot.setFixedWidth(12)
        dot.setStyleSheet(f"color: {color}; font-size: 10px;")
        row1.addWidget(dot)

        name_lbl = QLabel(p.device)
        name_lbl.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: 600;")
        row1.addWidget(name_lbl)

        alias_edit = QLineEdit()
        alias_edit.setPlaceholderText("备注名")
        alias_edit.setText(settings.get("alias", ""))
        alias_edit.setFixedWidth(80)
        alias_edit.setStyleSheet(
            "QLineEdit { background: transparent; color: #c9d1d9;"
            "border: none; border-bottom: 1px solid #30363d;"
            "font-size: 11px; padding: 0 2px; }"
            "QLineEdit:focus { border-bottom-color: #1f6feb; }"
        )
        port_name = p.device
        alias_edit.editingFinished.connect(
            lambda n=port_name, w=alias_edit: self._on_alias_changed(n, w.text().strip())
        )
        row1.addWidget(alias_edit)

        desc = QLabel(p.description or "")
        desc.setStyleSheet("color: #484f58; font-size: 10px;")
        desc.setWordWrap(False)
        row1.addWidget(desc, 1)

        el.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(4)

        combo_baud = NoScrollComboBox()
        combo_baud.setFixedWidth(88)
        combo_baud.setStyleSheet(_SIDEBAR_BAUD_COMBO_SS)
        combo_baud.setToolTip("波特率")
        combo_baud.setEditable(True)
        combo_baud.setInsertPolicy(QComboBox.NoInsert)
        combo_baud.blockSignals(True)
        for br in BAUD_RATES:
            combo_baud.addItem(str(br), br)
        combo_baud.addItem("自定义", None)
        baud_val = settings["baudrate"]
        idx = combo_baud.findData(baud_val)
        if idx >= 0:
            combo_baud.setCurrentIndex(idx)
        else:
            combo_baud.setEditText(str(baud_val))
        combo_baud.blockSignals(False)
        row2.addWidget(combo_baud)

        combo_data = NoScrollComboBox()
        combo_data.setFixedWidth(30)
        combo_data.setStyleSheet(_SIDEBAR_COMBO_SS)
        combo_data.setToolTip("数据位")
        combo_data.blockSignals(True)
        for db in DATA_BITS_OPTIONS:
            combo_data.addItem(str(db), db)
        combo_data.setCurrentText(str(settings["bytesize"]))
        combo_data.blockSignals(False)
        row2.addWidget(combo_data)

        combo_parity = NoScrollComboBox()
        combo_parity.setFixedWidth(44)
        combo_parity.setStyleSheet(_SIDEBAR_COMBO_SS)
        combo_parity.setToolTip("校验位")
        combo_parity.blockSignals(True)
        for label, val in PARITY_OPTIONS:
            combo_parity.addItem(label, val)
        combo_parity.setCurrentIndex(
            next((i for i, (_, v) in enumerate(PARITY_OPTIONS) if v == settings["parity"]), 0)
        )
        combo_parity.blockSignals(False)
        row2.addWidget(combo_parity)

        combo_stop = NoScrollComboBox()
        combo_stop.setFixedWidth(30)
        combo_stop.setStyleSheet(_SIDEBAR_COMBO_SS)
        combo_stop.setToolTip("停止位")
        combo_stop.blockSignals(True)
        for sb in STOP_BITS_OPTIONS:
            combo_stop.addItem(str(sb), sb)
        combo_stop.setCurrentText(str(settings["stopbits"]))
        combo_stop.blockSignals(False)
        row2.addWidget(combo_stop)

        row2.addStretch()
        el.addLayout(row2)

        port_name = p.device
        baud_timer = QTimer(self)
        baud_timer.setSingleShot(True)
        baud_timer.setInterval(500)
        baud_timer.timeout.connect(
            lambda n=port_name: self._on_port_setting_changed(n)
        )
        self._baud_edit_timers[port_name] = baud_timer
        combo_baud.currentIndexChanged.connect(
            lambda idx, n=port_name: self._on_port_setting_changed(n)
        )
        combo_baud.editTextChanged.connect(
            lambda txt, n=port_name: self._baud_edit_timers[n].start()
        )
        combo_data.currentIndexChanged.connect(
            lambda idx, n=port_name: self._on_port_setting_changed(n)
        )
        combo_parity.currentIndexChanged.connect(
            lambda idx, n=port_name: self._on_port_setting_changed(n)
        )
        combo_stop.currentIndexChanged.connect(
            lambda idx, n=port_name: self._on_port_setting_changed(n)
        )

        self._port_list_lay.addWidget(entry)
        self._port_combos[p.device] = {
            "baudrate": combo_baud,
            "bytesize": combo_data,
            "parity": combo_parity,
            "stopbits": combo_stop,
        }

    def _on_port_setting_changed(self, port_name: str):
        combos = self._port_combos.get(port_name)
        if not combos:
            return
        baud_combo = combos["baudrate"]
        baud = baud_combo.currentData()
        if baud is None:
            try:
                baud = int(baud_combo.currentText())
            except (ValueError, TypeError):
                baud = 115200
        self._port_settings[port_name] = {
            "baudrate": baud,
            "bytesize": combos["bytesize"].currentData(),
            "parity": combos["parity"].currentData(),
            "stopbits": combos["stopbits"].currentData(),
        }
        if port_name in self._shared_workers:
            self._stop_port_worker(port_name)
            self._start_port_worker(port_name)

    def _collect_config(self) -> dict:
        windows = []
        for w in self._log_windows:
            windows.append({
                "title": w._title,
                "bound_ports": sorted(w._bound_ports),
            })
        return {
            "version": 1,
            "port_settings": self._port_settings,
            "windows": windows,
        }

    def _apply_config(self, cfg: dict):
        for w in list(self._log_windows):
            w._do_close()
        self._port_settings.update(cfg.get("port_settings", {}))
        self._prev_port_names.clear()
        self._refresh_port_list()
        for win_cfg in cfg.get("windows", []):
            w = self.create_log_window()
            w._title = win_cfg.get("title", w._title)
            w._title_edit.setText(w._title)
            for pn in win_cfg.get("bound_ports", []):
                w._bind_port(pn)

    def _save_settings(self):
        try:
            with open(_DEFAULT_CFG, "w", encoding="utf-8") as f:
                json.dump(self._collect_config(), f, ensure_ascii=False, indent=2)
            QMessageBox.information(self, "保存成功", f"设置已保存到:\n{_DEFAULT_CFG}")
        except Exception as e:
            QMessageBox.warning(self, "保存失败", str(e))

    def _export_settings(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "导出设置", "uart_config.json",
            "JSON (*.json);;All (*)",
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self._collect_config(), f, ensure_ascii=False, indent=2)
        except Exception as e:
            QMessageBox.warning(self, "导出失败", str(e))

    def _load_settings(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "加载设置", "",
            "JSON (*.json);;All (*)",
        )
        if not path:
            return
        self._load_settings_from(path)

    def _load_settings_from(self, path: str):
        try:
            with open(path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception as e:
            QMessageBox.warning(self, "加载失败", str(e))
            return
        self._apply_config(cfg)

    def _auto_load_settings(self):
        if os.path.isfile(_DEFAULT_CFG):
            try:
                with open(_DEFAULT_CFG, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                self._apply_config(cfg)
            except Exception:
                pass

    def _force_refresh_ports(self):
        self._prev_port_names.clear()
        self._refresh_port_list()

    def _on_alias_changed(self, port_name: str, alias: str):
        if port_name in self._port_settings:
            self._port_settings[port_name]["alias"] = alias

    def get_port_alias(self, port_name: str) -> str:
        s = self._port_settings.get(port_name, {})
        return s.get("alias", "") or port_name

    def subscribe_port(self, window_id: str, port_name: str):
        if port_name not in self._subscribers:
            self._subscribers[port_name] = set()
        self._subscribers[port_name].add(window_id)
        if port_name not in self._shared_workers:
            self._start_port_worker(port_name)

    def unsubscribe_port(self, window_id: str, port_name: str):
        subs = self._subscribers.get(port_name)
        if subs:
            subs.discard(window_id)
            if not subs:
                del self._subscribers[port_name]
                self._stop_port_worker(port_name)

    def _start_port_worker(self, port_name: str):
        settings = self._port_settings.get(port_name, {
            "baudrate": 115200, "bytesize": 8, "parity": "N", "stopbits": 1,
        })
        worker = SerialWorker(
            port_name,
            baudrate=settings["baudrate"],
            bytesize=settings["bytesize"],
            parity=settings["parity"],
            stopbits=settings["stopbits"],
            parent=self,
        )
        worker.data_received.connect(self._on_shared_data)
        worker.error_occurred.connect(self._on_shared_error)
        worker.connection_changed.connect(self._on_shared_conn)
        worker.start()
        self._shared_workers[port_name] = worker

    def _stop_port_worker(self, port_name: str):
        worker = self._shared_workers.pop(port_name, None)
        if worker:
            worker.data_received.disconnect(self._on_shared_data)
            worker.error_occurred.disconnect(self._on_shared_error)
            worker.connection_changed.disconnect(self._on_shared_conn)
            worker.stop()

    def _find_window_by_id(self, window_id: str):
        for w in self._log_windows:
            if w.window_id == window_id:
                return w
        return None

    def _on_shared_data(self, port_name: str, timestamp: str, data: bytes):
        for win_id in list(self._subscribers.get(port_name, set())):
            win = self._find_window_by_id(win_id)
            if win:
                win.on_port_data(port_name, timestamp, data)

    def _on_shared_error(self, port_name: str, error_msg: str):
        subs = list(self._subscribers.get(port_name, set()))
        self._stop_port_worker(port_name)
        self._subscribers.pop(port_name, None)
        for win_id in subs:
            win = self._find_window_by_id(win_id)
            if win:
                win.on_port_error(port_name, error_msg)

    def _on_shared_conn(self, port_name: str, connected: bool):
        for win_id in list(self._subscribers.get(port_name, set())):
            win = self._find_window_by_id(win_id)
            if win:
                win.on_port_conn(port_name, connected)

    def create_log_window(self, pos=None) -> LogWindowWidget:
        self._win_counter += 1
        wid = _gen_id()
        title = f"新建监控窗 {self._win_counter}"
        w = LogWindowWidget(wid, title, self)
        w.closed.connect(self._on_window_closed)
        self._log_windows.append(w)
        self._workspace.add_widget(w, pos)
        return w

    def _detach_window(self, w: LogWindowWidget):
        for fw in self._floating_windows:
            if fw._log_widget is w:
                return
        fw = FloatingWindow(w, self)
        fw.closed_signal.connect(self._on_floating_closed)
        self._floating_windows.append(fw)
        fw.show()

    def _on_floating_closed(self, window_id: str):
        for fw in list(self._floating_windows):
            if fw._log_widget.window_id == window_id:
                self._floating_windows.remove(fw)
                self._workspace.add_widget(fw._log_widget)
                fw.deleteLater()
                break

    def _on_window_closed(self, window_id: str):
        for fw in list(self._floating_windows):
            if fw._log_widget.window_id == window_id:
                fw._docked = True
                self._floating_windows.remove(fw)
                fw.close()
                fw.deleteLater()
                break
        for w in self._log_windows:
            if w.window_id == window_id:
                self._log_windows.remove(w)
                w.deleteLater()
                break
        self._workspace.rebuild()

    def window_count(self) -> int:
        return len(self._log_windows)

    def windows_list(self) -> list[LogWindowWidget]:
        return list(self._log_windows)

    def closeEvent(self, event):
        for fw in list(self._floating_windows):
            fw._docked = True
            fw.close()
        for w in list(self._log_windows):
            w._do_close()
        for port_name in list(self._shared_workers.keys()):
            self._stop_port_worker(port_name)
        super().closeEvent(event)
