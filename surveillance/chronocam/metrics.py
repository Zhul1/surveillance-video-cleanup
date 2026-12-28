import threading
import time

import psutil


class Monitor:
    """Sample whole-system load and process-tree RSS, disclosing partial visibility."""

    def __init__(self):
        self.start = time.monotonic()
        self.stop = threading.Event()
        self.peak = self.cpu = self.samples = 0
        self.seconds = self.cumulative = self.count = 0
        self.scope = "进程树"
        self.thread = threading.Thread(target=self._sample, daemon=True)

    def _sample(self):
        parent = psutil.Process()
        while True:
            memory = 0
            try:
                processes = [parent, *parent.children(recursive=True)]
            except (psutil.Error, OSError):
                processes = [parent]
                self.scope = "仅主进程"
            for process in processes:
                try:
                    memory += process.memory_info().rss
                except (psutil.Error, OSError):
                    pass
            self.peak = max(self.peak, memory)
            try:
                self.cpu += psutil.cpu_percent(interval=0.2)
                self.samples += 1
            except (psutil.Error, OSError):
                self.stop.wait(0.2)
            if self.stop.is_set():
                break

    def report(self, remaining, workers):
        wall = time.monotonic() - self.start
        return {
            "workers": workers,
            "processed": self.count,
            "wall_s": round(wall, 3),
            "worker_s": round(self.cumulative, 3),
            "video_s": round(self.seconds, 3),
            "speed": round(self.seconds / wall, 2),
            "cpu_system_pct": round(self.cpu / self.samples, 1)
            if self.samples
            else None,
            "peak_rss_mb": round(self.peak / 1048576, 1) if self.peak else None,
            "rss_scope": self.scope,
            "eta_s": round(remaining * wall / self.count) if self.count else None,
        }
