/* Unit tests for the C core, independent of the Python TUI. */
#include "pi_core.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

static int failures;

#define CHECK(cond, msg)                                        \
    do {                                                        \
        if (!(cond)) {                                          \
            fprintf(stderr, "FAIL: %s (%s:%d)\n",               \
                    (msg), __FILE__, __LINE__);                 \
            failures++;                                         \
        }                                                       \
    } while (0)

static int has_text(const char *s)
{
    return s != NULL && s[0] != '\0';
}

int main(void)
{
    PiContext *ctx;
    PiSnapshot snap;
    int i;

    CHECK(pi_algorithm_count() == 4, "four algorithms");
    for (i = 0; i < pi_algorithm_count(); i++) {
        const char *name = pi_algorithm_name(i);
        const char *formula = pi_algorithm_formula(i);

        CHECK(has_text(name), "algorithm name");
        CHECK(has_text(formula), "algorithm formula");
        CHECK(pi_algorithm_id(name) == i, "algorithm id round-trip");
    }
    CHECK(pi_algorithm_name(-1) == NULL, "bad algorithm id");
    CHECK(pi_create(-1) == NULL, "cannot create bad algorithm");
    CHECK(pi_create(99) == NULL, "cannot create out-of-range algorithm");

    /* Leibniz: one step at a time, with visible intermediate values. */
    ctx = pi_create(0);
    CHECK(ctx != NULL, "create Leibniz");
    pi_snapshot(ctx, &snap);
    CHECK(snap.iter == 0, "Leibniz starts at step 0");
    CHECK(snap.exact_digits == 0, "Leibniz starts with 0 digits");
    CHECK(has_text(snap.expr), "Leibniz has an expression");
    CHECK(has_text(snap.state_label[0]), "Leibniz has state labels");

    CHECK(pi_step(ctx, 1000) == 1000, "Leibniz takes 1000 steps");
    pi_snapshot(ctx, &snap);
    CHECK(snap.iter == 1000, "Leibniz step count");
    CHECK(snap.exact_digits >= 2, "Leibniz gets a couple of digits");
    CHECK(snap.error < 1.0, "Leibniz error shrinks");
    CHECK(strstr(snap.expr, "term") != NULL, "Leibniz expression mentions term");

    pi_step(ctx, 1);
    pi_snapshot(ctx, &snap);
    CHECK(snap.iter == 1001, "Leibniz increments one step");
    pi_reset(ctx);
    pi_snapshot(ctx, &snap);
    CHECK(snap.iter == 0, "Leibniz reset");

    CHECK(pi_step(ctx, 0) == 0, "zero steps is a no-op");
    pi_destroy(ctx);

    /* Nilakantha reaches useful precision quickly. */
    ctx = pi_create(1);
    CHECK(ctx != NULL, "create Nilakantha");
    CHECK(pi_step(ctx, 100000) == 100000, "Nilakantha steps");
    pi_snapshot(ctx, &snap);
    CHECK(snap.exact_digits >= 10, "Nilakantha reaches 10 digits");
    CHECK(fabs(snap.pi - 3.141592653589793) < 1e-10, "Nilakantha value");
    pi_destroy(ctx);

    /* Machin is capped and converges in a handful of terms. */
    ctx = pi_create(2);
    CHECK(ctx != NULL, "create Machin");
    CHECK(pi_step(ctx, 1000) <= 20, "Machin respects its cap");
    pi_snapshot(ctx, &snap);
    CHECK(snap.iter == 20, "Machin stops at the cap");
    CHECK(snap.converged == 1, "Machin reports convergence");
    CHECK(snap.exact_digits >= 15, "Machin reaches 15 digits");
    CHECK(fabs(snap.pi - 3.141592653589793) < 1e-12, "Machin value");
    pi_destroy(ctx);

    /* Gauss-Legendre converges quadratically. */
    ctx = pi_create(3);
    CHECK(ctx != NULL, "create Gauss-Legendre");
    CHECK(pi_step(ctx, 32) == 16, "Gauss respects its cap");
    pi_snapshot(ctx, &snap);
    CHECK(snap.iter == 16, "Gauss iteration count");
    CHECK(snap.converged == 1, "Gauss reports convergence");
    CHECK(snap.exact_digits >= 15, "Gauss reaches 15 digits");
    CHECK(fabs(snap.pi - 3.141592653589793) < 1e-12, "Gauss value");
    CHECK(has_text(snap.state_label[0]), "Gauss state labels");
    CHECK(strstr(snap.expr, "sqrt") != NULL, "Gauss expression");
    pi_destroy(ctx);

    if (failures != 0) {
        fprintf(stderr, "test_core: %d failure(s)\n", failures);
        return 1;
    }
    puts("test_core: all checks passed");
    return 0;
}
