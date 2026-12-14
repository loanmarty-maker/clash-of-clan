#!/usr/bin/env python3
"""Contrôles des images officielles (sans BlueStacks) : python outils/test_images.py
Découpes, noms -> clés, garde « autre appareil », rangement : images_jeu.verifier() sur outils/captures_test/."""
import os, sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
import images_jeu  # noqa: E402

if __name__ == "__main__":
    images_jeu.verifier()
