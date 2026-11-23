"""Look of the program (a Qt style sheet is like CSS for widgets)."""

APP_STYLE = """
QMainWindow, QWidget#root { background: #EEF1F5; }
QWidget { color: #1F2937; font-family: "Segoe UI", "Inter", sans-serif; font-size: 14px; }

/* ---------- top bar ---------- */
QFrame#header { background: #0F2A4A; }
QLabel#appTitle { color: white; font-size: 20px; font-weight: bold; }
QLabel#pcName { color: #C7D2E5; font-size: 13px; }
QPushButton#chip { background: rgba(255,255,255,0.14); color: white; border: 0;
                   border-radius: 18px; padding: 8px 18px; font-size: 14px; font-weight: bold; }
QPushButton#chip:checked { background: white; color: #0F2A4A; }
QPushButton#quit { background: rgba(255,255,255,0.14); color: white;
                   border: 1px solid rgba(255,255,255,0.45); border-radius: 8px;
                   padding: 8px 18px; font-weight: bold; }
QPushButton#quit:disabled { color: rgba(255,255,255,0.4); border-color: rgba(255,255,255,0.2); }

/* ---------- status banner ---------- */
QLabel#bannerState { color: white; font-size: 30px; font-weight: bold; }
QLabel#bannerSub { color: white; font-size: 16px; }
QLabel#bannerCaption { color: white; font-size: 15px; font-weight: bold; }
QLabel#bannerLeft { color: white; background: rgba(255,255,255,0.22); border-radius: 12px;
                    padding: 6px 18px; font-size: 26px; font-weight: bold; }

/* ---------- cards ---------- */
QFrame#card { background: white; border-radius: 14px; }
QLabel#badge { background: #1D6FE8; color: white; border-radius: 13px; font-size: 13px; font-weight: bold; }
QLabel#stepTitle { font-size: 16px; font-weight: bold; }
QLabel#stepStatus { color: #16A34A; font-size: 13px; font-weight: bold; }
QLabel#caption { color: #6B7280; font-size: 12px; font-weight: bold; }
QLabel#hint { color: #6B7280; font-size: 13px; }
QLabel#tag { background: #E0ECFF; color: #1D4ED8; border-radius: 12px; padding: 4px 12px;
             font-size: 13px; font-weight: bold; }
QLabel#nowTemp { color: #D97706; font-size: 38px; font-weight: bold; }

QLineEdit { border: 1.5px solid #D5DBE5; border-radius: 10px; padding: 8px 12px;
            background: #F8FAFC; font-size: 18px; font-weight: bold; }
QLineEdit:disabled { background: #EEF1F5; color: #8A93A3; }
QLineEdit#scan { border: 2px dashed #9FB4DA; background: #F3F7FF; font-size: 16px; }
QLineEdit#scan:disabled { border-color: #D5DBE5; background: #EEF1F5; }

QComboBox { border: 1.5px solid #D5DBE5; border-radius: 10px; padding: 8px 12px;
            background: #F8FAFC; font-size: 16px; font-weight: bold; min-height: 24px; }
QComboBox:disabled { background: #EEF1F5; color: #8A93A3; }
QComboBox QAbstractItemView { font-size: 16px; }

QTableWidget { background: white; border: 0; gridline-color: #E2E6EC; font-size: 14px; font-weight: bold; }
QHeaderView::section { background: white; color: #6B7280; border: 0; border-bottom: 1px solid #E2E6EC;
                       font-size: 11px; font-weight: bold; padding: 4px; }

QPushButton#dismiss { background: transparent; color: #6B7280; border: 0; font-size: 13px;
                      text-decoration: underline; }
"""


def button_style(color):
    """Big action button (START / RETRY ...). Written on the widget itself, so the
    :disabled colour has to be repeated here."""
    return (f"QPushButton {{ background: {color}; color: white; border: 0; border-radius: 14px;"
            f" font-size: 24px; font-weight: bold; }}"
            f"QPushButton:disabled {{ background: #C7CDD6; color: white; }}")
