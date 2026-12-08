/*
 * pi_core.c -- four pi algorithms behind one small stepping interface.
 *
 * The core only does arithmetic and produces a snapshot; the terminal UI
 * lives in Python (python/pi_tui.py) and talks to this library via ctypes.
 *
 * Copyright (c) 2026 yuki-lx
 * SPDX-License-Identifier: MIT
 */
#define _POSIX_C_SOURCE 200809L

#include "pi_core.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define REFERENCE "3.14159265358979323846264338327950288419716939937510"
#define PI_LD 3.14159265358979323846264338327950288L

#define MACHIN_CAP 20u
#define GAUSS_CAP 16u

struct PiContext {
    int algorithm;
    uint64_t iter;
    long double pi;
    long double delta;

    long double sum;        /* Leibniz, Nilakantha, Machin A */
    long double sum_b;      /* Machin B */
    long double term;
    long double term_b;
    long double pow5;
    long double pow239;

    long double a, b, t, p; /* Gauss-Legendre */
    long double prev_pi;

    long double state[PI_STATE_COUNT];
    char labels[PI_STATE_COUNT][PI_STATE_LABEL];
    char expr[PI_EXPR_SIZE];
    char detail[PI_EXPR_SIZE];

    int last_digits;
};

struct Algorithm {
    const char *name;
    const char *formula;
    uint64_t cap;
    void (*reset)(PiContext *);
    void (*step)(PiContext *, uint64_t);
    void (*describe)(PiContext *);
};

static long double signed_unit(uint64_t k)
{
    return (k & 1u) ? -1.0L : 1.0L;
}

static int digits_for(const char *text)
{
    const char *got = strchr(text, '.');
    const char *ref = strchr(REFERENCE, '.');
    int digits = 0;

    if (got == NULL || ref == NULL)
        return 0;
    got++;
    ref++;
    while (*got != '\0' && *got == *ref && digits < 18) {
        digits++;
        got++;
        ref++;
    }
    return digits;
}

static void copy_text(char *dst, size_t size, const char *src)
{
    if (size == 0)
        return;
    snprintf(dst, size, "%s", src);
}

/* ------------------------------------------------------------------ */
/* Leibniz: pi = 4 * sum((-1)^k / (2k+1))                              */
/* ------------------------------------------------------------------ */

static void leibniz_reset(PiContext *ctx)
{
    ctx->iter = 0;
    ctx->sum = 0.0L;
    ctx->pi = 0.0L;
    ctx->delta = 0.0L;
    ctx->term = 0.0L;
    copy_text(ctx->labels[0], PI_STATE_LABEL, "denominator");
    copy_text(ctx->labels[1], PI_STATE_LABEL, "last term");
    copy_text(ctx->labels[2], PI_STATE_LABEL, "sum");
    copy_text(ctx->labels[3], PI_STATE_LABEL, "terms");
}

static void leibniz_step(PiContext *ctx, uint64_t count)
{
    uint64_t i;

    for (i = 0; i < count; i++) {
        long double denom = (long double)(2u * ctx->iter + 1u);
        long double term = 4.0L / denom;

        if (ctx->iter & 1u)
            term = -term;
        ctx->sum += term;
        ctx->delta = term;
        ctx->term = term;
        ctx->iter++;
    }
    ctx->pi = ctx->sum;
}

static void leibniz_describe(PiContext *ctx)
{
    uint64_t k = ctx->iter > 0 ? ctx->iter - 1u : 0u;
    unsigned long long denom = (unsigned long long)(2u * k + 1u);
    long double term = 4.0L / (long double)denom;

    if (k & 1u)
        term = -term;
    ctx->state[0] = (long double)denom;
    ctx->state[1] = term;
    ctx->state[2] = ctx->sum;
    ctx->state[3] = (long double)ctx->iter;
    snprintf(ctx->expr, sizeof ctx->expr,
             "term = %c4/%llu = %+.6Le",
             (k & 1u) ? '-' : '+', denom, term);
    snprintf(ctx->detail, sizeof ctx->detail,
             "sum = %.18Lf  (%s pi)",
             ctx->sum, ctx->sum > PI_LD ? "above" : "below");
}

