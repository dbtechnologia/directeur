"""Couche de compatibilité pouOS Légère (i386) : FreeBSD i386 n'a pas PyQt6, seulement PyQt5.
Les outils pouOS (Boutique, Réglages, Réseau, Assistant…) sont écrits pour PyQt6 ; ce paquet expose PyQt5 sous les
noms PyQt6 (les énumérations qualifiées existent en PyQt5 5.15 ; QAction et QShortcut changent seulement de module)."""
