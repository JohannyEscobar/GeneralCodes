"""
Requirements:
- Python 3.10+
- pip install psutil matplotlib

Run:
- python UDLmeter.py

Description:
- Desktop widget-style app to monitor per-interface network usage in real time.
- Shows download/upload speed and plots rolling traffic history.
"""

from __future__ import annotations

import time
import tkinter as tk
from collections import deque
from dataclasses import dataclass
from tkinter import messagebox, ttk
from typing import Deque, Dict, Optional, Tuple

import psutil
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure


# -----------------------------
# Network data collector layer
# -----------------------------
@dataclass
class Sample:
    """Represents one instantaneous throughput sample in bytes/sec."""

    download_bps: float
    upload_bps: float
    timestamp: float


class NetworkCollector:
    """Collects per-interface network counters and computes throughput."""

    def __init__(self) -> None:
        self._previous: Dict[str, Tuple[float, float, float]] = {}
        # interface -> (bytes_recv, bytes_sent, sample_time)

    def list_interfaces(self) -> list[str]:
        """Return available network interfaces that expose counters."""
        counters = psutil.net_io_counters(pernic=True)
        return sorted(counters.keys())

    def most_active_interface(self) -> Optional[str]:
        """Return the interface with highest total bytes transferred."""
        counters = psutil.net_io_counters(pernic=True)
        if not counters:
            return None
        best_name = max(counters, key=lambda name: counters[name].bytes_recv + counters[name].bytes_sent)
        return best_name

    def reset_interface(self, interface: str) -> None:
        """Forget previous snapshot for selected interface."""
        self._previous.pop(interface, None)

    def sample(self, interface: str) -> Optional[Sample]:
        """Compute bytes/sec for the selected interface.

        Returns None on first sample (insufficient baseline) or if interface is unavailable.
        """
        counters = psutil.net_io_counters(pernic=True)
        nic = counters.get(interface)
        if nic is None:
            self._previous.pop(interface, None)
            return None

        now = time.time()
        current_recv = float(nic.bytes_recv)
        current_sent = float(nic.bytes_sent)

        prev = self._previous.get(interface)
        self._previous[interface] = (current_recv, current_sent, now)

        if prev is None:
            return None

        prev_recv, prev_sent, prev_time = prev
        dt = max(now - prev_time, 1e-6)

        # Guard against counter resets/restarts.
        down_delta = max(current_recv - prev_recv, 0.0)
        up_delta = max(current_sent - prev_sent, 0.0)

        return Sample(download_bps=down_delta / dt, upload_bps=up_delta / dt, timestamp=now)


# -------------------------
# Chart renderer layer
# -------------------------
class TrafficChart:
    """Owns matplotlib objects for live upload/download plotting."""

    def __init__(self, parent: tk.Widget, history_seconds: int) -> None:
        self.history_seconds = history_seconds
        self.figure = Figure(figsize=(6.2, 2.8), dpi=100)
        self.ax = self.figure.add_subplot(111)

        self.ax.set_title("Live Network Throughput")
        self.ax.set_xlabel("Time (s)")
        self.ax.set_ylabel("Speed (KB/s)")

        self._x_data: Deque[float] = deque(maxlen=history_seconds)
        self._down_data_kbps: Deque[float] = deque(maxlen=history_seconds)
        self._up_data_kbps: Deque[float] = deque(maxlen=history_seconds)

        # Color requirements:
        # - Download: blue
        # - Upload: orange
        (self.down_line,) = self.ax.plot([], [], color="tab:blue", linewidth=1.8, label="Download")
        (self.up_line,) = self.ax.plot([], [], color="tab:orange", linewidth=1.8, label="Upload")
        self.ax.legend(loc="upper left")
        self.ax.grid(alpha=0.25)

        self.canvas = FigureCanvasTkAgg(self.figure, master=parent)
        self.canvas_widget = self.canvas.get_tk_widget()

    def clear(self) -> None:
        """Clear plotted history."""
        self._x_data.clear()
        self._down_data_kbps.clear()
        self._up_data_kbps.clear()
        self._redraw()

    def set_history_seconds(self, seconds: int) -> None:
        """Resize rolling history window."""
        seconds = max(10, int(seconds))
        self.history_seconds = seconds
        self._x_data = deque(self._x_data, maxlen=seconds)
        self._down_data_kbps = deque(self._down_data_kbps, maxlen=seconds)
        self._up_data_kbps = deque(self._up_data_kbps, maxlen=seconds)
        self._redraw()

    def append(self, elapsed_seconds: float, download_bps: float, upload_bps: float) -> None:
        """Append one sample and redraw chart."""
        self._x_data.append(elapsed_seconds)
        self._down_data_kbps.append(download_bps / 1024.0)
        self._up_data_kbps.append(upload_bps / 1024.0)
        self._redraw()

    def _redraw(self) -> None:
        x = list(self._x_data)
        down = list(self._down_data_kbps)
        up = list(self._up_data_kbps)

        self.down_line.set_data(x, down)
        self.up_line.set_data(x, up)

        if not x:
            self.ax.set_xlim(0, max(self.history_seconds, 10))
            self.ax.set_ylim(0, 1)
        else:
            max_x = max(x)
            min_x = max(0.0, max_x - self.history_seconds)
            self.ax.set_xlim(min_x, min_x + self.history_seconds)

            max_y = max(max(down, default=0.0), max(up, default=0.0), 1.0)
            self.ax.set_ylim(0, max_y * 1.2)

        self.canvas.draw_idle()


