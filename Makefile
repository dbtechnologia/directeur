# Directeur — Makefile compatível com GNU make (Debian/Ubuntu) e BSD make (FreeBSD/pouOS).
# Uso: make install [PREFIX=/usr/local] [DESTDIR=]
NAME=		directeur
APPID=		org.pou.Directeur
VERSION=	0.7.0
PREFIX?=	/usr/local
DESTDIR?=
PYTHON?=	python3
DATADIR=	$(PREFIX)/share/$(NAME)
BINDIR=		$(PREFIX)/bin
APPDIR=		$(PREFIX)/share/applications
ICONDIR=	$(PREFIX)/share/icons/hicolor/scalable/apps
MIMEDIR=	$(PREFIX)/share/mime/packages
METADIR=	$(PREFIX)/share/metainfo
DOCDIR=		$(PREFIX)/share/doc/$(NAME)
PKGDIRS=	directeur directeur/qt directeur/ui

all:
	@echo "Nada a compilar (Python puro). Use: make install | make test | make deb"

install:
	for d in $(PKGDIRS); do \
		mkdir -p $(DESTDIR)$(DATADIR)/$$d; \
		for f in $$d/*.py; do install -m 644 $$f $(DESTDIR)$(DATADIR)/$$d/; done; \
	done
	install -m 644 directeur/directeur.svg $(DESTDIR)$(DATADIR)/directeur/
	mkdir -p $(DESTDIR)$(BINDIR) $(DESTDIR)$(APPDIR) $(DESTDIR)$(ICONDIR) $(DESTDIR)$(MIMEDIR) \
		$(DESTDIR)$(METADIR) $(DESTDIR)$(DOCDIR) $(DESTDIR)$(DATADIR)/assistants
	sed -e 's|@DATADIR@|$(DATADIR)|' -e 's|@PYTHON@|$(PYTHON)|' data/directeur.in > $(DESTDIR)$(BINDIR)/directeur
	chmod 755 $(DESTDIR)$(BINDIR)/directeur
	install -m 644 data/$(APPID).desktop $(DESTDIR)$(APPDIR)/$(APPID).desktop
	install -m 644 data/$(APPID).svg $(DESTDIR)$(ICONDIR)/$(APPID).svg
	install -m 644 data/$(APPID).mime.xml $(DESTDIR)$(MIMEDIR)/$(APPID).xml
	install -m 644 data/$(APPID).metainfo.xml $(DESTDIR)$(METADIR)/$(APPID).metainfo.xml
	install -m 644 README.md docs/sistema-de-design.md docs/assistentes.md $(DESTDIR)$(DOCDIR)/

uninstall:
	rm -rf $(DESTDIR)$(DATADIR) $(DESTDIR)$(DOCDIR)
	rm -f $(DESTDIR)$(BINDIR)/directeur $(DESTDIR)$(APPDIR)/$(APPID).desktop \
		$(DESTDIR)$(ICONDIR)/$(APPID).svg $(DESTDIR)$(MIMEDIR)/$(APPID).xml \
		$(DESTDIR)$(METADIR)/$(APPID).metainfo.xml

test:
	PYTHONPATH=. QT_QPA_PLATFORM=offscreen $(PYTHON) tests/test_core.py
	PYTHONPATH=. QT_QPA_PLATFORM=offscreen $(PYTHON) tests/test_v06.py
	PYTHONPATH=. QT_QPA_PLATFORM=offscreen $(PYTHON) tests/test_v07.py
	PYTHONPATH=. QT_QPA_PLATFORM=offscreen $(PYTHON) tests/test_pouos.py

deb:
	sh packaging/debian/build-deb.sh

run:
	PYTHONPATH=. $(PYTHON) -m directeur

.PHONY: all install uninstall test deb run
