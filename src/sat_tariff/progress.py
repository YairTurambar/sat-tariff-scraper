"""Terminal progress with an ETA that excludes manual CAPTCHA waits."""

from __future__ import annotations

import math
import time
from typing import Callable

from rich.console import Console
from rich.progress import BarColumn, Progress, TextColumn


class RunProgress:
    def __init__(
        self,
        total: int,
        *,
        console: Console | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.clock = monotonic
        self.started = self.clock()
        self.paused_at: float | None = None
        self.paused_seconds = 0.0
        self.processed = 0
        self.total = total
        self.console = console or Console(stderr=True)
        self.last_reported = self.started
        self.progress = Progress(
            TextColumn("{task.completed:,.0f}/{task.total:,.0f}"),
            BarColumn(),
            TextColumn("· lote {task.fields[batch]}/{task.fields[batches]} · ETA {task.fields[eta]}"),
            console=self.console,
        )
        self.task = self.progress.add_task("", total=total, batch=1, batches=1, eta="calculando")

    def __enter__(self) -> RunProgress:
        self.started = self.clock()
        self.progress.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.progress.stop()

    def set_batch(self, number: int, total: int) -> None:
        self.progress.update(self.task, batch=number, batches=total)

    def pause(self) -> None:
        if self.paused_at is None:
            self.paused_at = self.clock()
        self.progress.update(self.task, eta="en pausa (CAPTCHA)", refresh=True)

    def resume(self) -> None:
        if self.paused_at is not None:
            self.paused_seconds += self.clock() - self.paused_at
            self.paused_at = None
        self.progress.update(self.task, eta=self.eta())

    def eta(self) -> str:
        if self.paused_at is not None:
            return "en pausa (CAPTCHA)"
        if self.processed == 0:
            return "calculando"
        elapsed = max(0.0, self.clock() - self.started - self.paused_seconds)
        seconds = math.ceil(elapsed / self.processed * (self.total - self.processed))
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours:
            return f"{hours}h {minutes:02d}m"
        return f"{minutes}m {seconds:02d}s"

    def advance(self) -> None:
        self.processed += 1
        self.progress.update(self.task, completed=self.processed, eta=self.eta(), refresh=True)
        now = self.clock()
        if not self.console.is_terminal and self.processed < self.total and now - self.last_reported >= 30:
            self.console.print(self.progress.get_renderable())
            self.last_reported = now
