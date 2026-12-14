#!/usr/bin/env python3
"""
Bot « Clash of Clans » (com.supercell.clashofclans) — BlueStacks sur PC, écran 1600x900
========================================================================================

Ce que fait le bot, en boucle :
  1. au village : récolte (mines d'or, extracteurs, foreuses, charrette à butin), puis améliore
     des REMPARTS avec l'or / l'élixir au-dessus de la réserve (jamais d'anneau de rempart,
     jamais de gemmes) ;
  2. dézoome le village (le zoom du village est gardé en combat : vue fixe pour poser les troupes) ;
  3. « Combattre » -> « Trouver une partie » (combat normal, JAMAIS « Combat classé ») -> « Attaquer » ;
  4. passe les villages (« Suivant », 1 500 d'or) tant que or + élixir disponibles < 2 000 000 ;
  5. attaque avec l'armée « BOT EDRAG » (9 dragons électriques, 10 ballons, 4 rages, 3 gels,
     Stone Slammer, Prince gargouille, Championne royale, Roi, Reine) : ballons puis dragons en
     ligne sur un côté, héros derrière, rages puis gels au fil de l'attaque, capacités des héros,
     vitesse x4 quand le bouton « 1x » apparaît, « Rentrer » à la fin.

Sécurité : le bot ne touche que des boutons qu'il reconnaît (modèles dans modeles/) ou des
boutons verts dont le texte est sur une liste (OK, Réessayer, Recharger…), jamais s'ils
contiennent un prix ou parlent d'achat / de gemmes. Jamais : Magasin, « Booster », « Améliorer
l'armée », « Combat classé », « + » des gemmes / du bouclier, anneaux de rempart. Une fenêtre de
confirmation n'est validée que si c'est « Améliorer votre Rempart » payé en or ou en élixir.
Gemmes en baisse (3 lectures de suite, ou 2 juste après un « Confirmer ») : ARRÊT DE SÉCURITÉ (pas de relance).
« Connexion perdue - Un autre appareil se connecte à ce village » : le compte est joué ailleurs -> aucun toucher ni
RETOUR, attente de 10 min (30 puis 60 si ça revient dans les 2 h, arrêt la 4e fois), puis « RECHARGER ».

Utilisation :
  python coc_bot.py                 joue en boucle (Ctrl+C pour arrêter)
  python coc_bot.py --test img.png  analyse des captures sans BlueStacks (image annotée à côté)
"""
import argparse, datetime, gzip, json, math, os, queue, random, re, shutil, socket, subprocess, sys, \
    threading, time, traceback, unicodedata, zlib
from difflib import SequenceMatcher

import cv2
import numpy as np

import forge

# =============================================================================
#  RÉGLAGES
# =============================================================================
PAQUET = "com.supercell.clashofclans"
# appareil adb : --appareil, sinon ADB_SERIAL, sinon l'instance BlueStacks trouvée par bluestacks.py (resoudre_appareil)
SERIAL_OK = re.compile(r"(127\.0\.0\.1|localhost):\d{4,5}|emulator-\d{4,5}")    # BlueStacks local seulement
_DEVICE_DEFAUT = "127.0.0.1:5555"
_DEVICE_ENV = os.environ.get("ADB_SERIAL", "").strip()
DEVICE = _DEVICE_ENV if SERIAL_OK.fullmatch(_DEVICE_ENV) else _DEVICE_DEFAUT
_DEVICE_CHOISI = DEVICE == _DEVICE_ENV       # sinon choisi au premier besoin (appareil())
_DEVICE_AUTO = False                         # choisi par bluestacks.py : port relu à chaque reconnexion
SEUIL_BUTIN = 2_000_000          # or + élixir disponibles mini pour attaquer
RESERVE_OR = 1_000_000           # jamais dépensé dans les remparts (les recherches coûtent 1 500 d'or)
RESERVE_ELIXIR = 1_000_000
MIN_OR = MIN_ELIXIR = MIN_NOIR = 0   # minimum par ressource pour attaquer (0 = pas de condition)
MURS = True                      # améliorer les remparts (interface : case à cocher)
MURS_DES_OR = MURS_DES_ELIXIR = 0   # remparts seulement si la ressource atteint ce seuil (0 = dès la réserve)
MODE = "principal"               # « mdo » : farm de la base des ouvriers (interface : choix du village)
RECETTE = ""                     # recette sauvegardée à activer (interface : compo de mon HDV), "" = armée laissée telle quelle
MURS_PAR_PASSE = 8               # remparts améliorés au plus à chaque passage au village
RECHERCHES_MAX = 300             # « Suivant » d'affilée avant de rentrer au village
RECOLTE_TOUTES = 15 * 60         # s entre deux récoltes (mines, extracteurs, charrette)
RECOLTE = True                   # récolter les bulles et la charrette (interface : case à cocher)
AMELIORATION = False             # bâtiments, héros, labo, animaux au lieu d'attaquer (interface : objectif « amelio »)
FARMER = False                   # (--farmer, avec --amelioration) attaque aussi ; passage d'amélioration à chaque retour
ESSAI = False                    # essai à blanc : tout est lu, jamais un « Confirmer » qui dépense
AMELIO_LABO = AMELIO_ANIMAUX = AMELIO_HEROS = True
RESERVE_NOIR = 0                 # élixir noir jamais dépensé par le mode amélioration
MURS_MDO = False                 # remparts de la base des ouvriers (mode MDO)
FORGE = False                    # (--forge) objectif Forge : matériaux d'abord, commandes gratuites, récompenses gratuites
FORGE_COMMANDES = True           # (--forge-sans-commandes) visite du bâtiment d'événement
FORGE_TOUTES = 30 * 60           # s entre deux visites du bâtiment (4 commandes gratuites par jour)
FORGE_PASSES_MAX = 4             # villages avec bon butin mais matériau inutile passés d'affilée, puis on attaque quand même
FORGE_CHOIX_MAX = 4              # choix de récompense gérés au plus par combat (garde-fou de boucle)
EV = forge.charger()             # donnees/evenement_forge.json (None : pas d'événement)
# « Connexion perdue : un autre appareil se connecte » : le propriétaire joue ailleurs, on lui laisse la main
# (aucun toucher) : 10 min, puis 30 et 60 min si ça revient dans les 2 h ; la 4e fois, le bot s'arrête
ATTENTES_AUTRE_APPAREIL = (10 * 60, 30 * 60, 60 * 60)
ATTENTE_BLUESTACKS_MAX = 30 * 60   # BlueStacks injoignable plus longtemps : le bot s'arrête (code 3)
ATTENTE_ECRAN_INCONNU = 8        # s sur un écran inconnu avant RETOUR
RETOURS_AVANT_RELANCE = 3
RELANCES_MAX = 3
GARDER_CAPTURES = 200            # captures des cibles / résultats gardées dans captures/
DEBUG = False

HERE = os.path.dirname(os.path.abspath(__file__))
MODELES_DIR = os.path.join(HERE, "modeles")
A_VERIFIER_DIR = os.path.join(HERE, "a_verifier")
CAPTURES_DIR = os.path.join(HERE, "captures")
RAPPORTS_DIR = os.path.join(HERE, "rapports")
GEMMES_FICHIER = os.path.join(RAPPORTS_DIR, "gemmes.txt")   # dernière lecture des gemmes par le bot

# ---- écran 1600x900 (mesuré le 4 déc. 2026) ----
COMBATTRE = (105, 790)
CONSTRUIRE = (1495, 790)
TROUVER_PARTIE = (245, 666)
ATTAQUER = (1413, 800)
SUIVANT = (1456, 640)
TERMINER = (116, 670)
ONGLET_ARMEE = (240, 90)            # écran de l'armée : onglets « Mon armée » / « Recettes sauvegardées »
ONGLET_RECETTES = (790, 90)         # jamais : corbeille (en haut à droite de chaque recette), « Modifier »,
                                    # « Améliorer l'armée », « Booster les héros », bouton gemmes
RENTRER = (800, 770)
PLUS_TARD = (474, 526)              # fenêtre « Noter Clash of Clans » : jamais « JAMAIS » ni « COMMENTER »
ANNULER_QUITTER = (623, 578)        # « Voulez-vous quitter le jeu ? » (touche RETOUR au village)
BIENVENUE_OK = (818, 748)
PANNEAU_X = (1572, 28)              # croix du panneau « Bâtiments et héros »
CONFIRMER_MUR = (1120, 785)
CONFIRMER_MUR_X = (1413, 70)
CHARRETTE_PAUSE = 120               # s : charrette restée ouverte (réserve pleine) -> un seul « Récupérer » par pause

ZONES_ACCUEIL = {"or": (1290, 30, 1530, 64), "elixir": (1290, 92, 1530, 126),
                 "noir": (1330, 154, 1530, 188), "gemmes": (1390, 217, 1530, 251)}
# panneau « Bâtiments et héros » ouvert : les compteurs glissent de 432 px vers la gauche
ZONES_PANNEAU = {k: (x0 - 432, y0, x1 - 432, y1) for k, (x0, y0, x1, y1) in ZONES_ACCUEIL.items()}
ZONE_OUVRIERS = (1416, 672, 1500, 712)          # « 2/6 » au-dessus de « Construire » : 1er chiffre = libres
ZONES_BUTIN = {"or": (80, 110, 230, 145), "elixir": (80, 160, 230, 196), "noir": (80, 212, 230, 248)}
ZONES_GAINS = {"or": (600, 398, 835, 430), "elixir": (600, 458, 835, 490), "noir": (600, 518, 835, 550)}
ZONES_BONUS = {"or": (1135, 442, 1255, 467), "elixir": (1135, 487, 1255, 512), "noir": (1160, 532, 1255, 557)}
ZONE_POURCENT = (755, 128, 850, 164)

# carte du combat au dézoom maximal (vue fixe, mesurée le 4 déc.) : losange de la zone de jeu
GAUCHE, HAUT, DROITE, BAS = (202, 424), (799, -24), (1396, 424), (799, 872)
CENTRE = (799, 424)
DECALAGE = 18                    # px vers l'extérieur du losange : herbe toujours libre
COTES = {                        # côté -> (sommet A, sommet B, début, fin) : parties visibles et sans bouton
    "haut-gauche": (GAUCHE, HAUT, 0.12, 0.72),
    "haut-droit": (HAUT, DROITE, 0.28, 0.88),
}
POINT_SUR = {"haut-gauche": (186, 420), "haut-droit": (1412, 420)}     # juste à côté du sommet : toujours libre

# position d'origine (coin haut-gauche) de chaque modèle découpé dans une capture 1600x900
POS = {
    "accueil_combattre": (28, 838), "accueil_construire": (1420, 838), "menu_trouver": (80, 625),
    "armee_attaquer": (1350, 780), "recherche_suivant": (1410, 596), "terminer_bataille": (34, 648),
    "capituler": (34, 650), "vitesse_1x": (1502, 476), "resultats_rentrer": (720, 752),
    "noter_titre": (412, 362), "quitter_titre": (500, 245), "bienvenue_ok": (760, 725),
    "bienvenue_titre": (410, 85), "murs_confirmer_titre": (380, 45), "murs_confirmer_btn": (1050, 738),
    "panneau_titre": (1280, 18), "charrette_titre": (600, 580), "charrette_recuperer": (742, 732),
    "changer_titre": (428, 503),
}
CARTES = ("edrag", "ballon", "slammer", "mp", "rc", "bk", "aq", "gw", "dd", "rage", "gel", "extra")
HEROS = ("bk", "aq", "rc", "mp", "gw", "dd")                # dd : Duc draconique
SEUIL_CARTE = 0.80
MDO_ACTIF = False                # base des ouvriers désactivée le temps de la corriger (True pour la remettre)


def _trouver_adb():
    """Le même adb partout (deux adb de versions différentes se coupent le serveur) : variable ADB, sinon HD-Adb.exe de
    BlueStacks (bluestacks.py), sinon platform-tools/ du bot, sinon le PATH."""
    if os.environ.get("ADB"):
        return os.environ["ADB"]
    try:
        import bluestacks
        p = bluestacks.adb_exe()
        if p:
            return p
    except Exception:                   # bluestacks.py absent ou cassé : recherche simple
        pass
    p = os.path.join(HERE, "platform-tools", "adb.exe" if os.name == "nt" else "adb")
    return os.path.abspath(p) if os.path.exists(p) else (shutil.which("adb") or "adb")


ADB = _trouver_adb()
SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # interface (pythonw) : pas de console qui clignote


class ConfigIncorrecte(Exception):
    """Installation ou réglage à corriger par l'utilisateur (écran, DPI, langue, adb, Tesseract…) : le bot s'arrête
    avec ce message (code 7), le superviseur ne le relance pas."""


def resoudre_appareil(serial=""):
    """Choisit DEVICE (et ADB) : serial (--appareil), sinon ADB_SERIAL, sinon l'instance de bluestacks.choisir_appareil()
    (port relu dans bluestacks.conf), sinon 127.0.0.1:5555. Renvoie DEVICE."""
    global DEVICE, ADB, _DEVICE_CHOISI, _DEVICE_AUTO
    _DEVICE_CHOISI = True
    serial = (serial or _DEVICE_ENV).strip()
    if serial:
        if not SERIAL_OK.fullmatch(serial):
            raise ConfigIncorrecte(f"appareil « {serial} » refusé : seulement 127.0.0.1:<port> ou emulator-<n> "
                                   "(BlueStacks sur ce PC)")
        DEVICE, _DEVICE_AUTO = serial, False
        return DEVICE
    try:
        import bluestacks
        exe, s = bluestacks.choisir_appareil()
    except Exception:
        exe, s = None, None
    if s and SERIAL_OK.fullmatch(s):
        DEVICE, _DEVICE_AUTO = s, True
    if exe:
        ADB = exe
    return DEVICE


def appareil():
    """DEVICE, choisi au premier besoin s'il n'a été donné ni par --appareil / ADB_SERIAL ni posé par un autre
    module (images_jeu.py, interface)."""
    if not _DEVICE_CHOISI and DEVICE == _DEVICE_DEFAUT:
        resoudre_appareil()
    return DEVICE


def masquer(texte):
    """Texte pour le journal (envoyé au support) : dossier de l'utilisateur Windows remplacé par « ~ »."""
    maison = os.path.expanduser("~")
    return re.sub(re.escape(maison), "~", texte, flags=re.I) if texte and len(maison) > 3 else texte

# =============================================================================
#  JOURNAL
# =============================================================================
_JOURNAL = None
_VERROU = None
PORT_VERROU = 47231                  # tenu par le bot en marche (un seul bot à la fois)
PAUSE_FICHIER = os.path.join(RAPPORTS_DIR, "PAUSE")   # posés par l'interface : pause / arrêt propre
STOP_FICHIER = os.path.join(RAPPORTS_DIR, "STOP")
RECETTE_FICHIER = os.path.join(RAPPORTS_DIR, "recette_active.txt")   # dernière recette activée par le bot


def log(texte=""):
    ligne = f"{datetime.datetime.now():%H:%M:%S} {texte}" if texte else ""
    try:
        print(ligne, flush=True)
    except UnicodeEncodeError:
        print(ligne.encode("ascii", "replace").decode(), flush=True)
    if _JOURNAL:
        try:
            with open(_JOURNAL, "a", encoding="utf-8") as f:
                f.write(ligne + "\n")
        except OSError:
            pass


def lire_image(chemin, mode=cv2.IMREAD_COLOR):
    """cv2.imread qui accepte un chemin avec accents (Windows : cv2.imread rend None) ; None si illisible."""
    try:
        return cv2.imdecode(np.fromfile(chemin, np.uint8), mode)
    except (OSError, ValueError, cv2.error):
        return None


def ecrire_image(chemin, img):
    """cv2.imwrite qui accepte un chemin avec accents ; True si écrit."""
    try:
        ok, donnees = cv2.imencode(os.path.splitext(chemin)[1] or ".png", img)
        if ok:
            donnees.tofile(chemin)
        return bool(ok)
    except (OSError, ValueError, cv2.error):
        return False


def garder(img, dossier, nom, maxi=None):
    os.makedirs(dossier, exist_ok=True)
    chemin = os.path.join(dossier, f"{nom}_{datetime.datetime.now():%Y%m%d_%H%M%S_%f}"[:-3] + ".png")
    ecrire_image(chemin, img)
    if maxi is None and dossier == A_VERIFIER_DIR:
        maxi = 300                       # une nuit de « doute » répétés ne remplit pas le disque
    if maxi:
        # par date (« AAAAMMJJ_HHMMSS_mmm.png »), pas par nom ; les autres fichiers (« _annote.png »…) ne comptent pas
        fichiers = sorted((f for f in os.listdir(dossier) if re.search(r"_\d{8}_\d{6}_\d{3}\.png$", f)),
                          key=lambda f: f[-23:])
        for f in fichiers[:max(0, len(fichiers) - maxi)]:
            try:
                os.remove(os.path.join(dossier, f))
            except OSError:
                pass
    return chemin


def fmt(n):
    return "?" if n is None else f"{n:,}".replace(",", " ")


# =============================================================================
#  ADB (repris des bots Arrows / Mystery Town)
# =============================================================================
class TelephoneAbsent(RuntimeError):
    pass


class ArretSecurite(RuntimeError):
    pass


_MOTS_ABSENT = ("no devices", "not found", "offline", "unauthorized", "authorizing", "closed",
                "protocol fault", "connection reset", "no emulators", "cannot connect")


def _cmd(*args):
    return [ADB, "-s", appareil()] + list(args)


def adb(*args, binary=False, timeout=30):
    try:
        r = subprocess.run(_cmd(*args), capture_output=True, timeout=timeout, creationflags=SANS_FENETRE)
    except subprocess.TimeoutExpired:
        raise TelephoneAbsent(f"adb ne répond plus ({' '.join(args)})")
    except FileNotFoundError:
        raise ConfigIncorrecte(f"adb introuvable ({masquer(ADB)}) : installe BlueStacks 5 (son HD-Adb.exe sert au bot)")
    if r.returncode != 0:
        err = r.stderr.decode(errors="ignore").strip()
        classe = TelephoneAbsent if any(m in err.lower() for m in _MOTS_ABSENT) else RuntimeError
        raise classe(f"adb a échoué ({' '.join(args)}) : {err}")
    return r.stdout if binary else r.stdout.decode(errors="ignore")


def connecter():
    """BlueStacks s'atteint par le réseau (127.0.0.1:<port>) : « adb connect » avant tout."""
    d = appareil()
    if ":" in d:
        try:
            subprocess.run([ADB, "connect", d], capture_output=True, timeout=15, creationflags=SANS_FENETRE)
        except Exception:
            pass


class Shell:
    """Une session « adb shell » ouverte en permanence."""
    def __init__(self):
        self.p = subprocess.Popen(_cmd("shell"), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, bufsize=0, creationflags=SANS_FENETRE)
        self.n, self.mort, self.lignes = 0, False, queue.Queue()
        threading.Thread(target=self._lire, daemon=True).start()

    def _lire(self):
        try:
            for ligne in iter(self.p.stdout.readline, b""):
                self.lignes.put(ligne)
        except (OSError, ValueError):
            pass
        self.lignes.put(None)

    def run(self, commande, timeout=20):
        self.n += 1
        fin = f"__FIN{self.n}__"
        try:
            self.p.stdin.write(f"{commande}; echo {fin}\n".encode())
            self.p.stdin.flush()
        except (OSError, ValueError):
            self.fermer()
            raise TelephoneAbsent("La session adb s'est fermée (BlueStacks fermé ?)")
        out, limite = [], time.time() + timeout
        while True:
            try:
                ligne = self.lignes.get(timeout=max(0.1, limite - time.time()))
            except queue.Empty:
                self.fermer()
                raise TelephoneAbsent("BlueStacks ne répond plus")
            if ligne is None:
                self.fermer()
                raise TelephoneAbsent("La session adb s'est fermée (BlueStacks fermé ?)")
            ligne = ligne.decode(errors="ignore").rstrip("\r\n")
            if ligne == fin:
                return "\n".join(out)
            out.append(ligne)

    def fermer(self):
        self.mort = True
        try:
            self.p.kill()
            self.p.wait(timeout=5)
        except Exception:
            pass


_SHELL = None


def sh(commande, timeout=20):
    global _SHELL
    if _SHELL is None or _SHELL.mort or _SHELL.p.poll() is not None:
        try:
            _SHELL = Shell()
        except FileNotFoundError:
            raise ConfigIncorrecte(f"adb introuvable ({masquer(ADB)}) : installe BlueStacks 5 (son HD-Adb.exe sert au bot)")
    return _SHELL.run(commande, timeout)


def capture():
    """Image BGR 1600x900 de l'écran. Autre taille (rotation passagère) : nouvel essai ; encore fausse après ~10 s, le
    jeu au premier plan -> ConfigIncorrecte (tous les touchers du bot tomberaient à côté)."""
    for _ in range(6):
        img = _capture()
        if img.shape[:2] == (900, 1600):
            return img
        time.sleep(2)
    if appli_au_premier_plan() != PAQUET:      # autre appli (en portrait) : la boucle relance le jeu
        return img
    raise ConfigIncorrecte(f"BlueStacks envoie des images de {img.shape[1]}x{img.shape[0]} : règle l'instance en "
                           "1600x900, DPI 240 (paramètres de BlueStacks > Affichage), puis relance le bot")


def _capture():
    """Image BGR de l'écran (capture compressée par BlueStacks)."""
    for essai in range(2):
        try:
            try:
                raw = gzip.decompress(adb("exec-out", "screencap | gzip -1", binary=True, timeout=10))
            except (OSError, EOFError, zlib.error, MemoryError):   # MemoryError : PC à court de mémoire (vu le 09/12)
                raw = adb("exec-out", "screencap", binary=True, timeout=10)
            w, h = int.from_bytes(raw[0:4], "little"), int.from_bytes(raw[4:8], "little")
            entete = len(raw) - w * h * 4
            if 0 < w < 10000 and 0 < h < 10000 and entete in (12, 16):
                rgba = np.frombuffer(raw, np.uint8, offset=entete).reshape(h, w, 4)
                return cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGR)
        except TelephoneAbsent:
            if essai:
                raise
        except (OSError, EOFError, zlib.error, ValueError):
            pass
    png = adb("exec-out", "screencap", "-p", binary=True, timeout=30)
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise TelephoneAbsent("Capture illisible")
    return img


def tap(x, y):
    sh(f"input tap {int(x)} {int(y)}")


def taps(points):
    """Plusieurs touchers d'un coup (une seule commande : ~0,1 s par toucher)."""
    if points:
        sh(";".join(f"input tap {int(x)} {int(y)}" for x, y in points))


def glisser(x1, y1, x2, y2, ms=500):
    sh(f"input swipe {int(x1)} {int(y1)} {int(x2)} {int(y2)} {ms}")


def back():
    """Touche RETOUR, jamais sur « Connexion perdue : un autre appareil se connecte » (le jeu se reconnecterait et
    éjecterait le propriétaire de son autre appareil)."""
    if autre_appareil(_capture()):
        log("  RETOUR refusé : fenêtre « Connexion perdue » (compte ouvert sur un autre appareil)")
        return
    sh("input keyevent KEYCODE_BACK")


_FENETRE = ""


def appli_au_premier_plan():
    global _FENETRE
    _FENETRE = ""
    try:
        sortie = sh("dumpsys window | grep -E 'mCurrentFocus|mFocusedApp'")
    except TelephoneAbsent:
        raise
    except Exception:
        return None
    for l in sortie.splitlines():
        for bloc in l.split():
            if "/" in bloc and "." in bloc:
                _FENETRE = bloc.strip("{}")
                break
        for mot in l.replace("/", " ").split():
            mot = mot.strip("{}")
            if mot.count(".") >= 2 and all(c.isalnum() or c in "._" for c in mot):
                return mot
    return None


DERNIERE_RELANCE = [0.0]


