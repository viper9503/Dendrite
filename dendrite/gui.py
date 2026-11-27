"""Qt control panel (PySide6, or PyQt6 if that is what is installed)."""

import signal
import sys
from concurrent.futures import ThreadPoolExecutor

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    Signal = QtCore.Signal
except ImportError:
    from PyQt6 import QtCore, QtGui, QtWidgets
    Signal = QtCore.pyqtSignal

from .devices import blackshark as bs
from . import config, sound
from .devices import nommo as nm
from .hidraw import DeviceNotFound

Qt = QtCore.Qt
LOW_BATTERY = 15


class Worker(QtCore.QObject):
    """Runs device and PipeWire calls off the UI thread, one at a time."""

    _finished = Signal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._finished.connect(self._deliver)

    def submit(self, func, on_done=None, on_error=None):
        def job():
            try:
                result = func()
            except Exception as exc:  # shown to the user by on_error
                callback, payload = on_error, exc
            else:
                callback, payload = on_done, result
            try:
                self._finished.emit(callback, payload)
            except RuntimeError:  # window already closed
                pass
        self._pool.submit(job)

    def _deliver(self, callback, payload):
        if callback is not None:
            callback(payload)

    def shutdown(self):
        self._pool.shutdown(wait=False, cancel_futures=True)


def _freq_label(freq):
    return "%gk" % (freq / 1000) if freq >= 1000 else str(freq)


def _debounce(parent, callback, msec=400):
    timer = QtCore.QTimer(parent)
    timer.setSingleShot(True)
    timer.setInterval(msec)
    timer.timeout.connect(lambda: callback())
    return timer


