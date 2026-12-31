"""
Cross-platform app-window MP4 recorder using ffmpeg with retain-on-failure semantics.

Captures ONLY the target application window region (or Xvfb display area), encodes
lightweight H.264 yuv420p video, finalizes cleanly via stdin 'q', and lets the
pytest fixture delete recordings for passing tests while keeping videos on failure.
"""

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple


def sanitize_filename(name: str) -> str:
    """Converts a pytest node ID into a safe, portable MP4 filename stem."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_")
    return (cleaned or "test")[:120]


def is_ffmpeg_available() -> bool:
    """Returns True if ffmpeg executable is available on PATH."""
    return shutil.which("ffmpeg") is not None


def has_graphical_display() -> bool:
    """Returns True when a real or virtual Xvfb graphical display is reachable."""
    if sys.platform in ("win32", "darwin"):
        return True
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return False
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def build_ffmpeg_command(
    output_path: Path,
    bbox: Optional[Tuple[int, int, int, int]] = None,
    window_title: Optional[str] = None,
    fps: int = 10,
) -> List[str]:
    """
    Constructs a discrete, shell=False ffmpeg argument list for app-window recording.

    Args:
        output_path: Destination .mp4 path.
        bbox: Optional (x, y, width, height) region on screen / Xvfb display.
        window_title: Optional window title for Windows gdigrab capture.
        fps: Lightweight capture frame rate (default: 10).
    """
    cmd: List[str] = ["ffmpeg", "-y", "-loglevel", "error"]

    if sys.platform.startswith("linux"):
        display = os.environ.get("DISPLAY", ":0.0")
        if bbox:
            x, y, w, h = bbox
            even_w = max(2, w & ~1)
            even_h = max(2, h & ~1)
            cmd.extend([
                "-f", "x11grab",
                "-draw_mouse", "0",
                "-framerate", str(fps),
                "-video_size", f"{even_w}x{even_h}",
                "-i", f"{display}+{max(0, x)},{max(0, y)}",
            ])
        else:
            cmd.extend([
                "-f", "x11grab",
                "-draw_mouse", "0",
                "-framerate", str(fps),
                "-i", display,
            ])
    elif sys.platform == "win32":
        target = f"title={window_title}" if window_title else "desktop"
        cmd.extend([
            "-f", "gdigrab",
            "-draw_mouse", "0",
            "-framerate", str(fps),
            "-i", target,
        ])
    elif sys.platform == "darwin":
        cmd.extend([
            "-f", "avfoundation",
            "-framerate", str(fps),
            "-i", "1:none",
        ])
        if bbox:
            x, y, w, h = bbox
            even_w = max(2, w & ~1)
            even_h = max(2, h & ~1)
            cmd.extend(["-vf", f"crop={even_w}:{even_h}:{max(0, x)}:{max(0, y)}"])
    else:
        raise RuntimeError(f"Unsupported platform for screen recording: {sys.platform}")

    cmd.extend([
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-crf", "28",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(output_path),
    ])
    return cmd


class WindowVideoRecorder:
    """Manages the lifecycle of a single app-window ffmpeg MP4 recording."""

    def __init__(self, output_path: Path, fps: int = 10):
        self.output_path = Path(output_path)
        self.fps = fps
        self.process: Optional[subprocess.Popen] = None
        self.is_recording = False

    def start(
        self,
        bbox: Optional[Tuple[int, int, int, int]] = None,
        window_title: Optional[str] = None,
    ) -> bool:
        """Starts recording if ffmpeg and a display are available; returns True if started."""
        if self.is_recording or not is_ffmpeg_available() or not has_graphical_display():
            return False

        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = build_ffmpeg_command(
            self.output_path,
            bbox=bbox,
            window_title=window_title,
            fps=self.fps,
        )
        try:
            self.process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            self.is_recording = True
            return True
        except OSError:
            self.process = None
            self.is_recording = False
            return False

    def stop(self, keep_file: bool = True, tail_delay: float = 0.25) -> Optional[Path]:
        """
        Finalizes ffmpeg MP4 cleanly via stdin 'q'. Deletes the file when keep_file=False.
        Returns the saved Path if kept and non-empty, otherwise None.
        """
        proc = self.process
        self.process = None
        self.is_recording = False

        if proc is not None and proc.poll() is None:
            if keep_file and tail_delay > 0:
                time.sleep(tail_delay)
            try:
                if proc.stdin:
                    proc.stdin.write(b"q")
                    proc.stdin.flush()
                    proc.stdin.close()
                proc.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)

        if not keep_file:
            self.output_path.unlink(missing_ok=True)
            return None

        if self.output_path.is_file() and self.output_path.stat().st_size > 0:
            return self.output_path
        return None
