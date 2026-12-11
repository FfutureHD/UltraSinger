"""Progress lines for loops that run long"""

import time

from modules.console_colors import ULTRASINGER_HEAD

PROGRESS_INTERVAL_SECONDS = 5.0


class ProgressReporter:
    """Prints one plain line like ``Notes 40/120 (33%)`` at most every interval.

    The lines hold none of the words the GUI takes for a stage
    (``ConversionWorker._STAGE_KEYWORDS``), so they never change its stage.
    """

    def __init__(self, label: str, total: int, interval: float | None = None, clock=None):
        self.label = label
        self.total = total
        self.interval = PROGRESS_INTERVAL_SECONDS if interval is None else interval
        self._clock = clock or time.monotonic
        self._last = self._clock()

    def update(self, current: int) -> None:
        """Report ``current`` of ``total`` done, when the interval has passed since the last line."""
        now = self._clock()
        if now - self._last < self.interval:
            return
        self._last = now
        percent = int(100 * current / self.total) if self.total else 100
        print(f"{ULTRASINGER_HEAD} {self.label} {current}/{self.total} ({percent}%)")
