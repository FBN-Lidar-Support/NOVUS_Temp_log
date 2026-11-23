"""One oven = one panel: bake setting, serial numbers, live graph, saving to FITs.

Everything that belongs to a single oven lives here, so the main window can hold
any number of panels (one per datalog) and every oven runs on its own.
"""
import pandas as pd
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFrame, QGridLayout,
                             QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                             QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                             QVBoxLayout, QWidget)
from matplotlib.figure import Figure
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as Canvas

import plotting
from fitsdll import fn_Log, fn_Query
from novus import LogboxReadError, STATUS_OK, read_temp
from operation_config import SettingSelector, format_duration, format_target
from oven_run import OvenRun
from recorder import LiveLog, record_results
from ui_style import button_style

ENGINEER = "EXT:7763 Atthaphanp"

# state: (icon, title, banner colour)
STATE_INFO = {
    "idle":     ("🟢", "READY",       "#16A34A"),
    "warming":  ("🔥", "WARMING UP",  "#F59E0B"),
    "baking":   ("♨️", "BAKING",      "#D97706"),
    "nosignal": ("⚠️", "NO SIGNAL",   "#DC2626"),
    "saving":   ("💾", "SAVING",      "#2563EB"),
    "done":     ("✅", "DONE",        "#0F766E"),
    "error":    ("❌", "FITs ERROR",  "#DC2626"),
}

# state: (big button text, enabled, colour)   (idle: enabled is decided by refresh())
BUTTONS = {
    "idle":     ("▶  START", False, "#16A34A"),
    "warming":  ("⏳  BAKING...", False, "#16A34A"),
    "baking":   ("⏳  BAKING...", False, "#16A34A"),
    "nosignal": ("⏳  BAKING...", False, "#16A34A"),
    "saving":   ("💾  SAVING...", False, "#16A34A"),
    "done":     ("✔  UNITS REMOVED — NEW BATCH", True, "#16A34A"),
    "error":    ("🔁  RETRY SAVE TO FITs", True, "#2563EB"),
}

HINTS = {
    "warming": "Baking in progress — settings are locked. Keep this program open.",
    "baking": "Baking in progress — settings are locked. Keep this program open.",
    "nosignal": "Datalog not answering. The time keeps counting — check the USB cable.",
    "saving": "Saving the result to FITs — please wait.",
    "done": "Take the units out of the oven, then press the green button.",
    "error": f"Check the FITs connection and press RETRY. If it keeps failing call {ENGINEER}.",
}

REMOVE_COLUMN = 5


class MplCanvas(Canvas):
    def __init__(self):
        self.fig = Figure()
        self.ax = self.fig.add_subplot(111)
        super().__init__(self.fig)
        self.updateGeometry()

    def save_image(self, filepath):
        self.figure.savefig(filepath, dpi=150, bbox_inches="tight")