/* ------------------------------------------------------------------ */
/* Nilakantha: pi = 3 + 4 * sum((-1)^k / ((2k+2)(2k+3)(2k+4)))         */
/* ------------------------------------------------------------------ */

static void nilakantha_reset(PiContext *ctx)
{
    ctx->iter = 0;
    ctx->sum = 3.0L;
    ctx->pi = 3.0L;
    ctx->delta = 0.0L;
    ctx->term = 0.0L;
    copy_text(ctx->labels[0], PI_STATE_LABEL, "denominator");
    copy_text(ctx->labels[1], PI_STATE_LABEL, "last term");
    copy_text(ctx->labels[2], PI_STATE_LABEL, "sum");
    copy_text(ctx->labels[3], PI_STATE_LABEL, "terms");
}

static void nilakantha_step(PiContext *ctx, uint64_t count)
{
    uint64_t i;

    for (i = 0; i < count; i++) {
        long double x = (long double)(2u * ctx->iter + 2u);
        long double denom = x * (x + 1.0L) * (x + 2.0L);
        long double term = 4.0L / denom;

        if (ctx->iter & 1u)
            term = -term;
        ctx->sum += term;
        ctx->delta = term;
        ctx->term = term;
        ctx->iter++;
    }
    ctx->pi = ctx->sum;
}

static void nilakantha_describe(PiContext *ctx)
{
    uint64_t k = ctx->iter > 0 ? ctx->iter - 1u : 0u;
    unsigned long long x = (unsigned long long)(2u * k + 2u);
    unsigned long long denom = x * (x + 1u) * (x + 2u);
    long double term = 4.0L / (long double)denom;

    if (k & 1u)
        term = -term;
    ctx->state[0] = (long double)denom;
    ctx->state[1] = term;
    ctx->state[2] = ctx->sum;
    ctx->state[3] = (long double)ctx->iter;
    snprintf(ctx->expr, sizeof ctx->expr,
             "term = %c4/(%llu*%llu*%llu) = %+.6Le",
             (k & 1u) ? '-' : '+', x, x + 1u, x + 2u, term);
    snprintf(ctx->detail, sizeof ctx->detail,
             "sum = 3 + ... = %.18Lf  (%s pi)",
             ctx->sum, ctx->sum > PI_LD ? "above" : "below");
}

/* ------------------------------------------------------------------ */
/* Machin: pi = 16*atan(1/5) - 4*atan(1/239)                           */
/* ------------------------------------------------------------------ */

static void machin_reset(PiContext *ctx)
{
    ctx->iter = 0;
    ctx->sum = 0.0L;
    ctx->sum_b = 0.0L;
    ctx->pow5 = 1.0L / 5.0L;
    ctx->pow239 = 1.0L / 239.0L;
    ctx->term = 0.0L;
    ctx->term_b = 0.0L;
    ctx->pi = 0.0L;
    ctx->delta = 0.0L;
    copy_text(ctx->labels[0], PI_STATE_LABEL, "atan(1/5)");
    copy_text(ctx->labels[1], PI_STATE_LABEL, "atan(1/239)");
    copy_text(ctx->labels[2], PI_STATE_LABEL, "term A");
    copy_text(ctx->labels[3], PI_STATE_LABEL, "term B");
}

