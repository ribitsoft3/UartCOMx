import json
import time

from PySide6.QtCore import Qt, Signal, QTimer, QMimeData, QRect
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor, QFont, QPainter, QDrag, QPixmap, QPen
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTextEdit,
    QCheckBox, QFileDialog, QLineEdit, QFrame,
    QApplication, QMenu,
)

from serial_worker import list_serial_ports, get_port_color


BAUD_RATES = [
    300, 600, 1200, 2400, 4800, 9600, 14400, 19200,
    28800, 38400, 57600, 115200, 230400, 460800, 921600,
]

PARITY_OPTIONS = [
    ("None", "N"), ("Even", "E"), ("Odd", "O"),
    ("Mark", "M"), ("Space", "S"),
]

DATA_BITS_OPTIONS = [5, 6, 7, 8]

STOP_BITS_OPTIONS = [1, 1.5, 2]

_SS = """
    background-color: transparent; border: none; border-radius: 4px;
    color: #7d8590; font-size: 15px;
"""
_SS_HOVER = _SS + "QPushButton:hover { background-color: #30363d; color: #e6edf3; }"
_SS_CLOSE = _SS + "QPushButton:hover { background-color: #da3633; color: white; }"


class ResizeGrip(QWidget):
    def __init__(self, target, parent=None):
        super().__init__(parent)
        self._target = target
        self._resize_target = target
        self.setFixedSize(16, 16)
        self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        self._press_pos = None
        self._press_size = None

    def set_resize_target(self, widget):
        self._resize_target = widget

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._press_size = self._resize_target.size()

    def mouseMoveEvent(self, event):
        if self._press_pos is None:
            return
        delta = event.globalPosition().toPoint() - self._press_pos
        rt = self._resize_target
        new_w = max(rt.minimumWidth(), self._press_size.width() + delta.x())
        new_h = max(rt.minimumHeight(), self._press_size.height() + delta.y())
        rt.resize(new_w, new_h)

    def mouseReleaseEvent(self, event):
        self._press_pos = None

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor("#484f58"))
        for i in range(1, 4):
            offset = i * 4
            p.drawLine(0, self.height() - offset, self.width() - offset, self.height())
        p.end()


class DraggableHeader(QFrame):
    def __init__(self, log_widget, parent=None):
        super().__init__(parent)
        self._log_widget = log_widget
        self._drag_offset = None
        self._drag_origin = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def _get_snap_overlay(self):
        container = self._log_widget.parentWidget()
        if not container:
            return None
        viewport = container.parentWidget()
        if not viewport:
            return None
        workspace = viewport.parentWidget()
        if workspace and hasattr(workspace, '_snap_overlay'):
            return workspace._snap_overlay
        return None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition().toPoint()
            if self._log_widget._snapped_zone:
                overlay = self._get_snap_overlay()
                if overlay:
                    overlay._unsnap_window(self._log_widget)
            if not self._log_widget._is_floating:
                container = self._log_widget.parentWidget()
                if container:
                    mouse_in_container = container.mapFromGlobal(event.globalPosition().toPoint())
                    self._drag_offset = mouse_in_container - self._log_widget.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is None or not (event.buttons() & Qt.MouseButton.LeftButton):
            super().mouseMoveEvent(event)
            return

        delta = event.globalPosition().toPoint() - self._drag_origin
        if delta.manhattanLength() < QApplication.startDragDistance():
            super().mouseMoveEvent(event)
            return

        if self._log_widget._is_floating:
            return

        container = self._log_widget.parentWidget()
        if not container:
            return

        mouse_in_container = container.mapFromGlobal(event.globalPosition().toPoint())
        new_pos = mouse_in_container - self._drag_offset
        new_pos.setX(max(0, new_pos.x()))
        new_pos.setY(max(0, new_pos.y()))
        self._log_widget.move(new_pos)

        overlay = self._get_snap_overlay()
        if overlay:
            global_pos = event.globalPosition().toPoint()
            overlay.update_zone(global_pos, self._log_widget)

        if hasattr(container, '_update_size'):
            container._update_size()

    def mouseReleaseEvent(self, event):
        if self._drag_offset is not None and not self._log_widget._is_floating:
            overlay = self._get_snap_overlay()
            if overlay:
                zone = overlay.active_zone()
                if zone:
                    overlay.hide_overlay()
                    viewport = self._log_widget.parentWidget().parentWidget()
                    workspace = viewport.parentWidget()
                    if workspace and hasattr(workspace, 'snap_window'):
                        workspace.snap_window(self._log_widget, zone)
                    self._drag_offset = None
                    self._drag_origin = None
                    self.setCursor(Qt.CursorShape.OpenHandCursor)
                    super().mouseReleaseEvent(event)
                    return
                overlay.hide_overlay()
            self._check_detach(event.globalPosition().toPoint())
        self._drag_offset = None
        self._drag_origin = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)

    def _check_detach(self, global_pos):
        container = self._log_widget.parentWidget()
        if not container:
            return
        viewport = container.parentWidget()
        if not viewport:
            return
        workspace = viewport.parentWidget()
        if not workspace or not hasattr(workspace, 'detach_widget'):
            return
        vp_pos = viewport.mapFromGlobal(global_pos)
        if not viewport.rect().contains(vp_pos):
            workspace.detach_widget(self._log_widget)