# -------------------------
# UI controller layer
# -------------------------
class UDLMeterApp:
    """Widget-style desktop app that integrates collector and chart."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("UDL Meter")
        self.root.attributes("-topmost", True)
        self.root.resizable(False, False)

        self.collector = NetworkCollector()

        self.is_running = False
        self.after_job: Optional[str] = None
        self.start_time = time.time()

        # State vars
        self.interface_var = tk.StringVar()
        self.interval_var = tk.StringVar(value="1.0")
        self.history_var = tk.StringVar(value="60")
        self.status_var = tk.StringVar(value="Idle")
        self.download_var = tk.StringVar(value="Download: 0.00 KB/s")
        self.upload_var = tk.StringVar(value="Upload: 0.00 KB/s")

        self._build_ui()
        self._refresh_interfaces(initial=True)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=10)
        outer.grid(row=0, column=0, sticky="nsew")

        # Top controls row
        ttk.Label(outer, text="Interface:").grid(row=0, column=0, sticky="w")
        self.interface_combo = ttk.Combobox(outer, textvariable=self.interface_var, width=24, state="readonly")
        self.interface_combo.grid(row=0, column=1, sticky="w", padx=(4, 10))

        ttk.Button(outer, text="Refresh", command=self._refresh_interfaces).grid(row=0, column=2, padx=3)

        ttk.Label(outer, text="Interval (s):").grid(row=0, column=3, sticky="e")
        ttk.Entry(outer, textvariable=self.interval_var, width=6).grid(row=0, column=4, padx=(4, 10))

        ttk.Label(outer, text="History (s):").grid(row=0, column=5, sticky="e")
        ttk.Entry(outer, textvariable=self.history_var, width=6).grid(row=0, column=6, padx=(4, 0))

        # Control buttons row
        buttons = ttk.Frame(outer)
        buttons.grid(row=1, column=0, columnspan=7, sticky="w", pady=(8, 6))

        ttk.Button(buttons, text="Start", command=self.start).grid(row=0, column=0, padx=3)
        ttk.Button(buttons, text="Pause", command=self.pause).grid(row=0, column=1, padx=3)
        ttk.Button(buttons, text="Reset", command=self.reset).grid(row=0, column=2, padx=3)

        ttk.Label(buttons, textvariable=self.status_var).grid(row=0, column=3, padx=(12, 0))

        # Live speed labels
        labels = ttk.Frame(outer)
        labels.grid(row=2, column=0, columnspan=7, sticky="w", pady=(2, 6))

        ttk.Label(labels, textvariable=self.download_var, foreground="blue").grid(row=0, column=0, padx=(0, 16))
        ttk.Label(labels, textvariable=self.upload_var, foreground="orange").grid(row=0, column=1)

        # Chart
        history_seconds = self._safe_history_seconds()
        self.chart = TrafficChart(outer, history_seconds=history_seconds)
        self.chart.canvas_widget.grid(row=3, column=0, columnspan=7, sticky="nsew")

    def _safe_interval_ms(self) -> int:
        """Convert interval string to milliseconds with safe bounds."""
        try:
            seconds = float(self.interval_var.get())
        except ValueError:
            seconds = 1.0
        seconds = min(max(seconds, 0.2), 10.0)
        return int(seconds * 1000)

    def _safe_history_seconds(self) -> int:
        """Convert history string to seconds with safe bounds."""
        try:
            value = int(float(self.history_var.get()))
        except ValueError:
            value = 60
        return min(max(value, 10), 600)

    def _refresh_interfaces(self, initial: bool = False) -> None:
        interfaces = self.collector.list_interfaces()
        self.interface_combo["values"] = interfaces

        selected = self.interface_var.get().strip()
        if selected and selected in interfaces:
            return

        default_iface = self.collector.most_active_interface()
        if default_iface:
            self.interface_var.set(default_iface)
        elif interfaces:
            self.interface_var.set(interfaces[0])
        else:
            self.interface_var.set("")
            if not initial:
                messagebox.showwarning("No interfaces", "No network interfaces found.")

    def _format_speed(self, bps: float) -> str:
        """Format bytes/sec to a readable string."""
        kb = bps / 1024.0
        mb = kb / 1024.0
        if mb >= 1.0:
            return f"{mb:.2f} MB/s"
        return f"{kb:.2f} KB/s"

    def start(self) -> None:
        if self.is_running:
            return

        interface = self.interface_var.get().strip()
        if not interface:
            self._refresh_interfaces()
            interface = self.interface_var.get().strip()
            if not interface:
                messagebox.showerror("No interface", "Please select a network interface.")
                return

        self.chart.set_history_seconds(self._safe_history_seconds())
        self.collector.reset_interface(interface)
        self.start_time = time.time()
        self.is_running = True
        self.status_var.set(f"Running on {interface}")
        self._schedule_next_tick(immediate=True)

    def pause(self) -> None:
        self.is_running = False
        self.status_var.set("Paused")
        if self.after_job:
            self.root.after_cancel(self.after_job)
            self.after_job = None

    def reset(self) -> None:
        self.pause()
        self.chart.set_history_seconds(self._safe_history_seconds())
        self.chart.clear()
        self.download_var.set("Download: 0.00 KB/s")
        self.upload_var.set("Upload: 0.00 KB/s")
        self.status_var.set("Idle")
        iface = self.interface_var.get().strip()
        if iface:
            self.collector.reset_interface(iface)

    def _schedule_next_tick(self, immediate: bool = False) -> None:
        delay = 1 if immediate else self._safe_interval_ms()
        self.after_job = self.root.after(delay, self._tick)

    def _tick(self) -> None:
        if not self.is_running:
            return

        interface = self.interface_var.get().strip()
        if not interface:
            self.status_var.set("No interface selected")
            self.pause()
            return

        sample = self.collector.sample(interface)
        if sample is None:
            # Interface may be disconnected or first baseline sample.
            if interface not in self.collector.list_interfaces():
                self.status_var.set(f"Interface '{interface}' unavailable")
                self.download_var.set("Download: 0.00 KB/s")
                self.upload_var.set("Upload: 0.00 KB/s")
            self._schedule_next_tick()
            return

        elapsed = sample.timestamp - self.start_time
        self.chart.append(elapsed, sample.download_bps, sample.upload_bps)

        self.download_var.set(f"Download: {self._format_speed(sample.download_bps)}")
        self.upload_var.set(f"Upload: {self._format_speed(sample.upload_bps)}")
        self.status_var.set(f"Running on {interface}")

        self._schedule_next_tick()


def main() -> None:
    root = tk.Tk()
    app = UDLMeterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