class OvenPanel(QWidget):
    status_changed = pyqtSignal()

    def __init__(self, oven_id, comport, op_table, log_path, tick_seconds, machine,
                 serial_in_use, parent=None):
        super().__init__(parent)
        self.oven_id = oven_id
        self.comport = comport
        self.op_table = op_table
        self.log_path = log_path
        self.tick_ms = int(tick_seconds * 1000)
        self.machine = machine
        self.serial_in_use = serial_in_use   # function(serial, this_panel) -> oven using it, or None

        self.state = "idle"
        self.rows = []          # [{"serial", "part", "product", "opn", "jig"}]
        self.run = None         # OvenRun of the current bake
        self.live = None        # LiveLog checkpoint file
        self.line = None
        self.span = None
        self.fail_count = 0
        self.time_left = "--"

        self._build()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.line = plotting.setup_axes(self.canvas.ax, self.oven_id)
        self.canvas.draw_idle()
        self.set_state("idle")

    # ------------------------------------------------------------------ layout
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        # status banner
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(26, 10, 26, 10)
        bl.setSpacing(16)
        self.lbl_state = QLabel()
        self.lbl_state.setObjectName("bannerState")
        self.lbl_sub = QLabel()
        self.lbl_sub.setObjectName("bannerSub")
        self.lbl_sub.setWordWrap(True)
        caption = QLabel("⏱ Time left")
        caption.setObjectName("bannerCaption")
        self.lbl_left = QLabel("--")
        self.lbl_left.setObjectName("bannerLeft")
        bl.addWidget(self.lbl_state)
        bl.addWidget(self.lbl_sub, 1)
        bl.addWidget(caption)
        bl.addWidget(self.lbl_left)
        root.addWidget(self.banner)

        body = QHBoxLayout()
        body.setSpacing(14)
        root.addLayout(body, 1)

        # ---- left column: steps 1-3 + button
        left = QWidget()
        left.setFixedWidth(450)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(10)
        body.addWidget(left)

        card1, lay1, self.lbl_en_ok = self._card(1, "👤 Employee ID (EN)")
        self.en = QLineEdit()
        self.en.setMaxLength(6)
        self.en.setPlaceholderText("6 digits")
        self.en.textChanged.connect(self.on_en_changed)
        lay1.addWidget(self.en)
        ll.addWidget(card1)

        card2, lay2, _ = self._card(2, "🌡️ Bake setting")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        cap_t = QLabel("🌡️ Temperature")
        cap_t.setObjectName("caption")
        cap_d = QLabel("⏱ Time")
        cap_d.setObjectName("caption")
        self.cb_target = QComboBox()
        self.cb_duration = QComboBox()
        grid.addWidget(cap_t, 0, 0)
        grid.addWidget(cap_d, 0, 1)
        grid.addWidget(self.cb_target, 1, 0)
        grid.addWidget(self.cb_duration, 1, 1)
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(1, 3)
        lay2.addLayout(grid)
        ll.addWidget(card2)
        self.settings = SettingSelector(self.op_table, self.cb_target, self.cb_duration)
        self.settings.fill()
        self.cb_target.currentIndexChanged.connect(self.on_target_changed)
        self.cb_duration.currentIndexChanged.connect(self.refresh)

        card3, lay3, self.lbl_count = self._card(3, "📦 Serial numbers")
        self.scan = QLineEdit()
        self.scan.setObjectName("scan")
        self.scan.setPlaceholderText("▮▯▮▮  Scan serial here, then press Enter")
        self.scan.returnPressed.connect(self.on_scan)
        self.lbl_msg = QLabel("")
        self.lbl_msg.setWordWrap(True)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Serial", "Part", "Model", "Operation", "Jig", ""])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.cellClicked.connect(self.on_cell_clicked)
        lay3.addWidget(self.scan)
        lay3.addWidget(self.lbl_msg)
        lay3.addWidget(self.table, 1)
        ll.addWidget(card3, 1)

        self.btn_action = QPushButton()
        self.btn_action.setMinimumHeight(64)
        self.btn_action.clicked.connect(self.on_action)
        ll.addWidget(self.btn_action)
        self.btn_dismiss = QPushButton("Dismiss (the temperature data stays in the LIVE csv file)")
        self.btn_dismiss.setObjectName("dismiss")
        self.btn_dismiss.clicked.connect(self.on_dismiss)
        ll.addWidget(self.btn_dismiss)
        self.lbl_hint = QLabel()
        self.lbl_hint.setObjectName("hint")
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ll.addWidget(self.lbl_hint)

        # ---- right column: graph
        gcard = QFrame()
        gcard.setObjectName("card")
        gl = QVBoxLayout(gcard)
        gl.setContentsMargins(16, 12, 16, 12)
        head = QHBoxLayout()
        title = QLabel("📈 Oven temperature")
        title.setObjectName("stepTitle")
        self.tag_target = QLabel("")
        self.tag_target.setObjectName("tag")
        self.tag_hold = QLabel("")
        self.tag_hold.setObjectName("tag")
        self.lbl_now = QLabel("-- °C")
        self.lbl_now.setObjectName("nowTemp")
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.tag_target)
        head.addWidget(self.tag_hold)
        head.addSpacing(10)
        head.addWidget(self.lbl_now)
        self.canvas = MplCanvas()
        gl.addLayout(head)
        gl.addWidget(self.canvas, 1)
        body.addWidget(gcard, 1)

    def _card(self, number, title):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(8)
        head = QHBoxLayout()
        badge = QLabel(str(number))
        badge.setObjectName("badge")
        badge.setFixedSize(26, 26)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name = QLabel(title)
        name.setObjectName("stepTitle")
        status = QLabel("")
        status.setObjectName("stepStatus")
        head.addWidget(badge)
        head.addWidget(name)
        head.addStretch(1)
        head.addWidget(status)
        lay.addLayout(head)
        return card, lay, status

    # ------------------------------------------------------------------ small helpers
    def is_busy(self):
        """True while this oven must not be closed (baking, saving or data not saved)."""
        return self.state not in ("idle", "done")

    def has_serial(self, serial):
        return any(r["serial"] == serial for r in self.rows)

    def show_msg(self, text, color):
        self.lbl_msg.setText(f'<span style="color:{color}; font-weight:bold">{text}</span>')

    def fail(self, text):
        self.show_msg(f"✖ {text}", "#DC2626")
        QApplication.beep()

    def current_setting(self):
        """(temp, seconds) of the running bake, or of the combo boxes when idle."""
        if self.run is not None and self.state != "idle":
            return self.run.temp_target, self.run.hold_seconds
        return self.settings.current()

    def problems(self):
        """What is still missing before START is allowed (empty list = ready)."""
        out = []
        if len(self.en.text().strip()) != 6:
            out.append("Step 1: type your 6-digit EN")
        if not self.rows:
            out.append("Step 3: scan at least 1 serial")
        temp, sec = self.settings.current()
        allowed = self.op_table.operations(temp, sec)
        for r in self.rows:
            if r["opn"] not in allowed:
                out.append(f'{r["serial"]} ({r["opn"]}) can not be baked at '
                           f'{format_target(temp)} / {format_duration(sec)}')
            elif r["opn"] == "IN323" and not r["jig"]:
                out.append(f'{r["serial"]}: weight jig is missing — remove it (✕) and scan again')
        return out

    @staticmethod
    def rows_to_df(rows):
        return pd.DataFrame([{
            "Serial Number": r["serial"], "Part Number": r["part"],
            "Product Model": r["product"], "Operation": r["opn"], "Sub-Serial": r["jig"],
        } for r in rows])

    # ------------------------------------------------------------------ state
    def default_sub(self, state):
        target = self.run.temp_target if self.run else "?"
        return {
            "idle": "Fill in steps 1 → 3, then press START",
            "warming": f"Waiting for the oven to reach {target} °C",
            "baking": f"Holding {target} °C",
            "nosignal": "Can not read the datalog",
            "saving": "Saving to FITs",
            "done": "Saved to FITs",
            "error": "Not saved to FITs yet",
        }[state]

    def set_state(self, state, sub=None):
        self.state = state
        icon, title, color = STATE_INFO[state]
        self.lbl_state.setText(f"{icon} {title}")
        self.lbl_sub.setText(sub if sub is not None else self.default_sub(state))
        self.banner.setStyleSheet(f"QFrame#banner {{ background: {color}; border-radius: 14px; }}")

        idle = state == "idle"
        for widget in (self.en, self.cb_target, self.cb_duration, self.scan):
            widget.setEnabled(idle)
        text, enabled, button_color = BUTTONS[state]
        self.btn_action.setText(text)
        self.btn_action.setEnabled(enabled)
        self.btn_action.setStyleSheet(button_style(button_color))
        self.btn_dismiss.setVisible(state == "error")
        if state in ("idle", "saving", "done", "error"):
            self.set_time_left("--")
        if state in HINTS:
            self.lbl_hint.setText(HINTS[state])
        self.refresh()
        self.status_changed.emit()
        if idle and self.isVisible():
            (self.scan if len(self.en.text().strip()) == 6 else self.en).setFocus()

    def set_time_left(self, text):
        self.time_left = text
        self.lbl_left.setText(text)

    def refresh(self, *_):
        """Re-draw everything that depends on EN / setting / serial list."""
        self.lbl_en_ok.setText("✔ 6 digits" if len(self.en.text().strip()) == 6 else "")
        self.lbl_count.setText(f"✔ {len(self.rows)} unit(s)" if self.rows else "")
        temp, sec = self.current_setting()
        if temp is not None and sec is not None:
            self.tag_target.setText(f"🎯 Target {format_target(temp)}")
            self.tag_hold.setText(f"⏱ Hold {format_duration(sec)}")
        if self.state == "idle":
            problems = self.problems()
            self.btn_action.setEnabled(not problems)
            self.lbl_hint.setText(f"👉 {problems[0]}" if problems else "✔ Everything is ready — press START")

    # ------------------------------------------------------------------ inputs
    def on_en_changed(self, *_):
        self.refresh()
        if self.state == "idle" and len(self.en.text().strip()) == 6:
            self.scan.setFocus()

    def on_target_changed(self, *_):
        self.cb_duration.blockSignals(True)   # the time list is rebuilt: refresh only once
        self.settings.on_target_changed()
        self.cb_duration.blockSignals(False)
        self.refresh()

    def on_scan(self):
        serial = self.scan.text().strip()
        self.scan.clear()
        if serial and self.state == "idle":
            self.add_serial(serial)
            self.refresh()

    def add_serial(self, serial):
        if self.has_serial(serial):
            return self.fail(f"{serial} is already in this list")
        other = self.serial_in_use(serial, self)
        if other:
            return self.fail(f"{serial} is already in {other}")
        try:
            result = fn_Query("*", "*", serial, "#NEXT_OPN,#SHIPDATE,#Part_No,#product")
        except Exception as e:
            return self.fail(f"Can not query FITs: {e}")
        if not result:
            return self.fail("Can not query FITs — check the network / FITs connection")
        query = [q.strip() for q in str(result).split(",")]
        if len(query) < 4 or all(q in ("", "None") for q in query):
            return self.fail(f"{serial} not found in FITs")
        next_opn, shipdate, part_no, product = query[:4]
        if shipdate not in ("", "-"):
            return self.fail(f"{serial} was already shipped on {shipdate}")

        temp, sec = self.settings.current()
        if next_opn not in self.op_table.operations(temp, sec):
            valid = ", ".join(f"{format_target(t)} / {format_duration(s)}"
                              for t, s in self.op_table.settings_for(next_opn))
            hint = f" — set: {valid}" if valid else f" — {next_opn} is not in Config.ini"
            return self.fail(f"{serial} ({next_opn}) can not be baked at "
                             f"{format_target(temp)} / {format_duration(sec)}{hint}")

        jig = ""
        if next_opn == "IN323":
            jig, ok = QInputDialog.getText(self, "Scan weight jig",
                                           f"{serial}\nPlease scan the weight jig serial:")
            jig = jig.strip()
            if not ok or not jig:
                return self.fail(f"{serial} was not added — weight jig not scanned")

        self.rows.append({"serial": serial, "part": part_no, "product": product,
                          "opn": next_opn, "jig": jig})
        self.render_table()
        self.show_msg(f"✔ {serial} added ({next_opn})", "#16A34A")

    def render_table(self):
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            values = (r["serial"], r["part"], r["product"], r["opn"], r["jig"] or "—", "✕")
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col == REMOVE_COLUMN:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(i, col, item)

    def on_cell_clicked(self, row, col):
        if col == REMOVE_COLUMN and self.state == "idle" and 0 <= row < len(self.rows):
            removed = self.rows.pop(row)
            self.render_table()
            self.show_msg(f"{removed['serial']} removed", "#6B7280")
            self.refresh()

    # ------------------------------------------------------------------ run
    def on_action(self):
        if self.state == "idle":
            self.start()
        elif self.state == "done":
            self.reset_to_idle()
        elif self.state == "error":
            self.begin_saving()

    def start(self):
        if self.problems():
            self.refresh()
            return
        temp, sec = self.settings.current()
        self.run = OvenRun(temp, sec)
        self.live = LiveLog(self.log_path, self.oven_id)
        self.live.start()
        self.fail_count = 0
        self.line = plotting.setup_axes(self.canvas.ax, self.oven_id, temp, sec)
        self.span = None
        self.canvas.draw_idle()
        self.lbl_now.setText("-- °C")
        self.lbl_msg.setText("")
        self.set_state("warming")
        self.timer.start(self.tick_ms)
        QTimer.singleShot(0, self.tick)    # first reading right away

    def tick(self):
        if self.run is None or self.state not in ("warming", "baking", "nosignal"):
            return
        try:
            now, status, temp = read_temp(self.comport, 1)
        except LogboxReadError as e:
            return self.read_failed(str(e))
        if status != STATUS_OK:
            # 2=Underflow, 3=Overflow, 4=Cold joint error, 5=Open sensor
            return self.read_failed(f"channel status = {status} (5 = sensor wire disconnected)")

        self.fail_count = 0
        state = self.run.add_reading(now, temp)
        self.live.append(now, temp, state)
        wanted = "baking" if self.run.triggered else "warming"
        if self.state != wanted:
            self.set_state(wanted)

        self.span = plotting.update_axes(self.canvas.ax, self.line, self.run, self.span)
        self.canvas.draw_idle()
        self.lbl_now.setText(f"{temp:.1f} °C")

        minutes = self.run.minutes_left(now)
        if minutes is not None:
            self.set_time_left(f"{minutes} mins" if minutes > 1 else "< 1 min")
        self.status_changed.emit()

        if self.run.is_finished(now):
            self.timer.stop()
            self.begin_saving()

    def read_failed(self, reason):
        self.fail_count += 1
        print(f"[{self.oven_id}] read failed ({self.fail_count}): {reason}")
        self.set_state("nosignal", f"{reason}  (failed {self.fail_count} times)")

    # ------------------------------------------------------------------ saving
    def begin_saving(self):
        self.set_state("saving")
        QTimer.singleShot(150, self.save_results)     # let the banner repaint first

    def save_results(self):
        try:
            failures = record_results(
                log_path=self.log_path, run=self.run, oven_id=self.oven_id,
                employee_id=self.en.text().strip(), machine=self.machine,
                table_df=self.rows_to_df(self.rows), save_image=self.canvas.save_image,
                log_fn=fn_Log)
        except Exception as e:
            self.set_state("error", f"Can not write the result files: {e}")
            return
        if failures:
            failed = {serial for serial, _ in failures}
            self.rows = [r for r in self.rows if r["serial"] in failed]
            self.render_table()
            detail = "; ".join(f"{serial}: {message}" for serial, message in failures)
            self.set_state("error", f"{len(failures)} serial(s) NOT saved — {detail}")
            return
        if self.live:
            self.live.remove()
        self.set_state("done")

    def on_dismiss(self):
        answer = QMessageBox.question(
            self, "Dismiss",
            "These serials were NOT saved to FITs.\n"
            "Dismiss anyway? (the temperature data stays in the LIVE csv file)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            self.reset_to_idle()

    def reset_to_idle(self):
        self.rows = []
        self.render_table()
        self.run = None
        self.live = None
        self.fail_count = 0
        self.lbl_msg.setText("")
        self.lbl_now.setText("-- °C")
        self.set_state("idle")
