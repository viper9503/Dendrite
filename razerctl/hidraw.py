"""Minimal hidraw access (feature reports only), no third-party dependencies."""

import contextlib
import errno
import glob
import os
import re

try:
    import fcntl
except ImportError:  # not Linux: the protocol modules stay importable for tests
    fcntl = None

RAZER_VID = 0x1532


class HidError(Exception):
    pass


class DeviceNotFound(HidError):
    pass


def _ioc(direction, type_char, nr, size):
    return (direction << 30) | (size << 16) | (ord(type_char) << 8) | nr


def _hidiocsfeature(length):
    return _ioc(3, "H", 0x06, length)


def _hidiocgfeature(length):
    return _ioc(3, "H", 0x07, length)


class HidrawInfo:
    def __init__(self, path, vid, pid, interface, name):
        self.path = path
        self.vid = vid
        self.pid = pid
        self.interface = interface
        self.name = name

    def __repr__(self):
        return "<hidraw %s %04x:%04x if%s %r>" % (
            self.path, self.vid, self.pid, self.interface, self.name)


def enumerate_devices(vid=RAZER_VID, pids=None):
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
    def __init__(self, info):
        self.info = info
        self.fd = None
        if fcntl is None:
            raise HidError("hidraw access needs Linux")
        try:
            self.fd = os.open(info.path, os.O_RDWR | os.O_NONBLOCK)
        except PermissionError:
            raise HidError(
                "No permission to open %s. Install the udev rule "
                "(see install.sh) and replug the device." % info.path)
        except OSError as exc:
            raise HidError("Cannot open %s: %s" % (info.path, exc))

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @contextlib.contextmanager
    def locked(self):
        """Serialise exchanges between processes (CLI and GUI)."""
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(self.fd, fcntl.LOCK_UN)

    def set_feature(self, data):
        """Send a feature report. data[0] is the report id (0 if unnumbered)."""
        buf = bytearray(data)
        try:
            fcntl.ioctl(self.fd, _hidiocsfeature(len(buf)), buf, True)
        except OSError as exc:
            raise HidError("SET_FEATURE failed on %s: %s" % (
                self.info.path, errno.errorcode.get(exc.errno, exc)))

    def get_feature(self, report_id, length):
        """Read a feature report. Byte 0 of the result is the report id."""
        buf = bytearray(length)
        buf[0] = report_id
        try:
            got = fcntl.ioctl(self.fd, _hidiocgfeature(length), buf, True)
        except OSError as exc:
            raise HidError("GET_FEATURE failed on %s: %s" % (
                self.info.path, errno.errorcode.get(exc.errno, exc)))
        return bytes(buf[:got])
