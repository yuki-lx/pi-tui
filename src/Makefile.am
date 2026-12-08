AM_CFLAGS = -std=c11 -Wall -Wextra -Wpedantic

lib_LTLIBRARIES = libpi_core.la
libpi_core_la_SOURCES = pi_core.c pi_core.h
libpi_core_la_LDFLAGS = -version-info 0:0:0 -no-undefined
libpi_core_la_LIBADD = -lm

include_HEADERS = pi_core.h

EXTRA_DIST = pi_core.h
