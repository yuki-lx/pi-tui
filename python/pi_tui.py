#!/usr/bin/env python3
"""Pi TUI Lab -- an interactive terminal view of pi algorithms.

The C library (libpi_core) does the arithmetic and exposes one snapshot per
step.  This file is the glue and the UI: ctypes bridge, 100-level speed
control, digit highlighting, intermediate-value panels and charts.

Controls
--------
    1-4          switch algorithm
    left/right   speed -1 / +1
    +/-          speed -5 / +5
    Home/End     slowest / fastest
    space        pause / resume
    m            MAX mode (compute as fast as possible)
    r            reset current algorithm
    q            quit

Run headless checks with ``--self-test`` or ``--list-algorithms``.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import json
import locale
import math
import os
import sys
import time
from collections import deque
from pathlib import Path

VERSION = "0.2.0"
STATE_COUNT = 4
MIN_W = 64
MIN_H = 22
MAX_SPS = 1_000_000.0
FRAME = 1.0 / 30.0


# ---------------------------------------------------------------------------
# ctypes bridge
# ---------------------------------------------------------------------------

class PiSnapshot(ctypes.Structure):
    _fields_ = [
        ("iter", ctypes.c_uint64),
        ("pi", ctypes.c_double),
        ("delta", ctypes.c_double),
        ("error", ctypes.c_double),
        ("exact_digits", ctypes.c_int),
        ("digit_jumped", ctypes.c_int),
        ("converged", ctypes.c_int),
        ("_padding", ctypes.c_int),
        ("state", ctypes.c_double * STATE_COUNT),
        ("state_label", (ctypes.c_char * 24) * STATE_COUNT),
        ("pi_text", ctypes.c_char * 64),
        ("ref_text", ctypes.c_char * 64),
        ("expr", ctypes.c_char * 192),
        ("detail", ctypes.c_char * 192),
        ("name", ctypes.c_char * 32),
        ("formula", ctypes.c_char * 96),
    ]


def _text(buf: bytes) -> str:
    return bytes(buf).decode("utf-8", "replace").split("\x00", 1)[0]


def _library_candidates(explicit: str | None) -> list[Path]:
    here = Path(__file__).resolve().parent
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    env = os.environ.get("PI_CORE_LIB")
    if env:
        candidates.append(Path(env))
    candidates.extend(
        [
            here.parent / "src" / ".libs" / "libpi_core.so",
            here.parent / "src" / "libpi_core.so",
            here.parent / "lib" / "libpi_core.so",
            here.parent / "lib64" / "libpi_core.so",
        ]
    )
    return candidates


def load_core(explicit: str | None = None):
    tried: list[str] = []
    for path in _library_candidates(explicit):
        tried.append(str(path))
        if path.is_file():
            lib = ctypes.CDLL(str(path))
            return _configure(lib)

    found = ctypes.util.find_library("pi_core")
    if found:
        tried.append(found)
        try:
            return _configure(ctypes.CDLL(found))
        except OSError:
            pass
    try:
        return _configure(ctypes.CDLL("libpi_core.so"))
    except OSError:
        pass

    raise RuntimeError(
        "cannot load libpi_core.so\n  tried:\n    "
        + "\n    ".join(tried)
        + "\n  build it with: ./autogen.sh && ./configure && make\n"
        "  or point PI_CORE_LIB at the shared library."
    )


def _configure(lib) -> object:
    lib.pi_create.argtypes = [ctypes.c_int]
    lib.pi_create.restype = ctypes.c_void_p
    lib.pi_destroy.argtypes = [ctypes.c_void_p]
    lib.pi_destroy.restype = None
    lib.pi_reset.argtypes = [ctypes.c_void_p]
    lib.pi_reset.restype = None
    lib.pi_step.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
    lib.pi_step.restype = ctypes.c_uint64
    lib.pi_snapshot.argtypes = [ctypes.c_void_p, ctypes.POINTER(PiSnapshot)]
    lib.pi_snapshot.restype = None
    lib.pi_algorithm_count.argtypes = []
    lib.pi_algorithm_count.restype = ctypes.c_int
    lib.pi_algorithm_name.argtypes = [ctypes.c_int]
    lib.pi_algorithm_name.restype = ctypes.c_char_p
    lib.pi_algorithm_formula.argtypes = [ctypes.c_int]
    lib.pi_algorithm_formula.restype = ctypes.c_char_p
    lib.pi_algorithm_id.argtypes = [ctypes.c_char_p]
    lib.pi_algorithm_id.restype = ctypes.c_int

    # Fail early if the struct layout drifted from the C header.
    if ctypes.sizeof(PiSnapshot) < 800:
        raise RuntimeError("PiSnapshot layout mismatch")
    return lib


# ---------------------------------------------------------------------------
# formatting helpers
# ---------------------------------------------------------------------------

def level_to_sps(level: int) -> float:
    """1 step/s at level 1, 1M step/s at level 100, log scale between."""
    level = max(1, min(100, level))
    if level == 1:
        return 1.0
    return MAX_SPS ** ((level - 1) / 99.0)


def fmt_rate(value: float) -> str:
    if value >= 999_500:
        return f"{value / 1e6:.2f}M"
    if value >= 1e3:
        return f"{value / 1e3:.1f}k"
    if value >= 10:
        return f"{value:.0f}"
    return f"{value:.1f}"


def fmt_time(seconds: float) -> str:
    minutes, sec = divmod(max(0.0, seconds), 60.0)
    return f"{int(minutes):02d}:{sec:04.1f}"


def fmt_value(value: float) -> str:
    av = abs(value)
    if av >= 1e5 or (0.0 < av < 1e-3):
        return f"{value:.3g}"
    return f"{value:.4g}"


STATE_SHORT = {
    "denominator": "denom",
    "last term": "term",
    "terms": "steps",
    "atan(1/5)": "A",
    "atan(1/239)": "B",
    "term A": "tA",
    "term B": "tB",
}


def sparkline(values, low: float, high: float, width: int, chars: str) -> str:
    values = list(values)[-width:]
    if not values:
        return ""
    span = high - low or 1.0
    out = []
    for value in values:
        t = (value - low) / span
        t = max(0.0, min(1.0, t))
        out.append(chars[int(t * (len(chars) - 1))])
    return "".join(out)


class Glyphs:
    def __init__(self, unicode_ok: bool):
        self.unicode = unicode_ok
        if unicode_ok:
            self.rule = "─"
            self.left = "←"
            self.right = "→"
            self.check = "✓"
            self.dot = "·"
            self.full = "█"
            self.empty = "·"
            self.spark = "▁▂▃▄▅▆▇█"
            self.pi = "π"
            self.ellipsis = "…"
        else:
            self.rule = "-"
            self.left = "<"
            self.right = ">"
            self.check = "+"
            self.dot = "."
            self.full = "#"
            self.empty = "."
            self.spark = ".:-=+*#@"
            self.pi = "pi"
            self.ellipsis = "..."


# ---------------------------------------------------------------------------
# curses application
# ---------------------------------------------------------------------------

class App:
    def __init__(self, stdscr, lib, algo_index: int, level: int, max_mode: bool):
        self.stdscr = stdscr
        self.lib = lib
        self.names = [_text(lib.pi_algorithm_name(i)) for i in range(lib.pi_algorithm_count())]
        self.unicode_ok = self._detect_unicode()
        self.g = Glyphs(self.unicode_ok)
        self.level = max(1, min(100, level))
        self.max_mode = max_mode
        self.paused = False
        self.quit = False
        self.ctx = None
        self.snap = PiSnapshot()
        self.ui = {}
        self._setup_colors()
        self.algo_index = 0
        self.reset_algo(algo_index)

    @staticmethod
    def _detect_unicode() -> bool:
        if os.environ.get("PI_TUI_ASCII"):
            return False
        try:
            encoding = locale.getpreferredencoding(False).upper()
        except Exception:
            return False
        return "UTF-8" in encoding or "UTF8" in encoding

    def _setup_colors(self) -> None:
        self.ui = {
            "normal": 0,
            "dim": curses.A_DIM,
            "bold": curses.A_BOLD,
            "reverse": curses.A_REVERSE,
            "green": 0,
            "yellow": curses.A_REVERSE,
            "red": curses.A_BOLD,
            "cyan": curses.A_BOLD,
            "magenta": curses.A_BOLD,
        }
        if os.environ.get("NO_COLOR") or not curses.has_colors():
            return
        try:
            curses.start_color()
            try:
                curses.use_default_colors()
                bg = -1
            except curses.error:
                bg = 0
            curses.init_pair(1, curses.COLOR_GREEN, bg)
            curses.init_pair(2, curses.COLOR_YELLOW, bg)
            curses.init_pair(3, curses.COLOR_RED, bg)
            curses.init_pair(4, curses.COLOR_CYAN, bg)
            curses.init_pair(5, curses.COLOR_MAGENTA, bg)
            self.ui.update(
                green=curses.color_pair(1),
                yellow=curses.color_pair(2) | curses.A_BOLD,
                red=curses.color_pair(3) | curses.A_BOLD,
                cyan=curses.color_pair(4) | curses.A_BOLD,
                magenta=curses.color_pair(5) | curses.A_BOLD,
            )
        except curses.error:
            pass

    # -- state ---------------------------------------------------------

    def reset_algo(self, index: int) -> None:
        if self.ctx:
            self.lib.pi_destroy(self.ctx)
            self.ctx = None
        index = max(0, min(len(self.names) - 1, index))
        self.algo_index = index
        self.ctx = self.lib.pi_create(index)
        if not self.ctx:
            raise RuntimeError(f"pi_create({index}) failed")
        self.snap = PiSnapshot()
        self.lib.pi_snapshot(self.ctx, ctypes.byref(self.snap))
        self.steps = 0
        self.active = 0.0
        self.accum = 0.0
        self.rate_steps = 0
        self.measured = 0.0
        self.rate_t = time.perf_counter()
        self.last_draw = 0.0
        self.prev_pi = _text(self.snap.pi_text)
        self.flashes: dict[int, float] = {}
        self.digits_hist = deque([self.snap.exact_digits], maxlen=240)
        self.error_hist = deque([max(self.snap.error, 1e-19)], maxlen=240)
        self.trace = deque([(self.snap.iter, _text(self.snap.expr))], maxlen=8)
        self.converged = bool(self.snap.converged)
        self.accum = 0.0

    def target_sps(self) -> float:
        return level_to_sps(self.level)

    def adjust_level(self, delta: int) -> None:
        self.level = max(1, min(100, self.level + delta))
        self.max_mode = False
        self.accum = 0.0

    def toggle_pause(self) -> None:
        self.paused = not self.paused
        self.accum = 0.0
        self.rate_t = time.perf_counter()
        self.rate_steps = 0
        if self.paused:
            self.measured = 0.0

    # -- stepping ------------------------------------------------------

    def advance(self, dt: float) -> None:
        if self.paused or self.converged:
            return
        total = 0
        if self.max_mode:
            deadline = time.perf_counter() + 0.010
            while time.perf_counter() < deadline and total < 4_000_000:
                done = self.lib.pi_step(self.ctx, 10000)
                total += int(done)
                if done == 0:
                    break
        else:
            self.accum += dt * self.target_sps()
            batch = int(self.accum)
            if batch <= 0:
                return
            self.accum -= batch
            batch = min(batch, 2_000_000)
            total = int(self.lib.pi_step(self.ctx, batch))
        if total:
            self.steps += total
            self.rate_steps += total

    def update_rate(self, now: float) -> None:
        elapsed = now - self.rate_t
        if elapsed >= 0.5:
            if self.paused:
                self.measured = 0.0
            else:
                self.measured = self.rate_steps / elapsed
            self.rate_steps = 0
            self.rate_t = now

    def handle_keys(self) -> None:
        while True:
            ch = self.stdscr.getch()
            if ch == -1:
                return
            if ch in (ord("q"), ord("Q")):
                self.quit = True
            elif ch in (curses.KEY_LEFT, ord("h"), ord("H")):
                self.adjust_level(-1)
            elif ch in (curses.KEY_RIGHT, ord("l"), ord("L")):
                self.adjust_level(1)
            elif ch in (getattr(curses, "KEY_SLEFT", -1), ord("["), ord("-"), ord("_")):
                self.adjust_level(-5)
            elif ch in (getattr(curses, "KEY_SRIGHT", -1), ord("]"), ord("+"), ord("=")):
                self.adjust_level(5)
            elif ch == curses.KEY_HOME:
                self.level = 1
                self.max_mode = False
                self.accum = 0.0
            elif ch == curses.KEY_END:
                self.level = 100
                self.max_mode = False
                self.accum = 0.0
            elif ch == ord(" "):
                self.toggle_pause()
            elif ch in (ord("m"), ord("M")):
                self.max_mode = not self.max_mode
                self.accum = 0.0
            elif ch in (ord("r"), ord("R")):
                self.reset_algo(self.algo_index)
            elif ch in (ord("1"), ord("2"), ord("3"), ord("4")):
                self.reset_algo(ch - ord("1"))
            # KEY_RESIZE and unknown keys need no action

    # -- drawing -------------------------------------------------------

    def put(self, y: int, x: int, text: str, attr: int = 0) -> None:
        if y < 0 or y >= self.h or x >= self.w:
            return
        if x < 0:
            text = str(text)[-x:]
            x = 0
        limit = self.w - x
        if y == self.h - 1:
            limit -= 1  # never write the bottom-right cell
        if limit <= 0:
            return
        try:
            self.stdscr.addstr(y, x, str(text)[:limit], attr)
        except curses.error:
            pass

    def rule(self, y: int) -> None:
        self.put(y, 0, self.g.rule * (self.w - 1), self.ui["dim"])

    def render(self, now: float) -> None:
        self.h, self.w = self.stdscr.getmaxyx()
        self.update_rate(now)
        self.lib.pi_snapshot(self.ctx, ctypes.byref(self.snap))
        snap = self.snap
        self.converged = bool(snap.converged)

        pi_text = _text(snap.pi_text)
        if pi_text != self.prev_pi:
            for i in range(min(len(pi_text), len(self.prev_pi))):
                if pi_text[i] != self.prev_pi[i]:
                    self.flashes[i] = now + 0.55
            self.prev_pi = pi_text

        self.digits_hist.append(snap.exact_digits)
        self.error_hist.append(max(snap.error, 1e-19))
        if not self.trace or self.trace[-1][0] != snap.iter:
            self.trace.append((snap.iter, _text(snap.expr)))

        self.stdscr.erase()
        if self.w < MIN_W or self.h < MIN_H:
            self.draw_too_small()
            self.stdscr.refresh()
            return
        self.draw(now)
        self.stdscr.refresh()

    def draw_too_small(self) -> None:
        self.put(0, 0, f" {self.g.pi} TUI LAB ", self.ui["cyan"] | curses.A_REVERSE)
        self.put(2, 2, "Terminal too small.", self.ui["bold"])
        self.put(3, 2, f"Need at least {MIN_W}x{MIN_H}, current {self.w}x{self.h}.", self.ui["dim"])
        self.put(5, 2, "q quit", self.ui["dim"])

    def draw_header(self) -> None:
        name = self.names[self.algo_index]
        status = "PAUSED" if self.paused else (
            "CONVERGED" if self.converged else ("MAX" if self.max_mode else "RUNNING")
        )
        header_attr = self.ui["cyan"] | curses.A_REVERSE
        self.put(0, 0, " " * (self.w - 1), header_attr)
        self.put(0, 1, f" {self.g.pi} TUI LAB ", header_attr | curses.A_BOLD)
        self.put(0, 14, f"{name}", header_attr | curses.A_BOLD)
        self.put(0, max(14 + len(name) + 2, self.w - len(status) - 2), status, header_attr)

    def draw_speed(self, y: int) -> None:
        target = self.target_sps()
        label = f" speed {self.g.left} "
        rate = (
            f"actual {fmt_rate(self.measured)}/s"
            if self.max_mode
            else f"target {fmt_rate(target)}/s  actual {fmt_rate(self.measured)}/s"
        )
        suffix = " MAX " if self.max_mode else f" {self.level:3d}/100"
        barw = self.w - len(label) - len(suffix) - len(rate) - 6
        barw = max(8, min(28, barw))
        filled = barw if self.max_mode else max(1, round(self.level * barw / 100))

        self.put(y, 1, label, self.ui["dim"])
        x = 1 + len(label)
        self.put(y, x, self.g.full * filled, self.ui["cyan"])
        self.put(y, x + filled, self.g.empty * (barw - filled), self.ui["dim"])
        x += barw
        self.put(y, x, f" {self.g.right}", self.ui["dim"])
        x += 3
        self.put(y, x, suffix, self.ui["bold"])
        rate_x = max(x + len(suffix) + 2, self.w - len(rate) - 1)
        if rate_x > x + len(suffix):
            self.put(y, rate_x, rate, self.ui["dim"])

    def draw_time(self, y: int) -> None:
        error = "<1e-19" if self.snap.error == 0.0 else f"{self.snap.error:.2e}"
        self.put(
            y,
            1,
            f" time {fmt_time(self.active)}   steps {self.steps:,}   error {error}",
            self.ui["dim"],
        )

    def draw_digits(self, y_pi: int, y_ref: int, y_ok: int) -> None:
        snap = self.snap
        text = _text(snap.pi_text)
        digits = snap.exact_digits
        dot = text.find(".")
        verified_end = dot + 1 + digits if dot >= 0 else 0
        now = time.perf_counter()

        self.put(y_pi, 1, f" {self.g.pi} ", self.ui["cyan"] | curses.A_BOLD)
        start = 4
        for i, ch in enumerate(text):
            if i < verified_end:
                attr = self.ui["green"]
            elif i == verified_end and digits < 18:
                attr = self.ui["yellow"] | curses.A_REVERSE
            elif self.flashes.get(i, 0.0) > now:
                attr = self.ui["red"]
            else:
                attr = self.ui["dim"]
            self.put(y_pi, start + i, ch, attr)

        self.put(y_ref, 1, " ref ", self.ui["dim"])
        ref = _text(snap.ref_text)
        if len(ref) > self.w - 10:
            ref = ref[: self.w - 13] + self.g.ellipsis
        self.put(y_ref, 7, ref, self.ui["dim"])

        self.put(y_ok, 1, " verified ", self.ui["dim"])
        x = 11
        chk = min(digits, 18)
        self.put(y_ok, x, self.g.check * chk, self.ui["green"])
        rest = 18 - chk
        if rest > 0:
            self.put(y_ok, x + chk, self.g.dot, self.ui["yellow"])
            self.put(y_ok, x + chk + 1, self.g.dot * (rest - 1), self.ui["dim"])
        self.put(y_ok, x + 19, f" {digits:2d}/18 digits", self.ui["bold"])

    def draw_process(self, y_expr: int, y_detail: int, y_formula: int | None) -> None:
        snap = self.snap
        expr = _text(snap.expr)
        detail = _text(snap.detail)
        self.put(y_expr, 1, f" step {snap.iter:>10,}  ", self.ui["dim"])
        self.put(y_expr, 18, expr, self.ui["normal"])
        self.put(y_detail, 1, " detail ", self.ui["dim"])
        self.put(y_detail, 10, detail, self.ui["normal"])
        if y_formula is not None:
            formula = _text(snap.formula)
            self.put(y_formula, 1, " formula ", self.ui["dim"])
            self.put(y_formula, 10, formula, self.ui["dim"])

    def draw_charts(self, y: int) -> None:
        width = max(18, min(self.w - 12, 88))
        digits = sparkline(self.digits_hist, 0, 18, width, self.g.spark)
        errs = []
        for value in self.error_hist:
            exponent = 0 if value <= 0 else -math.log10(max(value, 1e-19))
            errs.append(max(0.0, min(18.0, exponent)))
        err = sparkline(errs, 0, 18, width, self.g.spark)
        self.put(y, 1, " digits ", self.ui["dim"])
        self.put(y, 9, digits.rjust(width), self.ui["green"])
        self.put(y + 1, 1, " logerr ", self.ui["dim"])
        self.put(y + 1, 9, err.rjust(width), self.ui["yellow"])

    def draw_state(self, y: int) -> None:
        parts = []
        limit = STATE_COUNT if self.w >= 78 else 3
        for i in range(STATE_COUNT):
            label = _text(self.snap.state_label[i])
            if not label or label == "terms":
                continue
            label = STATE_SHORT.get(label, label)
            parts.append(f"{label}={fmt_value(self.snap.state[i])}")
            if len(parts) >= limit:
                break
        line = "  ".join(parts)
        self.put(y, 1, " state  ", self.ui["dim"])
        self.put(y, 9, line, self.ui["normal"])

    def draw_tabs(self, y: int) -> None:
        x = 1
        for i, name in enumerate(self.names):
            label = f"[{i + 1}] {name}"
            attr = (self.ui["green"] | curses.A_BOLD) if i == self.algo_index else self.ui["dim"]
            self.put(y, x, label, attr)
            x += len(label) + 2

    def draw_trace(self, y: int, limit: int) -> None:
        if limit <= 0:
            return
        entries = list(self.trace)[-limit:]
        for idx, (iteration, expr) in enumerate(entries):
            label = " recent " if idx == 0 else "        "
            attr = self.ui["bold"] if idx == len(entries) - 1 else self.ui["dim"]
            self.put(y + idx, 1, f"{label}# {iteration:>10,}  {expr}", attr)

    def draw_help(self) -> None:
        if self.w < 74:
            line1 = "arrows speed  +/- 5  space pause  m MAX  r reset  q quit"
            line2 = "1-4 algo  green=verified  red=changed"
        else:
            line1 = (
                f"[{self.g.left}/{self.g.right}] speed   [Home/End] 1/100   "
                "[space] pause   [m] MAX   [r] reset   [q] quit"
            )
            line2 = "[1-4] algorithm   [+/-] speed ±5   green=verified   red=just changed"
        self.put(self.h - 3, 1, line1, self.ui["dim"])
        self.put(self.h - 2, 1, line2, self.ui["dim"])

    def draw(self, now: float) -> None:
        self.draw_header()
        self.rule(1)
        self.draw_speed(2)
        self.draw_time(3)
        self.rule(4)

        y = 5
        show_formula = self.h >= 22
        self.draw_digits(y, y + 1, y + 2)
        y += 4
        self.draw_process(y, y + 1, y + 2 if show_formula else None)
        if show_formula:
            y += 3
        else:
            y += 2
        y += 1
        self.draw_charts(y)
        y += 3

        if self.h >= 23:
            self.draw_state(y)
            self.draw_tabs(y + 1)
            self.rule(y + 2)
            trace_start = y + 3
        else:
            self.draw_state(y)
            trace_start = y + 2

        help_start = self.h - 3
        trace_room = max(0, help_start - trace_start)
        self.draw_trace(trace_start, min(5, trace_room))
        self.draw_help()


# ---------------------------------------------------------------------------
# headless modes and entry point
# ---------------------------------------------------------------------------

CURSES_KEYS = None


def import_curses():
    global curses, CURSES_KEYS
    if CURSES_KEYS is None:
        import curses as _curses

        curses = _curses
        CURSES_KEYS = True
    return curses


def list_algorithms(lib) -> int:
    for i in range(lib.pi_algorithm_count()):
        print(f"{i}  {_text(lib.pi_algorithm_name(i)):<16} {_text(lib.pi_algorithm_formula(i))}")
    return 0


def self_test(lib) -> int:
    steps = [1000, 100000, 14, 5]
    minimum = [2, 10, 15, 15]
    ok = True
    for i in range(lib.pi_algorithm_count()):
        ctx = lib.pi_create(i)
        if not ctx:
            print(f"FAIL: cannot create algorithm {i}", file=sys.stderr)
            return 1
        lib.pi_step(ctx, steps[i])
        snap = PiSnapshot()
        lib.pi_snapshot(ctx, ctypes.byref(snap))
        row = {
            "algorithm": _text(snap.name),
            "iterations": snap.iter,
            "digits": snap.exact_digits,
            "pi": _text(snap.pi_text),
            "expr": _text(snap.expr),
        }
        print(json.dumps(row))
        if snap.exact_digits < minimum[i]:
            print(
                f"FAIL: {row['algorithm']} only {snap.exact_digits} digits "
                f"(expected {minimum[i]})",
                file=sys.stderr,
            )
            ok = False
        lib.pi_destroy(ctx)
    return 0 if ok else 1


def run_app(stdscr, lib, args) -> None:
    import_curses()
    app = App(stdscr, lib, args.algo_index, args.level, args.max)
    stdscr.nodelay(True)
    stdscr.keypad(True)
    try:
        curses.curs_set(0)
    except curses.error:
        pass

    last = time.perf_counter()
    try:
        while not app.quit:
            now = time.perf_counter()
            dt = min(0.20, now - last)
            last = now
            app.handle_keys()
            if not app.paused and not app.converged:
                app.active += dt
                app.advance(dt)
            if now - app.last_draw >= FRAME:
                app.render(now)
                app.last_draw = now
            time.sleep(0.004)
    finally:
        if app.ctx:
            lib.pi_destroy(app.ctx)
            app.ctx = None


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Pi TUI Lab: watch pi algorithms converge in the terminal.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "controls: 1-4 algorithm | left/right speed | +/- speed 5 | "
            "Home/End min/max | space pause | m MAX | r reset | q quit"
        ),
    )
    parser.add_argument("--lib", help="path to libpi_core.so")
    parser.add_argument("--algo", default="leibniz", help="initial algorithm name")
    parser.add_argument("--level", type=int, default=1, help="initial speed level (1-100)")
    parser.add_argument("--max", action="store_true", help="start in MAX mode")
    parser.add_argument("--self-test", action="store_true", help="run the C bridge headlessly")
    parser.add_argument("--list-algorithms", action="store_true", help="show algorithm ids")
    parser.add_argument("--version", action="version", version=f"pi-tui-lab {VERSION}")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        lib = load_core(args.lib)
    except RuntimeError as exc:
        print(f"pi-tui: {exc}", file=sys.stderr)
        return 1

    if args.list_algorithms:
        return list_algorithms(lib)
    if args.self_test:
        return self_test(lib)

    if not 1 <= args.level <= 100:
        print("pi-tui: --level must be between 1 and 100", file=sys.stderr)
        return 2

    aliases = {
        "leibniz": 0,
        "nilakantha": 1,
        "machin": 2,
        "gauss": 3,
        "gauss-legendre": 3,
        "gauss_legendre": 3,
    }
    names = [_text(lib.pi_algorithm_name(i)).lower() for i in range(lib.pi_algorithm_count())]
    key = args.algo.lower()
    if key in names:
        args.algo_index = names.index(key)
    elif key in aliases:
        args.algo_index = aliases[key]
    else:
        print(
            f"pi-tui: unknown algorithm '{args.algo}' (choose from: {', '.join(names)})",
            file=sys.stderr,
        )
        return 2

    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass
    try:
        import_curses()
    except ImportError:
        print("pi-tui: Python curses module is not available", file=sys.stderr)
        return 1
    try:
        curses.wrapper(run_app, lib, args)
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
