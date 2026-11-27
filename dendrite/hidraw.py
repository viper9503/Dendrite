"""Minimal hidraw access, no third-party dependencies.

Feature reports carry the commands and their replies. Input reports are what
a device sends by itself, for instance when a knob is turned.
"""

from __future__ import annotations

import contextlib
import errno
import glob
import os
import re
import select
from dataclasses import dataclass

try:
    import fcntl
except ImportError:  # not Linux: the protocol modules stay importable for tests
    fcntl = None

RAZER_VID = 0x1532


class HidError(Exception):
    pass


class DeviceNotFound(HidError):
    pass


def _ioc(direction: int, type_char: str, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord(type_char) << 8) | nr


def _hidiocsfeature(length: int) -> int:
    return _ioc(3, "H", 0x06, length)


def _hidiocgfeature(length: int) -> int:
    return _ioc(3, "H", 0x07, length)


@dataclass(frozen=True)
class HidrawInfo:
    """One /dev/hidraw* node."""

    path: str
    vid: int
    pid: int
    interface: int | None  # USB interface number
    name: str


def enumerate_devices(vid: int = RAZER_VID, pids=None) -> list[HidrawInfo]:
    """List hidraw nodes for a USB vendor, optionally filtered by product id."""
    found = []
    for sysdir in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            with open(os.path.join(sysdir, "device", "uevent")) as fh:
                uevent = dict(
                    line.strip().split("=", 1) for line in fh if "=" in line)
        except OSError:
            continue
        match = re.match(r"([0-9A-Fa-f]+):([0-9A-Fa-f]+):([0-9A-Fa-f]+)",
                         uevent.get("HID_ID", ""))
        if not match:
            continue
        dev_vid = int(match.group(2), 16)
        dev_pid = int(match.group(3), 16)
        if dev_vid != vid or (pids is not None and dev_pid not in pids):
            continue
        # .../usb1/1-2/1-2:1.0/0003:1532:057D.0005 -> interface 0
        real = os.path.realpath(os.path.join(sysdir, "device"))
        iface = re.search(r":\d+\.(\d+)/[^/]+$", real)
        found.append(HidrawInfo(
            "/dev/" + os.path.basename(sysdir), dev_vid, dev_pid,
            int(iface.group(1)) if iface else None,
            uevent.get("HID_NAME", "")))
    return found


class HidDevice:
    def __init__(self, info: HidrawInfo):
        self.info = info
        self.fd = None
        if fcntl is None:
            raise HidError("hidraw access needs Linux")
        try:
            self.fd = os.open(info.path, os.O_RDWR | os.O_NONBLOCK)
        except PermissionError:
            raise HidError(
                f"No permission to open {info.path}. Install the udev rule "
                f"(see install.sh) and replug the device.") from None
        except OSError as exc:
            raise HidError(f"Cannot open {info.path}: {exc}") from None

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @contextlib.contextmanager
    def locked(self):
        """Serialize exchanges between processes (CLI and GUI)."""
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(self.fd, fcntl.LOCK_UN)

    def read_report(self, timeout: float) -> bytes | None:
        """Wait for an input report. None if nothing arrives in time."""
        try:
            if not select.select([self.fd], [], [], timeout)[0]:
                return None
            return os.read(self.fd, 64)
        except BlockingIOError:
            return None
        except OSError as exc:
            raise HidError(f"Lost {self.info.path}: "
                           f"{errno.errorcode.get(exc.errno, exc)}") from None

    def set_feature(self, data: bytes) -> None:
        """Send a feature report. data[0] is the report id (0 if unnumbered)."""
        buf = bytearray(data)
        try:
            fcntl.ioctl(self.fd, _hidiocsfeature(len(buf)), buf, True)
        except OSError as exc:
            raise HidError(f"SET_FEATURE failed on {self.info.path}: "
                           f"{errno.errorcode.get(exc.errno, exc)}") from None

    def get_feature(self, report_id: int, length: int) -> bytes:
        """Read a feature report. Byte 0 of the result is the report id."""
        buf = bytearray(length)
        buf[0] = report_id
        try:
            got = fcntl.ioctl(self.fd, _hidiocgfeature(length), buf, True)
        except OSError as exc:
            raise HidError(f"GET_FEATURE failed on {self.info.path}: "
                           f"{errno.errorcode.get(exc.errno, exc)}") from None
        return bytes(buf[:got])
