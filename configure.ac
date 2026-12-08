AC_PREREQ([2.69])
AC_INIT([pi-tui-lab], [0.2.0], [https://github.com/yuki-lx/pi-tui/issues])
AC_CONFIG_SRCDIR([src/pi_core.c])
AC_CONFIG_AUX_DIR([build-aux])

AM_INIT_AUTOMAKE([foreign -Wall -Werror])

AC_PROG_CC
AM_PROG_AR
LT_INIT
AC_CHECK_LIB([m], [sqrtl], [], [AC_MSG_ERROR([libm is required])])

dnl Python is the TUI, the ctypes bridge and the test harness.
AM_PATH_PYTHON([3.8])

AC_CONFIG_FILES([
    Makefile
    src/Makefile
    tests/Makefile
])
AC_OUTPUT
