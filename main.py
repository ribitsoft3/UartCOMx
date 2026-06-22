import sys

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont

from main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    p = app.palette()
    p.setColor(p.ColorRole.Window, "#0d1117")
    p.setColor(p.ColorRole.WindowText, "#e6edf3")
    p.setColor(p.ColorRole.Base, "#0d1117")
    p.setColor(p.ColorRole.AlternateBase, "#161b22")
    p.setColor(p.ColorRole.ToolTipBase, "#1c2128")
    p.setColor(p.ColorRole.ToolTipText, "#e6edf3")
    p.setColor(p.ColorRole.Text, "#e6edf3")
    p.setColor(p.ColorRole.Button, "#21262d")
    p.setColor(p.ColorRole.ButtonText, "#c9d1d9")
    p.setColor(p.ColorRole.BrightText, "#ffffff")
    p.setColor(p.ColorRole.Link, "#58a6ff")
    p.setColor(p.ColorRole.Highlight, "#1f6feb")
    p.setColor(p.ColorRole.HighlightedText, "#ffffff")
    app.setPalette(p)

    app.setStyleSheet("""
        QToolTip {
            background-color: #1c2128; color: #e6edf3;
            border: 1px solid #30363d; padding: 4px;
        }
        QComboBox {
            background-color: #21262d; color: #c9d1d9;
            border: 1px solid #30363d; border-radius: 6px;
            padding: 4px 8px;
        }
        QComboBox::drop-down { border: none; }
        QComboBox QAbstractItemView {
            background-color: #161b22; color: #c9d1d9;
            selection-background-color: #1f6feb;
            border: 1px solid #30363d;
        }
        QLineEdit {
            background-color: #0d1117; color: #e6edf3;
            border: 1px solid #30363d; border-radius: 6px;
            padding: 4px 8px; font-size: 12px;
        }
        QLineEdit:focus { border-color: #1f6feb; }
        QCheckBox { color: #c9d1d9; spacing: 4px; }
        QCheckBox::indicator { width: 14px; height: 14px; }
        QScrollBar:vertical {
            background: transparent; width: 8px;
        }
        QScrollBar::handle:vertical {
            background: #30363d; min-height: 24px; border-radius: 4px;
        }
        QScrollBar::handle:vertical:hover { background: #484f58; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
            height: 0;
        }
    """)

    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
