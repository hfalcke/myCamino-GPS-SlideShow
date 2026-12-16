"""Worker-owned counters for the Export window's main-thread polling timer.

SPDX-License-Identifier: GPL-3.0-or-later
"""

from dataclasses import dataclass, replace
from threading import Lock


@dataclass(frozen=True)
class ProgressSnapshot:
    message: str = "Preparing report..."
    current: int | float | None = None
    total: int = 0
    map_index: int = 0
    map_total: int = 0
    cached: int = 0
    downloaded: int = 0
    revalidated: int = 0
    stale: int = 0
    unavailable: int = 0
    retry: int = 0
    shared: int = 0
    retry_available: bool = False
    phase: str = ""
    phase_index: int = 0
    phases: int = 0
    complete: bool = False

    @property
    def fraction(self):
        if self.complete:
            return 1.0
        if self.current is None:
            return None
        fraction = self.current / max(1, self.total)
        if self.phases:
            fraction = (self.phase_index + fraction) / self.phases
        return min(.999, fraction)

    @property
    def label(self):
        if not self.map_index:
            if self.phase and self.current is not None and not self.complete:
                total = self.total - 1 if self.phase == "Writing report" else self.total
                return f"{self.phase} ({int(self.current):,}/{max(1, total):,}): {self.message}"
            return self.message
        if self.retry_available:
            return f"Map {self.map_index}/{self.map_total}: {self.message}"
        detail = f"{self.cached} cached, {self.downloaded} downloaded"
        for count, name in ((self.revalidated, "revalidated"), (self.stale, "cached offline"), (self.unavailable, "unavailable"),
                            (self.retry, "retry" if self.retry == 1 else "retries"), (self.shared, "shared")):
            if count:
                detail += f", {count} {name}"
        return f"Map {self.map_index}/{self.map_total}: {detail}. {self.message}"


class ReportProgress:
    def __init__(self):
        self._state = ProgressSnapshot()
        self._lock = Lock()
        self._phases = ()
        self._warnings = set()

    def add_warnings(self, warnings):
        with self._lock:
            self._warnings.update(warnings)

    def warnings(self):
        with self._lock:
            return tuple(sorted(self._warnings))

    def configure(self, phases):
        self._phases = tuple(phases)

    def skip_phase(self, phase):
        if phase in self._phases:
            self._phases = tuple(item for item in self._phases if item != phase)

    def start_phase(self, phase, total, message):
        self.update(phase=phase, phase_index=self._phases.index(phase) if phase in self._phases else 0,
                    phases=len(self._phases), current=0, total=max(1, total), map_index=0, message=message)

    def advance_phase(self, message=None):
        with self._lock:
            self._state = replace(self._state, current=min(self._state.total, int(self._state.current) + 1),
                                  message=message if message is not None else self._state.message)

    def phase_detail(self, done, total, message):
        """Subdivide the current unit without advancing to the next one."""
        with self._lock:
            if self._state.current is not None and total > 0:
                whole = int(self._state.current)
                value = max(self._state.current, whole + min(.99, max(0, done / total)))
                self._state = replace(self._state, current=value, message=message)

    def snapshot(self):
        with self._lock:
            return self._state

    def update(self, **fields):
        with self._lock:
            self._state = replace(self._state, **fields)

    def __call__(self, message):
        self.update(message=message)

    def start_content(self, maps):
        # Summary table and atomic save each count as one unit.
        self.update(current=0, total=maps + 2, message="Writing summary table...")

    def start_map(self, index, total, title):
        self.update(map_index=index, map_total=total, message=title,
                    cached=0, downloaded=0, revalidated=0, stale=0, unavailable=0, retry=0, shared=0,
                    retry_available=False)

    def tile(self, kind):
        with self._lock:
            fields = {kind: getattr(self._state, kind) + 1}
            if kind != "retry":
                fields["message"] = "Assembling map tiles..."
            self._state = replace(self._state, **fields)

    def finish_unit(self):
        with self._lock:
            self._state = replace(self._state, current=min(self._state.total - 1, self._state.current + 1))

    def saving(self):
        if "Saving" in self._phases:
            self.start_phase("Saving", 1, "Installing the report...")
        else:
            self.update(map_index=0, message="Saving report...")

    def saved(self):
        state = self.snapshot()
        self.update(current=state.total, map_index=0, message="Report saved.", complete=True)