def relancer_jeu(forcer=False, apres_attente=False):
    """apres_attente : l'attente « autre appareil » est finie, la relance est voulue (seul cas où elle est permise
    par-dessus « Connexion perdue »)."""
    if not apres_attente and autre_appareil(_capture()):   # relancer = reprendre la session de l'autre appareil
        log("  relance du jeu refusée : fenêtre « Connexion perdue » (compte ouvert sur un autre appareil)")
        return
    log(f"  -> {'redémarrage' if forcer else 'lancement'} du jeu ({PAQUET})")
    if forcer:
        sh(f"am force-stop {PAQUET}")
        time.sleep(2)
    sh(f"monkey -p {PAQUET} -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1")
    SESSION.relances += 1
    DERNIERE_RELANCE[0] = time.time()
    VUE["zoom_ok"] = False
    time.sleep(20)


def bluestacks_lance():
    """BlueStacks ouvert (bluestacks.py) ; dans le doute : oui (on ne le relance pas)."""
    try:
        import bluestacks
        return bluestacks.bluestacks_ouvert()
    except Exception:
        return True


def port_appareil(serial):
    """Port adb de l'appareil : « 127.0.0.1:5565 » -> 5565, « emulator-5554 » -> 5555 (même instance), sinon None."""
    m = re.fullmatch(r"(?:127\.0\.0\.1|localhost):(\d+)|emulator-(\d+)", serial or "")
    return None if not m else int(m[1]) if m[1] else int(m[2]) + 1


def lancer_bluestacks():
    """HD-Player.exe (dossier lu dans le registre par bluestacks.py, jamais dans bluestacks.conf) sur l'instance dont
    le port est celui de DEVICE (sinon la première). Lancé par « start » : hors de l'arbre des processus du bot, un
    arrêt forcé du bot ne ferme pas BlueStacks. True si lancé."""
    try:
        import bluestacks
        t = bluestacks.trouver()
    except Exception:
        return False
    exe = os.path.join(t["dossier"], "HD-Player.exe") if t["dossier"] else ""
    port = port_appareil(DEVICE)
    nom = next((i["nom"] for i in t["instances"] if i["port"] == port), None) or \
        next((i["nom"] for i in t["instances"]), None)
    if not os.path.isfile(exe) or not nom or not re.fullmatch(r"[A-Za-z0-9_]{1,40}", nom):
        return False
    subprocess.Popen(["cmd", "/c", "start", "", exe, "--instance", nom], creationflags=SANS_FENETRE)
    log(f"  BlueStacks lancé (instance {nom})")
    return True


def dormir(secondes, fin_session=None):
    """time.sleep qui s'interrompt : « stop » (demandé par l'interface) ou « limite » (fin de la session) dès qu'ils
    arrivent, sinon None une fois le temps passé. Une pause demandée ne l'interrompt pas."""
    fin = time.time() + secondes
    while time.time() < fin:
        if demande_interface() == "stop":
            return "stop"
        if fin_session and time.time() >= fin_session:
            return "limite"
        time.sleep(max(0.0, min(1.0, fin - time.time())))
    return None


def attendre_appareil(fin_session=None):
    """Reconnecte adb jusqu'au retour de BlueStacks. BlueStacks fermé : relancé seulement après 5 min (fermé exprès
    pour jouer ailleurs ? on laisse le temps), puis toutes les 5 min. Renvoie None (revenu), « limite » (arrêt
    demandé, fin de la session) ou « absent » (injoignable depuis 30 min : le bot s'arrête, code 3)."""
    global _SHELL
    log("  BlueStacks injoignable : on reconnecte adb, le bot reprend tout seul")
    debut = lance = time.time()
    while True:
        if _SHELL:
            _SHELL.fermer()
        _SHELL = None
        if _DEVICE_AUTO:
            resoudre_appareil()                   # le port de l'instance change quand BlueStacks redémarre
        connecter()
        try:
            if "device" in adb("get-state", timeout=10):
                log("  BlueStacks revenu")
                VUE["zoom_ok"] = False
                return None
        except ConfigIncorrecte:
            raise
        except Exception:
            pass
        if time.time() - debut > ATTENTE_BLUESTACKS_MAX:
            log(f"  ! BlueStacks injoignable depuis {ATTENTE_BLUESTACKS_MAX // 60} min ({DEVICE}) : arrêt du bot")
            return "absent"
        if time.time() - lance > 300 and not bluestacks_lance():
            log("  BlueStacks est fermé -> on le relance")
            if not lancer_bluestacks():
                log("  (BlueStacks introuvable : pas relancé)")
            lance = time.time()
        if dormir(10, fin_session):
            log("  arrêt pendant l'attente de BlueStacks")
            return "limite"


# =============================================================================
#  ZOOM : pincement à deux doigts (sendevent sur l'écran tactile virtuel de BlueStacks)
# =============================================================================
_TACTILE = {}


def tactile():
    """Périphérique multi-touch (/dev/input/eventN) et ses maxima X / Y."""
    if _TACTILE:
        return _TACTILE
    dev, maxi, cur = "/dev/input/event4", {"X": 32767, "Y": 32767}, None
    try:
        for l in sh("getevent -pl 2>/dev/null", timeout=15).splitlines():
            if l.startswith("add device"):
                cur = l.split(":", 1)[1].strip()
            m = re.search(r"ABS_MT_POSITION_([XY]).*max (\d+)", l)
            if m and cur:
                if m.group(1) == "X":
                    dev = cur
                if cur == dev:
                    maxi[m.group(1)] = int(m.group(2))
    except TelephoneAbsent:
        raise
    except Exception:
        pass
    _TACTILE.update(dev=dev, X=maxi["X"], Y=maxi["Y"])
    return _TACTILE


def pincer(a0, b0, a1, b1, etapes=5):
    """Deux doigts : A de a0 vers a1, B de b0 vers b1 (pixels écran). Rapprochés = dézoom."""
    t = tactile()
    d = t["dev"]
    X = lambda x: int(x * t["X"] / 1600)
    Y = lambda y: int(y * t["Y"] / 900)
    L = []
    ev = lambda typ, code, val: L.append(f"sendevent {d} {typ} {code} {val}")
    for i in range(etapes + 1):
        f = i / etapes
        ax, ay = a0[0] + (a1[0] - a0[0]) * f, a0[1] + (a1[1] - a0[1]) * f
        bx, by = b0[0] + (b1[0] - b0[0]) * f, b0[1] + (b1[1] - b0[1]) * f
        ev(3, 47, 0)
        if i == 0:
            ev(3, 57, 100)
        ev(3, 53, X(ax)); ev(3, 54, Y(ay))
        ev(3, 47, 1)
        if i == 0:
            ev(3, 57, 101)
        ev(3, 53, X(bx)); ev(3, 54, Y(by))
        if i == 0:
            ev(1, 330, 1)
        ev(0, 0, 0)
    ev(3, 47, 0); ev(3, 57, -1); ev(3, 47, 1); ev(3, 57, -1); ev(1, 330, 0); ev(0, 0, 0)
    sh(";".join(L), timeout=40)


VUE = {"zoom_ok": False}


def dezoomer():
    """Village : pincements jusqu'à ce que l'image ne bouge plus (dézoom maximal). JAMAIS en combat :
    le doigt poserait la troupe choisie."""
    avant = capture()
    for i in range(4):
        pincer((250, 450), (1350, 450), (760, 450), (840, 450))
        time.sleep(0.6)
        apres = capture()
        if ecran(apres) != "accueil":
            return False
        diff = np.abs(apres[100:700, 300:1300].astype(np.int16) - avant[100:700, 300:1300].astype(np.int16)).mean()
        avant = apres
        if diff < 8:
            VUE["zoom_ok"] = True
            return True
    VUE["zoom_ok"] = True
    return True


# =============================================================================
#  MODÈLES : boutons et cartes découpés dans des captures 1600x900 (modeles/*.png)
# =============================================================================
_MOD = {}


def modele(nom):
    t = _MOD.get(nom)
    if t is None:
        t = lire_image(os.path.join(MODELES_DIR, nom + ".png"))
        if t is None:
            raise ConfigIncorrecte(f"modèle manquant : modeles/{nom}.png (dossier du bot incomplet : décompresse "
                                   "à nouveau le .zip)")
        _MOD[nom] = t
    return t


def modele_present(nom):
    """Modèles optionnels (forge_*, découpés au calibrage) : modele() lève ConfigIncorrecte s'il en manque un."""
    return os.path.exists(os.path.join(MODELES_DIR, nom + ".png"))


def choix_actif():
    """Overlay de choix de l'événement Forge possible en combat (relu à chaque appel : fin en cours de session)."""
    return MODE == "principal" and forge.actif(EV)


def cherche(img, nom, marge=40, seuil=0.8, zone=None):
    """(score, (cx, cy)) du modèle, cherché autour de sa place d'origine (± marge) ou dans zone."""
    t = modele(nom)
    h, w = t.shape[:2]
    H, W = img.shape[:2]
    if zone is None:
        x, y = POS[nom]
        zone = (x - marge, y - marge, x + w + marge, y + h + marge)
    x0, y0 = max(0, int(zone[0])), max(0, int(zone[1]))
    x1, y1 = min(W, int(zone[2])), min(H, int(zone[3]))
    if x1 - x0 < w or y1 - y0 < h:
        return None
    r = cv2.matchTemplate(img[y0:y1, x0:x1], t, cv2.TM_CCOEFF_NORMED)
    _, s, _, (mx, my) = cv2.minMaxLoc(r)
    if s < seuil:
        return None
    return float(s), (x0 + mx + w / 2, y0 + my + h / 2)


def cherche_tous(img, nom, zone, seuil=0.8, ecart=20):
    """Toutes les places du modèle dans zone : [(score, (cx, cy))], les meilleures d'abord."""
    t = modele(nom)
    h, w = t.shape[:2]
    H, W = img.shape[:2]
    x0, y0 = max(0, int(zone[0])), max(0, int(zone[1]))
    x1, y1 = min(W, int(zone[2])), min(H, int(zone[3]))
    if x1 - x0 < w or y1 - y0 < h:
        return []
    r = cv2.matchTemplate(img[y0:y1, x0:x1], t, cv2.TM_CCOEFF_NORMED)
    ys, xs = np.where(r >= seuil)
    res = []
    for s, x, y in sorted(zip(r[ys, xs], xs, ys), reverse=True):
        cx, cy = x0 + x + w / 2, y0 + y + h / 2
        if all(abs(cx - a) > ecart or abs(cy - b) > ecart for _, (a, b) in res):
            res.append((float(s), (cx, cy)))
    return res


def autre_appareil(img):
    """« Connexion perdue - Un autre appareil se connecte à ce village » : le joueur est sur un autre appareil.
    Titre seul (sans Tesseract) : une simple coupure du réseau a le même titre, et y est traitée pareil (aucun
    toucher ni RETOUR, attente puis « RECHARGER »)."""
    return cherche(img, "connexion_perdue", zone=(300, 250, 1300, 650), seuil=0.85) is not None


def autre_appareil_confirme(img):
    """La fenêtre dit bien « Un autre appareil se connecte à ce village » (modèle du texte, sinon Tesseract) : ces
    fois-là comptent pour l'arrêt du bot (4e fois en 2 h)."""
    if cherche(img, "autre_appareil_texte", zone=(380, 390, 1000, 470), seuil=0.85):
        return True
    return "appareil" in lire_texte(img, (400, 400, 1210, 460), psm=7)


def ecran(img):
    """Écran affiché : accueil, mdo (base des ouvriers), menu, armee, recherche, combat, resultats, noter, quitter,
    bienvenue, panneau, charrette, confirmer_mur, inactif — ou None (inconnu / chargement)."""
    if autre_appareil(img):
        return None                  # « Un autre appareil se connecte » par-dessus le village : pause (écran inconnu)
    if cherche(img, "inactivite_recharger", zone=(200, 250, 1400, 750), seuil=0.85):
        return "inactif"             # « Il y a quelqu'un ? » par-dessus le village assombri (boutons encore reconnus)
    if cherche(img, "quitter_titre"):
        return "quitter"
    if cherche(img, "noter_titre"):
        return "noter"
    if cherche(img, "bienvenue_titre", marge=30):
        return "bienvenue"
    if cherche(img, "murs_confirmer_titre", marge=30):
        return "confirmer_mur"
    if cherche(img, "resultats_rentrer"):
        return "resultats"
    if cherche(img, "recherche_suivant"):
        return "recherche"
    if cherche(img, "capituler") or cherche(img, "terminer_bataille"):
        return "combat"
    if cherche(img, "armee_attaquer"):
        return "armee"
    if cherche(img, "menu_trouver"):
        return "menu"
    if cherche(img, "panneau_titre"):
        return "panneau"
    if cherche(img, "charrette_titre", marge=30) and time.time() - VUE.get("charrette", 0) > CHARRETTE_PAUSE:
        return "charrette"           # sinon réserve pleine : elle reste sélectionnée après « Récupérer » -> accueil
    if cherche(img, "accueil_combattre") and cherche(img, "accueil_construire"):
        # mêmes boutons dans la base des ouvriers : seule l'icône de « Combattre » change (haches)
        return "mdo" if cherche(img, "mdo_combattre", zone=(0, 650, 260, 880), seuil=0.85) else "accueil"
    return None


def attendre_ecran(voulus, delai=8, pas=0.4):
    """Capture jusqu'à voir un des écrans voulus : (écran, img) ou (None, dernière img)."""
    fin = time.time() + delai
    img = None
    while True:
        img = capture()
        e = ecran(img)
        if e in voulus:
            return e, img
        if time.time() >= fin:
            return None, img
        time.sleep(pas)


# =============================================================================
#  LECTURE : nombres (chiffres de référence du jeu), texte des fenêtres (Tesseract)
# =============================================================================
def _tesseract_registre():
    """tesseract.exe d'après le registre (installateur UB-Mannheim : HKLM\\SOFTWARE\\Tesseract-OCR, InstallDir)."""
    try:
        import winreg
    except ImportError:
        return None
    for vue in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Tesseract-OCR", 0, winreg.KEY_READ | vue) as k:
                return os.path.join(winreg.QueryValueEx(k, "InstallDir")[0], "tesseract.exe")
        except OSError:
            pass
    return None


