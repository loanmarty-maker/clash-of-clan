#!/usr/bin/env python3
"""
Polices du jeu pour l'interface, prises dans le jeu installé sur le BlueStacks de l'utilisateur (lecture seule).

Le bot ne livre AUCUN fichier de Supercell : au premier lancement de l'interface, les deux polices du jeu
sont copiées depuis l'appli Clash of Clans de l'utilisateur vers ressources_jeu/ (dossier local, à ne pas
partager). Sans elles, l'interface prend une police proche (Arial Black / Segoe UI).

    python ressources_jeu.py      copie les polices (BlueStacks allumé, jeu installé)

Commandes adb utilisées (lecture seule) : connect, get-state, shell pm path, shell wm size,
exec-out unzip -p. Jamais de toucher, de glisser ni de touche.

adb et appareil : ceux de bluestacks.py (HD-Adb.exe de BlueStacks, instance trouvée toute seule), sauf si
l'interface pose APPAREIL / INSTANCE (réglages « appareil » et « instance ») ou si ADB / ADB_SERIAL sont définis.
"""
import os, subprocess, sys

import bluestacks

ICI = os.path.dirname(os.path.abspath(__file__))
DOSSIER = os.path.join(ICI, "ressources_jeu")
POLICES = ("Supercell-Magic_5.ttf", "CCBackBeat-Light_5.ttf")       # titres / textes du jeu
PAQUET = "com.supercell.clashofclans"
SANS_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)          # l'interface (pythonw) n'a pas de console
APPAREIL = ""        # posé par l'interface : réglage « appareil » (adresse adb), "" = automatique
INSTANCE = ""        # posé par l'interface : réglage « instance » (nom BlueStacks), "" = automatique


def adb_exe():
    """Le même adb que le bot (bluestacks.adb_exe : variable ADB, sinon HD-Adb.exe de BlueStacks…) ; None si aucun."""
    return bluestacks.adb_exe()


def appareil():
    """Adresse adb de l'appareil : réglage de l'interface, sinon ADB_SERIAL, sinon l'instance BlueStacks choisie."""
    return APPAREIL or os.environ.get("ADB_SERIAL") or bluestacks.choisir_appareil(INSTANCE)[1]


def adb(*args, timeout=10):
    """(code de retour, sortie en octets) d'une commande adb sur l'appareil du bot, sans fenêtre de console."""
    exe = adb_exe()
    if not exe:
        raise FileNotFoundError("adb introuvable")
    r = subprocess.run([exe, "-s", appareil(), *args], capture_output=True, timeout=timeout,
                       creationflags=SANS_CONSOLE)
    return r.returncode, r.stdout


def appareil_pret():
    """(joignable, détail). Même « adb connect » que coc_bot.connecter(), mais sans fenêtre de console."""
    exe, serie = adb_exe(), appareil()
    if not exe:
        return False, "adb introuvable"
    if ":" in serie:
        try:
            subprocess.run([exe, "connect", serie], capture_output=True, timeout=8, creationflags=SANS_CONSOLE)
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        code, sortie = adb("get-state", timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return False, f"pas de réponse de {serie}"
    etat = sortie.decode(errors="ignore").strip()
    return code == 0 and etat == "device", f"{serie} : {etat or 'absent'}"


def ttf_valide(octets):
    return len(octets) > 10_000 and octets[:4] == b"\x00\x01\x00\x00"


def manquantes():
    """Polices absentes (ou abîmées) de ressources_jeu/."""
    def bonne(nom):
        try:
            with open(os.path.join(DOSSIER, nom), "rb") as f:
                return ttf_valide(f.read())
        except OSError:
            return False
    return [n for n in POLICES if not bonne(n)]


def extraire_polices():
    """Copie les polices du jeu installé vers ressources_jeu/ si elles manquent. (réussi, message) ; ne lève jamais."""
    try:
        a_faire = manquantes()
        if not a_faire:
            return True, "Les polices du jeu sont déjà là."
        pret, detail = appareil_pret()
        if not pret:
            return False, ("BlueStacks n'est pas joignable (" + detail + "). Ouvre BlueStacks, attends l'écran "
                           "d'accueil d'Android, puis réessaie.")
        os.makedirs(DOSSIER, exist_ok=True)
        for nom in a_faire:
            # les polices sont dans un des APK du jeu (aujourd'hui « install_time_asset_pack ») : on essaie chacun
            commande = (f"for P in $(pm path {PAQUET} | cut -d: -f2); do "
                        f"unzip -p \"$P\" assets/font/{nom} 2>/dev/null && break; done")
            code, octets = adb("exec-out", commande, timeout=30)
            if not ttf_valide(octets):
                return False, (f"Police {nom} introuvable dans le jeu (Clash of Clans installé sur BlueStacks ? "
                               "mis à jour ?). L'interface garde une police proche.")
            with open(os.path.join(DOSSIER, nom + ".tmp"), "wb") as f:
                f.write(octets)
            os.replace(os.path.join(DOSSIER, nom + ".tmp"), os.path.join(DOSSIER, nom))
        return True, "Polices du jeu récupérées : rouvre ou actualise la fenêtre (F5) pour les voir."
    except Exception as e:                                   # adb absent, disque plein… : jamais d'exception
        return False, f"Polices non récupérées : {e}"


if __name__ == "__main__":
    ok, texte = extraire_polices()
    print(texte)
    sys.exit(0 if ok else 1)