static void machin_step(PiContext *ctx, uint64_t count)
{
    uint64_t i;

    for (i = 0; i < count; i++) {
        long double denom = (long double)(2u * ctx->iter + 1u);
        long double sign = signed_unit(ctx->iter);
        long double ta = sign * ctx->pow5 / denom;
        long double tb = sign * ctx->pow239 / denom;

        ctx->sum += ta;
        ctx->sum_b += tb;
        ctx->term = ta;
        ctx->term_b = tb;
        ctx->delta = 16.0L * ta - 4.0L * tb;
        ctx->pow5 /= 25.0L;
        ctx->pow239 /= 57121.0L;
        ctx->iter++;
        ctx->pi = 16.0L * ctx->sum - 4.0L * ctx->sum_b;
    }
}

static void machin_describe(PiContext *ctx)
{
    uint64_t k = ctx->iter > 0 ? ctx->iter - 1u : 0u;

    ctx->state[0] = ctx->sum;
    ctx->state[1] = ctx->sum_b;
    ctx->state[2] = ctx->term;
    ctx->state[3] = ctx->term_b;
    snprintf(ctx->expr, sizeof ctx->expr,
             "atan(1/5) %c 1/(%llu*5^%llu) = %+.6Le",
             (k & 1u) ? '-' : '+',
             (unsigned long long)(2u * k + 1u),
             (unsigned long long)(2u * k + 1u),
             ctx->term);
    snprintf(ctx->detail, sizeof ctx->detail,
             "pi = 16*A - 4*B = %.18Lf", ctx->pi);
}

/* ------------------------------------------------------------------ */
/* Gauss-Legendre: quadratic convergence                               */
/* ------------------------------------------------------------------ */

static void gauss_reset(PiContext *ctx)
{
    ctx->iter = 0;
    ctx->a = 1.0L;
    ctx->b = 1.0L / sqrtl(2.0L);
    ctx->t = 0.25L;
    ctx->p = 1.0L;
    ctx->pi = (ctx->a + ctx->b) * (ctx->a + ctx->b) / (4.0L * ctx->t);
    ctx->prev_pi = ctx->pi;
    ctx->delta = 0.0L;
    copy_text(ctx->labels[0], PI_STATE_LABEL, "a");
    copy_text(ctx->labels[1], PI_STATE_LABEL, "b");
    copy_text(ctx->labels[2], PI_STATE_LABEL, "t");
    copy_text(ctx->labels[3], PI_STATE_LABEL, "p");
}

static void gauss_step(PiContext *ctx, uint64_t count)
{
    uint64_t i;

    for (i = 0; i < count; i++) {
        long double an = (ctx->a + ctx->b) * 0.5L;
        long double bn = sqrtl(ctx->a * ctx->b);
        long double d = ctx->a - an;

        ctx->t -= ctx->p * d * d;
        ctx->a = an;
        ctx->b = bn;
        ctx->p *= 2.0L;
        ctx->prev_pi = ctx->pi;
        ctx->pi = (ctx->a + ctx->b) * (ctx->a + ctx->b) / (4.0L * ctx->t);
        ctx->delta = ctx->pi - ctx->prev_pi;
        ctx->iter++;
    }
}

static void gauss_describe(PiContext *ctx)
{
    ctx->state[0] = ctx->a;
    ctx->state[1] = ctx->b;
    ctx->state[2] = ctx->t;
    ctx->state[3] = ctx->p;
    snprintf(ctx->expr, sizeof ctx->expr,
             "a'=(a+b)/2  b'=sqrt(a*b)  t'=t-p(a-a')^2  p'=2p");
    snprintf(ctx->detail, sizeof ctx->detail,
             "a=%.12Lg b=%.12Lg t=%.12Lg p=%.12Lg",
             ctx->a, ctx->b, ctx->t, ctx->p);
}

/* ------------------------------------------------------------------ */

static const struct Algorithm algorithms[] = {
    {"Leibniz", "pi = 4 * sum( (-1)^k / (2k+1) )",
     0, leibniz_reset, leibniz_step, leibniz_describe},
    {"Nilakantha", "pi = 3 + 4 * sum( (-1)^k / ((2k+2)(2k+3)(2k+4)) )",
     0, nilakantha_reset, nilakantha_step, nilakantha_describe},
    {"Machin", "pi = 16*atan(1/5) - 4*atan(1/239)",
     MACHIN_CAP, machin_reset, machin_step, machin_describe},
    {"Gauss-Legendre", "a,b,t,p iteration; digits roughly double each round",
     GAUSS_CAP, gauss_reset, gauss_step, gauss_describe}
};

