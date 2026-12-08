/*
 * pi_core.h -- shared C core for the Pi TUI Lab.
 *
 * Copyright (c) 2026 yuki-lx
 * SPDX-License-Identifier: MIT
 */
#ifndef PI_CORE_H
#define PI_CORE_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define PI_STATE_COUNT 4
#define PI_STATE_LABEL 24
#define PI_TEXT_SIZE 64
#define PI_EXPR_SIZE 192
#define PI_NAME_SIZE 32
#define PI_FORMULA_SIZE 96

/*
 * One immutable view of the computation at the current step.
 * `state` / `state_label` are algorithm-specific (for example a, b, t, p
 * for Gauss-Legendre, or the current term and partial sum for Leibniz).
 */
typedef struct {
    uint64_t iter;
    double pi;              /* approximate value, for charts */
    double delta;           /* last step contribution / change */
    double error;           /* |pi - reference| in long double */
    int exact_digits;       /* leading decimal digits matching the reference */
    int digit_jumped;       /* 1 if exact_digits grew since the last snapshot */
    int converged;          /* 1 when the algorithm cannot improve further */
    int _padding;
    double state[PI_STATE_COUNT];
    char state_label[PI_STATE_COUNT][PI_STATE_LABEL];
    char pi_text[PI_TEXT_SIZE];
    char ref_text[PI_TEXT_SIZE];
    char expr[PI_EXPR_SIZE];
    char detail[PI_EXPR_SIZE];
    char name[PI_NAME_SIZE];
    char formula[PI_FORMULA_SIZE];
} PiSnapshot;

typedef struct PiContext PiContext;

/* Algorithm ids: 0 = Leibniz, 1 = Nilakantha, 2 = Machin, 3 = Gauss-Legendre. */
int pi_algorithm_count(void);
const char *pi_algorithm_name(int algorithm);
const char *pi_algorithm_formula(int algorithm);
int pi_algorithm_id(const char *name);

PiContext *pi_create(int algorithm);
void pi_destroy(PiContext *ctx);

/* Reset to the algorithm's initial state. */
void pi_reset(PiContext *ctx);

/*
 * Advance at most `count` steps and return how many were actually taken.
 * Converged algorithms (Machin, Gauss-Legendre) stop at their iteration cap.
 */
uint64_t pi_step(PiContext *ctx, uint64_t count);

/* Fill `out` with the current step's values.  Also updates digit_jumped. */
void pi_snapshot(PiContext *ctx, PiSnapshot *out);

#ifdef __cplusplus
}
#endif

#endif /* PI_CORE_H */