class SnapOverlay(QWidget):
    _EDGE = 20
    _CORNER = 40

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()
        self._zone = None

    def update_zone(self, global_pos, win=None):
        vp = self.parent()
        if not vp:
            return
        vp_rect = vp.rect()
        vp_pos = vp.mapFromGlobal(global_pos)
        x, y = vp_pos.x(), vp_pos.y()
        w, h = vp_rect.width(), vp_rect.height()
        e, c = self._EDGE, self._CORNER

        zone = None
        if y <= e and x >= w // 2 - 150 and x <= w // 2 + 150:
            zone = "maximize"
        elif x <= e:
            if y <= c:
                zone = "top_left"
            elif y >= h - c:
                zone = "bottom_left"
            else:
                zone = "left"
        elif x >= w - e:
            if y <= c:
                zone = "top_right"
            elif y >= h - c:
                zone = "bottom_right"
            else:
                zone = "right"

        if zone:
            self._zone = zone
            self.setGeometry(vp_rect)
            self.show()
            self.raise_()
            self.update()
        elif self.isVisible():
            self.hide_overlay()

    def active_zone(self):
        return self._zone

    def hide_overlay(self):
        self._zone = None
        self.hide()

    def zone_geometry(self, zone=None):
        vp = self.parent()
        if not vp:
            return None
        r = vp.rect()
        z = zone or self._zone
        m = 4
        hw, hh = r.width() // 2, r.height() // 2
        geo = {
            "maximize": (m, m, r.width() - 2 * m, r.height() - 2 * m),
            "left": (m, m, hw - m, r.height() - 2 * m),
            "right": (hw, m, hw - m, r.height() - 2 * m),
            "top_left": (m, m, hw - m, hh - m),
            "top_right": (hw, m, hw - m, hh - m),
            "bottom_left": (m, hh, hw - m, hh - m),
            "bottom_right": (hw, hh, hw - m, hh - m),
        }
        g = geo.get(z)
        return QRect(*g) if g else None

    def _unsnap_window(self, win):
        if not win._snapped_zone:
            return
        win._snapped_zone = None
        win.setMinimumSize(420, 200)
        win._resize_grip.show()
        win._resize_grip.setEnabled(True)
        win.resize(460, 400)
        ws = self.parent().parentWidget() if self.parent() else None
        if ws and hasattr(ws, '_update_size'):
            ws._update_size()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 80))
        if self._zone:
            geo = self.zone_geometry()
            if geo:
                p.setPen(QPen(QColor("#58a6ff"), 2))
                p.setBrush(QColor(88, 166, 255, 50))
                p.drawRoundedRect(geo, 8, 8)
                label = {
                    "maximize": "最大化",
                    "left": "左半屏",
                    "right": "右半屏",
                    "top_left": "左上 ¼",
                    "top_right": "右上 ¼",
                    "bottom_left": "左下 ¼",
                    "bottom_right": "右下 ¼",
                }.get(self._zone, "")
                if label:
                    p.setPen(QColor("#e6edf3"))
                    p.setFont(QFont("Microsoft YaHei", 12, QFont.Weight.Bold))
                    p.drawText(geo, Qt.AlignmentFlag.AlignCenter, label)
        p.end()