class BandSliders(QtWidgets.QWidget):
    """A row of vertical gain sliders. 'edited' fires after user changes."""

    edited = Signal()

    def __init__(self, freqs, limit, parent=None):
        super().__init__(parent)
        self._loading = False
        self._sliders = []
        self._labels = []
        grid = QtWidgets.QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        for column, freq in enumerate(freqs):
            value = QtWidgets.QLabel("0")
            value.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            slider = QtWidgets.QSlider(Qt.Orientation.Vertical)
            slider.setRange(-limit, limit)
            slider.setPageStep(1)
            slider.setTickPosition(
                QtWidgets.QSlider.TickPosition.TicksBothSides)
            slider.setTickInterval(limit // 2)
            slider.setMinimumHeight(140)
            slider.valueChanged.connect(self._on_value)
            name = QtWidgets.QLabel(_freq_label(freq))
            name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            grid.addWidget(value, 0, column)
            grid.addWidget(slider, 1, column, Qt.AlignmentFlag.AlignHCenter)
            grid.addWidget(name, 2, column)
            self._sliders.append(slider)
            self._labels.append(value)
        self._timer = _debounce(self, self.edited.emit)

    def _on_value(self, _value):
        for slider, label in zip(self._sliders, self._labels):
            label.setText("%+d" % slider.value() if slider.value() else "0")
        if not self._loading:
            self._timer.start()

    def values(self):
        return [slider.value() for slider in self._sliders]

    def set_values(self, values):
        if self._timer.isActive():
            return  # the user is mid-edit; do not overwrite their change
        self._loading = True
        try:
            for slider, value in zip(self._sliders, values):
                slider.setValue(int(round(value)))
        finally:
            self._loading = False


class ColorButton(QtWidgets.QPushButton):
    picked = Signal()

    def __init__(self, rgb, parent=None):
        super().__init__(parent)
        self.setFixedSize(56, 28)
        self.rgb = tuple(rgb)
        self._paint()
        self.clicked.connect(lambda *_: self._choose())

    def _paint(self):
        self.setStyleSheet(
            "background-color: #%02x%02x%02x; border: 1px solid #555;"
            % self.rgb)

    def _choose(self):
        color = QtWidgets.QColorDialog.getColor(
            QtGui.QColor(*self.rgb), self, "Pick a colour")
        if color.isValid():
            self.rgb = (color.red(), color.green(), color.blue())
            self._paint()
            self.picked.emit()


class HeadsetTab(QtWidgets.QWidget):
    battery_changed = Signal(object, object)  # percent or None, charging

    def __init__(self, worker, notify, parent=None):
        super().__init__(parent)
        self.worker = worker
        self.notify = notify
        self._loading = False
        self._online = False

        layout = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        self.state_label = QtWidgets.QLabel("Looking for the headset...")
        self.battery_bar = QtWidgets.QProgressBar()
        self.battery_bar.setRange(0, 100)
        self.battery_bar.setFixedWidth(160)
        refresh = QtWidgets.QPushButton("Refresh")
        refresh.clicked.connect(lambda *_: self.refresh())
        top.addWidget(self.state_label, 1)
        top.addWidget(self.battery_bar)
        top.addWidget(refresh)
        layout.addLayout(top)

        self.controls = QtWidgets.QWidget()
        self.controls.setEnabled(False)
        body = QtWidgets.QVBoxLayout(self.controls)
        body.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.controls)

        eq_box = QtWidgets.QGroupBox("Equalizer (stored on the headset)")
        eq_layout = QtWidgets.QVBoxLayout(eq_box)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Preset"))
        self.preset = QtWidgets.QComboBox()
        for name in bs.EQ_PRESETS:
            self.preset.addItem(name.capitalize(), name)
        self.preset.currentIndexChanged.connect(self._preset_changed)
        row.addWidget(self.preset)
        row.addWidget(QtWidgets.QLabel(
            "Moving a slider switches to Custom."), 1)
        eq_layout.addLayout(row)
        self.bands = BandSliders(bs.EQ_BAND_HZ, bs.EQ_DB_MAX)
        self.bands.edited.connect(self._bands_edited)
        eq_layout.addWidget(self.bands)
        body.addWidget(eq_box)

        mic_box = QtWidgets.QGroupBox("Microphone")
        mic = QtWidgets.QGridLayout(mic_box)
        self.sidetone_on = QtWidgets.QCheckBox("Sidetone (hear your own voice)")
        self.sidetone_on.toggled.connect(self._sidetone_toggled)
        self.sidetone = QtWidgets.QSlider(Qt.Orientation.Horizontal)
        self.sidetone.setRange(0, bs.SIDETONE_MAX)
        self.sidetone.setPageStep(1)
        self.sidetone.valueChanged.connect(self._sidetone_moved)
        self.sidetone_value = QtWidgets.QLabel("0")
        self._sidetone_timer = _debounce(self, self._sidetone_commit)
        self.noise = QtWidgets.QCheckBox("Microphone noise reduction")
        self.noise.toggled.connect(self._noise_toggled)
        mic.addWidget(self.sidetone_on, 0, 0)
        mic.addWidget(self.sidetone, 0, 1)
        mic.addWidget(self.sidetone_value, 0, 2)
        mic.addWidget(self.noise, 1, 0)
        mic.setColumnStretch(1, 1)
        body.addWidget(mic_box)

        power_box = QtWidgets.QGroupBox("Power and notifications")
        power = QtWidgets.QHBoxLayout(power_box)
        self.auto_off = QtWidgets.QCheckBox("Turn off when idle for")
        self.auto_off.toggled.connect(self._auto_off_changed)
        self.minutes = QtWidgets.QSpinBox()
        self.minutes.setRange(1, 240)
        self.minutes.setSuffix(" min")
        self.minutes.valueChanged.connect(self._auto_off_changed)
        self._auto_off_timer = _debounce(self, self._auto_off_commit, 700)
        self.dnd = QtWidgets.QCheckBox("Do not disturb")
        self.dnd.toggled.connect(self._dnd_toggled)
        power.addWidget(self.auto_off)
        power.addWidget(self.minutes)
        power.addStretch(1)
        power.addWidget(self.dnd)
        body.addWidget(power_box)
        layout.addStretch(1)

    # -- plumbing -----------------------------------------------------------
    def _call(self, func, done=None):
        def job():
            with bs.BlackShark.open() as headset:
                return func(headset)
        self.worker.submit(job, done, self._failed)

    def _failed(self, exc):
        if isinstance(exc, DeviceNotFound):
            self._set_offline("Headset dongle or cable not connected.")
        elif isinstance(exc, bs.NotLinked):
            self._set_offline("Dongle connected - headset is off or out of "
                              "range.")
        else:
            self.notify("Headset: %s" % exc)

    def _set_offline(self, text):
        self._online = False
        self.controls.setEnabled(False)
        self.state_label.setText(text)
        self.battery_bar.setValue(0)
        self.battery_changed.emit(None, False)

    def refresh(self):
        self._call(lambda headset: headset.snapshot(), self._show)

    def poll(self):
        def read(headset):
            level = headset.battery()
            charging = False
            if level is not None:
                try:
                    charging = headset.charging()
                except bs.ProtocolError:
                    pass
            return level, charging
        self._call(read, self._polled)

    def _polled(self, result):
        level, charging = result
        if level is None:
            self._set_offline("Dongle connected - headset is off or out of "
                              "range.")
        elif not self._online:
            self.refresh()
        else:
            self._show_battery(level, charging)

    def _show_battery(self, level, charging):
        text = "Battery %d%%" % level
        if charging:
            text += " - charging"
        self.state_label.setText(text)
        self.battery_bar.setValue(level)
        self.battery_changed.emit(level, bool(charging))

    def _show(self, state):
        if not state.get("online"):
            self._set_offline("Dongle connected - headset is off or out of "
                              "range.")
            return
        self._online = True
        self.controls.setEnabled(True)
        self._loading = True
        try:
            index = self.preset.findData(state.get("eq_preset"))
            if index >= 0:
                self.preset.setCurrentIndex(index)
            if state.get("eq_bands") is not None:
                self.bands.set_values(state["eq_bands"])
            self.sidetone_on.setChecked(bool(state.get("sidetone_enabled")))
            self.sidetone.setValue(state.get("sidetone") or 0)
            self.sidetone.setEnabled(self.sidetone_on.isChecked())
            self.noise.setChecked(bool(state.get("mic_noise_reduction")))
            self.dnd.setChecked(bool(state.get("dnd")))
            self.auto_off.setChecked(bool(state.get("auto_off_enabled")))
            if state.get("auto_off_seconds"):
                self.minutes.setValue(
                    max(1, round(state["auto_off_seconds"] / 60)))
            self.minutes.setEnabled(self.auto_off.isChecked())
        finally:
            self._loading = False
        self._show_battery(state["battery"], state.get("charging"))

    # -- handlers -----------------------------------------------------------
    def _preset_changed(self, _index):
        if self._loading:
            return
        name = self.preset.currentData()

        def apply(headset):
            headset.set_eq_preset(name)
            return headset.eq_bands()
        self._call(apply, self.bands.set_values)

    def _bands_edited(self):
        values = self.bands.values()

        def done(_result):
            self._loading = True
            self.preset.setCurrentIndex(self.preset.findData("custom"))
            self._loading = False
        self._call(lambda headset: headset.set_eq_bands(values), done)

    def _sidetone_toggled(self, enabled):
        self.sidetone.setEnabled(enabled)
        if not self._loading:
            self._call(lambda headset: headset.set_sidetone_enabled(enabled))

    def _sidetone_moved(self, value):
        self.sidetone_value.setText(str(value))
        if not self._loading:
            self._sidetone_timer.start()

    def _sidetone_commit(self):
        level = self.sidetone.value()
        self._call(lambda headset: headset.set_sidetone(level))

    def _noise_toggled(self, enabled):
        if not self._loading:
            self._call(
                lambda headset: headset.set_mic_noise_reduction(enabled))

    def _dnd_toggled(self, enabled):
        if not self._loading:
            self._call(lambda headset: headset.set_dnd(enabled))

    def _auto_off_changed(self, *_):
        self.minutes.setEnabled(self.auto_off.isChecked())
        if not self._loading:
            self._auto_off_timer.start()

    def _auto_off_commit(self):
        enabled = self.auto_off.isChecked()
        seconds = self.minutes.value() * 60

        def apply(headset):
            headset.set_auto_off_enabled(enabled)
            if enabled:
                headset.set_auto_off_seconds(seconds)
        self._call(apply)


