#!/usr/bin/env python3
"""Tests for the Pi TUI Lab Python glue.

The C core is exercised through the same ctypes ABI the TUI uses, and the
headless `--self-test` path checks that the Python bridge can create, step and
snapshot every algorithm.  No curses screen is needed.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

STATE_COUNT = 4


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


def text(buf: bytes) -> str:
    return bytes(buf).decode("utf-8", "replace").split("\x00", 1)[0]


def find_library() -> Path:
    env = os.environ.get("PI_CORE_LIB")
    if env:
        return Path(env)
    here = Path(__file__).resolve().parent.parent
    return here / "src" / ".libs" / "libpi_core.so"


LIB_PATH = find_library()
TUI = Path(os.environ.get("PI_TUI", Path(__file__).resolve().parent.parent / "python" / "pi_tui.py"))


def load() -> ctypes.CDLL:
    lib = ctypes.CDLL(str(LIB_PATH))
    lib.pi_create.argtypes = [ctypes.c_int]
    lib.pi_create.restype = ctypes.c_void_p
    lib.pi_destroy.argtypes = [ctypes.c_void_p]
    lib.pi_reset.argtypes = [ctypes.c_void_p]
    lib.pi_reset.restype = None
    lib.pi_step.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
    lib.pi_step.restype = ctypes.c_uint64
    lib.pi_snapshot.argtypes = [ctypes.c_void_p, ctypes.POINTER(PiSnapshot)]
    lib.pi_algorithm_count.restype = ctypes.c_int
    lib.pi_algorithm_name.argtypes = [ctypes.c_int]
    lib.pi_algorithm_name.restype = ctypes.c_char_p
    lib.pi_algorithm_formula.argtypes = [ctypes.c_int]
    lib.pi_algorithm_formula.restype = ctypes.c_char_p
    lib.pi_algorithm_id.argtypes = [ctypes.c_char_p]
    lib.pi_algorithm_id.restype = ctypes.c_int
    return lib


class CoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = load()

    def snapshot(self, lib, ctx) -> PiSnapshot:
        snap = PiSnapshot()
        lib.pi_snapshot(ctx, ctypes.byref(snap))
        return snap

    def test_algorithms_are_exposed(self) -> None:
        self.assertEqual(self.lib.pi_algorithm_count(), 4)
        names = [text(self.lib.pi_algorithm_name(i)) for i in range(4)]
        self.assertEqual(names, ["Leibniz", "Nilakantha", "Machin", "Gauss-Legendre"])
        for i, name in enumerate(names):
            self.assertTrue(text(self.lib.pi_algorithm_formula(i)))
            self.assertEqual(self.lib.pi_algorithm_id(name.encode()), i)
        self.assertEqual(self.lib.pi_algorithm_id(b"nope"), -1)

    def test_leibniz_intermediate_state(self) -> None:
        ctx = self.lib.pi_create(0)
        self.assertTrue(ctx)
        try:
            self.assertEqual(int(self.lib.pi_step(ctx, 1000)), 1000)
            snap = self.snapshot(self.lib, ctx)
            self.assertEqual(snap.iter, 1000)
            self.assertGreaterEqual(snap.exact_digits, 2)
            self.assertLess(snap.error, 1.0)
            self.assertIn("term", text(snap.expr))
            self.assertIn("sum", text(snap.detail))
            self.assertEqual(text(snap.state_label[0]), "denominator")

            self.lib.pi_reset(ctx)
            reset = self.snapshot(self.lib, ctx)
            self.assertEqual(reset.iter, 0)
            self.assertEqual(reset.exact_digits, 0)
        finally:
            self.lib.pi_destroy(ctx)

    def test_nilakantha_reaches_precision(self) -> None:
        ctx = self.lib.pi_create(1)
        try:
            self.assertEqual(int(self.lib.pi_step(ctx, 100000)), 100000)
            snap = self.snapshot(self.lib, ctx)
            self.assertGreaterEqual(snap.exact_digits, 12)
            self.assertAlmostEqual(snap.pi, 3.141592653589793, places=11)
        finally:
            self.lib.pi_destroy(ctx)

    def test_machin_caps_and_converges(self) -> None:
        ctx = self.lib.pi_create(2)
        try:
            taken = int(self.lib.pi_step(ctx, 1000))
            self.assertLessEqual(taken, 20)
            snap = self.snapshot(self.lib, ctx)
            self.assertEqual(snap.iter, 20)
            self.assertEqual(snap.digit_jumped in (0, 1), True)
            self.assertGreaterEqual(snap.exact_digits, 15)
            self.assertEqual(snap.converged, 1)
            self.assertAlmostEqual(snap.pi, 3.141592653589793, places=12)
        finally:
            self.lib.pi_destroy(ctx)

    def test_gauss_legendre_state(self) -> None:
        ctx = self.lib.pi_create(3)
        try:
            self.assertEqual(int(self.lib.pi_step(ctx, 32)), 16)
            snap = self.snapshot(self.lib, ctx)
            self.assertEqual(snap.iter, 16)
            self.assertGreaterEqual(snap.exact_digits, 15)
            self.assertEqual([text(x) for x in snap.state_label], ["a", "b", "t", "p"])
            self.assertIn("sqrt", text(snap.expr))
        finally:
            self.lib.pi_destroy(ctx)

    def test_invalid_algorithm(self) -> None:
        self.assertFalse(self.lib.pi_create(-1))
        self.assertFalse(self.lib.pi_create(99))


class HeadlessCliTest(unittest.TestCase):
    def run_tui(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["PI_CORE_LIB"] = str(LIB_PATH)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run(
            [sys.executable, str(TUI), *args],
            capture_output=True,
            text=True,
            timeout=30,
            env=env,
            check=False,
        )

    def test_self_test_covers_all_algorithms(self) -> None:
        proc = self.run_tui("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rows = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        self.assertEqual(len(rows), 4)
        self.assertEqual([row["algorithm"] for row in rows],
                         ["Leibniz", "Nilakantha", "Machin", "Gauss-Legendre"])
        self.assertGreaterEqual(rows[2]["digits"], 15)
        self.assertGreaterEqual(rows[3]["digits"], 15)

    def test_list_algorithms(self) -> None:
        proc = self.run_tui("--list-algorithms")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for name in ("Leibniz", "Nilakantha", "Machin", "Gauss-Legendre"):
            self.assertIn(name, proc.stdout)

    def test_rejects_bad_level_and_algorithm(self) -> None:
        bad_level = self.run_tui("--level", "0")
        self.assertEqual(bad_level.returncode, 2)
        self.assertIn("between 1 and 100", bad_level.stderr)

        bad_algo = self.run_tui("--algo", "nope")
        self.assertEqual(bad_algo.returncode, 2)
        self.assertIn("unknown algorithm", bad_algo.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