class PortTag(QLabel):
    def __init__(self, port_name: str, log_widget, display_name: str = "", parent=None):
        super().__init__(display_name or port_name, parent)
        self._port_name = port_name
        self._log_widget = log_widget
        color = get_port_color(port_name)
        self.setStyleSheet(
            f"background-color: {color}; color: #0d1117;"
            "border-radius: 3px; padding: 1px 6px;"
            "font-size: 10px; font-weight: 700;"
        )
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("右键删除 / 拖出移除")
        self._drag_origin = None

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background-color: #21262d; color: #e6edf3;"
            "border: 1px solid #30363d; padding: 4px; }"
            "QMenu::item:selected { background-color: #1f6feb; }"
        )
        rm = menu.addAction(f"移除 {self._port_name}")
        rm.triggered.connect(lambda: self._log_widget._unbind_port(self._port_name))
        menu.exec(event.globalPos())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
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

        drag = QDrag(self)
        mime = QMimeData()
        mime.setText(self._port_name)
        drag.setMimeData(mime)

        color = get_port_color(self._port_name)
        px = QPixmap(100, 24)
        px.fill(QColor(color))
        p = QPainter(px)
        p.setPen(QColor("white"))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        p.drawText(px.rect(), Qt.AlignmentFlag.AlignCenter, self._port_name)
        p.end()
        drag.setPixmap(px)

        result = drag.exec(Qt.DropAction.MoveAction)
        if result == Qt.DropAction.IgnoreAction:
            self._log_widget._unbind_port(self._port_name)
        self._drag_origin = None

    def mouseReleaseEvent(self, event):
        self._drag_origin = None
        super().mouseReleaseEvent(event)


