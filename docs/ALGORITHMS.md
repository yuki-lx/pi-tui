# Algorithms and state

All four algorithms share one stepping interface in `src/pi_core.c`. A step
advances the arithmetic and leaves text/state for the UI; `pi_snapshot()`
formats one immutable view.

## Shared measurement

- `pi_text` is the approximation formatted with `%.18Lf` (18 decimals).
- `exact_digits` is the length of the common prefix with a 50-digit reference
  string, after the decimal point. It is capped at 18.
- `error` is `|pi - reference|` computed in `long double`; when it rounds to
  zero the UI prints `<1e-19`.
- `digit_jumped` is true when `exact_digits` grew since the previous snapshot.
- `converged` becomes true at the algorithm cap or at 18 verified digits.

The reference prefix is:

```text
3.14159265358979323846264338327950288419716939937510
```

## Leibniz

```text
π = 4 * (1/1 - 1/3 + 1/5 - 1/7 + ...)
```

The partial sums alternate above and below π. The error of the partial sum is
roughly the size of the next term, so progress is slow (`~1/n`) and the
verified digit count can move both up and down. This is intentional: it is the
clearest way to see an alternating series converge.

State: `denominator = 2k+1`, `last term`, `sum`.

## Nilakantha

```text
π = 3 + 4 * (1/(2·3·4) - 1/(4·5·6) + 1/(6·7·8) - ...)
```

Same idea as Leibniz but each term is cubic in the index, so the error falls as
`~1/n³`. At 100k steps it already reaches 14 verified digits. State:
`denominator`, `last term`, `sum`.

## Machin

```text
π = 16·atan(1/5) - 4·atan(1/239)
atan(1/x) = 1/x - 1/(3x³) + 1/(5x⁵) - ...
```

Each step adds one term to both arctan series. The `1/5` series dominates the
error and gains roughly one decimal digit per half term. The core caps the
algorithm at 20 terms, by which point `long double` cannot represent more
digits. State: `A = atan(1/5)` partial sum, `B = atan(1/239)` partial sum,
`term A`, `term B`.

## Gauss-Legendre

Initialize:

```text
a = 1
b = 1/√2
t = 1/4
p = 1
```

Each iteration:

```text
a' = (a + b) / 2
b' = √(a·b)
t' = t - p·(a - a')²
a, b, t = a', b', t'
p' = 2p
π ≈ (a + b)² / (4t)
```

The number of correct digits roughly doubles each round: 3 iterations are
enough for 18 digits with `long double`. The core caps at 16 iterations; the
extra rounds only exercise the floating-point limit. State: `a`, `b`, `t`, `p`.

## Speed scheduling

The Python layer owns time. Let `sps(level) = 1e6^((level-1)/99)`:

- level 1: 1 step/s;
- level 50: ~1k steps/s;
- level 100: 1M steps/s.

Each frame accumulates `dt * sps` and asks the C core for that many steps.
MAX mode instead calls the core in 10k-step chunks until a ~10 ms frame budget
is used, then renders at up to 30 FPS. The measured rate is computed over a
0.5 s window from the number of steps actually taken, which matters for capped
algorithms and for slow hardware.

## Adding an algorithm

1. Add reset / step / describe functions in `src/pi_core.c`.
2. Append an entry to `algorithms[]` with a name, formula, cap and functions.
3. Add its TUI alias in `python/pi_tui.py` (optional; the numeric keys are
   generated from `pi_algorithm_count()`).
4. Add a threshold test in `tests/test_pi.py` and, if useful, a C check in
   `tests/test_core.c`.
