"""深色主題（對照 UI.png）。"""

ACCENT = "#d58fe0"

STYLE = f"""
* {{ font-family: "Microsoft JhengHei UI", "Segoe UI"; font-size: 15px; color: #f2f2f2; }}
QMainWindow, QDialog {{ background: #202020; }}
QLabel#title {{ font-size: 27px; font-weight: 700; color: #ffffff; }}
QLabel#status {{ font-size: 15px; color: #e8e8e8; }}
QLabel#hint {{ color: #8a8a8a; font-size: 14px; }}
QLabel#info {{ color: #c8c8c8; }}
QLabel#section {{ font-weight: 700; color: #ffffff; padding: 4px 0 3px 0; border-bottom: 1px solid #454545; }}
QScrollArea#pageScroll {{ background: #2b2b2b; border: none; }}

QScrollArea#chat {{ background: #2a2a2a; border: 1px solid #3c3c3c; border-radius: 3px; }}
QWidget#chatBody {{ background: #2a2a2a; }}
QFrame#userBubble {{ background: #cfe5ff; }}
QFrame#aiBubble {{ background: #f1f1f1; }}
QFrame#userBubble QLabel, QFrame#aiBubble QLabel {{ color: #111111; background: transparent; }}
QLabel#bubbleName {{ font-weight: 700; }}

QLineEdit, QPlainTextEdit, QListWidget {{
    background: #1c1c1c; border: 1px solid #3c3c3c; border-radius: 4px; padding: 4px 6px;
    selection-background-color: {ACCENT}; selection-color: #111;
}}
QLineEdit:focus, QPlainTextEdit:focus {{ border-bottom: 2px solid {ACCENT}; }}
QListWidget::item {{ padding: 5px 2px; }}
QListWidget::item:selected {{ background: #45344a; }}

QPushButton {{
    background: #333333; border: 1px solid #454545; border-radius: 4px; padding: 4px 14px; min-height: 22px;
}}
QPushButton:hover {{ background: #3d3d3d; }}
QPushButton:pressed {{ background: #2a2a2a; }}
QPushButton:disabled {{ color: #777; background: #2b2b2b; border-color: #383838; }}
QPushButton#talk {{ min-height: 38px; }}
QPushButton#talk[recording="true"] {{ background: #8c1d1d; border-color: #c03a3a; }}

QCheckBox {{ spacing: 7px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid #8a8a8a; border-radius: 3px; background: #1c1c1c; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url(__CHECK__); }}

QTabWidget::pane {{ background: #2b2b2b; border: 1px solid #3c3c3c; border-radius: 3px; top: -1px; }}
QTabBar::tab {{
    background: #262626; border: 1px solid #3c3c3c; border-bottom: none; padding: 5px 12px; margin-right: 1px;
    border-top-left-radius: 4px; border-top-right-radius: 4px;
}}
QTabBar::tab:selected {{ background: #2b2b2b; }}
QTabBar::tab:!selected {{ color: #c0c0c0; }}
QWidget#tabPage {{ background: #2b2b2b; }}

QComboBox {{ background: #333333; border: 1px solid #454545; border-radius: 4px; padding: 3px 8px; min-height: 22px; }}
QComboBox:disabled {{ color: #777; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: #2b2b2b; border: 1px solid #454545; selection-background-color: #45344a; }}

QLabel#preview {{ background: #111111; border: 1px solid #3c3c3c; }}
QLabel#camOn {{ background: #e00000; color: #ffffff; padding: 3px 14px; font-weight: 600; }}
QLabel#camOff {{ background: #3a3a3a; color: #bdbdbd; padding: 3px 14px; }}

QProgressBar {{ background: #1c1c1c; border: 1px solid #3c3c3c; border-radius: 4px; height: 16px; text-align: center; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::groove:horizontal {{ height: 4px; background: #454545; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; margin: -6px 0; border-radius: 7px; background: {ACCENT}; }}
QStatusBar {{ color: #9a9a9a; font-size: 13px; }}
QStatusBar QLabel {{ color: #9a9a9a; font-size: 13px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #8f8f8f; border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
"""