# label, effect name, colours used, wave direction
LIGHT_MODES = (
    ("Off", "off", 0, None),
    ("Static", "static", 1, None),
    ("Breathing - one colour", "breathing", 1, None),
    ("Breathing - two colours", "breathing", 2, None),
    ("Breathing - random colours", "breathing", 0, None),
    ("Spectrum cycling", "spectrum", 0, None),
    ("Wave left", "wave", 0, "left"),
    ("Wave right", "wave", 0, "right"),
)


class NommoTab(QtWidgets.QWidget):
    def __init__(self, worker, notify, parent=None):
        super().__init__(parent)
        self.worker = worker
        self.notify = notify
        self._loading = False
        saved = config.load().get("nommo_light", {})

        layout = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        self.state_label = QtWidgets.QLabel("Looking for the speakers...")
        refresh = QtWidgets.QPushButton("Refresh")
        refresh.clicked.connect(lambda *_: self.refresh())
        top.addWidget(self.state_label, 1)
        top.addWidget(refresh)
        layout.addLayout(top)

        self.controls = QtWidgets.QWidget()
        self.controls.setEnabled(False)
        body = QtWidgets.QVBoxLayout(self.controls)
        body.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.controls)

        sound_box = QtWidgets.QGroupBox("Sound (stored on the speakers)")
        sound_row = QtWidgets.QHBoxLayout(sound_box)
        sound_row.addWidget(QtWidgets.QLabel("EQ preset"))
        self.preset = QtWidgets.QComboBox()
        for name in nm.EQ_PRESETS:
            self.preset.addItem(name.capitalize(), name)
        self.preset.currentIndexChanged.connect(self._preset_changed)
        sound_row.addWidget(self.preset)
        sound_row.addWidget(QtWidgets.QLabel(
            "For a custom curve use the Sound tab."), 1)
        body.addWidget(sound_box)

        light_box = QtWidgets.QGroupBox("Lighting")
        light = QtWidgets.QGridLayout(light_box)
        self.mode = QtWidgets.QComboBox()
        for label, _effect, _colors, _direction in LIGHT_MODES:
            self.mode.addItem(label)
        self.color1 = ColorButton(saved.get("color1", (0, 255, 0)))
        self.color2 = ColorButton(saved.get("color2", (0, 0, 255)))
        self.brightness = QtWidgets.QSlider(Qt.Orientation.Horizontal)
        self.brightness.setRange(0, 100)
        self.brightness_value = QtWidgets.QLabel("")
        self._brightness_timer = _debounce(self, self._brightness_commit)
        light.addWidget(QtWidgets.QLabel("Effect"), 0, 0)
        light.addWidget(self.mode, 0, 1)
        light.addWidget(self.color1, 0, 2)
        light.addWidget(self.color2, 0, 3)
        light.addWidget(QtWidgets.QLabel("Brightness"), 1, 0)
        light.addWidget(self.brightness, 1, 1, 1, 2)
        light.addWidget(self.brightness_value, 1, 3)
        light.setColumnStretch(1, 1)
        body.addWidget(light_box)
        layout.addStretch(1)

        self._loading = True
        self.mode.setCurrentIndex(
            min(int(saved.get("mode", 5)), len(LIGHT_MODES) - 1))
        self._loading = False
        self._sync_colors()
        self.mode.currentIndexChanged.connect(self._light_changed)
        self.color1.picked.connect(self._light_changed)
        self.color2.picked.connect(self._light_changed)
        self.brightness.valueChanged.connect(self._brightness_moved)

    def _call(self, func, done=None):
        def job():
            with nm.Nommo.open() as speakers:
                return func(speakers)
        self.worker.submit(job, done, self._failed)

    def _failed(self, exc):
        if isinstance(exc, DeviceNotFound):
            self.controls.setEnabled(False)
            self.state_label.setText("Nommo Chroma not connected.")
        else:
            self.notify("Speakers: %s" % exc)

    def refresh(self):
        self._call(lambda speakers: speakers.snapshot(), self._show)

    def _show(self, state):
        self.controls.setEnabled(True)
        self.state_label.setText(
            "Nommo Chroma - firmware %s" % (state.get("firmware") or "?"))
        self._loading = True
        try:
            index = self.preset.findData(state.get("eq_preset"))
            if index >= 0:
                self.preset.setCurrentIndex(index)
            if state.get("brightness") is not None:
                self.brightness.setValue(state["brightness"])
            # Keep the remembered variant if it matches what the device shows.
            effect = state.get("effect")
            if effect and LIGHT_MODES[self.mode.currentIndex()][1] != effect:
                for index, mode in enumerate(LIGHT_MODES):
                    if mode[1] == effect:
                        self.mode.setCurrentIndex(index)
                        break
        finally:
            self._loading = False
        self._sync_colors()

    def _sync_colors(self):
        used = LIGHT_MODES[self.mode.currentIndex()][2]
        self.color1.setVisible(used >= 1)
        self.color2.setVisible(used >= 2)

    def _preset_changed(self, _index):
        if not self._loading:
            name = self.preset.currentData()
            self._call(lambda speakers: speakers.set_eq_preset(name))

    def _light_changed(self, *_):
        self._sync_colors()
        if self._loading:
            return
        index = self.mode.currentIndex()
        _label, effect, used, direction = LIGHT_MODES[index]
        colors = [self.color1.rgb, self.color2.rgb][:used]
        config.update("nommo_light", {
            "mode": index, "color1": list(self.color1.rgb),
            "color2": list(self.color2.rgb)})
        self._call(lambda speakers: speakers.apply_effect(
            effect, colors, direction or "left"))

    def _brightness_moved(self, value):
        self.brightness_value.setText("%d%%" % value)
        if not self._loading:
            self._brightness_timer.start()

    def _brightness_commit(self):
        percent = self.brightness.value()
        self._call(lambda speakers: speakers.set_brightness(percent))


