PORTNAME=	directeur
DISTVERSION=	0.7.0
CATEGORIES=	multimedia python
MASTER_SITES=	LOCAL
# Coloque directeur-0.7.0.tar.gz em ${DISTDIR} (veja o README).

MAINTAINER=	directeur@localhost
COMMENT=	Editor de vídeo não linear do pouOS
WWW=		https://example.invalid/directeur

LICENSE=	GPLv3+

RUN_DEPENDS=	${PYTHON_PKGNAMEPREFIX}qt6-pyqt>0:devel/py-qt6-pyqt@${PY_FLAVOR} \
		${PYNUMPY} \
		ffmpeg>0:multimedia/ffmpeg

OPTIONS_DEFINE=		FREI0R LADSPA LV2 INTER
OPTIONS_DEFAULT=	FREI0R LADSPA LV2 INTER
FREI0R_DESC=		Plugins de vídeo frei0r
LADSPA_DESC=		Plugins de áudio LADSPA (swhplugins)
LV2_DESC=		Plugins de áudio LV2 (lilv, swh-lv2)
INTER_DESC=		Fonte Inter da interface do pouOS
FREI0R_RUN_DEPENDS=	frei0r>0:graphics/frei0r
LADSPA_RUN_DEPENDS=	swhplugins>0:audio/swhplugins
LV2_RUN_DEPENDS=	lv2ls:audio/lilv swh-lv2>0:audio/swh-lv2
INTER_RUN_DEPENDS=	inter>0:x11-fonts/inter

USES=		python:3.9+ shebangfix
NO_ARCH=	yes
NO_BUILD=	yes

do-install:
	cd ${WRKSRC} && ${MAKE_CMD} install DESTDIR=${STAGEDIR} PREFIX=${PREFIX}
	${REINPLACE_CMD} -e 's|:-python3}|:-${PYTHON_CMD}}|' ${STAGEDIR}${PREFIX}/bin/directeur

.include <bsd.port.mk>
