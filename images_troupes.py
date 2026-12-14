#!/usr/bin/env python3
"""Ancien nom de images_jeu.py, gardé pour ce qui l'importe encore (outils/test_lecture.py, interface.py d'avant) :
à supprimer quand plus rien ne l'importe. Les images vont désormais dans ressources_jeu/images/<catégorie>/."""
from images_jeu import *  # noqa: F401,F403
from images_jeu import capturer as capturer_troupes  # noqa: F401

if __name__ == "__main__":
    import runpy, sys
    sys.argv[0] = "images_jeu.py"
    runpy.run_module("images_jeu", run_name="__main__")