class LogWindowWidget(QWidget):
    closed = Signal(str)

    def __init__(self, window_id: str, title: str, main_win, parent=None):
        super().__init__(parent)
        self.window_id = window_id
        self._title = title
        self._main_win = main_win
        self._bound_ports: set[str] = set()
        self._is_recording = False
        self._is_monitoring = True
        self._jsonl_file = None
        self._line_count = 0
        self._record_count = 0
        self._is_floating = False
        self._snapped_zone = None

        self._rec_timer = QTimer()
        self._rec_timer.timeout.connect(self._tick_rec)

        self.setMinimumHeight(200)
        self.setMinimumWidth(420)
        self.resize(460, 400)
        self.setStyleSheet(
            "LogWindowWidget { background-color: #161b22;"
            "border: 1px solid #30363d; border-radius: 8px; }"
        )
        self._build_ui()

        self.setAcceptDrops(True)

        self._resize_grip = ResizeGrip(self, self)
        self._resize_grip.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        g = self._resize_grip.size()
        self._resize_grip.move(self.width() - g.width(), self.height() - g.height())

    def dragEnterEvent(self, event):
        if event.mimeData().hasText() and event.mimeData().text().startswith("port:"):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasText() and event.mimeData().text().startswith("port:"):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasText() and event.mimeData().text().startswith("port:"):
            event.acceptProposedAction()
            port_name = event.mimeData().text()[5:]
            if port_name not in self._bound_ports:
                self._bind_port(port_name)
                if port_name in self._port_checks:
                    self._port_checks[port_name].blockSignals(True)
                    self._port_checks[port_name].setChecked(True)
                    self._port_checks[port_name].blockSignals(False)
        else:
            super().dropEvent(event)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())

        self._settings_panel = self._build_settings()
        self._settings_panel.hide()
        root.addWidget(self._settings_panel)

        self._save_panel = self._build_save()
        self._save_panel.hide()
        root.addWidget(self._save_panel)

        self._log_view = QTextEdit()
        self._log_view.setReadOnly(True)
        self._log_view.setFont(QFont("Consolas", 9))
        self._log_view.setStyleSheet(
            "QTextEdit { background-color: #0d1117; color: #e6edf3;"
            "border: none; }"
            "QScrollBar:vertical { background: #0d1117; width: 8px; }"
            "QScrollBar::handle:vertical { background: #30363d;"
            "min-height: 24px; border-radius: 4px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical"
            "{ height: 0; }"
        )
        self._log_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._log_view.customContextMenuRequested.connect(self._show_log_context_menu)
        root.addWidget(self._log_view, 1)

        root.addWidget(self._build_status())

    def _build_header(self) -> QFrame:
        h = DraggableHeader(self)
        h.setFixedHeight(38)
        h.setStyleSheet(
            "QFrame { background-color: #161b22;"
            "border-bottom: 1px solid #30363d; border-top-left-radius: 8px;"
            "border-top-right-radius: 8px; }"
        )
        lay = QHBoxLayout(h)
        lay.setContentsMargins(12, 0, 6, 0)
        lay.setSpacing(6)

        icon = QLabel("\u25b8")
        icon.setStyleSheet("color: #7d8590; font-size: 13px;")
        lay.addWidget(icon)

        self._title_edit = QLineEdit(self._title)
        self._title_edit.setStyleSheet(
            "QLineEdit { color: #e6edf3; font-size: 13px; font-weight: 600;"
            "background: transparent; border: 1px solid transparent;"
            "border-radius: 3px; padding: 1px 4px; }"
            "QLineEdit:focus { border-color: #1f6feb; background: #0d1117; }"
        )
        self._title_edit.setFixedWidth(160)
        self._title_edit.editingFinished.connect(self._on_title_edited)
        lay.addWidget(self._title_edit)

        self._rec_lbl = QLabel(" \u25cf REC")
        self._rec_lbl.setStyleSheet(
            "color: #f85149; font-size: 11px; font-weight: bold;"
        )
        self._rec_lbl.hide()
        lay.addWidget(self._rec_lbl)
        lay.addStretch()

        _SS_MONITOR = (
            "background-color: transparent; border: none; border-radius: 4px;"
            "color: #f85149; font-size: 15px;"
            "QPushButton:hover { background-color: rgba(248,81,73,0.2); color: #f85149; }"
        )
        self._btn_monitor = QPushButton("\u25a0")
        self._btn_monitor.setFixedSize(28, 28)
        self._btn_monitor.setStyleSheet(_SS_MONITOR)
        self._btn_monitor.setToolTip("停止监控")
        self._btn_monitor.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_monitor.clicked.connect(self._toggle_monitoring)
        lay.addWidget(self._btn_monitor)

        for text, tip, slot, ss in [
            ("\u2699", "设置", self._toggle_settings, _SS_HOVER),
            ("\u2b07", "存储", self._toggle_save, _SS_HOVER),
            ("\u29c9", "独立窗口", self._pop_out, _SS_HOVER),
            ("\u00d7", "关闭", self._do_close, _SS_CLOSE),
        ]:
            btn = QPushButton(text)
            btn.setFixedSize(28, 28)
            btn.setStyleSheet(ss)
            btn.setToolTip(tip)
            btn.clicked.connect(slot)
            lay.addWidget(btn)

        self._btn_save_hdr = lay.itemAt(lay.count() - 2).widget()
        return h

    def _build_settings(self) -> QFrame:
        f = QFrame()
        f.setStyleSheet(
            "QFrame { background-color: #161b22;"
            "border-bottom: 1px solid #30363d; }"
        )
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        title_row = QHBoxLayout()
        t = QLabel("绑定串口")
        t.setStyleSheet(
            "color: #7d8590; font-size: 11px; font-weight: bold;"
        )
        title_row.addWidget(t)
        title_row.addStretch()

        btn_ref = QPushButton("刷新端口")
        btn_ref.setStyleSheet(
            "background-color: #21262d; color: #c9d1d9; border: 1px solid #30363d;"
            "border-radius: 6px; padding: 3px 10px; font-size: 12px;"
        )
        btn_ref.clicked.connect(self._refresh_ports)
        title_row.addWidget(btn_ref)
        lay.addLayout(title_row)

        self._port_list_container = QWidget()
        self._port_list_lay = QVBoxLayout(self._port_list_container)
        self._port_list_lay.setContentsMargins(0, 0, 0, 0)
        self._port_list_lay.setSpacing(4)
        lay.addWidget(self._port_list_container)

        self._port_checks: dict[str, QCheckBox] = {}
        self._refresh_ports()
        return f

    def _build_save(self) -> QFrame:
        f = QFrame()
        f.setStyleSheet(
            "QFrame { background-color: #161b22;"
            "border-bottom: 1px solid #30363d; }"
        )
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        t = QLabel("存储设置 (JSONL)")
        t.setStyleSheet(
            "color: #7d8590; font-size: 11px; font-weight: bold;"
        )
        lay.addWidget(t)

        row = QHBoxLayout()
        row.setSpacing(6)
        lbl = QLabel("保存路径 (文件名):")
        lbl.setStyleSheet("color: #7d8590; font-size: 12px;")
        row.addWidget(lbl)

        self._edit_path = QLineEdit()
        self._edit_path.setPlaceholderText("例如: nav_module.jsonl")
        row.addWidget(self._edit_path, 1)

        btn_br = QPushButton("浏览...")
        btn_br.setStyleSheet(
            "background-color: #21262d; color: #c9d1d9; border: 1px solid #30363d;"
            "border-radius: 6px; padding: 3px 10px; font-size: 12px;"
        )
        btn_br.clicked.connect(self._browse)
        row.addWidget(btn_br)
        lay.addLayout(row)

        self._btn_record = QPushButton("\u25b6  开始记录")
        self._btn_record.setStyleSheet(
            "QPushButton { background-color: #1f6feb; color: white;"
            "border: none; border-radius: 6px; padding: 6px 16px;"
            "font-size: 13px; font-weight: 600; }"
            "QPushButton:hover { background-color: #388bfd; }"
        )
        self._btn_record.clicked.connect(self._toggle_recording)
        lay.addWidget(self._btn_record)
        return f

    def _pop_out(self):
        if not self._is_floating:
            self._main_win._detach_window(self)

    def _on_title_edited(self):
        new_title = self._title_edit.text().strip()
        if not new_title:
            self._title_edit.setText(self._title)
            return
        self._title = new_title
        if self._is_floating:
            pw = self.parentWidget()
            while pw and not pw.windowFlags() & Qt.WindowType.Window:
                pw = pw.parentWidget()
            if pw:
                pw.setWindowTitle(new_title)

    def _build_status(self) -> QFrame:
        f = QFrame()
        f.setFixedHeight(28)
        f.setStyleSheet(
            "QFrame { background-color: #161b22;"
            "border-top: 1px solid #30363d;"
            "border-bottom-left-radius: 8px;"
            "border-bottom-right-radius: 8px; }"
        )
        lay = QHBoxLayout(f)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(6)

        self._lbl_bound = QLabel("未绑定串口")
        self._lbl_bound.setStyleSheet("color: #7d8590; font-size: 11px;")
        lay.addWidget(self._lbl_bound)

        self._port_tags_container = QWidget()
        self._port_tags_lay = QHBoxLayout(self._port_tags_container)
        self._port_tags_lay.setContentsMargins(0, 0, 0, 0)
        self._port_tags_lay.setSpacing(4)
        lay.addWidget(self._port_tags_container)

        lay.addStretch()

        btn_copy = QPushButton("\u2398  复制全部")
        btn_copy.setStyleSheet(
            "QPushButton { background: transparent; border: none;"
            "color: #7d8590; font-size: 11px; }"
            "QPushButton:hover { color: #e6edf3; }"
        )
        btn_copy.clicked.connect(self._copy_all)
        lay.addWidget(btn_copy)

        btn_clr = QPushButton("\U0001f5d1  清除视窗")
        btn_clr.setStyleSheet(
            "QPushButton { background: transparent; border: none;"
            "color: #7d8590; font-size: 11px; }"
            "QPushButton:hover { color: #e6edf3; }"
        )
        btn_clr.clicked.connect(self._clear_logs)
        lay.addWidget(btn_clr)
        return f

    def _refresh_ports(self):
        while self._port_list_lay.count():
            item = self._port_list_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._port_checks.clear()

        ports = list_serial_ports()
        for p in ports:
            color = get_port_color(p.device)

            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(4, 2, 4, 2)
            rl.setSpacing(6)

            dot = QLabel("\u25cf")
            dot.setFixedWidth(14)
            dot.setStyleSheet(f"color: {color}; font-size: 10px;")
            rl.addWidget(dot)

            cb = QCheckBox(p.device)
            cb.setStyleSheet(f"color: {color}; font-size: 12px;")
            if p.device in self._bound_ports:
                cb.setChecked(True)
            cb.toggled.connect(
                lambda checked, n=p.device: self._on_port_toggled(n, checked)
            )
            rl.addWidget(cb, 1)

            desc = QLabel(
                (p.description[:22] + "...") if p.description and len(p.description) > 22
                else (p.description or "")
            )
            desc.setStyleSheet("color: #484f58; font-size: 10px;")
            rl.addWidget(desc)

            self._port_list_lay.addWidget(row)
            self._port_checks[p.device] = cb

        self._port_list_lay.addStretch()

    def _on_port_toggled(self, port_name: str, checked: bool):
        if checked:
            self._bind_port(port_name)
        else:
            self._unbind_port(port_name)

    def _bind_port(self, port_name: str):
        if port_name in self._bound_ports:
            return
        self._bound_ports.add(port_name)
        self._main_win.subscribe_port(self.window_id, port_name)
        self._update_bound()

    def _unbind_port(self, port_name: str):
        if port_name not in self._bound_ports:
            return
        self._bound_ports.discard(port_name)
        self._main_win.unsubscribe_port(self.window_id, port_name)
        self._update_bound()
        if port_name in self._port_checks:
            self._port_checks[port_name].blockSignals(True)
            self._port_checks[port_name].setChecked(False)
            self._port_checks[port_name].blockSignals(False)

    def _update_bound(self):
        while self._port_tags_lay.count():
            item = self._port_tags_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        if self._bound_ports:
            self._lbl_bound.setText("监听:")
            for pn in sorted(self._bound_ports):
                alias = self._main_win.get_port_alias(pn)
                tag = PortTag(pn, self, display_name=alias)
                self._port_tags_lay.addWidget(tag)
        else:
            self._lbl_bound.setText("未绑定串口")

    def on_port_data(self, port_name: str, timestamp: str, data: bytes):
        if not self._is_monitoring:
            return
        try:
            text = data.decode("utf-8", errors="replace").rstrip("\r\n")
        except Exception:
            text = repr(data)

        self._append_log(timestamp, port_name, text)

        if self._is_recording and self._jsonl_file:
            rec = {
                "ts": int(time.time() * 1000),
                "port": port_name,
                "type": "rx",
                "hex": data.hex(" "),
                "data": text,
            }
            try:
                self._jsonl_file.write(json.dumps(rec, ensure_ascii=False) + "\n")
                self._jsonl_file.flush()
                self._record_count += 1
            except Exception:
                pass

    def on_port_error(self, port_name: str, error_msg: str):
        ts = time.strftime("%H:%M:%S", time.localtime())
        self._append_log(ts, port_name, f"ERROR: {error_msg}", is_error=True)
        self._bound_ports.discard(port_name)
        self._update_bound()
        if port_name in self._port_checks:
            self._port_checks[port_name].blockSignals(True)
            self._port_checks[port_name].setChecked(False)
            self._port_checks[port_name].blockSignals(False)

    def on_port_conn(self, port_name: str, connected: bool):
        ts = time.strftime("%H:%M:%S", time.localtime())
        self._append_log(
            ts, port_name, "已连接" if connected else "已断开", is_info=True
        )

    def _append_log(
        self, timestamp: str, port_name: str, text: str,
        is_error: bool = False, is_info: bool = False
    ):
        text = text.replace('\x00', '')
        display = self._main_win.get_port_alias(port_name)
        cursor = self._log_view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)

        fmt = QTextCharFormat()
        fmt.setForeground(QColor("#7d8590"))
        cursor.insertText(f"[{timestamp}] ", fmt)

        fmt2 = QTextCharFormat()
        fmt2.setForeground(QColor(get_port_color(port_name)))
        fmt2.setFontWeight(QFont.Weight.DemiBold)
        cursor.insertText(f"[{display}] ", fmt2)

        fmt3 = QTextCharFormat()
        if is_error:
            fmt3.setForeground(QColor("#f85149"))
        elif is_info:
            fmt3.setForeground(QColor("#58a6ff"))
        else:
            fmt3.setForeground(QColor("#e6edf3"))
        cursor.insertText(text + "\n", fmt3)
        self._log_view.setTextCursor(cursor)

        self._line_count += 1
        if self._line_count > 1000:
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            cursor.movePosition(
                QTextCursor.MoveOperation.Down,
                QTextCursor.MoveMode.KeepAnchor, 100,
            )
            cursor.removeSelectedText()
            self._line_count -= 100
            self._log_view.setTextCursor(cursor)

        self._log_view.verticalScrollBar().setValue(
            self._log_view.verticalScrollBar().maximum()
        )

    def _toggle_settings(self):
        vis = not self._settings_panel.isVisible()
        self._settings_panel.setVisible(vis)
        if vis:
            self._save_panel.hide()
            self._refresh_ports()

    def _toggle_save(self):
        vis = not self._save_panel.isVisible()
        self._save_panel.setVisible(vis)
        if vis:
            self._settings_panel.hide()

    def _browse(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "保存 JSONL 文件", "", "JSONL (*.jsonl);;All (*)"
        )
        if path:
            self._edit_path.setText(path)

    def _toggle_recording(self):
        if self._is_recording:
            self._is_recording = False
            if self._jsonl_file:
                try:
                    self._jsonl_file.close()
                except Exception:
                    pass
                self._jsonl_file = None
            self._btn_record.setText("\u25b6  开始记录")
            self._btn_record.setStyleSheet(
                "QPushButton { background-color: #1f6feb; color: white;"
                "border: none; border-radius: 6px; padding: 6px 16px;"
                "font-size: 13px; font-weight: 600; }"
                "QPushButton:hover { background-color: #388bfd; }"
            )
            self._rec_lbl.hide()
            self._rec_timer.stop()
            self._edit_path.setEnabled(True)
            self._btn_save_hdr.setStyleSheet(_SS_HOVER)
        else:
            path = self._edit_path.text().strip()
            if not path:
                path = f"log_{self.window_id}.jsonl"
                self._edit_path.setText(path)
            try:
                self._jsonl_file = open(path, "a", encoding="utf-8")
            except Exception:
                return
            self._is_recording = True
            self._record_count = 0
            self._btn_record.setText("\u25a0  停止并导出 JSONL")
            self._btn_record.setStyleSheet(
                "QPushButton { background-color: rgba(248,81,73,0.2);"
                "color: #f85149; border: 1px solid rgba(248,81,73,0.5);"
                "border-radius: 6px; padding: 6px 16px;"
                "font-size: 13px; font-weight: 600; }"
                "QPushButton:hover { background-color: rgba(248,81,73,0.3); }"
            )
            self._rec_lbl.show()
            self._rec_timer.start(500)
            self._edit_path.setEnabled(False)
            self._btn_save_hdr.setStyleSheet(_SS + "color: #f85149;")

    def _toggle_monitoring(self):
        if self._is_monitoring:
            self._is_monitoring = False
            self._btn_monitor.setText("\u25b6")
            self._btn_monitor.setToolTip("开始监控")
            self._btn_monitor.setStyleSheet(
                "background-color: transparent; border: none; border-radius: 4px;"
                "color: #7d8590; font-size: 15px;"
                "QPushButton:hover { background-color: #30363d; color: #e6edf3; }"
            )
        else:
            self._is_monitoring = True
            self._btn_monitor.setText("\u25a0")
            self._btn_monitor.setToolTip("停止监控")
            self._btn_monitor.setStyleSheet(
                "background-color: transparent; border: none; border-radius: 4px;"
                "color: #f85149; font-size: 15px;"
                "QPushButton:hover { background-color: rgba(248,81,73,0.2); color: #f85149; }"
            )

    def _tick_rec(self):
        self._rec_lbl.setVisible(not self._rec_lbl.isVisible())
        self._btn_record.setText(
            f"\u25a0  停止并导出 JSONL ({self._record_count} 条)"
        )

    def _copy_all(self):
        text = self._log_view.toPlainText()
        if text:
            QApplication.clipboard().setText(text.replace('\x00', ''))

    def _show_log_context_menu(self, pos):
        menu = QMenu(self._log_view)
        menu.setStyleSheet(
            "QMenu { background-color: #21262d; color: #e6edf3;"
            "border: 1px solid #30363d; padding: 4px; }"
            "QMenu::item:selected { background-color: #1f6feb; }"
        )
        cursor = self._log_view.textCursor()
        if cursor.hasSelection():
            menu.addAction("复制选中", self._copy_selection)
        menu.addAction("复制全部", self._copy_all)
        menu.exec(self._log_view.viewport().mapToGlobal(pos))

    def _copy_selection(self):
        cursor = self._log_view.textCursor()
        if cursor.hasSelection():
            text = cursor.selectedText()
            text = text.replace("\u2029", "\n").replace('\x00', '')
            QApplication.clipboard().setText(text)

    def _clear_logs(self):
        self._log_view.clear()
        self._line_count = 0

    def _do_close(self):
        for name in list(self._bound_ports):
            self._unbind_port(name)
        if self._is_recording:
            self._toggle_recording()
        self.closed.emit(self.window_id)