def _trouver_tesseract():
    for p in (os.environ.get("TESSERACT"), _tesseract_registre(), shutil.which("tesseract"),
              r"C:\Program Files\Tesseract-OCR\tesseract.exe",
              r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
              os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe")):
        if p and os.path.exists(p):
            return p
    return None


TESSERACT = _trouver_tesseract()
_ENV_OCR = dict(os.environ, OMP_THREAD_LIMIT="1")        # sans ça : 8 s par lecture au lieu de 0,3 s
# fra.traineddata livré avec le bot (tessdata/) : le Tesseract de winget n'a que l'anglais
_TESSDATA = os.path.join(HERE, "tessdata")
TESSDATA = ["--tessdata-dir", _TESSDATA] if os.path.isfile(os.path.join(_TESSDATA, "fra.traineddata")) else []


def langues_tesseract():
    """Langues de Tesseract ({"fra", "eng"…}), vide s'il est absent ou ne répond pas."""
    if not TESSERACT:
        return set()
    try:
        r = subprocess.run([TESSERACT] + TESSDATA + ["--list-langs"], capture_output=True, timeout=15,
                           creationflags=SANS_FENETRE)
    except Exception:
        return set()
    return {l.strip() for l in r.stdout.decode("utf-8", "ignore").splitlines()[1:] if l.strip()}


def ocr(gris, psm=7, liste=None, langue="fra"):
    """Texte lu par Tesseract. L'image passe par stdin : pas de fichier temporaire (un nom d'utilisateur Windows avec
    accent empêchait cv2.imwrite dans %TEMP% : lecture toujours vide)."""
    if not TESSERACT:
        return ""
    ok, png = cv2.imencode(".png", gris)
    if not ok:
        return ""
    extra = ["-c", f"tessedit_char_whitelist={liste}"] if liste else []
    try:
        r = subprocess.run([TESSERACT] + TESSDATA + ["stdin", "stdout", "-l", langue, "--psm", str(psm)] + extra,
                           input=png.tobytes(), capture_output=True, timeout=15, env=_ENV_OCR,
                           creationflags=SANS_FENETRE)
        return r.stdout.decode("utf-8", "ignore")
    except Exception:
        return ""


_CHIFFRES = []


def _chiffres_ref():
    """Chiffres de référence (police du jeu) : modeles/chiffres/<chiffre>_<source>_<n>.png, 24x30."""
    if not _CHIFFRES:
        d = os.path.join(MODELES_DIR, "chiffres")
        for f in sorted(os.listdir(d)):
            im = lire_image(os.path.join(d, f), cv2.IMREAD_GRAYSCALE)
            if im is not None and f[0].isdigit():
                _CHIFFRES.append((f[0], im.astype(np.float32) / 255))
        if not _CHIFFRES:
            raise ConfigIncorrecte("modeles/chiffres/ est vide (dossier du bot incomplet : décompresse à nouveau le .zip)")
    return _CHIFFRES


def masque_rouge_clair(z):
    """Chiffres rouge clair (BGR ~115, 125, 251) des commandes de l'événement Forge."""
    return (z[..., 2] > 215) & (z[..., 1] < 165) & (z[..., 0] < 165)


def lire_nombre(img, zone, seuil=200, couleur="blanc", premier=False, pourcent=False, confiance=0.8,
                milliers=True, debut=0, fin=0):
    """Nombre écrit dans zone (x0, y0, x1, y1) : chaque chiffre (tache blanche — ou verte — de la police
    du jeu) est comparé aux chiffres de référence. Tesseract se trompait (« 898 226 » lu « 89 825 »,
    « 4 000 000 » lu « 3 000 000 ») : plus jamais pour les nombres. None si illisible ou douteux.
    premier : seulement le premier chiffre (ouvriers « 2/6 ») ; pourcent : le dernier signe est « % » ;
    milliers : nombre écrit « 1 234 567 » (groupes de 3 chiffres), sinon None (False : « +325000 ») ;
    debut, fin : premiers / derniers signes ignorés (1 pour « x180 », 5 pour « 180/1000 »)."""
    x0, y0, x1, y1 = (int(v) for v in zone)
    z = img[max(0, y0):y1, max(0, x0):x1]
    if z.size == 0:
        return None
    if couleur == "vert":
        b, g, r = (z[..., i].astype(np.int16) for i in range(3))
        m = ((g > 170) & (g > r + 30) & (g > b + 60)).astype(np.uint8)
    elif couleur == "jaune":                   # butin « x2 » d'un événement : chiffres jaunes (bleu ~100)
        m = (np.minimum(z[..., 1], z[..., 2]) > seuil).astype(np.uint8)
    elif couleur == "rouge":                   # événement Forge : quantité que le stock ne couvre pas
        m = masque_rouge_clair(z).astype(np.uint8)
    else:
        m = (z.min(axis=2) > seuil).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    taches = [(st[k][0], st[k][1], st[k][2], st[k][3], k) for k in range(1, n) if st[k][4] >= 12]
    if not taches:
        return None
    hs = [t[3] for t in taches if t[3] >= 9]
    if not hs:
        return None
    # hauteur des chiffres = la hauteur partagée par le plus de taches (ni le bruit ni un décor blanc
    # plus grand posé à côté du nombre ne la faussent)
    H = max(hs, key=lambda h: (sum(0.85 * h <= g <= 1.15 * h for g in hs), h))
    taches = [t for t in taches if 0.72 * H <= t[3] <= 1.3 * H]           # bruit, signe « + », décor
    if not taches:
        return None
    bas = np.median([t[1] + t[3] for t in taches])
    taches = sorted(t for t in taches if abs(t[1] + t[3] - bas) <= 0.25 * H)
    if not taches:                          # médiane entre deux hauteurs de bas : rien d'aligné
        return None
    groupes = [[taches[0]]]                # un grand blanc sépare le nombre d'un décor posé à côté
    for a, t in zip(taches, taches[1:]):
        if t[0] - (a[0] + a[2]) > 1.2 * H:
            groupes.append([])
        groupes[-1].append(t)
    taches = max(groupes, key=len)
    if pourcent or fin:
        taches = taches[:-(fin or 1)]
    taches = taches[debut:]
    if premier:
        taches = taches[:1]
    if not taches or len(taches) > 9:
        return None
    if milliers and not (premier or pourcent):
        # un décor blanc collé au nombre ferait un groupe de 1 ou 4 chiffres : refusé (jamais un faux nombre)
        tailles = [1]
        for a, t in zip(taches, taches[1:]):
            if t[0] - (a[0] + a[2]) > 0.35 * H:
                tailles.append(0)
            tailles[-1] += 1
        if tailles[0] > 3 or any(k != 3 for k in tailles[1:]):
            return None
    refs = _chiffres_ref()
    texte = ""
    for x, y, w, h, k in taches:
        d = (lab[y:y + h, x:x + w] == k).astype(np.uint8) * 255
        d = cv2.resize(d, (min(max(1, round(w * 24 / h)), 30), 24), interpolation=cv2.INTER_AREA)
        c = np.zeros((24, 30), np.uint8)
        dx = (30 - d.shape[1]) // 2
        c[:, dx:dx + d.shape[1]] = d
        v = c.astype(np.float32) / 255
        score, ch = max((1 - np.abs(v - r).mean(), ch) for ch, r in refs)
        if score < confiance:
            return None
        texte += ch
    return int(texte)


def lire_nombre_vote(img, zone):
    """Lecture prudente : 3 seuils, le nombre lu au moins 2 fois (sinon None)."""
    lus = [lire_nombre(img, zone, s) for s in (185, 205, 225)]
    lus = [v for v in lus if v is not None]
    for v in lus:
        if lus.count(v) >= 2:
            return v
    return None


def lire_texte(img, zone, psm=6):
    x0, y0, x1, y1 = (int(v) for v in zone)
    gris = cv2.cvtColor(img[max(0, y0):y1, max(0, x0):x1], cv2.COLOR_BGR2GRAY)
    if gris.size == 0:
        return ""
    gris = cv2.resize(gris, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    return " ".join(ocr(gris, psm=psm).lower().split())


def ressources(img, vote=False, zones=ZONES_ACCUEIL):
    """Compteurs du village : {"or", "elixir", "noir", "gemmes"} (None si illisible)."""
    lire = lire_nombre_vote if vote else lire_nombre
    return {k: lire(img, z) for k, z in zones.items()}


def ouvriers_libres(img):
    """Premier chiffre de « 2/6 » au-dessus de « Construire » (ouvriers libres), ou None."""
    return lire_nombre(img, ZONE_OUVRIERS, seuil=200, premier=True)


def monnaie(img, zone):
    """Icône dans zone : « or » (pièce jaune), « elixir » (goutte rose) ou None."""
    x0, y0, x1, y1 = (int(v) for v in zone)
    z = img[max(0, y0):y1, max(0, x0):x1].astype(np.int16)
    if z.size == 0:
        return None
    b, g, r = z[..., 0], z[..., 1], z[..., 2]
    elixir = ((r > 120) & (b > 120) & (g < 100)).mean()
    gold = ((r > 200) & (g > 140) & (b < 90)).mean()
    if elixir > 0.10 and elixir > gold:
        return "elixir"
    if gold > 0.10:
        return "or"
    return None


# =============================================================================
#  SESSION / GARDE-FOUS
# =============================================================================
class Session:
    def __init__(self):
        self.debut = time.time()
        self.attaques = self.suivants = self.murs = self.recoltes = self.charrettes = 0
        self.retours = self.relances = self.ecrans_inconnus = self.popups = 0
        self.gains = {"or": 0, "elixir": 0, "noir": 0}
        self.depense_murs = {"or": 0, "elixir": 0}
        self.etoiles_pct = []
        self.ameliorations = []          # « Caserne niv 17 -> 18, 15 000 000 élixir » (mode amélioration)
        self.depart = self.actuel = None
        self.forge_mat = dict.fromkeys(forge.MATERIAUX, 0)   # matériaux pris aux choix de récompense
        self.forge_commandes = self.forge_sans_choix = 0
        self.forge_points = None                             # « P/B » lu dans la fenêtre d'événement

    def resume(self):
        h = max((time.time() - self.debut) / 3600, 1e-6)
        lignes = [f"Durée : {h * 60:.0f} min",
                  f"Attaques : {self.attaques} ; villages passés (« Suivant ») : {self.suivants}",
                  f"Butin gagné (écran de fin, bonus compris) : or {fmt(self.gains['or'])}, élixir "
                  f"{fmt(self.gains['elixir'])}, noir {fmt(self.gains['noir'])}"
                  f" (soit {fmt(int((self.gains['or'] + self.gains['elixir']) / h))} or+élixir / heure)",
                  f"Remparts améliorés : {self.murs} (or {fmt(self.depense_murs['or'])}, élixir "
                  f"{fmt(self.depense_murs['elixir'])})",
                  f"Récoltes : {self.recoltes} ; charrettes à butin : {self.charrettes}",
                  f"Dégâts par attaque : {', '.join(f'{p} %' for p in self.etoiles_pct[-30:]) or '-'}",
                  f"Ressources : {self.depart} -> {self.actuel}",
                  f"Fenêtres fermées : {self.popups} ; RETOUR : {self.retours} ; relances du jeu : "
                  f"{self.relances} ; écrans inconnus : {self.ecrans_inconnus}"]
        if self.ameliorations:
            lignes.insert(1, f"Améliorations lancées : {len(self.ameliorations)} ({' ; '.join(self.ameliorations)})")
        if any(self.forge_mat.values()) or self.forge_commandes or self.forge_sans_choix:
            lignes.append("Forge : " + ", ".join(f"{m} +{n}" for m, n in self.forge_mat.items())
                          + f" ; commandes : {self.forge_commandes} ; choix sans tap : {self.forge_sans_choix}"
                          f" ; points : {self.forge_points or '?'}")
        return lignes


SESSION = Session()
ATTAQUES_AVANT = 0               # attaques déjà faites dans la session du superviseur (bot relancé)


def lire_etat(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, TypeError):
        return {}


def ecrire_etat(chemin, **valeurs):
    if not chemin:
        return
    e = lire_etat(chemin)
    e.update(valeurs)
    try:
        with open(chemin + ".tmp", "w", encoding="utf-8") as f:
            json.dump(e, f)
        os.replace(chemin + ".tmp", chemin)
    except OSError:
        pass


class Gemmes:
    """Le bot ne dépense JAMAIS de gemmes : une baisse vue 3 fois de suite (lectures prudentes,
    pas une erreur de lecture) -> arrêt de sécurité."""
    def __init__(self):
        self.ref, self.baisse, self.vu = None, 0, 0.0

    def verifier(self, img, force=False, zone=ZONES_ACCUEIL["gemmes"]):
        if not force and time.time() - self.vu < 120:
            return
        self.vu = time.time()
        v = lire_nombre_vote(img, zone)
        if v is None:
            return
        if self.ref is None:                     # début de session : comparé à la dernière lecture du bot
            try:
                with open(GEMMES_FICHIER) as f:
                    avant = int(f.read())
            except (OSError, ValueError):
                avant = None
            log(f"  gemmes : {v}" + (f" (bot arrêté à {avant} : {avant - v} dépensées hors du bot)"
                                     if avant and v < avant else ""))
        if self.ref is None or v >= self.ref:
            if self.ref is not None and v > self.ref:
                log(f"  gemmes : {self.ref} -> {v}")
            self.ref, self.baisse = v, 0
            with open(GEMMES_FICHIER, "w") as f:
                f.write(str(v))
            return
        self.baisse += 1
        log(f"  ! gemmes lues {v} (avant {self.ref}) : {self.baisse}/3")
        if self.baisse >= 3:
            garder(img, A_VERIFIER_DIR, "baisse_gemmes")
            raise ArretSecurite(f"gemmes passées de {self.ref} à {v}")

    def apres_depense(self, img, zone):
        """Juste après un « Confirmer » accepté (remparts, améliorations) : gemmes relues dans zone ; une baisse lue
        sur 2 captures -> arrêt de sécurité tout de suite (pas 3 lectures espacées de 2 min)."""
        if self.ref is None:
            return
        v = lire_nombre_vote(img, zone)
        if v is None or v >= self.ref:
            return
        time.sleep(1)
        v2 = lire_nombre_vote(capture(), zone)
        if v2 is not None and v2 < self.ref:
            garder(img, A_VERIFIER_DIR, "baisse_gemmes")
            raise ArretSecurite(f"gemmes passées de {self.ref} à {v2} juste après un « Confirmer »")


GEMMES = Gemmes()


# =============================================================================
#  FENÊTRES : boutons verts connus, croix rouges
# =============================================================================
MOTS_OK = ("ok", "réessayer", "reessayer", "recharger", "continuer", "fermer", "plus tard", "compris",
           "génial", "genial", "super", "rentrer", "reprendre", "suivant")
MOTS_INTERDITS = ("€", "$", "usd", "eur", "achat", "acheter", "prix", "offre", "offer", "boutique", "magasin",
                  "installer", "install", "payer", "gemme", "booster", "boost", "améliorer", "ameliorer",
                  "terminer", "accélérer", "accelerer", "pass", "s'inscrire", "inscrire", "classé", "classe",
                  "quitter", "jamais", "commenter", "noter", "acheter", "échanger", "echanger",
                  # événement Forge : Pass d'assemblage, « Actualiser 25 », échange avec le clan
                  "achetez", "actualiser", "débloquer", "debloquer", "demander", "craft")


def boutons_verts(img):
    """Boutons verts pleins : [(x, y, w, h, (cx, cy))]."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = (hsv[..., 0] >= 30) & (hsv[..., 0] <= 70) & (hsv[..., 1] > 90) & (hsv[..., 2] > 150)
    m = cv2.morphologyEx(m.astype(np.uint8) * 255, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(m)
    res = []
    for k in range(1, n):
        x, y, w, h, a = st[k]
        if h < 40 or w < 90 or w > 700 or h > 160 or a < 0.55 * w * h:
            continue
        res.append((x, y, w, h, (float(cen[k][0]), float(cen[k][1]))))
    return res


def bouton_vert_connu(img):
    """Bouton vert dont le texte est sur la liste MOTS_OK (sans prix, sans mot interdit) : ((x, y), texte)."""
    for (x, y, w, h, c) in boutons_verts(img):
        t = lire_texte(img, (x, y, x + w, y + h), psm=7)
        if any(ch.isdigit() for ch in t) or any(m in t for m in MOTS_INTERDITS):
            continue
        mots = re.sub(r"[^a-zàâçéèêëîïôûùüÿ' ]", " ", t).split()
        if any(m in MOTS_OK for m in mots) or "plus tard" in " ".join(mots):
            return c, t
    return None


def bouton_vert_sur(img, mots, zone=None):
    """Bouton vert (entièrement dans zone, si donnée) dont le texte passe forge.bouton_sur (un des mots, aucun
    chiffre, aucun mot interdit) : (cx, cy) ou None."""
    for (x, y, w, h, c) in boutons_verts(img):
        if zone and not (zone[0] <= x and zone[1] <= y and x + w <= zone[2] and y + h <= zone[3]):
            continue
        # deux lectures : lire_texte() rend souvent '' sur le blanc sur vert ; un refus dans l'une suffit à refuser
        t = [lire_texte(img, (x, y, x + w, y + h), psm=7), ocr_clair(img, (x, y, x + w, y + h), seuil=210).lower()]
        if any(forge.bouton_sur(v, mots, MOTS_INTERDITS) for v in t) and forge.bouton_sur(" ".join(t), mots, MOTS_INTERDITS):
            return c
    return None


ZONE_APPUYEZ, COFFRE_ETOILES = (620, 160, 920, 215), (790, 460)   # coffre du bonus des étoiles


def coffre_etoiles(img):
    """Coffre du bonus des étoiles (« Appuyez ! » au-dessus d'un coffre posé sur une table) : récompense gratuite.
    Touchers sur le coffre jusqu'à son ouverture, puis « Continuer » (bouton vert de MOTS_OK, sans prix).
    True si l'écran était là (BACK ne le ferme pas, et il revient après une relance du jeu)."""
    if "appuyez" not in lire_texte(img, ZONE_APPUYEZ, psm=7):
        return False
    log("  coffre du bonus des étoiles -> ouverture (récompense gratuite)")
    for _ in range(12):
        tap(*COFFRE_ETOILES)
        time.sleep(1.2)
        img = capture()
        # « Continuer » blanc sur vert : lire_texte() ne le lit pas, ocr_clair() oui
        b = next((cc for (x, y, w, h, cc) in boutons_verts(img) for s in (190, 210)
                  if forge.bouton_sur(ocr_clair(img, (x, y, x + w, y + h), seuil=s).lower(), ("continuer",),
                                      MOTS_INTERDITS)), None)
        if b:
            tap(*b)
            time.sleep(2)
            break
    SESSION.popups += 1
    return True


def croix_rouge(img):
    """Croix de fermeture (carré rouge arrondi avec un X blanc) : (x, y) ou None."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    rouge = ((hsv[..., 0] <= 8) | (hsv[..., 0] >= 170)) & (hsv[..., 1] > 140) & (hsv[..., 2] > 140)
    rouge = cv2.morphologyEx(rouge.astype(np.uint8) * 255, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(rouge)
    for k in range(1, n):
        x, y, w, h, a = st[k]
        if not (38 < w < 100 and 38 < h < 100 and 0.8 < w / h < 1.25 and a > 0.45 * w * h):
            continue
        zone = img[y:y + h, x:x + w]
        blanc = zone.min(axis=2) > 200
        if 0.08 < blanc.mean() < 0.45 and blanc[h // 2 - 3:h // 2 + 4, w // 2 - 3:w // 2 + 4].any():
            return float(cen[k][0]), float(cen[k][1])
    return None


def gerer_fenetre(e, img):
    """Fenêtres connues : renvoie True si quelque chose a été touché."""
    if e == "quitter":
        log("  « Voulez-vous quitter le jeu ? » -> Annuler")
        tap(*ANNULER_QUITTER)
    elif e == "noter":
        log("  « Noter Clash of Clans » -> PLUS TARD")
        tap(*PLUS_TARD)
    elif e == "inactif":
        log("  « Il y a quelqu'un ? » (déconnecté pour inactivité) -> RECHARGER LE JEU")
        tap(*cherche(img, "inactivite_recharger", zone=(200, 250, 1400, 750), seuil=0.85)[1])
        VUE["zoom_ok"] = False
    elif e == "bienvenue":
        b = cherche(img, "bienvenue_ok", marge=60)
        log("  « Heureux de vous revoir, chef ! » -> OK")
        tap(*(b[1] if b else BIENVENUE_OK))
    elif e == "panneau":
        log("  panneau « Bâtiments et héros » ouvert -> on le ferme")
        tap(*PANNEAU_X)
    elif e == "confirmer_mur":
        log("  fenêtre « Améliorer votre Rempart » hors séquence -> on la ferme (croix)")
        tap(*CONFIRMER_MUR_X)
    elif e == "charrette":
        b = cherche(img, "charrette_recuperer", marge=40)
        if b:
            log("  charrette à butin -> Récupérer")
            tap(*b[1])
            VUE["charrette"] = time.time()
            SESSION.charrettes += 1
        else:
            back()
    else:
        return False
    SESSION.popups += 1
    time.sleep(1.2)
    return True


# =============================================================================
#  VILLAGE : récolte, remparts
# =============================================================================
def recolter(img):
    """Bulles au-dessus des mines / extracteurs / foreuses (une bulle touchée = toutes celles du même
    type), puis la charrette à butin (« Récupérer » au-dessus d'elle)."""
    zone = (150, 55, 1430, 720)
    fait = []
    bulles = ("bulle_or", "bulle_elixir", "bulle_noir")
    if choix_actif() and FORGE_COMMANDES and modele_present("forge_bulle"):
        bulles += ("forge_bulle",)                     # matériau produit par le bâtiment d'événement (gratuit)
    for nom in bulles:
        b = cherche_tous(img, nom, zone, seuil=0.82)
        if b:
            tap(*b[0][1])
            fait.append("forge" if nom == "forge_bulle" else nom.split("_")[1])
            time.sleep(0.6)
    if fait:
        log(f"  récolte : {', '.join(fait)}")
        SESSION.recoltes += 1
    img = capture()
    lab = cherche(img, "charrette_label", zone=(150, 55, 1430, 720), seuil=0.8)
    if lab and ecran(img) == "accueil":
        x, y = lab[1]
        tap(x, y + 32)
        e, img2 = attendre_ecran(("charrette",), delai=3)
        if e == "charrette":
            b = cherche(img2, "charrette_recuperer", marge=40)
            if b:
                tap(*b[1])
                VUE["charrette"] = time.time()
                SESSION.charrettes += 1
                log("  charrette à butin : récupérée")
                time.sleep(1.2)
        elif ecran(img2) not in ("accueil", "quitter"):
            back()
            time.sleep(1)


def forge_zone(nom):
    """Zone calibrée de l'écran d'événement, ou None (une seule ligne de journal par zone manquante)."""
    z = EV["ecran"].get(nom)
    manque = VUE.setdefault("forge_manque", set())
    if z is None and nom not in manque:
        manque.add(nom)
        log(f"  FORGE : {nom} pas calibrée -> étape sautée")
    return z


def forge_mat(img, zone):
    """Matériau dont l'icône (modeles/forge_mat_<m>.png, optionnels) est dans zone, ou None."""
    vus = [(r[0], m) for m in forge.MATERIAUX if modele_present(f"forge_mat_{m}")      # recherche ~0,7, commande 1
           and (r := cherche_echelles(img, f"forge_mat_{m}", zone, 0.75, (1.0, 0.76, 0.72, 0.68)))]
    return max(vus)[1] if vus else None


def fenetre_forge(img):
    """Fenêtre de l'événement ouverte (un mot de mots.fenetre lu dans la zone des onglets) ?"""
    z = EV["ecran"].get("onglets")
    if not z:
        return False
    simple = lambda s: re.sub(r"(.)\1+", r"\1", s)          # « commanndes » (lu) = « commandes »
    t = simple(lire_texte(img, z))
    return any(simple(m) in t for m in EV["mots"]["fenetre"])


def forge_lire(img):
    """Fenêtre d'événement -> (points (P, B) ou None, stock {m: n ou None}, commandes [{"i", "lignes": [(matériau,
    quantité, rouge)], "bouton": zone}]) ; retient le stock et les matériaux voulus (VUE) pour les choix en combat."""
    ecr = EV["ecran"]
    pts = forge.lire_fraction(lire_texte(img, ecr["points"])) if ecr.get("points") else None
    if pts and (n := lire_nombre(img, ecr["points"], milliers=False, fin=1 + len(str(pts[1])))) is not None:
        pts = (n, pts[1])                          # « 192/4500 » se lit « 1932/4500 »
    stock = dict.fromkeys(forge.MATERIAUX)
    for m, z in zip(forge.MATERIAUX, ecr.get("inventaire") or []):
        n = lire_nombre(img, z, milliers=False, fin=1 + len(str(EV["materiaux"][m]["plafond"])))     # « 180/1000 »
        stock[m] = n if n is not None and n <= EV["materiaux"][m]["plafond"] else None
    cmds = []
    for i, c in enumerate((ecr.get("commandes") or [])[:4]):          # jamais la 5e (Pass d'assemblage)
        lignes = []
        for zq, zm in zip(c["quantites"], c["materiaux"]):
            x0, y0, x1, y1 = zq
            rouge = bool(masque_rouge_clair(img[y0:y1, x0:x1]).mean() > 0.03)          # rouge : stock insuffisant
            q = lire_nombre(img, zq, couleur="rouge" if rouge else "blanc", milliers=False)
            lignes.append((forge_mat(img, zm), q, rouge))
        cmds.append({"i": i, "lignes": lignes, "bouton": c["bouton"]})
    ouvertes = [{m: q for m, q, _ in c["lignes"]} for c in cmds if c["lignes"] and all(m and q for m, q, _ in c["lignes"])]
    VUE["forge_cmd"], VUE["forge_stock"], VUE["forge_voulus"] = ouvertes, stock, forge.voulus(ouvertes, stock)
    return pts, stock, cmds


def commande_faisable(c, stock):
    """Toutes les lignes lues, aucune quantité rouge, stock suffisant (quand il est lu)."""
    return bool(c["lignes"]) and all(m and q and not rouge and (stock.get(m) is None or stock[m] >= q)
                                     for m, q, rouge in c["lignes"])


def forge_fermer(img):
    """Ferme la fenêtre d'événement (croix, sinon RETOUR) ; gemmes relues au retour à l'accueil."""
    if ecran(img) != "accueil":
        x = croix_rouge(img)
        if x:
            tap(*x)
        else:
            back()
    e, img = attendre_ecran(("accueil",), 6)
    if e == "accueil":
        GEMMES.verifier(img, force=True)


def forge_commandes(img):
    """Accueil, événement Forge : bâtiment d'événement -> commandes gratuites (« Fabriquer » seulement si tout est
    payable en matériaux), puis récompenses gratuites de la piste. Jamais touchés : 5e commande (Pass), « Actualiser »,
    « Échanger » / « Demander » (clan), rangée du Pass, tout bouton avec un chiffre. JSON pas calibré : la fenêtre est
    lue, aucune commande ni récompense n'est touchée."""
    if not modele_present("forge_batiment"):
        if not VUE.get("forge_sans_batiment"):
            VUE["forge_sans_batiment"] = True
            log("  FORGE : modèle forge_batiment pas calibré -> visite du bâtiment sautée")
        return
    if forge_zone("onglets") is None:               # fenêtre impossible à reconnaître : on n'ouvre rien
        return
    ecr, mots = EV["ecran"], EV["mots"]
    b = cherche_echelles(img, "forge_batiment", ecr["zone_batiment"])
    if not b:
        log("  FORGE : bâtiment d'événement introuvable")
        if time.time() - VUE.get("forge_capture", 0) > 3600:
            VUE["forge_capture"] = time.time()
            garder(img, A_VERIFIER_DIR, "forge_batiment")
        return
    for _ in range(2):                             # bulle de matériau : le 1er toucher la récolte, le 2e ouvre
        tap(*b[1])
        fin = time.time() + 3
        while time.time() < fin and not (ouverte := fenetre_forge(img := capture())):
            time.sleep(0.4)
        if ouverte or ecran(img) != "accueil":
            break
    if not ouverte:
        log("  FORGE : fenêtre d'événement pas reconnue -> fermée")
        garder(img, A_VERIFIER_DIR, "forge_fenetre")
        forge_fermer(img)
        return
    pts, stock, cmds = forge_lire(img)
    k = 0
    for _ in range(4):
        cible = next(((c, p) for c in cmds if commande_faisable(c, stock)
                      and (p := bouton_vert_sur(img, mots["fabriquer"], c["bouton"]))), None)
        if cible is None:
            break
        c, p = cible
        if ESSAI or not EV.get("calibre"):
            log(f"  {'ESSAI' if ESSAI else 'FORGE'} : « Fabriquer » non touché (commande {c['i'] + 1} faisable"
                + ("" if ESSAI else ", observation : JSON pas calibré") + ")")
            break
        tap(*p)
        time.sleep(1.5)
        img = capture()
        if any(m in lire_texte(img, (300, 150, 1300, 750)) for m in mots["insuffisants"]):
            x = croix_rouge(img)                     # jamais le bouton vert à gemmes de cette fenêtre
            if x:
                tap(*x)
            else:
                back()
            log("  FORGE : « Matériaux insuffisants » -> fermé (rien payé)")
            garder(img, A_VERIFIER_DIR, "forge_insuffisants")
            time.sleep(1)
            img = capture()
            break
        SESSION.forge_commandes += 1
        k += 1
        if not fenetre_forge(img):                 # animation du gain : on laisse passer
            time.sleep(1.5)
            img = capture()
            if not fenetre_forge(img):
                break
        pts, stock, cmds = forge_lire(img)
    if (EV.get("calibre") and not ESSAI and fenetre_forge(img) and forge_zone("badge_recompenses")
            and forge_zone("onglet_recompenses") and forge_zone("rangee_gratuite")
            and forge.part_rouge(img, ecr["badge_recompenses"]) > 0.25):
        tap(*ecr["onglet_recompenses"])
        time.sleep(1.2)
        n = 0
        for _ in range(5):
            img = capture()
            p = bouton_vert_sur(img, mots["recuperer"], ecr["rangee_gratuite"])     # rangée du bas seulement
            if p is None:
                break
            tap(*p)
            n += 1
            time.sleep(1.5)
            img = capture()
            if not fenetre_forge(img):             # fenêtre du lot : « OK » / « Super », sinon sa croix
                ok, x = bouton_vert_connu(img), croix_rouge(img)
                if ok or x:
                    tap(*(ok[0] if ok else x))
                    time.sleep(1.2)
        if n:
            log(f"  FORGE récompenses : {n} récupérée(s)")
        else:
            log("  FORGE : récompense signalée sans bouton « Récupérer » reconnu (capture dans a_verifier)")
            garder(img, A_VERIFIER_DIR, "forge_recompenses")
    forge_fermer(img)
    pl = {m: EV["materiaux"][m]["plafond"] for m in forge.MATERIAUX}
    SESSION.forge_points = f"{pts[0] if pts else '?'}/{pts[1] if pts else EV['points_equipement']}"
    log(f"  FORGE commandes : +{k} (total {SESSION.forge_commandes}) ; points {SESSION.forge_points} ; stock "
        + " ".join(f"{m} {'?' if stock[m] is None else stock[m]}/{pl[m]}" for m in forge.MATERIAUX))


def rangees_rempart(img):
    """Lignes « Rempart x N » visibles dans le panneau : [(prix, (cx, cy))] (prix None = illisible / trop cher,
    écrit en rouge)."""
    res = []
    for s, (cx, cy) in cherche_tous(img, "liste_rempart", (1225, 55, 1420, 805), seuil=0.8, ecart=30):
        prix = lire_nombre(img, (1440, cy + 8, 1568, cy + 34), seuil=200)
        res.append((prix, (cx, cy)))
    return res


def boutons_mur(img):
    """Boutons « Améliorer » du rempart sélectionné : {"or": ((x, y), prix), "elixir": (...)}.
    Le bouton bleu de l'anneau de rempart n'est JAMAIS retenu."""
    res = {}
    for s, (cx, cy) in cherche_tous(img, "btn_ameliorer", (300, 560, 1420, 895), seuil=0.75, ecart=40):
        cx, cy = int(cx), int(cy)
        fond = img[cy - 40:cy - 20, cx - 58:cx - 48].reshape(-1, 3).astype(int)
        if fond.size == 0:
            continue
        b, g, r = fond.mean(axis=0)
        if b > r:                  # fond bleu (b 232, r 18) : anneau de rempart -> JAMAIS ; beige : b 160, r 212
            continue
        m = monnaie(img, (cx + 35, cy - 104, cx + 75, cy - 74))
        if m and m not in res:
            prix = lire_nombre(img, (cx - 62, cy - 102, cx + 42, cy - 76), seuil=200)
            if prix:                                   # « Améliorer plus » n'a pas de prix : jamais retenu
                res[m] = ((cx, cy - 40), prix)
    return res


def ameliorer_murs(img, mdo=False):
    """Remparts : « Construire » -> lignes « Rempart x N » (la moins chère) -> « Améliorer » (or ou élixir,
    selon ce qui dépasse le plus la réserve) -> « Confirmer » (vérifié : titre, bouton, icône, prix).
    mdo : base des ouvriers (--murs-mdo), son or et son élixir au-dessus de RESERVE_MDO ; même panneau, mêmes boutons,
    fenêtre « Améliorer au niveau N ? » lue par mdo_fenetre()."""
    r = ressources(img)
    if r["or"] is None or r["elixir"] is None:
        r = ressources(capture(), vote=True)
    if r["or"] is None or r["elixir"] is None:
        return 0
    if not (MURS_MDO if mdo else MURS):
        return 0
    quoi = "remparts MDO" if mdo else "remparts"
    libres = ouvriers_libres(img)
    # seules les ressources qui ont atteint leur seuil de déclenchement payent ce passage
    actives = dict(RESERVE_MDO) if mdo else {
        k: res for k, res, des in (("or", RESERVE_OR, MURS_DES_OR), ("elixir", RESERVE_ELIXIR, MURS_DES_ELIXIR))
        if r[k] >= des}
    surplus = max((r[k] - res for k, res in actives.items()), default=0)
    # MDO : prix du rempart le moins cher vu au dernier passage (jamais moins ensuite), sinon le moins cher du jeu
    # prix du rempart le moins cher vu au dernier passage (village : 1 M avant le 1er passage, ex. HDV 11 niveau 12)
    if surplus < (VUE.get("mdo_mur_mini", MDO_MURS_PRIX[0]) if mdo else VUE.get("mur_mini", 1_000_000)):
        return 0
    if not libres:                   # sans ouvrier libre le jeu proposerait des gemmes : on n'essaie pas
        if time.time() - VUE.get("log_ouvriers", 0) > 1800:
            VUE["log_ouvriers"] = time.time()
            log(f"  {quoi} : {'aucun ouvrier libre' if libres == 0 else 'compteur des ouvriers illisible'} -> plus tard")
        return 0
    faits, touche = 0, False
    img = ouvrir_onglet("mdo_ouvriers" if mdo else "ouvriers")     # pas l'onglet du labo resté ouvert
    if img is None or ecran(img) != "panneau":
        return 0
    VUE["zoom_ok"] = False
    try:
        dernier_prix = 0
        for _ in range(MURS_PAR_PASSE):
            surplus = {k: (r[k] - actives[k] if k in actives else -1) for k in ("or", "elixir")}
            if max(surplus.values()) < dernier_prix:   # le rempart suivant ne coûte jamais moins : inutile de chercher
                return faits
            lignes, sens, vu, fin_liste = [], 1, False, False
            for essai in range(20):     # liste longue, réordonnée après chaque rempart : vers le bas puis le haut
                toutes = rangees_rempart(img)
                vu = vu or bool(toutes)                 # ligne « Rempart » vue, même trop chère
                lignes = [l for l in toutes if l[0]]
                if lignes:
                    break
                vue = img[60:800, 1180:1590].astype(np.int16)
                y0, y1 = (760, 240) if sens > 0 else (240, 760)
                glisser(1390, y0, 1390, y1, 450)
                time.sleep(1.0)
                img = capture()
                if ecran(img) != "panneau":
                    return faits
                if np.abs(img[60:800, 1180:1590].astype(np.int16) - vue).mean() < 3:      # bout de la liste
                    if sens < 0:
                        fin_liste = True
                        break
                    sens = -1
            cle = "murs_absents_mdo" if mdo else "murs_absents"
            if not faits:                               # liste vue en entier sans aucune ligne « Rempart » :
                VUE[cle] = VUE.get(cle, 0) + 1 if fin_liste and not vu else 0     # 2 fois de suite = tous au max
                if VUE[cle] == 2:
                    log(f"  {quoi} : plus aucune ligne « Rempart » dans la liste -> l'ouvrier gardé est libéré")
            if not lignes:
                log(f"  {quoi} : ligne « Rempart » introuvable dans la liste")
                garder(img, A_VERIFIER_DIR, "rempart_introuvable")
                return faits
            prix, (x, y) = min(lignes)
            mini, maxi = MDO_MURS_PRIX if mdo else (1_000_000, 20_000_000)
            if prix < mini or prix > maxi:
                log(f"  {quoi} : prix lu bizarre ({fmt(prix)}) -> on arrête")
                return faits
            VUE["mdo_mur_mini" if mdo else "mur_mini"] = prix
            choix = max(surplus, key=surplus.get)
            if surplus[choix] < prix:
                return faits
            tap(x + 40, y + 12)                         # la ligne : la caméra va sur un rempart de ce niveau
            touche = True
            time.sleep(1.6)
            img = capture()
            boutons = boutons_mur(img)
            if choix not in boutons:
                autre = "or" if choix == "elixir" else "elixir"
                if autre in boutons and surplus[autre] >= prix:
                    choix = autre
                else:
                    log(f"  {quoi} : bouton « Améliorer » ({choix}) introuvable -> on arrête")
                    garder(img, A_VERIFIER_DIR, "bouton_rempart")
                    return faits
            (bx, by), prix_bouton = boutons[choix]
            if prix_bouton and prix_bouton != prix:
                log(f"  {quoi} : prix du bouton {fmt(prix_bouton)} (liste {fmt(prix)})")
                prix = max(prix, prix_bouton)
                if surplus[choix] < prix:
                    return faits
            tap(bx, by)
            time.sleep(1.3)
            img = capture()
            if mdo:                                     # pas de mot « Confirmer » : prix lu obligatoire
                f = mdo_fenetre(img) or {}
                ok_titre, icone, prix_conf = bool(f), f.get("monnaie"), f.get("prix")
                ok_btn = f and (1.0, f["bouton"])
            else:
                ok_titre = cherche(img, "murs_confirmer_titre", marge=30)
                ok_btn = cherche(img, "murs_confirmer_btn", marge=40)
                icone = monnaie(img, (1185, 772, 1248, 830))
                prix_conf = lire_nombre(img, (1008, 780, 1188, 820), seuil=200)
            if not (ok_titre and ok_btn) or icone != choix or (prix_conf and abs(prix_conf - prix) > prix * 0.05) \
                    or (mdo and not prix_conf):
                log(f"  ! {quoi} : fenêtre de confirmation inattendue (titre {bool(ok_titre)}, bouton "
                    f"{bool(ok_btn)}, icône {icone}, prix {fmt(prix_conf)}) -> fermée sans valider")
                garder(img, A_VERIFIER_DIR, "confirmation_rempart")
                if mdo or ok_titre:
                    fermer(img, mdo)
                else:
                    back()
                    time.sleep(1)
                return faits
            if ESSAI:
                log(f"  ESSAI : aurait lancé Rempart{' MDO' if mdo else ''} pour {fmt(prix)} "
                    f"{'or' if choix == 'or' else 'élixir'}")
                fermer(img, mdo)
                return faits
            avant = r[choix]
            tap(*ok_btn[1])
            time.sleep(1.6)
            img = capture()
            e = ecran(img)
            if (mdo_fenetre(img) if mdo else e == "confirmer_mur"):
                log(f"  ! {quoi} : la confirmation est restée ouverte -> fermée")
                fermer(img, mdo)
                return faits
            zones = ZONES_PANNEAU if e == "panneau" else ZONES_ACCUEIL      # le panneau reste ouvert
            r = ressources(img, zones=zones)
            apres = r.get(choix)
            if r["or"] is None or r["elixir"] is None or apres is None or \
                    not (avant - prix * 1.05 <= apres <= avant - prix * 0.5):
                time.sleep(1.5)                          # compteur encore en train de descendre ?
                r = ressources(capture(), vote=True, zones=zones)
                apres = r.get(choix)
            if apres is None or not (avant - prix * 1.05 <= apres <= avant - prix * 0.5):
                log(f"  ! {quoi} : {choix} {fmt(avant)} -> {fmt(apres)} après la confirmation : on arrête")
                garder(img, A_VERIFIER_DIR, "rempart_apres")
                return faits
            GEMMES.apres_depense(img, zones["noir" if mdo else "gemmes"])     # MDO : gemmes sur la 3e ligne
            faits += 1
            dernier_prix = prix
            SESSION.murs += 1
            SESSION.depense_murs[choix] += avant - apres
            log(f"  rempart{' MDO' if mdo else ''} amélioré ({'or' if choix == 'or' else 'élixir'} {fmt(avant)} -> {fmt(apres)})")
            if r["or"] is None or r["elixir"] is None:
                return faits
            if ecran(img) != "panneau":                  # panneau refermé : on le rouvre
                img = ouvrir_onglet("mdo_ouvriers" if mdo else "ouvriers")
                if img is None or ecran(img) != "panneau":
                    return faits
        return faits
    finally:
        img = capture()
        if ecran(img) == "panneau":
            tap(*PANNEAU_X)
            time.sleep(0.8)
        if touche:
            deselectionner()
        if faits:
            log(f"  {quoi} : {faits} amélioré(s) ce passage (total session {SESSION.murs})")


# =============================================================================
#  MODE AMÉLIORATION (--amelioration) : bâtiments, héros, labo, animaux — jamais d'attaque
# =============================================================================
# Panneau « Construire » (vu le 8 déc. 2026, HDV 16) : 4 onglets en bas — ouvriers « 0/6 », laboratoire
# (« Améliorations d'armée ») « 0/1 », enclume (forge des équipements : jamais), animalerie (« Familiers ») « 0/1 ».
# Chaque liste : améliorations en cours (barre verte) en haut, puis une ligne par objet : nom, durée + chrono, prix
# (blanc = payable, rouge = trop cher) + icône. Toucher une ligne ouvre DIRECTEMENT la fenêtre « Améliorer votre
# <nom> au niveau N ? » : croix (1413, 70), « Confirmer » vert avec prix et icône (comme les remparts) ; à gauche
# « Confirmer Marteau… » (objet magique : JAMAIS) ; au-dessus « Économisez jusqu'à » (jamais touché).
ONGLETS = {"ouvriers": (1222, 850), "labo": (1330, 850), "animaux": (1545, 850)}
ZONES_ONGLETS = {"ouvriers": (1195, 850, 1262, 878), "labo": (1300, 850, 1365, 878),
                 "animaux": (1520, 850, 1585, 878)}       # « 0/6 » : 1er chiffre = libres
ZONE_LABO = (1500, 672, 1570, 712)                       # accueil : « 0/1 » du labo à droite des ouvriers
FENETRE_X = CONFIRMER_MUR_X                              # même fenêtre que les remparts
ZONE_TITRE = (330, 40, 1275, 90)
ZONE_PRIX_CONF, ZONE_ICONE_CONF = (1008, 780, 1188, 820), (1185, 772, 1248, 830)
NOM_ONGLET = {"ouvriers": "ouvriers", "labo": "laboratoire", "animaux": "animalerie"}
OCCUPE = {"ouvriers": "aucun ouvrier libre", "labo": "laboratoire occupé", "animaux": "animalerie occupée"}
# shortcut: minuteurs du panneau (petite police) illisibles par Tesseract, donc pas lus : un passage toutes les
# 30 min au plus tard (jusqu'à 30 min d'ouvrier inactif) ; lire les minuteurs si ça devient gênant
AMELIO_PAUSE = 30 * 60
RESSOURCE_FR = {"or": "or", "elixir": "élixir", "noir": "élixir noir"}
# Base des ouvriers (vu le 8 déc. 2026, MDO 10) : panneau à 2 onglets, ouvriers « 1/3 » (Maître d'ouvrage, O.T.T.O…)
# et laboratoire astral « 1/1 » ; mêmes lignes (et mêmes remparts) que le village principal ; or et élixir de la MDO
# aux places de l'or et de l'élixir, gemmes sur la 3e ligne (pas d'élixir noir). Fenêtre « Améliorer au niveau N ? »
# sans nom ni mot « Confirmer » : bouton vert prix + icône, placé selon l'objet (rempart, piège : au centre ; héros,
# troupe : à droite), croix rouge en haut à droite de la fenêtre (place variable).
ONGLETS.update(mdo_ouvriers=(1277, 862), mdo_labo=(1492, 862))
ZONES_ONGLETS.update(mdo_ouvriers=(1240, 848, 1320, 880), mdo_labo=(1455, 848, 1535, 880))
NOM_ONGLET.update(mdo_ouvriers="ouvriers de la MDO", mdo_labo="laboratoire astral")
OCCUPE.update(mdo_ouvriers="aucun ouvrier libre dans la MDO", mdo_labo="laboratoire astral occupé")
RESERVE_MDO = {"or": 0, "elixir": 0}                    # or / élixir de la MDO jamais dépensés (rien gardé : ils
                                                         # ne servent qu'à la MDO)
MDO_MURS_PRIX = (2_000, 1_000_000)                       # prix possibles d'un rempart de la MDO (niveaux 2 à 10)
MDO_HORS_PLANNING = {"BB Builder Hall", "BB Wall", "BB Builders Hut"}   # maison des ouvriers, remparts, B.O.T.O (gemmes)


def ocr_clair(img, zone, psm=7, seuil=190):
    """Texte blanc ou jaune (police du jeu, contour noir) : masque des pixels clairs puis Tesseract. Bien plus juste
    que lire_texte() sur les titres et les noms du panneau (« Améliorer votre Grand gardien au Niveau 68 ? »)."""
    x0, y0, x1, y1 = (int(v) for v in zone)
    z = img[max(0, y0):y1, max(0, x0):x1].astype(np.int16)
    if z.size == 0:
        return ""
    m = ((z[..., 1] > seuil) & (z[..., 2] > seuil)).astype(np.uint8) * 255
    m = cv2.resize(255 - m, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    return " ".join(ocr(cv2.copyMakeBorder(m, 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255), psm=psm).split())


def monnaie_prix(img, zone):
    """Icône d'un prix : « or », « elixir », « noir » (goutte sombre) ou None. Une gemme n'est jamais reconnue :
    rien n'est payé sans une de ces trois icônes."""
    m = monnaie(img, zone)
    if m:
        return m
    x0, y0, x1, y1 = (int(v) for v in zone)
    z = img[max(0, y0):y1, max(0, x0):x1]
    return "noir" if z.size and (z.max(axis=2) < 70).mean() > 0.2 else None   # goutte 0,27-0,38 ; or, élixir 0,08-0,10


def prix_rouge(img, zone):
    """Prix écrit en rouge (ressource insuffisante) ?"""
    x0, y0, x1, y1 = (int(v) for v in zone)
    z = img[max(0, y0):y1, max(0, x0):x1].astype(np.int16)
    b, g, r = z[..., 0], z[..., 1], z[..., 2]
    return z.size > 0 and ((r > 220) & (g > 90) & (g < 165) & (b < 155)).mean() > 0.03


def panneau_ouvert(img):
    """Panneau « Construire » ouvert, quel que soit l'onglet (l'enclume de la barre d'onglets est là ; MDO, sans
    enclume : le bouton des filtres en haut à gauche du panneau)."""
    return (cherche(img, "panneau_enclume", zone=(1380, 800, 1500, 900), seuil=0.85) or
            cherche(img, "mdo_panneau_filtre", zone=(1170, 0, 1270, 60), seuil=0.85)) is not None


def lignes_liste(img):
    """Lignes de la liste du panneau avec un prix : [(y du nom, prix, monnaie)]. Prix None si rouge (trop cher) ou
    illisible. Repère : le chrono brun à droite du nom (absent des objets verrouillés ; les améliorations en cours
    n'ont pas de prix)."""
    res = []
    for _, (_, cy) in cherche_tous(img, "liste_chrono", (1555, 60, 1600, 800), seuil=0.7, ecart=15):
        y = int(cy)
        if 72 <= y <= 760:                            # ligne entière visible (prix sous le nom)
            zp = (1395, y + 12, 1566, y + 38)
            prix = None if prix_rouge(img, zp) else lire_nombre(img, zp)
            res.append((y, prix, monnaie_prix(img, (1566, y + 13, 1592, y + 35))))
    return sorted(res)


def fenetre_amelioration(img):
    """Fenêtre « Améliorer votre <nom> au niveau N ? » : {"nom", "niveau", "prix", "monnaie", "bouton"} ou None.
    Prix None si rouge ou illisible ; monnaie None si ce n'est ni or, ni élixir, ni noir (gemmes : jamais)."""
    b = cherche(img, "murs_confirmer_btn", marge=40)        # « Confirmer » du bouton vert (pas celui du marteau)
    if not b:
        return None
    for seuil in (190, 170, 210):                          # « Niveau Î16 » : bruit toléré, autre seuil sinon
        m = re.search(r"am[ée]liorer\s+votre\s+(.+?)\s+au\s+niveau\D{0,3}?(\d+)",
                      ocr_clair(img, ZONE_TITRE, seuil=seuil), re.I)
        if m:
            break
    else:
        return None
    prix = None if prix_rouge(img, ZONE_PRIX_CONF) else lire_nombre(img, ZONE_PRIX_CONF)
    return {"nom": m.group(1), "niveau": int(m.group(2)), "prix": prix,
            "monnaie": monnaie_prix(img, ZONE_ICONE_CONF), "bouton": b[1]}


def mdo_fenetre(img):
    """Fenêtre « Améliorer au niveau N ? » de la base des ouvriers : {"nom": None, "niveau", "prix", "monnaie",
    "bouton"} ou None. Bouton : le plus grand bouton vert du bas (jamais la flèche verte « retour » du labo, en haut).
    Prix None si rouge ou illisible ; monnaie « or », « elixir » ou None (gemmes : jamais reconnues)."""
    boutons = [b for b in boutons_verts(img) if b[1] > 600 and b[2] >= 200]
    if not boutons:
        return None
    for seuil in (190, 170, 210):                          # titre lu « AMEIIORER au Niveau 7 ? »
        m = re.search(r"r\s+au\s+niveau\D{0,3}?(\d+)", ocr_clair(img, ZONE_TITRE, seuil=seuil), re.I)
        if m:
            break
    else:
        return None
    x, y, w, h, c = max(boutons, key=lambda b: b[2] * b[3])
    zp = (x + 5, y + 15, x + w - 5, y + h - 15)            # prix blanc, icône à droite (ignorée par lire_nombre)
    z = img[y + 5:y + h - 5, x + w - 85:x + w - 5].astype(np.int16)
    b_, g, r = z[..., 0], z[..., 1], z[..., 2]
    # icône sur le vert clair du bouton (que le masque « or » de monnaie() prend pour de l'or : r < g ici)
    violet = ((r > 120) & (b_ > 120) & (g < 100)).mean()              # élixir 0,11-0,13
    jaune = ((r > 200) & (g > 140) & (b_ < 90) & (r > g + 15)).mean()  # or 0,24 ; bouton seul 0
    monn = "elixir" if violet > 0.06 and violet > jaune else "or" if jaune > 0.06 else None
    return {"nom": None, "niveau": int(m.group(1)), "prix": None if prix_rouge(img, zp) else lire_nombre(img, zp),
            "monnaie": monn, "bouton": c}


def deselectionner():
    """L'objet touché par une ligne du panneau reste sélectionné, panneau fermé (ses boutons restent à l'écran, dont
    l'anneau de rempart bleu) : ouvrir puis fermer le panneau « Construire » le désélectionne (vu dans la MDO)."""
    if ecran(capture()) not in ("accueil", "mdo"):
        return
    tap(*CONSTRUIRE)
    for _ in range(8):
        time.sleep(0.5)
        if panneau_ouvert(capture()):
            tap(*PANNEAU_X)
            time.sleep(0.8)
            return


def fermer(img, mdo=False):
    """Croix de la fenêtre d'amélioration. MDO : la croix change de place selon la fenêtre -> cherchée (jamais celle du
    panneau, plus à droite), sinon RETOUR."""
    x = croix_rouge(img[:, :1450]) if mdo else FENETRE_X
    if x:
        tap(*x)
    else:
        back()
    time.sleep(1.2)


_PRIO = {}


def priorites():
    """Ordre d'analyse.py, par onglet : {nom simple: (rang, secondes ou None)}. Ouvriers : héros 0, armée 1,
    défenses 2, pièges et cabanes 3, ressources 4, None = jamais (hôtel de ville, établi, remparts, cabanes de
    B.O.B et des assistants). Labo : compo du bot (E-drag, ballon, rage, gel, Slammer) 0, le reste 1. Animaux :
    ANIMAUX_PRIORITE. Secondes (si donnees/village.json) : chaîne restante (ouvriers : la plus longue d'abord) ou
    prochaine recherche (labo, animaux : la plus courte d'abord)."""
    if _PRIO:
        return _PRIO
    import analyse as A
    with open(os.path.join(A.JEU, "noms_fr.json"), encoding="utf-8") as f:
        noms = json.load(f)
    affiche = {}                                             # nom simple -> nom du jeu (journal)

    def fr(o):
        n = noms.get(o["lv"][0].get("TID"), o["name"])
        affiche.setdefault(nom_simple(n), n)
        return nom_simple(n)
    p = {"ouvriers": {}, "labo": {}, "animaux": {}, "mdo_ouvriers": {}, "mdo_labo": {}}
    for o in A.table("buildings") + A.table("traps"):
        l0 = o["lv"][0]
        if l0.get("BuildingClass", "").startswith("Npc"):
            continue
        mdo = l0.get("VillageType") == "1"                   # base des ouvriers : même ordre, ses propres exclus
        p["mdo_ouvriers" if mdo else "ouvriers"].setdefault(
            fr(o), None if o["name"] in (MDO_HORS_PLANNING if mdo else A.HORS_PLANNING)
            else A.RANG_CLASSE.get(l0.get("BuildingClass"), 3))
    for o in A.table("heroes"):                              # après les autels (même nom) : héros d'abord
        p["mdo_ouvriers" if o["lv"][0].get("VillageType") == "1" else "ouvriers"][fr(o)] = 0
    for o in A.table("characters") + A.table("spells"):
        if o["lv"][0].get("VillageType") != "1":
            p["labo"].setdefault(fr(o), 0 if o["name"] in A.COMPO_BOT else 1)
        else:                                                # MDO : toutes les cartes sont posées -> même rang
            p["mdo_labo"].setdefault(fr(o), 0)
    for o in A.table("pets"):
        p["animaux"].setdefault(fr(o), A.ANIMAUX_PRIORITE.index(o["name"]) if o["name"] in A.ANIMAUX_PRIORITE else 99)
    duree = {k: {} for k in p}
    chemin = os.path.join(HERE, "donnees", "village.json")
    if os.path.exists(chemin):
        try:
            for ch in A.analyser(A.charger_village(chemin))["chaines"]:
                if ch.fait:
                    f = {"animalerie": "animaux"}.get(ch.file, ch.file)
                    k, s = nom_simple(ch.nom), (sum(t[1] for t in ch.fait) if ch.file == "ouvriers" else ch.fait[0][1])
                    duree[f][k] = max(duree[f].get(k, s), s) if f == "ouvriers" else min(duree[f].get(k, s), s)
        except Exception as e:
            log(f"  amélioration : donnees/village.json illisible ({e}) -> ordre par catégorie seulement")
    for f in p:
        _PRIO[f] = {k: (rang, duree[f].get(k)) for k, rang in p[f].items()}
    _PRIO["_noms"] = affiche
    return _PRIO


def nom_liste(texte, onglet):
    """Nom du jeu reconnu dans le texte lu (« x 7 » retiré) : nom simple, ou None si rien n'est assez proche
    ou si deux noms se valent (doute = on ne touche pas)."""
    # aucun nom de ces listes n'a de chiffre : « L.A.5.5.1 » est « L.A.S.S.I »
    t = nom_simple(re.sub(r"\s+[xX]\s*\d+\s*$", "", texte)).translate(str.maketrans("501", "soi"))
    if len(t) < 3:
        return None
    notes = sorted(((SequenceMatcher(None, n, t).ratio(), n) for n in priorites()[onglet]), reverse=True)
    if notes[0][0] < 0.8 or (len(notes) > 1 and notes[0][0] - notes[1][0] < 0.05):
        return None
    return notes[0][1]


def nom_ligne(img, y, onglet):
    """Nom (simple) de la ligne y de la liste : plusieurs lectures (Tesseract rend parfois rien sur un mot court)."""
    zone = (1282 if onglet == "animaux" else 1238, y - 15, 1505, y + 15)     # animaux : 2 portraits à gauche
    for seuil, psm in ((190, 7), (190, 8), (170, 7), (200, 6)):        # psm 8 : un seul mot (« Dragon »)
        nom = nom_liste(ocr_clair(img, zone, psm=psm, seuil=seuil), onglet)
        if nom:
            return nom
    # mot court seul (« Mine » de la MDO) : lu seulement dans une zone serrée autour du texte clair
    z = img[zone[1]:zone[3], zone[0]:zone[2]]
    xs = np.where(((z[..., 1] > 200) & (z[..., 2] > 200)).any(axis=0))[0]
    if len(xs):
        serre = (zone[0] + xs[0] - 4, zone[1], zone[0] + xs[-1] + 5, zone[3])
        for seuil, psm in ((210, 7), (190, 8)):
            nom = nom_liste(ocr_clair(img, serre, psm=psm, seuil=seuil), onglet)
            if nom:
                return nom
    return None


def reserves(onglet=""):
    """Ressources payables et leur réserve (MDO : or et élixir de la base des ouvriers, pas d'élixir noir)."""
    if onglet.startswith("mdo"):
        return dict(RESERVE_MDO)
    return {"or": RESERVE_OR, "elixir": RESERVE_ELIXIR, "noir": RESERVE_NOIR}


def cle_priorite(onglet, nom, prix, monnaie, r):
    """Clé de tri (la plus petite d'abord). Sans export du village : le plus cher d'abord pour les ouvriers (le plus
    long, en gros), le moins cher d'abord pour le labo et les animaux (part du compteur de la ressource)."""
    rang, s = priorites()[onglet][nom]
    part = prix / max(1, r[monnaie])
    if onglet.endswith("ouvriers"):
        return rang, -(s if s is not None else part)
    return rang, (s if s is not None else part)


def pages_liste():
    """Captures de la liste de l'onglet ouvert, du haut vers le bas (seulement des glissés de la liste :
    ~620 px par glissé pour 745 visibles, chaque ligne est entière sur au moins une page)."""
    img, avant = capture(), None
    for _ in range(10):                                       # haut de la liste d'abord
        if not panneau_ouvert(img):
            return
        vue = img[60:800, 1180:1590].astype(np.int16)
        if avant is not None and np.abs(vue - avant).mean() < 3:
            break
        avant = vue
        glisser(1390, 250, 1390, 760, 450)
        time.sleep(1.0)
        img = capture()
    for _ in range(20):
        yield img
        avant = img[60:800, 1180:1590].astype(np.int16)
        glisser(1390, 760, 1390, 300, 450)
        time.sleep(1.0)
        img = capture()
        if not panneau_ouvert(img) or np.abs(img[60:800, 1180:1590].astype(np.int16) - avant).mean() < 3:
            return                                            # bas de la liste


def ouvrir_onglet(onglet):
    """Panneau « Construire » ouvert sur l'onglet (jamais un toucher d'onglet sans le panneau : au village, ces
    points tombent sur le sac à dos des objets magiques). Renvoie la capture, ou None."""
    img = capture()
    if not panneau_ouvert(img):
        if ecran(img) not in ("accueil", "mdo"):
            return None
        tap(*CONSTRUIRE)
        for _ in range(8):                            # rouvert sur le dernier onglet (labo : écran inconnu)
            time.sleep(0.5)
            img = capture()
            if panneau_ouvert(img):
                break
        else:
            return None
    tap(*ONGLETS[onglet])
    time.sleep(1.5)
    img = capture()
    return img if panneau_ouvert(img) else None


def fermer_fenetre(img, quoi, mdo=False):
    log(f"  ! amélioration : {quoi} -> fenêtre fermée sans valider")
    garder(img, A_VERIFIER_DIR, "amelioration")
    fermer(img, mdo)


def ouvriers_gardes(onglet):
    """Ouvriers laissés libres par les améliorations de l'onglet : 1 pour les remparts (remparts cochés, tant que la
    liste montre encore une ligne « Rempart »), sinon 0. Les remparts se font sans attente mais avec un ouvrier libre."""
    mdo = onglet.startswith("mdo")
    finis = VUE.get("murs_absents_mdo" if mdo else "murs_absents", 0) >= 2
    return int(onglet.endswith("ouvriers") and (MURS_MDO if mdo else MURS) and not finis)


def ameliorer_onglet(onglet, r):
    """Lance la 1re amélioration de l'onglet selon priorites(), parmi les lignes au prix blanc payé en or, élixir ou
    noir et <= compteur - réserve. Renvoie (résultat, compteurs) : « lance », « essai », « rien » ou « doute »
    (fenêtre inattendue, prix ou ressource qui ne collent pas : le passage s'arrête). Onglets « mdo_… » : base des
    ouvriers (or et élixir de la MDO, fenêtre lue par mdo_fenetre(), sans nom : prix et icône de la ligne vérifiés)."""
    mdo = onglet.startswith("mdo")
    lire_fenetre = mdo_fenetre if mdo else fenetre_amelioration
    img = ouvrir_onglet(onglet)
    if img is None:
        log(f"  amélioration : panneau « Construire » pas ouvert ({NOM_ONGLET.get(onglet, onglet)}) -> plus tard")
        VUE["amelio_rate"] = True
        return "doute", r
    libres = lire_nombre(img, ZONES_ONGLETS[onglet], premier=True)
    if libres is None:                                 # onglet encore en train de s'afficher : 2e lecture
        time.sleep(1)
        img = capture()
        libres = lire_nombre(img, ZONES_ONGLETS[onglet], premier=True)
    if libres is None and onglet == "animaux" and "bloquez" in lire_texte(img, (1180, 430, 1595, 530)):
        log("  animalerie pas encore débloquée (hôtel de ville 14) -> ignorée")
        VUE["sans_animaux"] = True
        return "rien", r
    if libres is None:
        log(f"  ! amélioration : compteur du {NOM_ONGLET[onglet]} illisible")
        garder(img, A_VERIFIER_DIR, "amelioration_compteur")
        return "doute", r
    garde = ouvriers_gardes(onglet)
    if garde and libres and not VUE.get("log_garde"):
        VUE["log_garde"] = True
        log(f"  1 ouvrier gardé pour les remparts{' de la MDO' if mdo else ''} (améliorés entre les attaques)")
    libres = max(0, libres - garde)
    if libres == 0 and not ESSAI:                     # sans ouvrier libre, « Confirmer » proposerait des gemmes
        return "rien", r
    res = reserves(onglet)
    cands = {}
    for page in pages_liste():
        for y, prix, m in lignes_liste(page):
            if prix and m in res and prix <= r[m] - res[m]:
                nom = nom_ligne(page, y, onglet)
                if nom and priorites()[onglet][nom][0] is not None and (onglet, nom) not in VUE.get("exclus", ()) and not (
                        onglet.endswith("ouvriers") and priorites()[onglet][nom][0] == 0 and not AMELIO_HEROS):
                    cands[(nom, prix, m)] = cle_priorite(onglet, nom, prix, m, r)
    if not cands:
        return "rien", r
    nom, prix, m = min(cands, key=cands.get)
    for page in pages_liste():                         # la ligne choisie, retrouvée depuis le haut
        y = next((y for y, p, mm in lignes_liste(page) if (p, mm) == (prix, m) and
                  nom_ligne(page, y, onglet) == nom), None)
        if y:
            tap(1330, y)
            break
    else:
        log(f"  amélioration : ligne {nom} ({fmt(prix)}) perdue dans la liste")
        return "doute", r
    time.sleep(1.5)
    img = capture()
    f = lire_fenetre(img)
    if not f:
        if panneau_ouvert(img):
            log(f"  ! amélioration : pas de fenêtre « Améliorer … » après la ligne {nom}")
            garder(img, A_VERIFIER_DIR, "amelioration_ligne")
        else:
            x = croix_rouge(img)                       # placement d'un bâtiment neuf : sa croix rouge annule
            if x and not mdo:
                log(f"  ! amélioration : fenêtre inconnue après la ligne {nom} -> croix, ignorée pour la session")
                garder(img, A_VERIFIER_DIR, "amelioration")
                tap(*x)
                time.sleep(1.2)
            else:
                fermer_fenetre(img, f"fenêtre inconnue après la ligne {nom} -> ignorée pour la session", mdo)
            # ex. bâtiment neuf à placer (croix / coche sur la carte) : pas une amélioration, on ne la reprend plus
            VUE.setdefault("exclus", set()).add((onglet, nom))
        return "doute", r
    if ((f["nom"] is not None and SequenceMatcher(None, nom_simple(f["nom"]), nom).ratio() < 0.75)
            or f["monnaie"] != m or not f["prix"]
            or abs(f["prix"] - prix) > prix * 0.05 or f["prix"] > r[m] - res[m]):
        fermer_fenetre(img, f"fenêtre « {f['nom']} » {fmt(f['prix'])} {f['monnaie']} (choix {nom} {fmt(prix)} {m})", mdo)
        return "doute", r
    prix, nom_jeu = f["prix"], priorites()["_noms"].get(nom, f["nom"])
    quoi = f"{nom_jeu} niv {f['niveau'] - 1} -> {f['niveau']}, {fmt(prix)} {RESSOURCE_FR[m]}"
    if ESSAI or not libres:
        log(f"  ESSAI : aurait lancé {nom_jeu} {f['niveau']} pour {fmt(prix)} {RESSOURCE_FR[m]}"
            + ("" if libres else f" ({OCCUPE[onglet]} : rien ne serait lancé)"))
        fermer(img, mdo)
        return "essai", r
    avant = r[m]
    tap(*f["bouton"])
    time.sleep(2)
    img = capture()
    if lire_fenetre(img):
        fermer_fenetre(img, "la fenêtre est restée ouverte après « Confirmer »", mdo)
        return "doute", r
    if panneau_ouvert(img):
        zones = ZONES_PANNEAU
    elif ecran(img) in ("accueil", "mdo"):
        zones = ZONES_ACCUEIL
    else:                                              # fenêtre surprise (gemmes ?) : croix, sinon RETOUR
        log("  ! amélioration : écran inattendu après « Confirmer » -> fermé, passage arrêté")
        garder(img, A_VERIFIER_DIR, "amelioration_apres")
        x = croix_rouge(img)
        if x:
            tap(*x)
        else:
            back()
        time.sleep(1.2)
        return "doute", r
    r2 = ressources(img, zones=zones)
    if r2[m] is None or not (avant - prix * 1.05 <= r2[m] <= avant - prix * 0.5):
        time.sleep(1.5)                                # compteur encore en train de descendre ?
        r2 = ressources(capture(), vote=True, zones=zones)
    if None in [r2[k] for k in res] or not (avant - prix * 1.05 <= r2[m] <= avant - prix * 0.5):
        log(f"  ! amélioration : {RESSOURCE_FR[m]} {fmt(avant)} -> {fmt(r2[m])} après « Confirmer » "
            f"({quoi}) : passage arrêté")
        garder(img, A_VERIFIER_DIR, "amelioration_ressource")
        return "doute", r
    GEMMES.apres_depense(img, zones["noir" if mdo else "gemmes"])
    log(f"AMÉLIORATION : {quoi}")
    SESSION.ameliorations.append(quoi)
    return "lance", {k: r2[k] for k in res}


# Assistants (vus le 10 déc. 2026, HDV 11) : panneau « Construire » ouvert, une bulle à gauche du panneau avec le
# portrait de l'apprenti ouvrier (onglet ouvriers) ou de l'assistant du labo (onglet labo) : « Disponible » s'il est
# libre, sinon son chrono. La bulle ouvre la fenêtre de l'assistant : améliorations en cours (la plus longue en haut),
# chacune avec un bouton vert « Assigner », puis « Accélérer votre <nom> ? / Voulez-vous assigner l'apprenti à … ? »
# et « Confirmer » (portrait, aucun prix) : gratuit, 1 h de travail. JAMAIS « Améliorer 500 » (gemmes) en bas de la
# fenêtre, jamais la case « Assigner jusqu'à la fin », jamais l'Alchimiste (« Convertir »).
ZONE_BULLE_ASSISTANT, BULLE_ASSISTANT = (975, 355, 1100, 400), (1060, 377)
ZONE_TITRE_ASSISTANT = (500, 35, 1100, 90)
ASSISTANTS = {"ouvriers": ("ouvrier", "Apprenti ouvrier"), "labo": ("labo", "Assistant du labo")}


def assistant_libre(img):
    """Bulle « Disponible » d'un assistant à gauche du panneau « Construire »."""
    return "disponible" in ocr_clair(img, ZONE_BULLE_ASSISTANT).lower()


def boutons_assigner(img):
    """Boutons « Assigner » de la fenêtre d'un assistant : [(y, (cx, cy))] du haut vers le bas. Texte lu : « assign… »
    (lu « ASSigNEeR » en direct), aucun chiffre, aucun mot interdit ; seulement dans la liste (jamais le grand
    « Améliorer » en gemmes du bas)."""
    return sorted((int(y), c) for x, y, w, h, c in boutons_verts(img)
                  if 1250 <= x and x + w <= 1430 and 320 <= y and y + h <= 715 and
                  forge.bouton_sur(ocr_clair(img, (x + 5, y + 3, x + w - 5, y + h - 3)), ("assign",), MOTS_INTERDITS))


def confirmer_assistant(img):
    """« Confirmer » de « Voulez-vous assigner l'apprenti / l'assistant à … ? » : (cx, cy) ou None (texte de la
    fenêtre et du bouton vérifiés : aucun chiffre, aucun mot interdit)."""
    if "assigner l" not in lire_texte(img, (380, 320, 1230, 410)):
        return None
    return next((c for x, y, w, h, c in boutons_verts(img) if 550 <= x and x + w <= 1050 and 600 <= y and
                 forge.bouton_sur(ocr_clair(img, (x + 5, y + 5, x + w - 5, y + h - 5)), ("confirmer",), MOTS_INTERDITS)),
                None)


def affecter_assistants():
    """Apprenti ouvrier et assistant du labo libres -> 1re amélioration (recherche) en cours de leur liste, la plus
    longue. Panneau « Construire » laissé ouvert. Fenêtre inattendue : croix (sinon RETOUR), on n'insiste pas.
    Renvoie le nombre d'affectations."""
    faits = 0
    for onglet, (mot, nom) in ASSISTANTS.items():
        img = ouvrir_onglet(onglet)
        if img is None or not assistant_libre(img):
            continue
        tap(*BULLE_ASSISTANT)
        time.sleep(1.5)
        img = capture()
        titre_ok = mot in ocr_clair(img, ZONE_TITRE_ASSISTANT).lower()
        boutons = boutons_assigner(img) if titre_ok else []
        if titre_ok and not boutons:                   # sa fenêtre, mais rien en cours à lui confier
            log(f"  assistant : {nom} libre, aucune amélioration en cours à lui assigner")
            fermer(img, mdo=True)
            continue
        if not boutons:
            log(f"  ! assistant : fenêtre inattendue après la bulle « Disponible » ({nom}) -> fermée")
            garder(img, A_VERIFIER_DIR, "assistant")
            fermer(img, mdo=True)
            return faits
        y, b = boutons[0]
        cible = ocr_clair(img, (780, y, 1040, y + 47)) or "?"
        if ESSAI:
            log(f"  ESSAI : aurait affecté {nom} -> {cible}")
            fermer(img, mdo=True)
            continue
        tap(*b)
        time.sleep(1.5)
        img = capture()
        ok = confirmer_assistant(img)
        if not ok:
            log(f"  ! assistant : confirmation inattendue ({nom} -> {cible}) -> fermée sans valider")
            garder(img, A_VERIFIER_DIR, "assistant_confirmer")
            back()                                     # la confirmation (par-dessus la fenêtre), puis la fenêtre
            time.sleep(1.2)
            fermer(capture(), mdo=True)
            return faits
        tap(*ok)
        time.sleep(2)
        img = capture()
        if confirmer_assistant(img) or boutons_assigner(img):
            log(f"  ! assistant : {nom} -> {cible} pas confirmé (fenêtre inchangée) -> fermée")
            garder(img, A_VERIFIER_DIR, "assistant_apres")
            back()
            time.sleep(1.2)
            fermer(capture(), mdo=True)
            return faits
        log(f"ASSISTANT : {nom} -> {cible}")
        faits += 1
        fermer(img, mdo=True)                          # croix de la fenêtre (jamais celle du panneau, plus à droite)
    return faits


def ameliorer_village(img, mdo=False):
    """Un passage du mode amélioration (écran d'accueil du village principal) : ouvriers (bâtiments et héros), labo,
    animalerie. mdo : base des ouvriers, ouvriers (bâtiments, Machine et Hélico de combat) puis laboratoire astral.
    Renvoie les secondes à attendre avant le passage suivant."""
    r = ressources(img, vote=True)
    if None in [r[k] for k in reserves("mdo" if mdo else "")]:
        return 60
    if mdo:
        onglets = ["mdo_ouvriers"] + (["mdo_labo"] if AMELIO_LABO else [])
    else:
        onglets = [o for o, oui in (("ouvriers", True), ("labo", AMELIO_LABO),
                                    ("animaux", AMELIO_ANIMAUX and not VUE.get("sans_animaux"))) if oui]
    lances = 0
    VUE["zoom_ok"] = False                             # la caméra suit chaque ligne touchée
    try:
        for onglet in onglets:
            for _ in range(6 if onglet.endswith("ouvriers") else 1):
                res, r = ameliorer_onglet(onglet, r)
                lances += res == "lance"
                if res != "lance":
                    break
            if res == "doute":
                break
        else:
            if not mdo:                                # assistants libres : gratuits, sur ce qui vient d'être lancé
                affecter_assistants()
    finally:
        img = capture()
        if (mdo_fenetre if mdo else fenetre_amelioration)(img):
            fermer(img, mdo)
            img = capture()
        if panneau_ouvert(img):
            tap(*PANNEAU_X)
            time.sleep(0.8)
        deselectionner()
    log(f"  passage d'amélioration{' MDO' if mdo else ''} : {lances} amélioration(s) lancée(s)")
    # panneau pas ouvert (coffre des étoiles, fenêtre par-dessus) : on réessaie au prochain arrêt à l'accueil, 3 fois
    if VUE.pop("amelio_rate", False) and not lances and VUE.get("amelio_echecs", 0) < 3:
        VUE["amelio_echecs"] = VUE.get("amelio_echecs", 0) + 1
        VUE["retour"] = True                           # --farmer : repassage avant la prochaine attaque
        return 60
    VUE["amelio_echecs"] = 0
    # quelque chose de lancé : un ouvrier peut rester libre pour un objet moins prioritaire -> on revient vite
    return 5 * 60 if lances else AMELIO_PAUSE


# =============================================================================
#  RECHERCHE D'UN VILLAGE
# =============================================================================
def lire_butin(img):
    """Butin disponible. Un décor blanc derrière les chiffres (neige) peut gêner un seuil : 4 seuils
    essayés, la première lecture valide (groupes de 3 chiffres) l'emporte ; puis chiffres jaunes (butin x2)."""
    res = {}
    for k in ("or", "elixir") + (("noir",) if MIN_NOIR else ()):   # noir lu seulement s'il est demandé
        res[k] = None
        for couleur, s in [(couleur, s) for couleur in ("blanc", "jaune") for s in (200, 185, 215, 230)]:
            res[k] = lire_nombre(img, ZONES_BUTIN[k], s, couleur=couleur)
            if res[k] is not None:
                break
    return res


def butin_stable(delai=10):
    """Butin disponible lu 2 fois pareil (0,3 s d'écart) sur l'écran de recherche : (img, butin) ou (img, None)."""
    fin = time.time() + delai
    prec, img = None, None
    while time.time() < fin:
        img = capture()
        if ecran(img) != "recherche":
            prec = None
            time.sleep(0.3)
            continue
        b = lire_butin(img)
        if b["or"] is not None and b["elixir"] is not None and b == prec:
            return img, b
        prec = b
        time.sleep(0.3)
    return img, None


def passer_suivant():
    """« Suivant » puis attente que l'ancien village parte (sinon on relirait le même)."""
    tap(*SUIVANT)
    SESSION.suivants += 1
    fin = time.time() + 5
    while time.time() < fin:
        time.sleep(0.3)
        if ecran(capture()) != "recherche":
            return True
    return False


def cible_ok(b):
    # noir illisible (None) : la cible ne passe que si le noir n'est pas demandé
    return (b["or"] + b["elixir"] >= SEUIL_BUTIN and b["or"] >= MIN_OR and b["elixir"] >= MIN_ELIXIR
            and (not MIN_NOIR or (b.get("noir") or 0) >= MIN_NOIR))


def materiau_repere(img):
    """Recherche : matériau d'événement de la cible (icône sous l'élixir noir), ou None (pas calibré / pas vu)."""
    z = EV and EV["ecran"].get("materiau_reco")
    return forge_mat(img, z) if z else None


def forge_cible_ok(img):
    """--forge : bon butin mais matériau dont les commandes n'ont pas besoin -> village suivant (au plus
    FORGE_PASSES_MAX d'affilée, puis on attaque quand même). La rune (rare) est toujours bonne."""
    VUE["forge_reco"] = m = materiau_repere(img) if FORGE else None
    v = VUE.get("forge_voulus")
    if not FORGE or m is None or not v or m in v or m == "rune":
        VUE["forge_passes"] = 0
        return True
    VUE["forge_passes"] = VUE.get("forge_passes", 0) + 1
    if VUE["forge_passes"] > FORGE_PASSES_MAX:
        VUE["forge_passes"] = 0
        return True
    log(f"  FORGE : matériau {m} pas utile -> village suivant")
    return False


def demande_interface():
    """« stop » / « pause » posés par l'interface, sinon None."""
    return "stop" if os.path.exists(STOP_FICHIER) else ("pause" if os.path.exists(PAUSE_FICHIER) else None)


def nom_simple(texte):
    """« Bot-EDRAG » et « bot edrag » -> « botedrag » (accents, espaces et tirets ignorés)."""
    t = unicodedata.normalize("NFKD", texte.lower())
    return "".join(c for c in t if c.isalnum())


def recette_deja_active():
    try:
        with open(RECETTE_FICHIER, encoding="utf-8") as f:
            return nom_simple(f.read()) == nom_simple(RECETTE)
    except OSError:
        return False


def activer_recette(nom):
    """Écran de l'armée -> « Recettes sauvegardées » -> « Utiliser » sur la recette nom (lue par OCR).
    Le jeu revient seul sur « Mon armée », armée prête. True si fait. Ne touche que l'onglet, le glissé
    de la liste et le bouton « Utiliser » dont le texte a été lu."""
    voulu = nom_simple(nom)
    tap(*ONGLET_RECETTES)
    time.sleep(1.5)
    avant = None
    for _ in range(8):                                    # haut de la liste d'abord
        petit = cv2.resize(capture(), (160, 90)).astype(int)
        if avant is not None and np.abs(petit - avant).mean() < 2:
            break
        avant = petit
        glisser(900, 300, 900, 850)
        time.sleep(1.0)
    avant, vus = None, []
    for _ in range(12):
        img = capture()
        for _, (x, y) in cherche_tous(img, "recette_crayon", (40, 120, 200, 880), seuil=0.85):
            lu = lire_texte(img, (x + 20, y - 18, x + 520, y + 18), psm=7)
            if lu not in vus:
                vus.append(lu)
            # OCR un peu flou toléré, mais chiffres identiques : « Armée 3 » n'est jamais « Armée 5 »
            if (SequenceMatcher(None, nom_simple(lu), voulu).ratio() < 0.8
                    or re.sub(r"\D", "", lu) != re.sub(r"\D", "", nom)):
                continue
            bouton = None                                 # 1er bouton vert de la recette, texte blanc lu
            for (bx, by, bw, bh, c) in boutons_verts(img):
                if 1380 < c[0] < 1560 and abs(c[1] - (y + 60)) < 25 and by + bh < 875:
                    g = cv2.cvtColor(img[by:by + bh, bx:bx + bw], cv2.COLOR_BGR2GRAY)
                    blanc = cv2.threshold(g, 235, 255, cv2.THRESH_BINARY_INV)[1]
                    if "utiliser" in ocr(cv2.resize(blanc, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC),
                                         psm=7).lower():
                        bouton = c
            if not bouton:
                continue                                  # bouton sous le bord : la liste va glisser
            log(f"  compo : recette « {lu} » -> Utiliser")
            tap(*bouton)
            e, _ = attendre_ecran(("armee",), delai=6)
            if e == "armee":
                return True
            log("  compo : écran de l'armée pas revenu après « Utiliser »")
            garder(capture(), A_VERIFIER_DIR, "recette")
            return False
        petit = cv2.resize(img, (160, 90)).astype(int)
        if avant is not None and np.abs(petit - avant).mean() < 2:
            break                                         # bas de la liste
        avant = petit
        glisser(900, 820, 900, 250)
        time.sleep(1.2)
    log(f"  compo : recette « {nom} » introuvable (lues : {', '.join(vus) or 'aucune'}) -> armée inchangée")
    garder(img, A_VERIFIER_DIR, "recette_introuvable")
    tap(*ONGLET_ARMEE)
    time.sleep(1.5)
    return False


def rechercher(fin_session=None):
    """Écran de recherche : passe les villages jusqu'à or + élixir >= SEUIL_BUTIN, puis attaque."""
    n, illisibles, debut = 0, 0, time.time()
    while True:
        d = demande_interface()
        if n > RECHERCHES_MAX or (fin_session and time.time() >= fin_session) or d:
            log(f"  {d} demandé(e) -> retour au village" if d else f"  {n} villages sans cible -> retour au village")
            tap(*TERMINER)                             # rien n'est posé : retour au village
            time.sleep(3)
            return "abandon"
        img, b = butin_stable()
        if b is None:
            if img is not None and ecran(img) == "recherche":
                illisibles += 1
                if illisibles <= 3:
                    garder(img, A_VERIFIER_DIR, "butin_illisible")
                log("  butin illisible -> village suivant")
                passer_suivant()
                n += 1
                continue
            return "perdu"
        total = b["or"] + b["elixir"]
        if cible_ok(b) and forge_cible_ok(img):
            log(f"  CIBLE après {n} « Suivant » ({time.time() - debut:.0f} s) : or {fmt(b['or'])} + élixir "
                f"{fmt(b['elixir'])} = {fmt(total)}" + (f", noir {fmt(b['noir'])}" if b.get("noir") is not None else "")
                + (f" ; matériau {VUE['forge_reco']}" if VUE.get("forge_reco") else ""))
            return attaquer(img, b)
        n += 1
        if n % 10 == 0:
            log(f"  {n} villages passés (dernier : {fmt(total)})")
        if n > RECHERCHES_MAX or (fin_session and time.time() >= fin_session) or demande_interface():
            continue                                   # retour au village en haut de la boucle, sans « Suivant »
        if not passer_suivant():
            log("  « Suivant » sans effet -> on réessaie")


# =============================================================================
#  ATTAQUE
# =============================================================================
def lire_barre(img):
    """Cartes de la barre du bas : {nom: (x, y)} + "cc": [x des sorts du château de clan]."""
    y0 = 728
    zone = img[y0:895, :]
    res = {}
    for n in CARTES:
        t = modele("carte_" + n)
        r = cv2.matchTemplate(zone, t, cv2.TM_CCOEFF_NORMED)
        _, s, _, (mx, my) = cv2.minMaxLoc(r)
        if s >= SEUIL_CARTE:
            res[n] = (mx + t.shape[1] // 2, 815)
    droite = max([res[k][0] for k in ("rage", "gel") if k in res] or [res.get("aq", (1100, 0))[0]])
    res["cc"] = [int(cx) + 35 for s, (cx, cy) in cherche_tous(img, "cc_bouclier", (0, 738, 1600, 790), 0.8, 40)
                 if cx > droite + 40]
    return res


def carte_vide(img, x):
    """Carte grise (plus rien à poser) ? Grise ET sombre : au début de la recherche, les nuages blanchissent
    toute la barre (grise mais très claire) alors que « Terminer la bataille » est déjà là -> faux combat repris."""
    z = img[770:860, int(x) - 40:int(x) + 40]
    if z.size == 0:
        return True
    hsv = cv2.cvtColor(z, cv2.COLOR_BGR2HSV)
    return hsv[..., 1].mean() < 45 and hsv[..., 2].mean() < 200


def troupes_posees(img):
    """Combat avec troupes déjà posées : « Capituler », ou carte dragons/ballons grise (après 1 étoile le
    bouton redevient « Terminer la bataille »)."""
    if cherche(img, "capituler"):
        return True
    cartes = lire_barre(img)
    return any(carte_vide(img, cartes[n][0]) for n in ("edrag", "ballon") if n in cartes)


def point_ok(x, y):
    """Point de la carte hors des boutons (jamais un toucher sur l'interface pendant le déploiement)."""
    if not (5 < x < 1595 and 5 < y < 722):
        return False
    if (x < 280 and y < 260) or (x > 1225 and y < 205):      # butin disponible / compteurs
        return False
    if (x < 490 and y > 630) or (x > 1320 and y > 575):      # Terminer / Améliorer l'armée / Suivant
        return False
    if x > 1480 and 455 < y < 570:                           # bouton de vitesse
        return False
    return True


def geometrie(cote):
    a, b, f0, f1 = COTES[cote]
    dx, dy = b[0] - a[0], b[1] - a[1]
    long = math.hypot(dx, dy)
    nx, ny = dy / long, -dx / long
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    if (mx - CENTRE[0]) * nx + (my - CENTRE[1]) * ny < 0:
        nx, ny = -nx, -ny
    def bord(f, ecart=DECALAGE):
        return (a[0] + dx * f + nx * ecart, a[1] + dy * f + ny * ecart)
    def ligne(n, ecart=DECALAGE):
        return [bord(f0 + (f1 - f0) * (i + 0.5) / n, ecart) for i in range(n)]
    def vers_centre(p, k):
        return (p[0] + (CENTRE[0] - p[0]) * k, p[1] + (CENTRE[1] - p[1]) * k)
    lat = (dx / long, dy / long)
    return bord, ligne, vers_centre, lat, (f0 + f1) / 2


def lire_cartes(img, d):
    """Cartes de l'overlay de choix, disposition d ; quantité des matériaux (« x105 ») relue par lire_nombre()."""
    cartes = [forge.classer_carte(lire_texte(img, z), EV, MOTS_INTERDITS) for z in d["cartes"]]
    for k, (x0, y0, x1, _) in zip(cartes, d["cartes"]):
        if k["cat"] == "materiau":
            k["qte"] = lire_nombre(img, (x0 + 60, y0, x1 - 60, y0 + 38), milliers=False, debut=1) or k["qte"]
    return cartes


def choix_affiche(img):
    """Overlay « Choisissez une récompense ! » (événement Forge) : bandeau rouge (sans OCR), puis un mot lu.
    Sa disposition (combat ou victoire), sinon None."""
    d = forge.voile_choix(img, EV)
    return d if d and any(m in lire_texte(img, d["bandeau"], psm=7) for m in EV["mots"]["choix"]) else None


def attendre_fin_choix():
    """Sans aucun toucher : l'overlay part seul à la fin de son compte à rebours (~10 s) ; 20 s au plus."""
    for _ in range(20):
        time.sleep(1)
        if not choix_affiche(capture()):
            return


def gerer_choix(img):
    """Overlay de choix de récompense (paliers de destruction, 3 étoiles) : True s'il était là (choix fait ou
    seulement observé), False sinon. Forge : matériaux d'abord (rune en tête) ; farm : ressources d'abord. Aucun toucher
    tant que le JSON n'est pas calibré, ni si une carte est inconnue ou contient un mot interdit : capture gardée,
    attente de la fin du compte à rebours."""
    if not choix_actif() or not choix_affiche(img):
        return False
    time.sleep(1.2)                                  # fondu des cartes
    img = capture()
    d = choix_affiche(img)
    if not d:                                        # parti pendant le fondu
        return True
    cartes = lire_cartes(img, d)
    i = forge.choisir(cartes, "forge" if FORGE else "farm", VUE.get("forge_voulus", set()), EV)
    pas = ("observation, JSON pas calibré" if not EV.get("calibre") else
           "cartes non reconnues" if i is None else
           f"déjà {FORGE_CHOIX_MAX} choix dans ce combat" if VUE.get("forge_choix_n", 0) >= FORGE_CHOIX_MAX else None)
    if pas:
        garder(img, A_VERIFIER_DIR, "forge_choix")
        log(f"  FORGE choix : aucun ({pas})")
        SESSION.forge_sans_choix += 1
        attendre_fin_choix()
        return True
    tap(*d["tap"][i])
    time.sleep(1)
    img = capture()
    if choix_affiche(img):                           # carte seulement sélectionnée : bouton de validation sûr
        p = bouton_vert_sur(img, EV["mots"]["valider_choix"])
        if p:
            tap(*p)
        else:
            attendre_fin_choix()
    VUE["forge_choix_n"] = VUE.get("forge_choix_n", 0) + 1
    c = cartes[i]
    q = "?" if c["qte"] is None else c["qte"]
    if c["cat"] == "troupes":
        log("  FORGE choix : troupes")
    else:
        log(f"  FORGE choix : {c['nom'] or 'matériau'} +{q}")
    if c["cat"] == "materiau" and c["nom"] and c["qte"]:
        SESSION.forge_mat[c["nom"]] += c["qte"]
        st = VUE.get("forge_stock")
        if st and st.get(c["nom"]) is not None:
            st[c["nom"]] += c["qte"]
            VUE["forge_voulus"] = forge.voulus(VUE.get("forge_cmd", []), st)
    return True


def attendre_t(t0, t):
    reste = t0 + t - time.time()
    if reste > 0:
        time.sleep(reste)
    # shortcut: le planning ne recule pas pendant la pause du choix (sorts suivants un peu plus tôt en temps de jeu),
    # à décaler si les replays montrent des sorts gaspillés
    if t >= 6 and choix_actif():                      # palier de destruction impossible avant 6 s
        gerer_choix(capture())


def poser(cartes, nom, points):
    """Choisit la carte puis touche les points (ceux qui tombent sur l'interface sont ignorés)."""
    if nom not in cartes:
        return 0
    pts = [(x, y) for x, y in points if point_ok(x, y)]
    if not pts:
        return 0
    tap(*cartes[nom])
    time.sleep(0.12)
    taps(pts)
    return len(pts)


def choisir_siege(cartes):
    """Engin de siège = la carte qui suit les ballons, si ce n'est pas une carte connue. Jamais le bouton
    d'échange : le jeu refusait le Slammer (« Votre Broyeur de pierres est vide ! »), la fenêtre « Changer »
    se rouvrait et mangeait le toucher des ballons -> engin posé à leur place, puis cassé en retouchant sa carte."""
    if "slammer" in cartes or "ballon" not in cartes:
        return cartes
    # le Slammer vide porte un « ! » qui fait rater son modèle ; l'engin suit la dernière carte de troupes
    x = max(cartes[k][0] for k in ("edrag", "ballon", "extra") if k in cartes) + 135
    if any(abs(v[0] - x) < 60 for k, v in cartes.items() if k != "cc"):
        return cartes                                  # pas d'engin : la carte suivante est connue
    cartes = dict(cartes)
    cartes["siege"] = (x, 815)
    return cartes


def attaquer(img, butin):
    """Déploiement en ligne sur un côté du losange (vue au dézoom maximal), puis suivi du combat."""
    VUE["forge_choix_n"] = 0
    cartes = lire_barre(img)
    manque = [n for n in ("edrag", "ballon", "rage", "gel") if n not in cartes]
    log(f"  barre : {', '.join(k for k in cartes if k != 'cc')}"
        f"{' + ' + str(len(cartes['cc'])) + ' sort(s) du château' if cartes['cc'] else ''}"
        f"{' ; manque ' + ', '.join(manque) if manque else ''}")
    if "edrag" not in cartes and "ballon" not in cartes:
        garder(img, A_VERIFIER_DIR, "barre_inconnue")
        log("  ! ni dragons ni ballons reconnus : on n'attaque pas (village suivant)")
        passer_suivant()
        return "rien"
    cartes = choisir_siege(cartes)
    siege = "slammer" if "slammer" in cartes else ("siege" if "siege" in cartes else None)
    cote = random.choice(list(COTES))
    bord, ligne, vers_centre, lat, fm = geometrie(cote)
    m = bord(fm)
    garder(img, CAPTURES_DIR, f"cible_{cote}", GARDER_CAPTURES)
    log(f"  attaque côté {cote}")

    t0 = time.time()
    premier = "ballon" if "ballon" in cartes else "edrag"    # armée sans ballons : les dragons ouvrent
    poser(cartes, premier, ligne(10 if premier == "ballon" else 9))
    time.sleep(0.25)
    if ecran(capture()) == "recherche":                # rien n'est parti : point sûr près du sommet
        log("  ! premier déploiement refusé -> point sûr près du sommet")
        poser(cartes, premier, [POINT_SUR[cote]])
        time.sleep(0.4)
        if ecran(capture()) == "recherche":
            garder(capture(), A_VERIFIER_DIR, "deploiement_refuse")
            log("  ! le combat ne démarre pas : village suivant (zoom à refaire au village)")
            VUE["zoom_ok"] = False
            passer_suivant()
            return "rien"
    if premier == "ballon":
        poser(cartes, "edrag", ligne(9))
    attendre_t(t0, 2.5)
    if siege:
        poser(cartes, siege, [m])
    attendre_t(t0, 3.5)
    for h, f in (("bk", fm - 0.08), ("aq", fm + 0.08), ("rc", fm), ("mp", fm), ("gw", fm), ("dd", fm)):
        poser(cartes, h, [bord(f)])
    # ce qui n'est pas parti (point refusé) : près du sommet, toujours libre
    img = capture()
    for n in ("ballon", "edrag"):
        if n in cartes and not carte_vide(img, cartes[n][0]):
            poser(cartes, n, [POINT_SUR[cote]] * 10)
    attendre_t(t0, 6)
    poser(cartes, "rage", [vers_centre(bord(fm - 0.15), 0.28), vers_centre(bord(fm + 0.15), 0.28)])
    attendre_t(t0, 8)
    if "extra" in cartes:                              # troupes d'événement gratuites : derrière la ligne
        poser(cartes, "extra", ligne(10) * 3)
    attendre_t(t0, 12)
    for h in HEROS:                                    # capacités des héros (toucher la carte du héros posé)
        if h in cartes:
            tap(*cartes[h])
            time.sleep(0.15)
    attendre_t(t0, 14)
    c2 = vers_centre(m, 0.6)
    poser(cartes, "rage", [(c2[0] + lat[0] * 90, c2[1] + lat[1] * 90), (c2[0] - lat[0] * 90, c2[1] - lat[1] * 90)])
    attendre_t(t0, 17)
    poser(cartes, "gel", [CENTRE])
    for x in cartes.get("cc", []):                     # sorts du château : vers le cœur
        cartes["_cc"] = (x, 815)
        poser(cartes, "_cc", [vers_centre(m, 0.8)])
    attendre_t(t0, 27)
    poser(cartes, "gel", [vers_centre(m, 1.2), (CENTRE[0] - lat[0] * 110, CENTRE[1] - lat[1] * 110)])
    SESSION.attaques += 1
    return suivre_combat(t0, butin)


def suivre_combat(t0, butin=None):
    """Attend l'écran de fin (vitesse x4 dès que le bouton « 1x » apparaît), lit le résultat, « Rentrer »."""
    vitesse = False
    while time.time() - t0 < 330:
        img = capture()
        if gerer_choix(img):                           # avant ecran() : l'overlay pourrait passer pour la fin
            continue
        e = ecran(img)
        if e == "resultats":
            time.sleep(1.5)                            # les chiffres défilent
            img = capture()
            return fin_combat(img)
        if e in ("noter", "quitter", "bienvenue"):
            gerer_fenetre(e, img)
            continue
        if e == "recherche":                           # pas un combat : « Suivant » est là, on reprend la recherche
            log("  pas de combat en cours (écran de recherche) -> recherche")
            return "recherche"
        if e is None and time.time() - t0 > 60:
            app = appli_au_premier_plan()
            if app != PAQUET:
                return "perdu"
        if not vitesse:
            v = cherche(img, "vitesse_1x", marge=30)
            if v:
                tap(*v[1])
                vitesse = True
                log("  vitesse x4")
        time.sleep(2)
    log("  ! pas d'écran de fin après 5 min 30")
    garder(capture(), A_VERIFIER_DIR, "combat_sans_fin")
    return "perdu"


def fin_combat(img):
    time.sleep(2.5)                                   # le bonus de ligue s'affiche ligne par ligne
    if choix_actif():                                 # choix final (3 étoiles) posé sur l'écran de fin ?
        for _ in range(3):
            if not gerer_choix(capture()):
                break
    img2 = capture()
    if ecran(img2) == "resultats":
        img = img2
    pct = lire_nombre(img, ZONE_POURCENT, couleur="vert", pourcent=True)
    gains = {k: lire_nombre(img, z) for k, z in ZONES_GAINS.items()}
    bonus = {k: lire_nombre(img, z, milliers=False) for k, z in ZONES_BONUS.items()}      # « +325000 »
    total = {k: (gains[k] or 0) + (bonus[k] or 0) for k in gains}
    for k in total:
        SESSION.gains[k] += total[k]
    if pct is not None and pct <= 100:
        SESSION.etoiles_pct.append(pct)
    log(f"  FIN : {pct if pct is not None else '?'} % ; or +{fmt(gains['or'])} élixir +{fmt(gains['elixir'])} "
        f"noir +{fmt(gains['noir'])} ; bonus or +{fmt(bonus['or'])} élixir +{fmt(bonus['elixir'])} "
        f"noir +{fmt(bonus['noir'])}")
    garder(img, CAPTURES_DIR, "resultat", GARDER_CAPTURES)
    r = cherche(img, "resultats_rentrer")
    if r or not (choix_actif() and choix_affiche(img2)):   # jamais de toucher à l'aveugle sur l'overlay de choix
        tap(*(r[1] if r else RENTRER))
    else:
        log("  FORGE : choix encore affiché -> « Rentrer » pas touché")
    time.sleep(3)
    return "fini"


# =============================================================================
#  BOUCLE PRINCIPALE
# =============================================================================
def attaque_permise():
    """Le bot peut-il lancer un combat (et activer une recette) ? Jamais en essai à blanc ; en amélioration,
    seulement avec --farmer."""
    return not ESSAI and (not AMELIORATION or FARMER)


def passage_farmer(retour, ouvriers, labo, depuis, garde=0):
    """--amelioration --farmer, à l'accueil : passage d'amélioration maintenant ? Seulement au premier arrêt à
    l'accueil après un combat (ou au lancement), et s'il y a de quoi faire : un ouvrier (en plus des garde gardés pour
    les remparts) ou le labo libre (compteurs de l'accueil ; None = illisible : on va voir), ou 30 min depuis le
    dernier passage (l'animalerie et les assistants n'ont pas de compteur sur l'accueil)."""
    if not retour:
        return False
    du = depuis >= AMELIO_PAUSE or ouvriers is None or labo is None or ouvriers > garde or labo > 0
    if not du:
        log("  retour au village : aucun ouvrier ni labo libre -> pas de passage d'amélioration")
    return du


def attente_autre_appareil(vus, maintenant):
    """Secondes d'attente sur « un autre appareil se connecte » (vus : heures des fois précédentes) : 10 min, puis 30
    et 60 min si ça revient dans les 2 h ; None la 4e fois en 2 h : le bot s'arrête (code 6)."""
    n = sum(maintenant - t < 2 * 3600 for t in vus)
    return ATTENTES_AUTRE_APPAREIL[n] if n < len(ATTENTES_AUTRE_APPAREIL) else None


def gerer_autre_appareil(img, fin_session=None):
    """« Connexion perdue » : le compte est ouvert sur un autre appareil (ou le réseau a coupé). Aucun toucher, aucun
    RETOUR pendant l'attente (le jeu reprendrait la session et éjecterait le joueur de son autre appareil), puis
    « RECHARGER ». Renvoie None (on reprend), « limite » (arrêt demandé ou fin de session pendant l'attente) ou
    « autre_appareil » (4e fois en 2 h : le bot s'arrête)."""
    confirme = autre_appareil_confirme(img)
    vus = VUE.setdefault("autre_appareil", [])
    attente = attente_autre_appareil(vus, time.time()) if confirme else ATTENTES_AUTRE_APPAREIL[0]
    garder(img, A_VERIFIER_DIR, "autre_appareil")
    if attente is None:
        log("  ! « Un autre appareil se connecte à ce village » 4 fois en 2 h : le compte est joué ailleurs, "
            "le bot s'arrête")
        return "autre_appareil"
    if confirme:
        vus.append(time.time())
    log(f"  « Connexion perdue{' : un autre appareil se connecte à ce village' if confirme else ''} » : le compte "
        f"est utilisé ailleurs -> le bot attend {attente // 60} min sans rien toucher")
    if dormir(attente, fin_session):
        log("  arrêt pendant l'attente « autre appareil »")
        return "limite"
    GEMMES.ref = None                        # gemmes peut-être dépensées sur l'autre appareil : pas un faux arrêt
    img = capture()
    if not autre_appareil(img):
        return None                          # fenêtre déjà fermée (par l'utilisateur ou le jeu)
    b = cherche(img, "connexion_recharger", zone=(380, 480, 700, 570), seuil=0.85)
    if b:
        log("  fin de l'attente « autre appareil » -> RECHARGER")
        tap(*b[1])
        time.sleep(5)
    else:
        log("  fin de l'attente « autre appareil » -> relance du jeu")
        relancer_jeu(forcer=True, apres_attente=True)
    VUE["zoom_ok"] = False
    return None


MOTS_ANGLAIS = ("attack", "build", "shop", "army", "train", "builder", "settings", "upgrade", "reload", "try again")


def verifier_langue(img):
    """Jeu au premier plan, pas un seul écran reconnu depuis le lancement du bot, même en relançant le jeu : le jeu
    doit être en français (modèles avec texte) et l'écran en 1600x900, DPI 240. Lève ConfigIncorrecte (avec la cause
    probable si des mots anglais sont lus)."""
    texte = lire_texte(img, (0, 0, 1600, 900), psm=11)
    anglais = sorted({m for m in MOTS_ANGLAIS if re.search(rf"\b{m}\b", texte)})
    if anglais:
        raise ConfigIncorrecte(f"le jeu n'est pas en français (lu : {', '.join(anglais)}). Dans Clash of Clans : "
                               "Réglages > Langue > Français, puis relance le bot")
    raise ConfigIncorrecte("aucun écran du jeu reconnu, même en relançant le jeu : le jeu doit être en français "
                           "et l'instance BlueStacks en 1600x900, DPI 240 (Aide > BlueStacks et installation)")


def boucle(fin_session=None, etat=None, attaques_max=None):
    """Renvoie « limite » (fin normale, arrêt demandé), « arret » (blocage : le superviseur relance), « absent »
    (BlueStacks injoignable) ou « autre_appareil » (compte joué ailleurs)."""
    inconnu_depuis, retours, relances = None, 0, 0
    erreurs, erreurs_adb = [], []
    derniere_recolte = 0.0
    murs_vus = 0.0
    reconnu = False                          # un écran du jeu reconnu depuis le lancement du bot
    VUE["retour"] = True                     # 1er arrêt à l'accueil : passage d'amélioration (--farmer)
    while True:
        try:
            if fin_session and time.time() >= fin_session:
                log("Limite de temps atteinte : fin de la session")
                return "limite"
            if attaques_max and ATTAQUES_AVANT + SESSION.attaques >= attaques_max:
                log(f"{attaques_max} attaques faites : fin de la session")
                return "limite"
            d = demande_interface()
            if d == "stop":
                log("Arrêt demandé depuis l'interface")
                return "limite"
            if d == "pause":
                if not VUE.get("pause"):
                    log("  pause (interface)")
                    VUE["pause"] = True
                time.sleep(1)
                continue
            if VUE.pop("pause", False):
                log("  reprise (interface)")
            img = capture()
            if autre_appareil(img):              # avant tout : aucun toucher sur cette fenêtre
                r = gerer_autre_appareil(img, fin_session)
                if r:
                    return r
                inconnu_depuis = None
                continue
            e = ecran(img)
            if e is not None:
                inconnu_depuis, reconnu = None, True
                if e not in ("quitter",):
                    retours = 0
            if e in ("recherche", "combat", "resultats"):
                VUE["retour"] = True             # la prochaine fois à l'accueil = retour d'un combat
            if e == "inactif" and AMELIORATION and not FARMER and time.time() < VUE.get("amelio_suivant", 0):
                time.sleep(5)                                 # rechargé au prochain passage seulement
                continue

            if MODE == "mdo" and e not in ("quitter", "noter", "bienvenue"):
                if mdo_ecran(img, attaque_permise()):
                    inconnu_depuis, retours, relances, reconnu = None, 0, 0, True
                    ecrire_etat(etat, attaques=ATTAQUES_AVANT + SESSION.attaques)
                    continue
                if e == "accueil":
                    if not changer_village("mdo"):
                        log("  ! bateau vers la base des ouvriers introuvable (capture dans a_verifier) : le jeu "
                            "va être relancé")
                        return "arret"
                    continue
                if e == "mdo":
                    GEMMES.verifier(img, zone=ZONES_ACCUEIL["noir"])   # MDO : gemmes sur la 3e ligne
                    r = ressources(img)                       # bilan : or et élixir de la MDO
                    SESSION.actuel = {k: r[k] for k in ("or", "elixir")}
                    if SESSION.depart is None and None not in SESSION.actuel.values():
                        SESSION.depart = dict(SESSION.actuel)
                    if RECOLTE and time.time() - derniere_recolte > RECOLTE_TOUTES:
                        derniere_recolte = time.time()
                        mdo_recolter(img)
                        continue
                    if AMELIORATION:                          # passages d'amélioration (attaque seulement en farmer)
                        if FARMER:
                            du = passage_farmer(VUE.pop("retour", False), ouvriers_libres(img),
                                                lire_nombre(img, ZONE_LABO, premier=True) if AMELIO_LABO else 0,
                                                time.time() - VUE.get("amelio_fait", 0), ouvriers_gardes("mdo_ouvriers"))
                        else:
                            du = time.time() >= VUE.get("amelio_suivant", 0)
                        if du:
                            VUE["amelio_suivant"] = time.time() + ameliorer_village(img, mdo=True)
                            VUE["amelio_fait"] = murs_vus = time.time()
                            img = capture()
                            if MURS_MDO and ecran(img) == "mdo":   # remparts avec ce qui reste au-dessus de la réserve
                                ameliorer_murs(img, mdo=True)
                            GEMMES.verifier(capture(), force=True, zone=ZONES_ACCUEIL["noir"])
                            ecrire_etat(etat, attaques=ATTAQUES_AVANT + SESSION.attaques)
                            continue
                        if not FARMER:
                            time.sleep(5)
                            continue
                    # avant chaque combat, comme au village principal (farmer : aussi entre deux passages d'amélioration)
                    if MURS_MDO and time.time() - murs_vus > 60:
                        murs_vus = time.time()
                        if ameliorer_murs(img, mdo=True):
                            GEMMES.verifier(capture(), force=True, zone=ZONES_ACCUEIL["noir"])
                        continue
                    if ESSAI:
                        log("ESSAI : pas de combat en essai à blanc -> fin de la session")
                        return "limite"
                    tap(*COMBATTRE)
                    time.sleep(1.5)
                    continue
                if e in ("combat", "recherche", "armee", "menu", "resultats"):
                    e = None                                  # écrans du village principal : pas ici
            elif e == "mdo":
                if not changer_village("accueil"):
                    log("  ! bateau vers le village principal introuvable (capture dans a_verifier) : le jeu va être "
                        "relancé")
                    return "arret"
                continue

            if e == "accueil":
                relances = 0
                GEMMES.verifier(img)
                r = ressources(img)
                SESSION.actuel = {k: r[k] for k in ("or", "elixir", "noir")}
                if SESSION.depart is None and None not in SESSION.actuel.values():
                    SESSION.depart = dict(SESSION.actuel)
                if AMELIORATION and not VUE["zoom_ok"]:       # la caméra a suivi le panneau (zoom) : vue
                    dezoomer()                                # d'ensemble, sinon les bulles de récolte ratent
                    continue
                if RECOLTE and time.time() - derniere_recolte > RECOLTE_TOUTES:
                    derniere_recolte = time.time()
                    recolter(img)
                    continue
                if FORGE and not forge.actif(EV) and not VUE.get("forge_fini"):
                    VUE["forge_fini"] = True
                    log("  FORGE : événement terminé -> farm normal")
                if FORGE and FORGE_COMMANDES and forge.actif(EV) and time.time() - VUE.get("forge", 0) > FORGE_TOUTES:
                    VUE["forge"] = time.time()
                    forge_commandes(img)
                    continue
                if AMELIORATION:                              # passages d'amélioration (attaque seulement en farmer)
                    if FARMER:                                # à chaque retour d'un combat, s'il y a de quoi faire
                        du = passage_farmer(VUE.pop("retour", False), ouvriers_libres(img),
                                            lire_nombre(img, ZONE_LABO, premier=True) if AMELIO_LABO else 0,
                                            time.time() - VUE.get("amelio_fait", 0), ouvriers_gardes("ouvriers"))
                    else:
                        du = time.time() >= VUE.get("amelio_suivant", 0)
                    if du:                                    # ouvriers, labo, animaux, puis remparts
                        VUE["amelio_suivant"] = time.time() + ameliorer_village(img)
                        VUE["amelio_fait"] = murs_vus = time.time()
                        img = capture()
                        if MURS and ecran(img) == "accueil":  # remparts avec ce qui dépasse encore la réserve
                            ameliorer_murs(img)
                        GEMMES.verifier(capture(), force=True)
                        ecrire_etat(etat, attaques=ATTAQUES_AVANT + SESSION.attaques)
                        continue
                    if not FARMER:
                        time.sleep(5)
                        continue
                if time.time() - murs_vus > 60:              # farmer : remparts aussi entre deux passages d'amélioration
                    murs_vus = time.time()
                    if ameliorer_murs(img):
                        GEMMES.verifier(capture(), force=True)
                    if ecran(capture()) != "accueil":
                        continue
                if ESSAI:                                     # récolte et remparts lus une fois, rien d'autre
                    log("ESSAI : pas de combat en essai à blanc -> fin de la session")
                    return "limite"
                if not VUE["zoom_ok"]:
                    dezoomer()
                    continue
                ecrire_etat(etat, attaques=ATTAQUES_AVANT + SESSION.attaques)
                tap(*COMBATTRE)
                time.sleep(1.2)
                continue

            if not attaque_permise() and e in ("menu", "armee", "recherche", "combat"):   # jamais de combat lancé
                log(f"  {'essai à blanc' if ESSAI else 'mode amélioration'} : écran « {e} » -> retour au village")
                if e in ("menu", "armee"):
                    back()
                elif e == "combat" and troupes_posees(img):
                    suivre_combat(time.time())
                else:
                    tap(*TERMINER)                     # recherche ou observation : rien n'est posé
                time.sleep(2)
                continue

            if e == "menu":
                tap(*TROUVER_PARTIE)
                time.sleep(1.2)
                continue

            if e == "armee":
                if RECETTE and not VUE.get("recette_essayee") and not recette_deja_active():
                    VUE["recette_essayee"] = True                 # une tentative par lancement du bot
                    if activer_recette(RECETTE):
                        with open(RECETTE_FICHIER, "w", encoding="utf-8") as f:
                            f.write(RECETTE)
                    continue
                tap(*ATTAQUER)
                time.sleep(2.5)
                continue

            if e == "recherche":
                if not VUE["zoom_ok"]:
                    log("  recherche sans dézoom vérifié -> retour au village d'abord")
                    tap(*TERMINER)
                    time.sleep(3)
                    continue
                res = rechercher(fin_session)
                murs_vus = 0.0
                ecrire_etat(etat, attaques=ATTAQUES_AVANT + SESSION.attaques)
                if res == "fini" and SESSION.attaques % 5 == 0:
                    ecrire_rapport(court=True)
                continue

            if e == "combat":
                if troupes_posees(img):
                    log("  combat en cours (repris en route) -> on attend la fin")
                    garder(img, A_VERIFIER_DIR, "combat_repris")
                    suivre_combat(time.time())
                    continue
                # « Terminer la bataille », cartes pleines : rien n'est posé. Soit « Suivant » n'est pas
                # encore affiché (début de recherche), soit les 30 s d'observation sont finies.
                e2, img2 = attendre_ecran(("recherche", "resultats", "accueil"), delai=4)
                if e2 is not None or ecran(img2) != "combat" or troupes_posees(img2):
                    continue
                b = lire_butin(img2)
                cartes = lire_barre(img2)
                if (None not in b.values() and cible_ok(b)
                        and ("edrag" in cartes or "ballon" in cartes)):
                    log(f"  observation finie sans troupe posée ; butin or {fmt(b['or'])} + élixir "
                        f"{fmt(b['elixir'])} -> on attaque")
                    attaquer(img2, b)
                else:
                    log(f"  observation finie sans troupe posée ; butin {b} -> « Terminer la bataille »")
                    tap(*TERMINER)                     # jamais « Suivant » ici : en combat, un toucher pose une troupe
                    time.sleep(3)
                continue

            if e == "resultats":
                fin_combat(img)
                continue

            if e is not None:
                gerer_fenetre(e, img)
                continue

            if MODE == "mdo" and time.time() - VUE.get("mdo_combat", 0) < 30:
                time.sleep(1)                                 # combat MDO (passage à la 2e étape…) : jamais RETOUR
                continue
            # ----- écran inconnu : chargement, fenêtre, autre appli -----
            app = appli_au_premier_plan()
            if app != PAQUET:
                log(f"  autre appli au premier plan ({app or '?'}) -> lancement du jeu")
                relances += 1
                if relances > RELANCES_MAX:
                    garder(img, A_VERIFIER_DIR, "arret")
                    return "arret"
                relancer_jeu()
                continue
            if inconnu_depuis is None:
                inconnu_depuis = time.time()
            attente = ATTENTE_ECRAN_INCONNU + (40 if time.time() - DERNIERE_RELANCE[0] < 60 else 0)
            if time.time() - inconnu_depuis < 2.5:
                time.sleep(0.8)
                continue
            texte = lire_texte(img, (300, 150, 1300, 750))
            if "maintenance" in texte or "mise à jour" in texte or "mise a jour" in texte:
                log(f"  maintenance / mise à jour du jeu ({texte[:60]}) -> pause 5 min puis relance")
                garder(img, A_VERIFIER_DIR, "maintenance")
                if dormir(300, fin_session):
                    return "limite"
                relancer_jeu(forcer=True)
                inconnu_depuis = None
                continue
            # bot relancé en plein choix de récompense ; borné : un choix qui ne part pas finit en RETOUR / relance
            if time.time() - inconnu_depuis < attente and gerer_choix(img):
                continue
            if coffre_etoiles(img):
                inconnu_depuis = None
                continue
            b = bouton_vert_connu(img)
            if b:
                log(f"  bouton « {b[1]} » -> on le touche")
                garder(img, A_VERIFIER_DIR, "bouton")
                tap(*b[0])
                SESSION.popups += 1
                inconnu_depuis = None
                time.sleep(2)
                continue
            x = croix_rouge(img)
            if x and time.time() - inconnu_depuis > 3:
                log("  fenêtre avec croix rouge -> on la ferme")
                garder(img, A_VERIFIER_DIR, "croix")
                tap(*x)
                SESSION.popups += 1
                inconnu_depuis = None
                time.sleep(1.5)
                continue
            if time.time() - inconnu_depuis < attente:
                time.sleep(1)
                continue
            SESSION.ecrans_inconnus += 1
            ch = garder(img, A_VERIFIER_DIR, "ecran_inconnu")
            if retours < RETOURS_AVANT_RELANCE:
                log(f"  écran inconnu ({os.path.basename(ch)}) -> RETOUR")
                back()
                SESSION.retours += 1
                retours += 1
                inconnu_depuis = time.time() - attente / 2
                time.sleep(1.5)
                continue
            relances += 1
            if relances > RELANCES_MAX:
                if not reconnu:                               # jamais un écran reconnu : langue ou écran mal réglés
                    verifier_langue(img)                      # ConfigIncorrecte : arrêt sans relance (code 7)
                log("  ! écran inconnu qui ne part pas même en relançant le jeu : arrêt")
                return "arret"
            relancer_jeu(forcer=True)
            retours, inconnu_depuis = 0, None
        except TelephoneAbsent as e:
            log(f"  ({e})")
            r = attendre_appareil(fin_session)
            if r:
                return r
        except (ArretSecurite, ConfigIncorrecte):
            raise
        except RuntimeError as e:
            log(f"  (erreur adb : {e}) -> on recommence")
            erreurs_adb[:] = [t for t in erreurs_adb if time.time() - t < 120] + [time.time()]
            if len(erreurs_adb) >= 20:
                log("  ! 20 erreurs adb en 2 min : arrêt du bot (BlueStacks à redémarrer ?)")
                return "arret"
            time.sleep(1)
        except Exception as e:
            erreurs.append(time.time())
            log(f"  ! erreur imprévue : {type(e).__name__}: {e} -> le bot continue")
            for l in traceback.format_exc().strip().splitlines()[-6:]:
                log(f"      {masquer(l)}")
            erreurs[:] = [t for t in erreurs if time.time() - t < 600]
            if len(erreurs) >= 5:
                log("  ! 5 erreurs imprévues en 10 min : arrêt du bot")
                return "arret"
            time.sleep(1)


# =============================================================================
#  BASE DES OUVRIERS (« MDO ») : attaques en boucle pour son or et son élixir
# =============================================================================
MDO_CARTES_X = (160, 304, 430, 556, 684, 810, 936, 1062, 1188, 1314)   # cartes du combat (1re = machine)
MDO_CARTE_Y = 775        # haut de la carte : en bas (y ≈ 854) il y a un petit bouton vert d'amélioration
# points de pose à gauche de la base, hors zone rouge, loin de « Capituler » et des boutons violets
# « Améliorer l'armée » / « Booster les héros » (x 224-744, y 596-656 avant le combat : jamais touchés)
MDO_POSES = ((300, 470), (240, 380), (420, 250))
MDO_ZONE_TITRE = (560, 0, 1040, 90)                  # « Début / Fin de la bataille dans : »


def cherche_echelles(img, nom, zone, seuil=0.8, echelles=(1.0, 0.9, 0.8, 1.1)):
    """Comme cherche(), modèle redimensionné : le zoom de la vue change d'un village à l'autre."""
    t0 = modele(nom)
    x0, y0, x1, y1 = (int(v) for v in zone)
    meilleur = None
    for k in echelles:
        t = cv2.resize(t0, None, fx=k, fy=k)
        h, w = t.shape[:2]
        if x1 - x0 < w or y1 - y0 < h:
            continue
        r = cv2.matchTemplate(img[y0:y1, x0:x1], t, cv2.TM_CCOEFF_NORMED)
        _, sc, _, (mx, my) = cv2.minMaxLoc(r)
        if sc >= seuil and (meilleur is None or sc > meilleur[0]):
            meilleur = (float(sc), (x0 + mx + w / 2, y0 + my + h / 2))
    return meilleur


def bouton_vert_texte(img, *mots):
    """Bouton vert dont le texte blanc contient un des mots : ((cx, cy), mot) ou None."""
    for (x, y, w, h, c) in boutons_verts(img):
        g = cv2.cvtColor(img[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
        blanc = cv2.threshold(g, 235, 255, cv2.THRESH_BINARY_INV)[1]
        t = ocr(cv2.resize(blanc, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), psm=7).lower()
        for m in mots:
            if m in t:
                return c, m
    return None


# 1.25 / 1.4 : vue zoomée par un passage d'amélioration (icône ~1,3x, vu en direct le 09/12)
ECHELLES_BATEAU = (1.0, 0.9, 0.8, 1.1, 1.25, 1.4)


def changer_village(cible):
    """Bateau : village principal <-> base des ouvriers (cible « mdo » ou « accueil »). True si arrivé.
    Le bateau est en bas à gauche du village principal, en haut à droite de la base des ouvriers : la vue
    glisse vers lui (jamais de tap ailleurs que sur le bateau)."""
    # MDO : vue bloquée en haut à droite -> l'icône du bateau passe sous « Magasin » : un glissé sur deux vers la gauche
    sens = [(1000, 600, 1150, 300)] if cible == "mdo" else [(900, 250, 700, 650), (1000, 200, 600, 300)]
    img = capture()
    for i in range(6):
        if ecran(img) == cible:
            return True
        m = cherche_echelles(img, "bateau_bulle", (200, 110, 1420, 620), seuil=0.8, echelles=ECHELLES_BATEAU)
        if m:
            x, y = m[1]
            log(f"  bateau -> {'base des ouvriers' if cible == 'mdo' else 'village principal'}")
            tap(x, y + 70)                                # la coque, sous l'icône
            e, img = attendre_ecran((cible,), delai=25)
            VUE["zoom_ok"] = False
            if e == cible:
                return True
            continue
        glisser(*sens[i % len(sens)], ms=600)
        time.sleep(1.2)
        img = capture()
    garder(img, A_VERIFIER_DIR, "bateau_introuvable")
    return False


def mdo_cartes_a_poser(img):
    """x des cartes pas encore posées : leur petit bouton vert (en bas à droite) n'est là qu'avant la pose."""
    hsv = cv2.cvtColor(img[842:866], cv2.COLOR_BGR2HSV)
    res = []
    for x in MDO_CARTES_X:
        z = hsv[:, x + 10:x + 44]
        if ((z[..., 0] >= 35) & (z[..., 0] <= 80) & (z[..., 1] > 120) & (z[..., 2] > 120)).mean() > 0.1:
            res.append(x)
    return res


def mdo_combat():
    """Pose toutes les cartes disponibles au même point (autre point si rien n'est parti), puis la
    capacité de la machine. Rappelé s'il reste des cartes (2e étape). Jamais « Capituler »."""
    for point in MDO_POSES:
        a_poser = mdo_cartes_a_poser(capture())
        if not a_poser:
            return
        log(f"  MDO : {len(a_poser)} carte(s) posée(s) en {point}")
        for x in a_poser:
            tap(x, MDO_CARTE_Y)
            time.sleep(0.3)
            tap(*point)
            time.sleep(0.4)
        time.sleep(1.0)
        if mdo_cartes_a_poser(capture()) != a_poser:
            time.sleep(3)
            tap(MDO_CARTES_X[0], MDO_CARTE_Y)              # capacité de la machine de combat
            return
    log("  MDO : aucune carte n'est partie (points de pose refusés ?)")
    garder(capture(), A_VERIFIER_DIR, "mdo_pose")


def mdo_resultat(img):
    gains = []
    for zone, icone in (((890, 540, 1080, 578), (1085, 540, 1130, 578)), ((890, 595, 1080, 632), (1085, 595, 1130, 632))):
        n = re.sub(r"\D", "", lire_texte(img, zone, psm=7))
        m = monnaie(img, icone)
        if n:
            gains.append(f"{m or 'trophées'} +{fmt(int(n))}")
            if m:
                SESSION.gains[m] += int(n)
    SESSION.attaques += 1
    VUE["retour"] = True
    log(f"FIN MDO : {', '.join(gains) or 'récompenses illisibles'} ({SESSION.attaques} attaques)")
    garder(img, CAPTURES_DIR, "mdo_fin", GARDER_CAPTURES)


def mdo_recolter(img):
    fait = []
    for nom in ("mdo_bulle_or", "mdo_bulle_elixir"):
        m = cherche_echelles(img, nom, (150, 55, 1430, 720), seuil=0.85)
        if m:
            tap(*m[1])
            fait.append(nom.split("_")[2])
            time.sleep(0.6)
    if fait:
        log(f"  récolte MDO : {', '.join(fait)}")
        SESSION.recoltes += 1


def mdo_ecran(img, attaquer=True):
    """Écrans de la base des ouvriers hors village (fenêtre « Lancer l'attaque », combat, fin). True si traité.
    attaquer False (essai à blanc, amélioration sans --farmer) : « Rentrer » seulement ; « Trouver ! » et
    « Attaquer » sont refermés par RETOUR, aucune carte n'est posée."""
    b = bouton_vert_texte(img, "rentrer", "trouver", "attaquer")
    if b:
        (x, y), mot = b
        if mot == "attaquer" and "plan" not in lire_texte(img, (430, 230, 1180, 300)):
            return False                                   # seulement « Plan défensif bloqué » -> Attaquer
        if mot != "rentrer" and not attaquer:
            log(f"  MDO : bouton « {mot} » mais pas de combat (essai ou amélioration) -> RETOUR")
            back()
            time.sleep(2)
            return True
        if mot == "attaquer":
            log("  « Plan défensif bloqué » -> Attaquer")
        elif mot == "rentrer":
            mdo_resultat(img)
        else:
            log("  MDO : Trouver !")
        tap(x, y)
        time.sleep(3)
        return True
    a_poser = mdo_cartes_a_poser(img)
    if not cherche(img, "mdo_degats", zone=(1280, 580, 1600, 700), seuil=0.85):   # cadre « Dégâts généraux »
        titre = lire_texte(img, MDO_ZONE_TITRE, psm=6)                        # avant la pose : pas de cadre
        if not a_poser or ("bataille" not in titre and "début" not in titre):
            return False
    VUE["mdo_combat"] = time.time()
    if a_poser and attaquer:
        mdo_combat()
    else:
        time.sleep(2)                                      # tout est posé : on attend la fin
    return True


def ecrire_rapport(court=False):
    log("— Bilan —" if not court else "— Point d'étape —")
    for l in SESSION.resume():
        log("  " + l)


# =============================================================================
#  TEST HORS LIGNE (captures)
# =============================================================================
def tester_image(chemin):
    img = lire_image(chemin)
    if img is None:
        print(f"{chemin} : illisible")
        return
    e = ecran(img)
    print(f"{os.path.basename(chemin)} : écran {e}")
    vue = img.copy()
    if EV:
        v = forge.voile_choix(img, EV)
        print(f"   voile_choix={v is not None}")
        if v:
            cartes = lire_cartes(img, v)
            for k, carte in enumerate(cartes):
                print(f"     carte {k} : {carte}")
            print(f"     choisir : forge {forge.choisir(cartes, 'forge', set(), EV)}, "
                  f"farm {forge.choisir(cartes, 'farm', set(), EV)}")
    if e == "accueil":
        print(f"   ressources {ressources(img)} ; ouvriers libres {ouvriers_libres(img)}")
        for nom in ("bulle_or", "bulle_elixir", "bulle_noir"):
            print(f"   {nom} : {[tuple(int(v) for v in p) for s, p in cherche_tous(img, nom, (150, 55, 1430, 720), 0.82)]}")
        lab = cherche(img, "charrette_label", zone=(150, 55, 1430, 720))
        print(f"   charrette : {lab}")
    if e == "recherche" or e == "combat":
        if e == "recherche":
            print(f"   butin {lire_butin(img)}")
            print(f"   materiau_repere={materiau_repere(img)}")
        cartes = lire_barre(img)
        print(f"   barre {cartes}")
        for n, (x, y) in cartes.items():
            if n != "cc":
                cv2.putText(vue, n, (int(x) - 30, 760), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 255), 2)
                print(f"     {n} vide={carte_vide(img, x)}")
        for cote in COTES:
            bord, ligne, vers_centre, lat, fm = geometrie(cote)
            for p in ligne(10):
                cv2.circle(vue, (int(p[0]), int(p[1])), 6, (0, 255, 255) if point_ok(*p) else (0, 0, 255), -1)
            for p in ligne(9):
                cv2.circle(vue, (int(p[0]), int(p[1])), 4, (255, 255, 0), -1)
            m = bord(fm)
            for p in (vers_centre(bord(fm - 0.15), 0.28), vers_centre(bord(fm + 0.15), 0.28)):
                cv2.circle(vue, (int(p[0]), int(p[1])), 10, (0, 0, 255), 2)
            c2 = vers_centre(m, 0.6)
            for p in ((c2[0] + lat[0] * 90, c2[1] + lat[1] * 90), (c2[0] - lat[0] * 90, c2[1] - lat[1] * 90)):
                cv2.circle(vue, (int(p[0]), int(p[1])), 10, (0, 0, 180), 2)
            for p in (CENTRE, vers_centre(m, 1.2), (CENTRE[0] - lat[0] * 110, CENTRE[1] - lat[1] * 110)):
                cv2.circle(vue, (int(p[0]), int(p[1])), 10, (255, 200, 0), 2)
            cv2.circle(vue, POINT_SUR[cote], 6, (0, 255, 0), -1)
    if e == "panneau":
        print(f"   lignes rempart {rangees_rempart(img)}")
    b = boutons_mur(img)
    if b:
        print(f"   boutons rempart {b}")
    if e == "resultats":
        print(f"   % {lire_nombre(img, ZONE_POURCENT, couleur='vert', pourcent=True)} gains "
              f"{ {k: lire_nombre(img, z) for k, z in ZONES_GAINS.items()} } bonus "
              f"{ {k: lire_nombre(img, z, milliers=False) for k, z in ZONES_BONUS.items()} }")
    if e is None:
        print(f"   bouton vert {bouton_vert_connu(img)} ; croix {croix_rouge(img)}")
    if e == "confirmer_mur":
        print(f"   icône {monnaie(img, (1185, 772, 1248, 830))} prix {lire_nombre(img, (1008, 780, 1188, 820))}")
    ecrire_image(os.path.splitext(chemin)[0] + "_annote.png", vue)


# calibrage de l'événement Forge (spec §8) : (nom du fichier, ce que tu affiches ; l'outil ne touche à rien)
ETAPES_CALIBRAGE = (
    ("village", "village dézoomé au maximum (pince à la main), bâtiment d'événement visible"),
    ("village_bulle", "même vue, avec la bulle de collecte au-dessus du bâtiment d'événement (attends qu'elle "
                      "apparaisse)"),
    ("tutoriel", "touche le bâtiment d'événement et passe le tutoriel toi-même ; « + » à chaque écran, Entrée au "
                 "dernier"),
    ("batiment_selectionne", "bâtiment d'événement touché, étiquette « Assembler » visible"),
    ("commandes", "fenêtre de l'événement, onglet Commandes"),
    ("commandes_rouge_blanc", "si possible une commande faisable (nombres blancs) et une non faisable (rouges)"),
    ("commande_faite", "touche « Fabriquer » sur une commande aux nombres BLANCS (gratuit), puis capture : coche verte "
                       "et « Actualiser 25 » (NE LE TOUCHE PAS)"),
    ("insuffisants", "facultatif (s pour passer) : « Fabriquer » sur une commande ROUGE, capture, puis ferme avec la "
                     "CROIX ROUGE seulement (jamais le bouton vert à gemmes)"),
    ("recompenses", "onglet Récompenses avec le badge « ! » ; « + », puis touche le bouton de la rangée gratuite (en "
                    "bas) et capture la fenêtre du lot"),
    ("menu_combattre", "menu « Combattre » ouvert ; ne touche rien dedans (jamais « Combat classé »)"),
    ("reco_1", "« Trouver une partie » (combat CLASSIQUE) : 1er village en recherche, icône du matériau visible"),
    ("reco_2", "« Suivant » à la main : 2e village (si possible un autre matériau)"),
    ("reco_3", "« Suivant » à la main : 3e village (si possible un 3e matériau)"),
    ("combat", "RAFALE (une capture par seconde, 6 min au plus, Ctrl+C pour arrêter) : attaque CLASSIQUE à la main, "
               "prends un choix à 30 %, LAISSE FINIR le compte à rebours à 70 % sans toucher, vise les 3 étoiles"),
    ("resultats", "écran de fin de combat (avec le choix final s'il y en a un)"),
)


def rafale(dossier, prefixe, duree=360, ecart=4):
    """Une capture par seconde ; gardée seulement si elle diffère de la précédente gardée (moyenne > ecart)."""
    gardee, n, fin = None, 0, time.time() + duree
    try:
        while time.time() < fin:
            img = capture()
            if gardee is None or cv2.absdiff(img, gardee).mean() > ecart:
                n += 1
                ecrire_image(os.path.join(dossier, f"{prefixe}_{n:03d}.png"), img)
                gardee = img
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    print(f"  {n} images gardées")


def calibrer_forge(serial=None):
    """--calibrer-forge : captures guidées de l'événement Forge (spec §8). AUCUN toucher (ni tap, ni RETOUR, ni
    glissé, ni pincement) : tu fais chaque geste, l'outil capture. N'écrit ni état ni journal de session."""
    try:
        resoudre_appareil(serial or "")
        connecter()
        adb("get-state", timeout=10)               # BlueStacks absent : erreur ici, pas de dossier vide
        dossier = os.path.join(CAPTURES_DIR, "forge_calibrage", f"{datetime.datetime.now():%Y-%m-%d_%H-%M-%S}")
        os.makedirs(dossier, exist_ok=True)
        print(f"Calibrage Forge : captures dans {os.path.relpath(dossier, HERE)}. L'outil ne touche à RIEN : "
              "fais chaque geste toi-même.")
        for k, (nom, consigne) in enumerate(ETAPES_CALIBRAGE, 1):
            n = 0
            while True:
                print(f"\n{k:02d} {nom} : {consigne}")
                r = input("Entrée = capture, + = capture et rester sur l'étape, s = passer, q = quitter : ")
                r = r.strip().lower()
                if r == "q":
                    return 0
                if r == "s":
                    break
                if nom == "combat":
                    rafale(dossier, f"{k:02d}_{nom}")
                    break
                n += 1
                chemin = os.path.join(dossier, f"{k:02d}_{nom}" + (f"_{n}" if n > 1 else "") + ".png")
                print(f"  {os.path.basename(chemin)}" if ecrire_image(chemin, capture()) else "  ! capture non écrite")
                if r != "+":
                    break
        print(f"\nFini : montre le dossier {os.path.relpath(dossier, HERE)} pour le calibrage.")
        return 0
    except (KeyboardInterrupt, EOFError):
        print("\nCalibrage interrompu.")
        return 0
    except (TelephoneAbsent, ConfigIncorrecte, RuntimeError) as e:
        print(f"BlueStacks injoignable ou mal réglé : {e}")
        return 3


def serial_adb(v):
    """--appareil : seulement un BlueStacks de ce PC (jamais un appareil distant)."""
    v = v.strip()
    if not SERIAL_OK.fullmatch(v):
        raise argparse.ArgumentTypeError(f"« {v} » refusé : seulement 127.0.0.1:<port> ou emulator-<n> "
                                         "(BlueStacks sur ce PC)")
    return v


def analyseur():
    """Options de la ligne de commande (aussi relues par les contrôles de l'interface)."""
    ap = argparse.ArgumentParser(description="Bot Clash of Clans")
    ap.add_argument("--test", nargs="+", help="analyse des captures (sans BlueStacks)")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--fin", type=float, help="(superviseur) heure de fin (secondes epoch)")
    ap.add_argument("--etat", help="(superviseur) fichier d'état de la session")
    ap.add_argument("--attaques", type=int, help="nombre d'attaques puis arrêt")
    ap.add_argument("--seuil", type=int, help=f"or + élixir mini pour attaquer (défaut {SEUIL_BUTIN})")
    ap.add_argument("--reserve-or", type=int, help=f"or gardé, jamais mis dans les remparts (défaut {RESERVE_OR})")
    ap.add_argument("--reserve-elixir", type=int, help=f"élixir gardé (défaut {RESERVE_ELIXIR})")
    ap.add_argument("--min-or", type=int, default=0, help="or mini pour attaquer (0 = pas de condition)")
    ap.add_argument("--min-elixir", type=int, default=0, help="élixir mini pour attaquer (0 = pas de condition)")
    ap.add_argument("--min-noir", type=int, default=0, help="élixir noir mini pour attaquer (0 = pas de condition)")
    ap.add_argument("--recherches-max", type=int, help=f"« Suivant » d'affilée avant de rentrer (défaut {RECHERCHES_MAX})")
    ap.add_argument("--sans-recolte", action="store_true", help="ne jamais récolter (bulles, charrette)")
    ap.add_argument("--murs-max", type=int, help=f"remparts au plus par passage au village (défaut {MURS_PAR_PASSE})")
    ap.add_argument("--sans-remparts", action="store_true", help="ne jamais améliorer les remparts")
    ap.add_argument("--murs-des-or", type=int, default=0, help="remparts en or seulement à partir de cet or")
    ap.add_argument("--murs-des-elixir", type=int, default=0, help="remparts en élixir seulement à partir de cet élixir")
    ap.add_argument("--mdo", action="store_true", help="farm de la base des ouvriers au lieu du village principal")
    ap.add_argument("--recette", default="", help="recette sauvegardée à activer une fois (compo de l'HDV)")
    ap.add_argument("--amelioration", action="store_true",
                    help="récolte, puis lance bâtiments, héros, recherches et animaux dès qu'un ouvrier, le labo ou "
                         "l'animalerie est libre ; n'attaque pas, sauf avec --farmer (avec --mdo : base des ouvriers)")
    ap.add_argument("--farmer", action="store_true",
                    help="(avec --amelioration) attaque aussi pour gagner de quoi payer les améliorations : passage "
                         "d'amélioration (ouvriers, labo, animaux, puis remparts) à chaque retour au village")
    ap.add_argument("--essai", action="store_true",
                    help="essai à blanc : lit tout, ne touche jamais un « Confirmer » qui dépense, aucun combat "
                         "(farm : s'arrête avant le 1er)")
    ap.add_argument("--sans-labo", action="store_true", help="(--amelioration) pas de recherches au laboratoire")
    ap.add_argument("--sans-animaux", action="store_true", help="(--amelioration) pas d'animaux")
    ap.add_argument("--sans-heros", action="store_true", help="(--amelioration) pas de héros")
    ap.add_argument("--reserve-noir", type=int, default=0,
                    help="(--amelioration) élixir noir gardé, jamais dépensé (défaut 0)")
    ap.add_argument("--murs-mdo", action="store_true",
                    help="(--mdo, farm ou --amelioration) remparts de la base des ouvriers avec son or et son "
                         "élixir (tout est utilisable : la MDO ne sert qu'à elle-même)")
    ap.add_argument("--appareil", type=serial_adb,
                    help="appareil adb (ex. 127.0.0.1:5565) ; sinon ADB_SERIAL, sinon l'instance BlueStacks trouvée")
    ap.add_argument("--relancer-jeu", action="store_true")
    ap.add_argument("--forge", action="store_true",
                    help="événement Forge (village principal) : attaque en prenant d'abord les matériaux d'assemblage, "
                         "commandes et récompenses gratuites ; refusé hors des dates de donnees/evenement_forge.json")
    ap.add_argument("--forge-sans-commandes", action="store_true",
                    help="(--forge) pas de visite du bâtiment d'événement (ni collecte, ni commandes, ni récompenses)")
    ap.add_argument("--calibrer-forge", action="store_true",
                    help="captures guidées de l'événement Forge pour le calibrage ; aucun toucher (tu fais les gestes)")
    return ap


def regler(a):
    """Options lues -> réglages du bot (variables globales). Renvoie les remarques à écrire dans le journal."""
    global DEBUG, SEUIL_BUTIN, RESERVE_OR, RESERVE_ELIXIR, MIN_OR, MIN_ELIXIR, MIN_NOIR, MURS, MURS_DES_OR
    global MURS_DES_ELIXIR, RECETTE, MODE, RECHERCHES_MAX, RECOLTE, MURS_PAR_PASSE, AMELIORATION, FARMER, ESSAI
    global AMELIO_LABO, AMELIO_ANIMAUX, AMELIO_HEROS, RESERVE_NOIR, MURS_MDO, FORGE, FORGE_COMMANDES
    if a.mdo and not MDO_ACTIF:
        raise ConfigIncorrecte("la base des ouvriers est désactivée pour l'instant (en cours de correction) : "
                               "choisis le village principal")
    if a.forge and (a.mdo or a.amelioration):
        raise ConfigIncorrecte("--forge se joue au village principal, en attaque : pas avec --mdo ni --amelioration")
    if a.forge and not forge.actif(EV):
        raise ConfigIncorrecte(
            "donnees/evenement_forge.json absent ou illisible : choisis Farmer" if not EV else
            f"l'événement Forge n'est pas en cours ({forge.date_locale(EV['debut'])} – {forge.date_locale(EV['fin'])}, "
            "heure de Paris) : choisis Farmer")
    FORGE, FORGE_COMMANDES = a.forge, not a.forge_sans_commandes
    AMELIORATION, ESSAI, RESERVE_NOIR, MURS_MDO = a.amelioration, a.essai, a.reserve_noir, a.murs_mdo
    FARMER = a.farmer and a.amelioration
    AMELIO_LABO, AMELIO_ANIMAUX, AMELIO_HEROS = not a.sans_labo, not a.sans_animaux, not a.sans_heros
    DEBUG = a.debug
    SEUIL_BUTIN = SEUIL_BUTIN if a.seuil is None else a.seuil       # 0 = n'importe quel butin
    RESERVE_OR = RESERVE_OR if a.reserve_or is None else a.reserve_or
    RESERVE_ELIXIR = RESERVE_ELIXIR if a.reserve_elixir is None else a.reserve_elixir
    MIN_OR, MIN_ELIXIR, MIN_NOIR, MURS = a.min_or, a.min_elixir, a.min_noir, not a.sans_remparts
    RECHERCHES_MAX = RECHERCHES_MAX if a.recherches_max is None else a.recherches_max
    MURS_PAR_PASSE = MURS_PAR_PASSE if a.murs_max is None else a.murs_max
    RECOLTE = not a.sans_recolte
    MURS_DES_OR, MURS_DES_ELIXIR = a.murs_des_or, a.murs_des_elixir
    RECETTE = a.recette.strip()
    MODE = "mdo" if a.mdo else "principal"
    return ["--farmer sans --amelioration : ignoré (le farm attaque déjà)"] if a.farmer and not a.amelioration else []


def verifier_installation():
    """Avant de toucher au jeu : Tesseract avec le français, écran 1600x900 et DPI 240 (tous les touchers et les
    modèles en dépendent). ConfigIncorrecte si quelque chose cloche ; renvoie la ligne « BlueStacks » du journal."""
    if not TESSERACT:
        raise ConfigIncorrecte("Tesseract (lecture du texte) introuvable : relance INSTALLER.bat")
    if "fra" not in langues_tesseract():
        raise ConfigIncorrecte("Tesseract n'a pas le français (fra.traineddata) : relance INSTALLER.bat")
    taille = sh("wm size").strip().splitlines()[-1]          # dernière ligne : taille forcée s'il y en a une
    densite = sh("wm density").strip().splitlines()[-1]
    m = re.search(r"(\d+)\s*$", densite)
    if not re.search(r"\b1600x900\b", taille) or not m or int(m[1]) != 240:
        raise ConfigIncorrecte(f"BlueStacks est réglé en « {taille} », « {densite} » : il faut 1600x900 et DPI 240 "
                               "(Aide > BlueStacks et installation > Régler, ou paramètres de BlueStacks > Affichage)")
    langue = sh("getprop persist.sys.locale").strip()
    return f"écran {taille}, {densite}, langue d'Android {langue or '?'}"


def main():
    """Codes de sortie : 0 limite atteinte ou arrêt demandé, 2 arrêt (le superviseur relance), 3 BlueStacks
    injoignable, 4 arrêt de sécurité (gemmes : pas de relance), 5 un autre bot tourne déjà, 6 compte joué sur un autre
    appareil (pas de relance), 7 installation ou réglage à corriger (pas de relance), 64 options invalides
    (pas de relance), 130 Ctrl+C."""
    global _JOURNAL, _VERROU, ATTAQUES_AVANT
    for flux in (sys.stdout, sys.stderr):                    # console en cp1252 / cp850 : jamais d'UnicodeEncodeError
        if flux is not None and hasattr(flux, "reconfigure"):
            flux.reconfigure(errors="replace")
    try:
        a = analyseur().parse_args()
    except SystemExit as e:
        return 0 if e.code in (0, None) else 64               # --help : 0 ; option inconnue ou valeur fausse : 64
    try:
        remarques, refus = regler(a), None
    except ConfigIncorrecte as e:                            # écrit dans le journal plus bas (code 7)
        remarques, refus = [], e
    if a.test:
        for c in a.test:
            tester_image(c)
        return 0
    if a.calibrer_forge:
        return calibrer_forge(a.appareil)
    # un seul bot à la fois : deux bots sur le même jeu se marchent dessus (vu le 04/12, 23:50-23:57).
    # Port local plutôt qu'un fichier verrou : Windows le libère tout seul si le bot est tué.
    _VERROU = socket.socket()
    try:
        _VERROU.bind(("127.0.0.1", PORT_VERROU))
    except OSError:
        print("Un autre bot Clash of Clans tourne déjà : celui-ci s'arrête (deux bots se gêneraient).")
        return 5
    ATTAQUES_AVANT = int(lire_etat(a.etat).get("attaques", 0))
    os.makedirs(RAPPORTS_DIR, exist_ok=True)
    _JOURNAL = os.path.join(RAPPORTS_DIR, f"session_{datetime.datetime.now():%Y-%m-%d_%H-%M-%S}.txt")
    log(f"Bot Clash of Clans — journal : {os.path.relpath(_JOURNAL, HERE)}")
    for l in remarques:
        log(f"  ! {l}")
    code = 0
    try:
        if refus:
            raise refus
        resoudre_appareil(a.appareil or "")
        log(f"adb : {masquer(ADB)} ; appareil : {DEVICE} ; tesseract : {masquer(TESSERACT) if TESSERACT else 'ABSENT'}")
        if attaque_permise() and MODE != "mdo":
            log(f"attaque si or + élixir >= {fmt(SEUIL_BUTIN)}"
                + (f", or >= {fmt(MIN_OR)}" if MIN_OR else "") + (f", élixir >= {fmt(MIN_ELIXIR)}" if MIN_ELIXIR else "")
                + (f", noir >= {fmt(MIN_NOIR)}" if MIN_NOIR else "") + f" ; {RECHERCHES_MAX} « Suivant » au plus")
        if MODE != "mdo":                               # MDO : ses propres remparts (--murs-mdo), voir plus bas
            log(("remparts : NON" if not MURS else
                 f"remparts : réserve or {fmt(RESERVE_OR)}, élixir {fmt(RESERVE_ELIXIR)}"
                 + (f" ; dès or {fmt(MURS_DES_OR)}" if MURS_DES_OR else "")
                 + (f" ; dès élixir {fmt(MURS_DES_ELIXIR)}" if MURS_DES_ELIXIR else "")
                 + f" ; {MURS_PAR_PASSE} au plus par passage"))
        if not RECOLTE:
            log("récolte : NON")
        combat = ("attaque aussi (farmer) : passage d'amélioration à chaque retour au village" if FARMER
                  else "aucune attaque")
        if AMELIORATION and MODE == "mdo":
            log(f"mode AMÉLIORATION (base des ouvriers) : {combat} ; or et élixir de la MDO gardés : "
                f"{fmt(RESERVE_MDO['or'])} ; laboratoire astral {'oui' if AMELIO_LABO else 'NON'}, héros "
                f"{'oui' if AMELIO_HEROS else 'NON'}, remparts {'oui' if MURS_MDO else 'NON'} ; ordre : héros, armée, "
                f"défenses, pièges, ressources (le plus cher d'abord), puis la recherche la moins chère")
        elif AMELIORATION:
            log(f"mode AMÉLIORATION (village principal) : {combat} ; "
                f"réserves or {fmt(RESERVE_OR)}, élixir {fmt(RESERVE_ELIXIR)}, noir {fmt(RESERVE_NOIR)} ; labo "
                f"{'oui' if AMELIO_LABO else 'NON'}, animaux {'oui' if AMELIO_ANIMAUX else 'NON'}, héros "
                f"{'oui' if AMELIO_HEROS else 'NON'} ; ordre : "
                + ("analyse de donnees/village.json" if os.path.exists(os.path.join(HERE, "donnees", "village.json"))
                   else "catégories (pas d'export du village)"))
        if FORGE:
            log(f"mode FORGE : {EV['nom']} jusqu'au {forge.date_locale(EV['fin'])} ; commandes "
                f"{'oui' if FORGE_COMMANDES else 'non'} ; calibré {'oui' if EV.get('calibre') else 'non'}")
        if ESSAI:
            log("ESSAI À BLANC : aucun « Confirmer » qui dépense ne sera touché, aucun combat (fin avant le 1er)")
        if MODE == "mdo" and not AMELIORATION:
            log("mode BASE DES OUVRIERS : attaques en boucle (tout posé à gauche), récolte"
                + ("" if MURS_MDO else ", pas de remparts"))
        if MODE == "mdo" and MURS_MDO:
            log(f"remparts de la MDO : avec l'or et l'élixir de la MDO au-dessus de {fmt(RESERVE_MDO['or'])} ; "
                f"{MURS_PAR_PASSE} au plus par passage")
        if RECETTE and attaque_permise() and MODE != "mdo":
            log(f"compo : recette « {RECETTE} »" + (" (déjà active)" if recette_deja_active() else " (activée avant la 1re attaque)"))
        connecter()
        try:
            etat_app = adb("get-state", timeout=10).strip()
        except (TelephoneAbsent, RuntimeError) as e:
            log(f"BlueStacks injoignable ({DEVICE}) : {e}")
            return 3
        log(f"BlueStacks : {etat_app}, {verifier_installation()}")
        if a.fin:
            log(f"fin prévue à {datetime.datetime.fromtimestamp(a.fin):%H:%M}")
        if a.relancer_jeu:
            relancer_jeu(forcer=True)          # refusée par-dessus « Connexion perdue » (compte joué ailleurs)
        elif appli_au_premier_plan() != PAQUET:
            relancer_jeu()
        r = boucle(a.fin, a.etat, a.attaques)
        code = {"limite": 0, "arret": 2, "absent": 3, "autre_appareil": 6}.get(r, 0)
    except ArretSecurite as e:
        log(f"  !!! {e} : ARRÊT DE SÉCURITÉ, le bot n'est pas relancé (capture dans a_verifier)")
        code = 4
    except ConfigIncorrecte as e:
        log(f"  !!! À CORRIGER : {e}. Le bot s'arrête (pas de relance).")
        code = 7
    except TelephoneAbsent as e:
        log(f"BlueStacks injoignable ({DEVICE}) : {e}")
        code = 3
    except KeyboardInterrupt:
        log("Arrêt demandé (Ctrl+C)")
        code = 130
    finally:
        ecrire_rapport()
        ecrire_etat(a.etat, attaques=ATTAQUES_AVANT + SESSION.attaques)
        if _SHELL:
            _SHELL.fermer()
    return code


if __name__ == "__main__":
    sys.exit(main())
