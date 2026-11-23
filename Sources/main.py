import configparser
import os
import sys
import traceback
from datetime import datetime

from PyQt6.QtCore import QDir, QLockFile
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow,
                             QMessageBox, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from novus import find_datalog_port
from operation_config import OperationTable
from oven_panel import OvenPanel, STATE_INFO
from ui_style import APP_STYLE


def fatal(message):
    QMessageBox.critical(None, "Close Program", message)
    sys.exit(1)


def install_excepthook(log_dir):
    """An error inside a button / timer would close the whole program without a word.
    Write it to Log\\error.log instead and keep running."""
    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        print(text)
        try:
            with open(os.path.join(log_dir, "error.log"), "a", encoding="utf-8") as f:
                f.write(f"--- {datetime.now():%Y-%m-%d %H:%M:%S}\n{text}\n")
        except OSError:
            pass
    sys.excepthook = hook


class MainAppWindow(QMainWindow):
    CONFIG_PATH = r"C:\Projects\novus_Temp_log\Properties\Config.ini"

    def __init__(self):
        super().__init__()
        self.allow_close = False
        self.MC = os.environ.get("COMPUTERNAME")
        print(self.MC)
        self.setWindowTitle("Oven Auto-Record")

        # ---------------- Config.ini
        config = configparser.ConfigParser()
        try:
            if not config.read(self.CONFIG_PATH):
                fatal(f"Config.ini not found:\n{self.CONFIG_PATH}")
            log_path = config["DEFAULT"].get("LogPath", "")
            tick_seconds = config["DEFAULT"].getint("tick_speed", 10)
        except Exception as e:
            fatal(f"{e}\nPlease check config.ini")
        if not log_path:
            fatal("LogPath is missing in Config.ini [DEFAULT]")
        os.makedirs(log_path, exist_ok=True)
        install_excepthook(log_path)

        if self.MC not in config:
            fatal(f"Computer name '{self.MC}' not found in Config.ini\nPlease check config.ini")
        if "Operation Config" in config:
            op_table = OperationTable(config["Operation Config"])
        if "Operation Config" not in config or op_table.is_empty:
            fatal("No bake setting found in Config.ini [Operation Config]\n"
                  "Each line must look like:   120-3600 = OB240,TP180")

        # ---------------- datalogs -> ovens
        datalogs = find_datalog_port()
        if not datalogs:
            fatal("Datalog COMPORT not found\nPlease check USB cable from Data logger to PC")
        ovens, skipped = {}, []
        for port, mac in datalogs.items():
            oven_id = config[self.MC].get(mac.replace(":", "-"), "").strip().upper()
            if not oven_id:
                skipped.append(f"{mac} ({port})")
            elif oven_id in ovens:
                skipped.append(f"{mac} ({port}) — {oven_id} is already used by {ovens[oven_id]}")
            else:
                ovens[oven_id] = port
        if not ovens:
            fatal(f"No datalog on this PC is listed in Config.ini [{self.MC}]\nPlease check config.ini")

        # ---------------- window
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("header")
        header.setFixedHeight(58)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 0, 20, 0)
        hl.setSpacing(10)
        title = QLabel("🔥 Oven Auto-Record")
        title.setObjectName("appTitle")
        hl.addWidget(title)
        hl.addSpacing(20)
        self.chip_box = QHBoxLayout()
        self.chip_box.setSpacing(8)
        hl.addLayout(self.chip_box)
        hl.addStretch(1)
        pc = QLabel(f"🖥 {self.MC}")
        pc.setObjectName("pcName")
        hl.addWidget(pc)
        self.btn_quit = QPushButton("🚪 Quit")
        self.btn_quit.setObjectName("quit")
        self.btn_quit.clicked.connect(self.on_quit)
        hl.addWidget(self.btn_quit)
        layout.addWidget(header)

        self.stack = QStackedWidget()
        body = QVBoxLayout()
        body.setContentsMargins(20, 14, 20, 14)
        body.addWidget(self.stack)
        layout.addLayout(body, 1)

        self.panels, self.chips = [], []
        self.chip_group = QButtonGroup(self)
        for index, (oven_id, port) in enumerate(sorted(ovens.items())):
            panel = OvenPanel(oven_id, port, op_table, log_path, tick_seconds, self.MC, self.serial_in_use)
            panel.status_changed.connect(self.refresh_chips)
            self.stack.addWidget(panel)
            self.panels.append(panel)

            chip = QPushButton()
            chip.setObjectName("chip")
            chip.setCheckable(True)
            chip.clicked.connect(lambda _checked=False, i=index: self.stack.setCurrentIndex(i))
            self.chip_group.addButton(chip)
            self.chip_box.addWidget(chip)
            self.chips.append(chip)
        self.chips[0].setChecked(True)
        self.refresh_chips()

        if skipped:
            QMessageBox.warning(self, "Datalog ignored",
                                f"These datalogs are not used (check Config.ini [{self.MC}]):\n\n"
                                + "\n".join(skipped))

    # ------------------------------------------------------------------ helpers
    def serial_in_use(self, serial, requester):
        """Name of another oven that already holds this serial, or None."""
        for panel in self.panels:
            if panel is not requester and panel.has_serial(serial):
                return panel.oven_id
        return None

    def refresh_chips(self):
        for panel, chip in zip(self.panels, self.chips):
            icon, title, _color = STATE_INFO[panel.state]
            left = f" · {panel.time_left}" if panel.state == "baking" else ""
            chip.setText(f"{icon} {panel.oven_id}  {title}{left}")
        self.btn_quit.setEnabled(not any(p.is_busy() for p in self.panels))

    def on_quit(self):
        self.allow_close = True
        self.close()

    def closeEvent(self, event):
        if self.allow_close:
            print("Close Software")
            event.accept()
        else:
            event.ignore()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(APP_STYLE)

    # only one copy may run: two copies would fight for the same COM ports
    lock = QLockFile(os.path.join(QDir.tempPath(), "novus_temp_log.lock"))
    lock.setStaleLockTime(0)      # a lock is only stale when its program is gone
    if not lock.tryLock(100):
        QMessageBox.critical(None, "Already running",
                             "Oven Auto-Record is already running on this PC.\n"
                             "Look for the open window (all ovens are in the same window).")
        sys.exit(1)

    main_window = MainAppWindow()
    main_window.showFullScreen()
    sys.exit(app.exec())
