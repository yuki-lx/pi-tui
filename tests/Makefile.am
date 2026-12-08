AM_CPPFLAGS = -I$(top_srcdir)/src
AM_CFLAGS = -std=c11 -Wall -Wextra -Wpedantic

check_PROGRAMS = test_core
test_core_SOURCES = test_core.c
test_core_LDADD = $(top_builddir)/src/libpi_core.la -lm

TESTS = test_core test_pi.py
TEST_EXTENSIONS = .py
PY_LOG_COMPILER = $(PYTHON)

AM_TESTS_ENVIRONMENT = \
	PI_CORE_LIB='$(abs_top_builddir)/src/.libs/libpi_core.so'; \
	PI_TUI='$(abs_top_srcdir)/python/pi_tui.py'; \
	PYTHONDONTWRITEBYTECODE=1; \
	export PI_CORE_LIB PI_TUI PYTHONDONTWRITEBYTECODE;

EXTRA_DIST = test_pi.py
