SUBDIRS = src tests

dist_doc_DATA = README.md

EXTRA_DIST = \
	autogen.sh \
	LICENSE \
	pi-tui \
	python/pi_tui.py \
	docs/ALGORITHMS.md

# The TUI is a single Python file; install it as a normal executable.
install-exec-local:
	$(MKDIR_P) $(DESTDIR)$(bindir)
	$(INSTALL_SCRIPT) $(srcdir)/python/pi_tui.py $(DESTDIR)$(bindir)/pi-tui

uninstall-local:
	rm -f $(DESTDIR)$(bindir)/pi-tui
