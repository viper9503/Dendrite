"""When a battery level is worth interrupting someone for."""

from __future__ import annotations

LOW = 20
CRITICAL = 10
# The level has to climb this far above a mark before the mark can warn
# again, so a reading that wobbles around it does not nag.
REARM_MARGIN = 5


class BatteryAlerts:
    """Says "low" or "critical" once each, on the way down.

        alerts = BatteryAlerts()
        alerts.check(21, charging=False)   # None
        alerts.check(20, charging=False)   # "low"
        alerts.check(19, charging=False)   # None: already said
        alerts.check(10, charging=False)   # "critical"

    Plugging in the charger, or the level recovering, arms it again.
    """

    def __init__(self):
        self._said: set[str] = set()

    def check(self, level: int | None, charging: bool) -> str | None:
        """The alert this reading calls for, if any."""
        if level is None:
            return None  # headset off: nothing to say, nothing forgotten
        if charging:
            self._said.clear()
            return None
        if level > CRITICAL + REARM_MARGIN:
            self._said.discard("critical")
        if level > LOW + REARM_MARGIN:
            self._said.discard("low")
        if level <= CRITICAL and "critical" not in self._said:
            # Going straight to critical covers "low" as well.
            self._said.update(("critical", "low"))
            return "critical"
        if level <= LOW and "low" not in self._said:
            self._said.add("low")
            return "low"
        return None
