"""Bake settings from the [Operation Config] section of Config.ini.

Each line of the section is
    <temp °C>-<seconds> = <operation>,<operation>,...
for example
    120-3600 = OB240,TP180

Optional line (what is selected when the program starts):
    default = 120-3600

No GUI code in here. SettingSelector only calls the usual QComboBox methods
(clear / addItem / findData / currentData / setCurrentIndex), so it can be
tested without PyQt.
"""
import re

_KEY = re.compile(r"^(\d+)-(\d+)$")


def format_target(temp):
    return f"{temp} °C"


def format_duration(seconds):
    if seconds >= 3600 and seconds % 3600 == 0:
        n = seconds // 3600
        return f"{n} Hour{'s' if n > 1 else ''} ({seconds} sec)"
    if seconds >= 60 and seconds % 60 == 0:
        n = seconds // 60
        return f"{n} Min{'s' if n > 1 else ''} ({seconds} sec)"
    return f"{seconds} sec"


class OperationTable:
    """(temp, seconds) -> list of operations that may be baked with that setting."""

    def __init__(self, section):
        self._ops = {}
        # section.items() also returns the keys inherited from [DEFAULT]
        # (LogPath, tick_speed ...). Only "<number>-<number>" keys are settings.
        for key, raw in section.items():
            match = _KEY.match(key.strip())
            if not match:
                continue
            operations = [o.strip() for o in raw.split(",") if o.strip()]
            if operations:
                self._ops[(int(match.group(1)), int(match.group(2)))] = operations

        self._default = None
        match = _KEY.match(str(section.get("default", "")).strip())
        if match:
            wanted = (int(match.group(1)), int(match.group(2)))
            if wanted in self._ops:
                self._default = wanted
            else:
                print(f"Config.ini: default = {wanted[0]}-{wanted[1]} is not in [Operation Config], ignored")

    @property
    def is_empty(self):
        return not self._ops

    def targets(self):
        """Temperatures, highest first."""
        return sorted({t for t, _ in self._ops}, reverse=True)

    def durations(self, temp):
        """Hold times (sec) that exist for this temperature, longest first."""
        return sorted((s for t, s in self._ops if t == temp), reverse=True)

    def operations(self, temp, seconds):
        return list(self._ops.get((temp, seconds), []))

    def settings_for(self, operation):
        """(temp, seconds) pairs this operation may be baked with, highest first."""
        return sorted((k for k, ops in self._ops.items() if operation in ops), reverse=True)

    def default_setting(self):
        if self._default:
            return self._default
        temp = self.targets()[0]
        return temp, self.durations(temp)[0]


class SettingSelector:
    """Keeps the Target and Duration combo boxes in step with the config.

    Duration only lists the hold times that exist for the selected Target,
    so a setting that is not in Config.ini can not be chosen.
    """

    def __init__(self, table, target_combo, duration_combo):
        self.table = table
        self.target = target_combo
        self.duration = duration_combo

    def fill(self):
        """Call once at start-up, before connecting the Target signal."""
        temp, seconds = self.table.default_setting()
        self.target.clear()
        for t in self.table.targets():
            self.target.addItem(format_target(t), t)
        self.target.setCurrentIndex(self.target.findData(temp))
        self._fill_durations(temp, seconds)

    def on_target_changed(self, *_):
        temp = self.target.currentData()
        if temp is None:
            return
        self._fill_durations(temp, self.duration.currentData())

    def current(self):
        """(temp_target, hold_seconds) as integers."""
        return self.target.currentData(), self.duration.currentData()

    def _fill_durations(self, temp, wanted):
        options = self.table.durations(temp)
        self.duration.clear()
        for s in options:
            self.duration.addItem(format_duration(s), s)
        # keep the previous hold time when the new temperature has it too
        self.duration.setCurrentIndex(self.duration.findData(wanted) if wanted in options else 0)