class SoundTab(QtWidgets.QWidget):
    def __init__(self, worker, notify, parent=None):
        super().__init__(parent)
        self.worker = worker
        self.notify = notify
        self.saved = config.load().get("sound", {})
        eq = self.saved.get("eq", {})
        surround = self.saved.get("surround", {})

        layout = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(
            "These run on the PC through PipeWire, like Synapse's software "
            "audio features. Each adds a new output device to pick in your "
            "volume applet.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        eq_box = QtWidgets.QGroupBox("Software equalizer and bass boost")
        eq_layout = QtWidgets.QVBoxLayout(eq_box)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Output"))
        self.eq_sink = QtWidgets.QComboBox()
        row.addWidget(self.eq_sink, 1)
        eq_layout.addLayout(row)
        self.eq_bands = BandSliders(sound.EQ_BAND_HZ, sound.EQ_DB_MAX)
        self.eq_bands.set_values(eq.get("gains", [0] * len(sound.EQ_BAND_HZ)))
        eq_layout.addWidget(self.eq_bands)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Bass boost"))
        self.bass = QtWidgets.QSlider(Qt.Orientation.Horizontal)
        self.bass.setRange(0, 12)
        self.bass_value = QtWidgets.QLabel("")
        self.bass.valueChanged.connect(
            lambda value: self.bass_value.setText("+%d dB" % value))
        self.bass.setValue(int(eq.get("bass", 0)))
        self.bass_value.setText("+%d dB" % self.bass.value())
        row.addWidget(self.bass, 1)
        row.addWidget(self.bass_value)
        eq_layout.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        self.eq_default = QtWidgets.QCheckBox("Make it the default output")
        self.eq_default.setChecked(bool(eq.get("default", True)))
        eq_apply = QtWidgets.QPushButton("Apply")
        eq_apply.clicked.connect(lambda *_: self._apply_eq())
        eq_off = QtWidgets.QPushButton("Turn off")
        eq_off.clicked.connect(lambda *_: self._run(
            sound.disable_eq, "Software equalizer is off."))
        row.addWidget(self.eq_default, 1)
        row.addWidget(eq_apply)
        row.addWidget(eq_off)
        eq_layout.addLayout(row)
        layout.addWidget(eq_box)

        sur_box = QtWidgets.QGroupBox("Virtual 7.1 surround for headphones")
        sur_layout = QtWidgets.QVBoxLayout(sur_box)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Output"))
        self.sur_sink = QtWidgets.QComboBox()
        row.addWidget(self.sur_sink, 1)
        sur_layout.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("HRIR file"))
        self.hrir = QtWidgets.QLineEdit(surround.get("hrir", ""))
        self.hrir.setPlaceholderText("14-channel HeSuVi .wav")
        browse = QtWidgets.QPushButton("Browse...")
        browse.clicked.connect(lambda *_: self._browse())
        row.addWidget(self.hrir, 1)
        row.addWidget(browse)
        sur_layout.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        self.sur_default = QtWidgets.QCheckBox("Make it the default output")
        self.sur_default.setChecked(bool(surround.get("default", True)))
        sur_apply = QtWidgets.QPushButton("Apply")
        sur_apply.clicked.connect(lambda *_: self._apply_surround())
        sur_off = QtWidgets.QPushButton("Turn off")
        sur_off.clicked.connect(lambda *_: self._run(
            sound.disable_surround, "Virtual surround is off."))
        row.addWidget(self.sur_default, 1)
        row.addWidget(sur_apply)
        row.addWidget(sur_off)
        sur_layout.addLayout(row)
        layout.addWidget(sur_box)
        layout.addStretch(1)

    def _run(self, func, message):
        self.worker.submit(func, lambda _result: self.notify(message),
                           lambda exc: self.notify("Sound: %s" % exc))

    def refresh(self):
        self.worker.submit(sound.list_sinks, self._fill_sinks,
                           lambda exc: self.notify("Sound: %s" % exc))

    def _fill_sinks(self, sinks):
        wanted = (
            (self.eq_sink, self.saved.get("eq", {}).get("sink"), "nommo"),
            (self.sur_sink, self.saved.get("surround", {}).get("sink"),
             "blackshark"))
        for combo, saved, keyword in wanted:
            combo.clear()
            choice = -1
            for index, (name, description) in enumerate(sinks):
                combo.addItem(description, name)
                if name == saved:
                    choice = index
                elif choice < 0 and keyword in (name + description).lower():
                    choice = index
            if choice >= 0:
                combo.setCurrentIndex(choice)

    def _remember(self):
        self.saved = {
            "eq": {"sink": self.eq_sink.currentData(),
                   "gains": self.eq_bands.values(),
                   "bass": self.bass.value(),
                   "default": self.eq_default.isChecked()},
            "surround": {"sink": self.sur_sink.currentData(),
                         "hrir": self.hrir.text().strip(),
                         "default": self.sur_default.isChecked()}}
        config.update("sound", self.saved)

    def _apply_eq(self):
        sink = self.eq_sink.currentData()
        if not sink:
            self.notify("Pick an output device first.")
            return
        gains, bass = self.eq_bands.values(), self.bass.value()
        default = self.eq_default.isChecked()
        self._remember()

        def job():
            sound.enable_eq(sink, gains, bass)
            if default:
                sound.set_default_sink(sound.EQ_SINK)
        self._run(job, "Software equalizer is on (output 'Razer EQ').")

    def _apply_surround(self):
        sink = self.sur_sink.currentData()
        path = self.hrir.text().strip()
        if not sink or not path:
            self.notify("Pick an output device and an HRIR file first.")
            return
        default = self.sur_default.isChecked()
        self._remember()

        def job():
            sound.enable_surround(sink, path)
            if default:
                sound.set_default_sink(sound.SURROUND_SINK)
        self._run(job, "Virtual surround is on (output 'Razer Virtual 7.1 "
                       "Surround').")

    def _browse(self):
        path, _filter = QtWidgets.QFileDialog.getOpenFileName(
            self, "Choose a HeSuVi impulse response", self.hrir.text(),
            "WAV files (*.wav);;All files (*)")
        if path:
            self.hrir.setText(path)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, keep_in_tray=False):
        super().__init__()
        self.setWindowTitle("dendrite")
        self.keep_in_tray = keep_in_tray
        self.worker = Worker(self)
        self._warned_low = False

        def notify(text):
            self.statusBar().showMessage(text, 8000)

        self.headset = HeadsetTab(self.worker, notify)
        self.speakers = NommoTab(self.worker, notify)
        self.sound = SoundTab(self.worker, notify)
        tabs = QtWidgets.QTabWidget()
        tabs.addTab(self.headset, "Headset")
        tabs.addTab(self.speakers, "Speakers")
        tabs.addTab(self.sound, "Sound")
        self.setCentralWidget(tabs)
        self.statusBar()

        icon = QtGui.QIcon.fromTheme(
            "audio-headset", self.style().standardIcon(
                QtWidgets.QStyle.StandardPixmap.SP_MediaVolume))
        self.setWindowIcon(icon)
        self.tray = None
        if QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QtWidgets.QSystemTrayIcon(icon, self)
            menu = QtWidgets.QMenu(self)
            menu.addAction("Open dendrite").triggered.connect(
                lambda *_: self._reveal())
            menu.addAction("Quit").triggered.connect(
                lambda *_: QtWidgets.QApplication.quit())
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(self._tray_activated)
            self.tray.setToolTip("dendrite")
            self.tray.show()
        self.headset.battery_changed.connect(self._battery_changed)

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(60000)
        self._timer.timeout.connect(lambda: self.headset.poll())
        self._timer.start()

        self.headset.refresh()
        self.speakers.refresh()
        self.sound.refresh()

    def _reveal(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def _tray_activated(self, reason):
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible():
                self.hide()
            else:
                self._reveal()

    def _battery_changed(self, level, charging):
        if self.tray is None:
            return
        if level is None:
            self.tray.setToolTip("dendrite - headset off")
            return
        self.tray.setToolTip("BlackShark V3 X: %d%%%s" % (
            level, " (charging)" if charging else ""))
        if level > LOW_BATTERY or charging:
            self._warned_low = False
        elif not self._warned_low:
            self._warned_low = True
            self.tray.showMessage(
                "Headset battery low", "%d%% remaining" % level,
                QtWidgets.QSystemTrayIcon.MessageIcon.Warning, 8000)

    def closeEvent(self, event):
        if self.keep_in_tray and self.tray is not None:
            event.ignore()
            self.hide()
        else:
            event.accept()


def run(tray=False):
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(
        sys.argv[:1])
    app.setApplicationName("dendrite")
    app.setDesktopFileName("dendrite")
    window = MainWindow(keep_in_tray=tray)
    app.aboutToQuit.connect(window.worker.shutdown)
    if tray and window.tray is not None:
        app.setQuitOnLastWindowClosed(False)
    else:
        window.show()
    return app.exec()
