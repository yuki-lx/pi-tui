# Pi TUI Lab

An interactive terminal laboratory for watching π being computed.

Four algorithms run one step at a time. The screen shows the formula, the
current term and partial sum, the algorithm's internal variables, the digits
that are already correct, and two convergence charts. Speed is adjustable on a
100-level logarithmic scale, from one step per second to about one million
steps per second.

```text
  π TUI LAB   Leibniz                                                  RUNNING
───────────────────────────────────────────────────────────────────────────────
  speed ← ███████████████████████████ →  100/100  target 1.00M/s  actual 1.00M/s
  time 00:02.9   steps 2,894,497   error 3.45e-07
───────────────────────────────────────────────────────────────────────────────
  π 3.141592999072963544
  ref  3.14159265358979323846264338327950288419716939937510
  verified ✓✓✓✓✓✓············   6/18 digits

  step  2,894,497 term = +4/5788993 = +6.909665e-07
  detail  sum = 3.141592999072963544  (above pi)
  formula pi = 4 * sum( (-1)^k / (2k+1) )

  digits       ▁▁▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▂▃▂▃▃▃▃▃▃▃▃▂▂▂▃▂▃▂▂▃▃▂▂▂▃▂▂▂▃▃▃
  logerr       ▁▁▂▂▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃▃

  state  denom=5.79e+06  term=6.91e-07  sum=3.142
 [1] Leibniz  [2] Nilakantha  [3] Machin  [4] Gauss-Legendre
───────────────────────────────────────────────────────────────────────────────
  recent #  2,859,148  term = -4/5718295 = -6.995092e-07
         #  2,894,497  term = +4/5788993 = +6.909665e-07
 [←/→] speed   [Home/End] 1/100   [space] pause   [m] MAX   [r] reset   [q] quit
 [1-4] algorithm   [+/-] speed ±5   green=verified   red=just changed
```

The digits chart is deliberately not smoothed: with Leibniz you can watch the
verified count go up *and down* as the alternating series overshoots π.

## Algorithms

| Algorithm | Formula | Convergence | Internal state |
|---|---|---|---|
| Leibniz | `π = 4 Σ (-1)^k / (2k+1)` | slow, oscillating, `~1/n` | denominator, last term, sum |
| Nilakantha | `π = 3 + 4 Σ (-1)^k / ((2k+2)(2k+3)(2k+4))` | `~1/n³` | denominator, last term, sum |
| Machin | `π = 16 atan(1/5) - 4 atan(1/239)` | fast, `~1/25^k` | both arctan sums, both last terms |
| Gauss-Legendre | `a,b,t,p` iteration | quadratic: digits roughly double | a, b, t, p |

All arithmetic uses C `long double`, which gives about 18 correct decimal
digits on x86-64. Machin is capped at 20 terms and Gauss-Legendre at 16
iterations; both are already exact to the limit at that point. No GMP or
arbitrary-precision backend is used, so the demo stays dependency-free.

## Build

Requirements: a C11 compiler, `make`, `autoconf`, `automake`, `libtool`,
Python 3.8+ with the standard `curses` module.

On Debian/Ubuntu:

```sh
sudo apt-get install build-essential autoconf automake libtool python3
```

From a fresh clone:

```sh
./autogen.sh
./configure
make
make check
./pi-tui
```

Install it globally (library, header, Python TUI):

```sh
sudo make install
pi-tui
```

`make distcheck` rebuilds from the release tarball, installs into a temporary
prefix, runs the tests and uninstalls again.

## Controls

| Key | Action |
|---|---|
| `1`-`4` | switch algorithm |
| `←` / `→` | speed -1 / +1 level |
| `+` / `-` | speed ±5 levels |
| `Home` / `End` | slowest / fastest level |
| `space` | pause / resume |
| `m` | MAX mode: compute until a 10 ms frame budget is used |
| `r` | reset the current algorithm |
| `q` | quit |

Shift+arrow is also mapped to ±5 where the terminal reports it.

## Speed scale

Level 1 is exactly one step per second. Level 100 is one million steps per
second. The mapping is logarithmic:

```text
steps/s = 1_000_000 ** ((level - 1) / 99)
```

Level 50 is therefore about 1k steps/s. The status line shows both the target
and the measured rate, so a slow algorithm or an overloaded machine is visible.
MAX mode ignores the level and keeps calling the C core in short batches; the
measured rate is the honest throughput (typically 1-3M steps/s on this phone).

## What the screen shows

- **Digits**: verified prefix in green, the first uncertain digit in yellow,
  digits that changed since the previous frame flash red.
- **Verified bar**: 18 check marks; the next position is the yellow frontier.
- **Process**: the current step number, term formula, partial sum (or
  Gauss-Legendre's `a,b,t,p`), and the algorithm's formula.
- **Charts**: digit-count history and `-log10(error)` history.
- **Recent**: the last few distinct steps, so a slow computation reads like a
  trace rather than a single overwritten value.
- **State**: algorithm-specific intermediate variables.

At 64×22 the layout keeps the main panels but drops the algorithm tabs and
limits the state line to three values; below 64×22 it asks for a larger
terminal.

## How the pieces fit

```text
src/pi_core.c        C algorithms -> PiSnapshot (numbers, text, state)
        ^
        | ctypes
python/pi_tui.py     curses UI, scheduler, history, speed control
        ^
        | subprocess
tests/test_pi.py     ctypes ABI tests + headless TUI self-test
tests/test_core.c    pure C API tests
```

The C core owns all arithmetic, state and decimal formatting. Python never
computes π; it decides how many steps to request, renders the snapshot, and
records history. This keeps the hot loop in C and the pretty terminal code in
Python.

`pi-tui --self-test` exercises the ctypes bridge without starting curses and
prints one JSON line per algorithm. `pi-tui --list-algorithms` is a quick
reference.

## Project layout

```text
autogen.sh              bootstrap (autoreconf)
configure.ac            autoconf + libtool + Python detection
Makefile.am             top-level build and TUI install rule
pi-tui                  in-tree launcher
src/pi_core.c           four algorithms, snapshot and formatting
src/pi_core.h           public C ABI
src/Makefile.am         shared library libpi_core
python/pi_tui.py        curses TUI + ctypes bridge
tests/test_core.c       C API tests
tests/test_pi.py        ctypes/ABI and headless CLI tests
docs/ALGORITHMS.md      formulas, state variables, convergence notes
```

## Testing

```sh
make check       # C test + Python tests (ctypes and --self-test)
make distcheck   # tarball, out-of-tree build, install, test, uninstall
```

The Python tests load the exact shared library through ctypes and check each
algorithm's step count, precision and intermediate state. They also run the
headless `--self-test` path used by users who only want to validate the build.

## Ideas for later

- arbitrary precision (GMP) with Chudnovsky and binary splitting
- a Monte Carlo algorithm with a scatter-plot panel
- an algorithm race / benchmark screen comparing iterations to 10 digits
- exporting a run as JSON or a small SVG chart

## License

MIT. See [LICENSE](LICENSE).
