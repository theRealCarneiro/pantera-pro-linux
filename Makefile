# Instalação manual:   sudo make install
# Desinstalar:         sudo make uninstall
# Pacotes usam:        make install DESTDIR="$pkgdir" PREFIX=/usr UDEVDIR=/usr/lib/udev/rules.d
PREFIX  ?= /usr/local
UDEVDIR ?= /etc/udev/rules.d
DESTDIR ?=

NAME    = pantera-pro-linux
LIBDIR  = $(PREFIX)/lib/$(NAME)
BINDIR  = $(PREFIX)/bin
APPDIR  = $(PREFIX)/share/applications
DOCDIR  = $(PREFIX)/share/doc/$(NAME)
DESKTOP = br.gabriel.Pantera.desktop

.PHONY: install uninstall

install:
	install -Dm644 pantera.py pantera_gtk.py -t "$(DESTDIR)$(LIBDIR)"
	install -d "$(DESTDIR)$(BINDIR)"
	printf '#!/bin/sh\nexec python3 %s/pantera.py "$$@"\n' "$(LIBDIR)" > "$(DESTDIR)$(BINDIR)/pantera"
	printf '#!/bin/sh\nexec python3 %s/pantera_gtk.py "$$@"\n' "$(LIBDIR)" > "$(DESTDIR)$(BINDIR)/pantera-gtk"
	chmod 755 "$(DESTDIR)$(BINDIR)/pantera" "$(DESTDIR)$(BINDIR)/pantera-gtk"
	install -Dm644 data/$(DESKTOP) "$(DESTDIR)$(APPDIR)/$(DESKTOP)"
	install -Dm644 data/70-pantera.rules "$(DESTDIR)$(UDEVDIR)/70-pantera.rules"
	install -Dm644 README.md PROTOCOLO.md -t "$(DESTDIR)$(DOCDIR)"
	@if [ -z "$(DESTDIR)" ] && command -v udevadm >/dev/null; then \
		udevadm control --reload && udevadm trigger --subsystem-match=hidraw; fi

uninstall:
	rm -rf "$(DESTDIR)$(LIBDIR)" "$(DESTDIR)$(DOCDIR)"
	rm -f "$(DESTDIR)$(BINDIR)/pantera" "$(DESTDIR)$(BINDIR)/pantera-gtk" \
		"$(DESTDIR)$(APPDIR)/$(DESKTOP)" "$(DESTDIR)$(UDEVDIR)/70-pantera.rules"