#define ALGORITHM_COUNT ((int)(sizeof algorithms / sizeof algorithms[0]))

int pi_algorithm_count(void)
{
    return ALGORITHM_COUNT;
}

const char *pi_algorithm_name(int algorithm)
{
    if (algorithm < 0 || algorithm >= ALGORITHM_COUNT)
        return NULL;
    return algorithms[algorithm].name;
}

const char *pi_algorithm_formula(int algorithm)
{
    if (algorithm < 0 || algorithm >= ALGORITHM_COUNT)
        return NULL;
    return algorithms[algorithm].formula;
}

int pi_algorithm_id(const char *name)
{
    int i;

    if (name == NULL)
        return -1;
    for (i = 0; i < ALGORITHM_COUNT; i++) {
        if (strcmp(name, algorithms[i].name) == 0)
            return i;
    }
    return -1;
}

PiContext *pi_create(int algorithm)
{
    PiContext *ctx;

    if (algorithm < 0 || algorithm >= ALGORITHM_COUNT)
        return NULL;
    ctx = calloc(1, sizeof *ctx);
    if (ctx == NULL)
        return NULL;
    ctx->algorithm = algorithm;
    algorithms[algorithm].reset(ctx);
    return ctx;
}

void pi_destroy(PiContext *ctx)
{
    free(ctx);
}

void pi_reset(PiContext *ctx)
{
    if (ctx == NULL)
        return;
    algorithms[ctx->algorithm].reset(ctx);
    ctx->last_digits = 0;
}

uint64_t pi_step(PiContext *ctx, uint64_t count)
{
    const struct Algorithm *algorithm;
    uint64_t done = count;

    if (ctx == NULL || count == 0)
        return 0;
    algorithm = &algorithms[ctx->algorithm];
    if (algorithm->cap != 0) {
        if (ctx->iter >= algorithm->cap)
            return 0;
        if (count > algorithm->cap - ctx->iter)
            done = algorithm->cap - ctx->iter;
    }
    algorithm->step(ctx, done);
    return done;
}

void pi_snapshot(PiContext *ctx, PiSnapshot *out)
{
    const struct Algorithm *algorithm;
    int i;

    if (ctx == NULL || out == NULL)
        return;
    algorithm = &algorithms[ctx->algorithm];
    algorithm->describe(ctx);

    memset(out, 0, sizeof *out);
    out->iter = ctx->iter;
    out->pi = (double)ctx->pi;
    out->delta = (double)ctx->delta;
    out->error = (double)fabsl(ctx->pi - PI_LD);
    snprintf(out->pi_text, sizeof out->pi_text, "%.18Lf", ctx->pi);
    snprintf(out->ref_text, sizeof out->ref_text, "%s", REFERENCE);
    out->exact_digits = digits_for(out->pi_text);
    out->digit_jumped = out->exact_digits > ctx->last_digits;
    out->converged = (algorithm->cap != 0 && ctx->iter >= algorithm->cap)
                     || out->exact_digits >= 18;
    ctx->last_digits = out->exact_digits;

    copy_text(out->name, sizeof out->name, algorithm->name);
    copy_text(out->formula, sizeof out->formula, algorithm->formula);
    copy_text(out->expr, sizeof out->expr, ctx->expr);
    copy_text(out->detail, sizeof out->detail, ctx->detail);

    for (i = 0; i < PI_STATE_COUNT; i++) {
        out->state[i] = (double)ctx->state[i];
        copy_text(out->state_label[i], PI_STATE_LABEL, ctx->labels[i]);
    }
}
