#!/usr/bin/env python3
"""
Interface du bot Clash of Clans (double-clic sur INTERFACE.bat) : une page web locale, ouverte dans une fenêtre
Edge (mode application, sans barre d'adresse).

interface.py est un petit serveur HTTP sur 127.0.0.1 seulement : il sert interface_web/ et une API JSON.
Réglages (village x objectif + options, contrat v3) -> arguments de superviseur.py (qui lance et relance
coc_bot.py). Pause et arrêt passent par deux fichiers que le bot lit entre deux actions : rapports/PAUSE et
rapports/STOP. Le bot finit toujours le combat en cours ; pendant une recherche il rentre au village (rien n'est
posé). Fenêtre fermée : le serveur s'arrête après 60 s sans nouvelles de la page, sauf si le bot tourne (rouvrir
INTERFACE.bat retrouve alors le bot en marche et son journal).

Polices et images officielles : prises au lancement dans le jeu du joueur (ressources_jeu.py, images_jeu.py,
lecture de son propre appareil) vers ressources_jeu/ ; rien de Supercell n'est livré avec le bot. Servies par
/jeu/<police>.ttf et /jeu/images/<catégorie>/<clé>.png ; sans elles la page prend une police proche, des
initiales ou rien.

BlueStacks : bluestacks.py (instances, adb, réglage d'une instance) ; images : images_jeu.py. Les deux sont
importés à la demande : absents, la page le dit et le reste marche.

    python interface.py                  serveur + fenêtre
    python interface.py --sans-fenetre   serveur seul (tests)
    python interface.py --verifier       contrôles, sans fenêtre ni serveur
    python interface.py --diagnostic     vérifie l'installation (Python, OpenCV, Tesseract, adb, BlueStacks)
"""
import collections, datetime, hmac, importlib.util, json, os, re, secrets, socket, subprocess, sys, threading, time
import urllib.parse, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import forge                                         # événement Forge : dates, nom (donnees/evenement_forge.json)
except ImportError:                                      # shortcut: forge.py absent = pas d'événement (livré à part
    forge = None                                         # pendant la v3.1) ; import simple quand il est dans le zip

ICI = os.path.dirname(os.path.abspath(__file__))
RAPPORTS = os.path.join(ICI, "rapports")
PAUSE = os.path.join(RAPPORTS, "PAUSE")
STOP = os.path.join(RAPPORTS, "STOP")
REGLAGES = os.path.join(ICI, "interface_reglages.json")
PROFILS = os.path.join(ICI, "interface_profils.json")
COMPOS = os.path.join(ICI, "donnees", "compos.json")
VILLAGE = os.path.join(ICI, "donnees", "village.json")    # dernier export du village (analyse du compte)
WEB = os.path.join(ICI, "interface_web")
CONTACT = os.path.join(ICI, "contact.json")
GUIDE = os.path.join(ICI, "GUIDE_INSTALLATION.md")
JEU = os.path.join(ICI, "ressources_jeu")
IMAGES_JEU = os.path.join(JEU, "images")
RAPPORT_HTML = re.compile(r"^analyse_[0-9_-]+\.html$")   # seuls fichiers de rapports/ servis par /api/fichier
FICHIER_WEB = re.compile(r"[a-z0-9_-]+\.(html|css|js)")  # vérifié AVANT tout accès disque (pas de \\hôte\partage)
CATEGORIES = ("troupes", "sorts", "heros", "batiments")
IMAGE_JEU = re.compile(r"images/(troupes|sorts|heros|batiments)/([a-z0-9_]{1,40})\.png")   # contrat v3 §5
APPAREIL = re.compile(r"(127\.0\.0\.1|localhost):\d{4,5}|emulator-\d{4}")   # jamais un appareil distant
INSTANCE = re.compile(r"[A-Za-z0-9_]{1,40}")
PORT = 47232
EDGE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]
# attributs style="" permis (largeurs des barres du schéma d'analyse) ; scripts : fichiers du serveur seulement
CSP = ("default-src 'self'; style-src-attr 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; "
       "form-action 'none'; object-src 'none'")
# rapport HTML autonome (CSS et JS dans la page) : bac à sable sans origine, il ne peut pas appeler l'API
CSP_RAPPORT = ("sandbox allow-scripts allow-modals; default-src 'none'; script-src 'unsafe-inline'; "
               "style-src 'unsafe-inline'; img-src data:; frame-ancestors 'none'")
SILENCE_MAX = 60                  # s sans nouvelles de la page (fenêtre fermée) avant d'arrêter le serveur
CORPS_MAX = 1_000_000             # octets d'une requête POST
SANS_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".png": "image/png"}   # pas mimetypes : le registre ment parfois
AIDE_EXPORT = ("Dans le jeu (bot en pause ou arrêté) : Profil > onglet « Paramètres » > « Paramètres "
               "supplémentaires » > « Exporter les données du village en format JSON » > « Copier ».\n"
               "Puis clique encore sur « Analyser le compte ».")
HDV = [str(n) for n in range(10, 18)]
DEFAUT = {"village": "principal", "objectif": "farm", "murs": True, "farmer": False, "essai": False,
          "amelio_labo": True, "amelio_animaux": True, "amelio_heros": True,
          "reserve_or": "1 000 000", "reserve_elixir": "1 000 000", "reserve_noir": "0",
          "murs_des_or": "0", "murs_des_elixir": "0", "murs_max": "8",
          "seuil": "2 000 000", "min_or": "0", "min_elixir": "0", "min_noir": "0", "recherches_max": "300",
          "recolte": True, "forge_commandes": True, "limite": "aucune", "heures": "2", "minutes": "0", "attaques": "40",
          "hdv": "16", **{f"compo_{n}": "" for n in range(10, 18)}, "instance": "", "appareil": ""}
DEFAUT["compo_16"] = DEFAUT["compo_17"] = "BOT EDRAG"
CHOIX = {"village": ("principal", "mdo"), "objectif": ("farm", "amelio", "forge"),
         "limite": ("aucune", "duree", "attaques"), "hdv": HDV}
# ancien choix « bot » (6 modes, v2) -> (village, objectif, remparts) ; remparts None = gardés tels quels
ANCIENS_BOTS = {"farm_remparts": ("principal", "farm", True), "farm": ("principal", "farm", False),
                "mdo": ("mdo", "farm", False), "mdo_remparts": ("mdo", "farm", True),
                "amelio": ("principal", "amelio", None), "amelio_mdo": ("mdo", "amelio", None)}
# préréglages fournis, non supprimables ; ils ne changent que les clés données (les recettes restent)
PROFILS_INTEGRES = {
    "Farm + remparts": {"village": "principal", "objectif": "farm", "murs": True, "seuil": "2 000 000",
                        "reserve_or": "1 000 000", "reserve_elixir": "1 000 000"},
    "Farm élixir noir": {"village": "principal", "objectif": "farm", "murs": True, "seuil": "1 500 000",
                         "min_noir": "15 000"},
    "Nuit tranquille": {"village": "principal", "objectif": "farm", "murs": True, "seuil": "2 500 000",
                        "limite": "attaques", "attaques": "40", "murs_max": "8"},
    "Forge (événement)": {"village": "principal", "objectif": "forge", "murs": True, "forge_commandes": True,
                          "seuil": "1 000 000"},
}


def nombre(texte):
    """« 2 000 000 », « 2M », « 1,5 M », « 500k » -> int ; ValueError sinon."""
    t = texte.strip().lower().replace(" ", "").replace(" ", "").replace("\xa0", "").replace(",", ".")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([km]?)", t)
    if not m:
        raise ValueError(texte)
    return int(round(float(m.group(1)) * {"": 1, "k": 1_000, "m": 1_000_000}[m.group(2)]))


def positif(texte, quoi):
    n = nombre(texte)
    if n <= 0:
        raise ValueError(quoi)
    return n


def arguments(r):
    """Réglages (dict passé par propres()) -> arguments de superviseur.py (contrat v3 §3). ValueError si un champ
    lu est faux. Seuls les champs utiles au choix village x objectif sont lus : même table que CHAMPS dans
    interface_web/app.js (verifier() contrôle que les deux sont identiques)."""
    mdo, amelio = r["village"] == "mdo", r["objectif"] == "amelio"
    forge_ = r["objectif"] == "forge" and not mdo         # événement Forge : un farm du village principal en plus
    farmer = amelio and r["farmer"]
    attaque = not amelio or farmer                       # le bot attaque (farm, ou amélioration + farmer)
    args = []
    if attaque and not mdo:                              # butin et « Suivant » : attaques du village principal
        args += ["--seuil", str(nombre(r["seuil"])), "--min-or", str(nombre(r["min_or"])),
                 "--min-elixir", str(nombre(r["min_elixir"])), "--min-noir", str(nombre(r["min_noir"])),
                 "--recherches-max", str(positif(r["recherches_max"], "0 recherche"))]
    if amelio and not mdo:                               # réserves des améliorations (et des remparts)
        args += ["--reserve-or", str(nombre(r["reserve_or"])), "--reserve-elixir", str(nombre(r["reserve_elixir"])),
                 "--reserve-noir", str(nombre(r["reserve_noir"]))]
    if r["murs"] and mdo:                                # remparts de la base des ouvriers (or et élixir de là-bas)
        args.append("--murs-mdo")
        if not amelio:
            args += ["--murs-max", str(positif(r["murs_max"], "0 rempart par passage"))]
    elif r["murs"]:
        if not amelio:
            args += ["--reserve-or", str(nombre(r["reserve_or"])),
                     "--reserve-elixir", str(nombre(r["reserve_elixir"]))]
        args += ["--murs-des-or", str(nombre(r["murs_des_or"])), "--murs-des-elixir", str(nombre(r["murs_des_elixir"])),
                 "--murs-max", str(positif(r["murs_max"], "0 rempart par passage"))]
    else:
        args.append("--sans-remparts")
    if forge_:
        args.append("--forge")
        if not r["forge_commandes"]:                     # lu seulement en Forge (même table que CHAMPS)
            args.append("--forge-sans-commandes")
    if amelio:
        args.append("--amelioration")
        options = (("--sans-labo", "amelio_labo"),) if mdo else (
            ("--sans-labo", "amelio_labo"), ("--sans-animaux", "amelio_animaux"), ("--sans-heros", "amelio_heros"))
        args += [o for o, k in options if not r[k]]
        if farmer:
            args.append("--farmer")
    if not r["recolte"]:
        args.append("--sans-recolte")
    if r["essai"]:
        args.append("--essai")
    if r["appareil"]:
        args.append(f"--appareil={r['appareil']}")
    if mdo:
        args.append("--mdo")                             # base des ouvriers : pas de recette du village principal
    elif attaque and r[f"compo_{r['hdv']}"].strip():
        args.append(f"--recette={r['compo_' + r['hdv']].strip()}")   # « = » : une recette « --duree » reste une recette
    limite = r["limite"]
    if limite == "attaques" and not attaque:              # le bot n'attaque pas : pas d'arrêt au nombre d'attaques
        limite = "aucune"
    if limite == "duree":
        minutes = nombre(r["heures"]) * 60 + nombre(r["minutes"])
        if minutes <= 0:
            raise ValueError("durée nulle")
        return ["--duree", f"{minutes}min"] + args
    if limite == "attaques":
        return ["--attaques", str(positif(r["attaques"], "0 attaque"))] + args
    return ["--sans-limite"] + args


def attaque(r):
    """Le bot attaque-t-il ? (farm, forge, ou amélioration + farmer) : l'arrêt au nombre d'attaques en dépend."""
    return r["objectif"] != "amelio" or r["farmer"]


def forge_info():
    """Clé « forge » de etat() : dates en heure locale (« 10/12 09:00 ») ; JSON absent ou faux : {"actif": False}."""
    ev = forge.charger() if forge else None
    try:
        heure = lambda k: f"{datetime.datetime.fromisoformat(ev[k]).astimezone():%d/%m %H:%M}"
        return {"actif": bool(forge.actif(ev)), "nom": str(ev.get("nom", "")),
                "equipement": str(ev.get("equipement", "")), "debut": heure("debut"), "fin": heure("fin")}
    except (TypeError, KeyError, ValueError, AttributeError):   # ev None ou dates illisibles
        return {"actif": False}


def migrer(r):
    """Ancien choix « bot » (v2) -> village, objectif, remparts ; les autres clés restent. Sans « bot » : rien."""
    r = dict(r) if isinstance(r, dict) else {}
    bot = ANCIENS_BOTS.get(r.pop("bot", None))
    if bot:
        r["village"], r["objectif"], r["farmer"] = bot[0], bot[1], False
        if bot[2] is not None:
            r["murs"] = bot[2]
    return r


def propres(r):
    """Réglages reçus (page, fichier, préréglage) -> seulement les clés connues, au type du défaut, valeurs
    permises (« appareil » : adresse locale seulement ; « instance » : nom simple). Ancien fichier migré."""
    r = migrer(r)
    p = {k: (r.get(k, d) is True if isinstance(d, bool) else re.sub(r"[\x00-\x1f\x7f]", "", str(r.get(k, d)))[:40])
         for k, d in DEFAUT.items()}
    for k, permis in CHOIX.items():
        if p[k] not in permis:
            p[k] = DEFAUT[k]
    if p["village"] == "mdo" and p["objectif"] == "forge":   # pas d'événement dans la base des ouvriers
        p["objectif"] = "farm"
    p["appareil"] = p["appareil"].strip() if APPAREIL.fullmatch(p["appareil"].strip()) else ""
    p["instance"] = p["instance"] if INSTANCE.fullmatch(p["instance"]) else ""
    return p


def autorise(methode, entetes, jeton, port=PORT):
    """Garde contre les autres sites ouverts dans un navigateur : Host exact (pas de « DNS rebinding »), requête
    venue de la page elle-même (Sec-Fetch-Site), Origin exact s'il est là, et jeton secret (glissé dans
    index.html) sur chaque POST."""
    hote = f"127.0.0.1:{port}"
    if entetes.get("Host") != hote:
        return False
    if entetes.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):   # <img> d'un autre site : refusé
        return False
    origine = entetes.get("Origin")
    if origine is not None and origine != f"http://{hote}":
        return False
    return methode != "POST" or hmac.compare_digest(entetes.get("X-Jeton", "").encode(), jeton.encode())


def masquer(texte):
    """« C:\\Users\\<nom>\\… » -> « ~\\… » : les acheteurs envoient des captures de l'interface au vendeur."""
    return re.sub(r"(?i)\b[a-z]:\\users\\[^\\\n\"']+(?=\\)", "~", str(texte))


def effacer(*fichiers):
    for f in fichiers:
        try:
            os.remove(f)
        except FileNotFoundError:
            pass


def lire_json(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else defaut
    except (OSError, ValueError):
        return defaut


def ecrire_json(chemin, donnees):
    with open(chemin + ".tmp", "w", encoding="utf-8") as f:   # fichier entier ou rien (coupure, 2 requêtes)
        json.dump(donnees, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    for essai in range(3):                               # antivirus qui tient le fichier un instant
        try:
            return os.replace(chemin + ".tmp", chemin)
        except PermissionError:
            if essai == 2:
                raise
            time.sleep(0.2)


def lire_reglages():
    return propres(lire_json(REGLAGES, {}))               # propres() complète avec DEFAUT et migre l'ancien fichier


class Bot:
    """Le superviseur lancé par l'interface et les 2000 dernières lignes de son journal."""

    def __init__(self):
        self.proc, self.lignes, self.n, self.verrou = None, collections.deque(maxlen=2000), 0, threading.RLock()
        self.debut, self.arret = None, None             # heure de démarrage ; arrêt prévu (carte « État »)

    def ecrire(self, ligne):
        with self.verrou:
            self.lignes.append(ligne)
            self.n += 1

    def depuis(self, i):
        """Lignes numéro i et suivantes, et le numéro de la prochaine ; i trop grand (serveur relancé) = tout."""
        with self.verrou:
            debut = self.n - len(self.lignes)
            i = 0 if i > self.n else i
            return list(self.lignes)[max(0, i - debut):], self.n

    def en_marche(self):
        return self.proc is not None

    def demarrer(self, args):
        with self.verrou:
            if self.proc:
                return False
            os.makedirs(RAPPORTS, exist_ok=True)
            effacer(PAUSE, STOP)
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
            try:                                         # même adb que l'interface (celui de BlueStacks si trouvé)
                import ressources_jeu
                adb = ressources_jeu.adb_exe()
                if adb and "ADB" not in env:
                    env["ADB"] = adb
            except Exception:                            # OpenCV absent… : le bot dira lui-même ce qui manque
                pass
            exe = sys.executable.replace("pythonw.exe", "python.exe")
            self.proc = subprocess.Popen([exe, os.path.join(ICI, "superviseur.py")] + args, cwd=ICI, env=env,
                                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, creationflags=SANS_CONSOLE)
            self.debut = time.time()
            self.ecrire("=== démarrage : " + " ".join(args))
            threading.Thread(target=self.lecteur, args=(self.proc,), daemon=True).start()
            return True

    def lecteur(self, proc):
        for brut in proc.stdout:
            self.ecrire(brut.decode("utf-8", "replace").rstrip())
        proc.wait()
        with self.verrou:
            self.proc, self.debut, self.arret = None, None, None
            effacer(PAUSE, STOP)
            self.ecrire(f"=== bot arrêté (code {proc.returncode})")

    def pause(self):
        if os.path.exists(PAUSE):
            effacer(PAUSE)
        else:
            open(PAUSE, "w").close()

    def arreter(self, forcer=False):
        """Arrêt propre (après le combat en cours) ; forcer = tout de suite, seulement après un arrêt demandé."""
        proc = self.proc
        if forcer and os.path.exists(STOP) and proc:
            taskkill = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "taskkill.exe")
            subprocess.run([taskkill, "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                           creationflags=SANS_CONSOLE)
        else:
            open(STOP, "w").close()


BOT = Bot()
JETON = secrets.token_urlsafe(24)
VERROU = threading.Lock()                                # lecture-écriture des fichiers de réglages et profils
VU = [time.monotonic()]                                  # dernière requête de la page
IMAGES = threading.Lock()                                # tenu pendant la récupération des images du jeu
PROGRES = [""]                                           # dernier message de la récupération des images


def etat(depuis=0):
    lignes, n = BOT.depuis(depuis)
    marche = BOT.en_marche()
    d = {"en_marche": marche, "pause": marche and os.path.exists(PAUSE),
         "arret_demande": marche and os.path.exists(STOP), "lignes": [masquer(l) for l in lignes], "n": n,
         "debut": BOT.debut, "arret": BOT.arret, "images_en_cours": IMAGES.locked(),
         "reglages": lire_reglages(), "premier": not os.path.exists(REGLAGES),   # premier : l'assistant s'ouvre
         "forge": forge_info()}
    if depuis == 0:
        d["defaut"] = DEFAUT                             # « 2 modifiés » des réglages avancés
        d["derniere"] = derniere_session()
    return d


def derniere_session():
    """Début (« 08/12 21:35 ») et durée en minutes de la dernière session (rapports/session_<date>.txt), ou None."""
    noms = sorted(f for f in os.listdir(RAPPORTS) if re.fullmatch(r"session_[0-9_-]+\.txt", f)) \
        if os.path.isdir(RAPPORTS) else []
    if not noms:
        return None
    try:
        debut = datetime.datetime.strptime(noms[-1][8:-4], "%Y-%m-%d_%H-%M-%S")
        fin = os.path.getmtime(os.path.join(RAPPORTS, noms[-1]))
    except (ValueError, OSError):
        return None
    return {"debut": f"{debut:%d/%m %H:%M}", "minutes": max(0, round((fin - debut.timestamp()) / 60))}


def liste_profils():
    return {"profils": [{"nom": n, "integre": True, "reglages": p} for n, p in PROFILS_INTEGRES.items()] +
                       [{"nom": n, "integre": False, "reglages": propres(p)} for n, p in lire_json(PROFILS, {}).items()]}


def compo(ident):
    import compos                                        # écrit à part ; absent = pas de compos proposées
    return next((c for c in compos.charger()["compos"] if c["id"] == ident), None), compos


def preparer_appareil():
    """Appareil des actions lancées par l'interface (diagnostic, Envoyer au jeu, images) et adresse à donner au
    bot : réglage « appareil », sinon bluestacks.choisir_appareil(instance). coc_bot.ADB et DEVICE sont posés
    pour ces actions. Renvoie l'adresse ('' : rien trouvé, coc_bot garde la sienne)."""
    try:
        import coc_bot
    except Exception:                                    # OpenCV absent : le diagnostic le dit
        return ""
    r = lire_reglages()
    adb, serie = None, r["appareil"]
    try:
        import bluestacks
        adb, trouve = bluestacks.choisir_appareil(r["instance"])
        serie = serie or trouve or ""
    except Exception:                                    # bluestacks.py absent ou BlueStacks pas installé
        pass
    if adb and os.path.isfile(adb):
        coc_bot.ADB = adb
    if serie and APPAREIL.fullmatch(serie):
        coc_bot.DEVICE = serie
        return serie
    return ""


def api_demarrer(c):
    if IMAGES.locked():
        return 409, {"erreur": "Récupération des images en cours. Attends la fin (voir Journal)."}
    r = propres(c.get("reglages"))
    try:
        args = arguments(r)
    except ValueError as e:
        return 400, {"erreur": f"Un réglage n'est pas compris (« {e} »). Écris un nombre, par exemple "
                               "2 000 000, 2M, 1,5M ou 500k."}
    f = forge_info()
    if r["objectif"] == "forge" and not f["actif"]:     # le bot refuserait aussi (code 7)
        dates = f" (du {f['debut']} au {f['fin']})" if "debut" in f else ""
        return 400, {"erreur": f"L'événement Forge n'est pas en cours{dates}. Choisis « Farmer »."}
    with VERROU:
        ecrire_json(REGLAGES, r)
    serie = "" if r["appareil"] else preparer_appareil() if r["instance"] else ""
    if serie:                                            # instance choisie : son adresse, trouvée maintenant
        args.append(f"--appareil={serie}")
    if not BOT.demarrer(args):
        return 409, {"erreur": "Le bot tourne déjà."}
    if r["limite"] == "duree":
        BOT.arret = {"fin": BOT.debut + 60 * (nombre(r["heures"]) * 60 + nombre(r["minutes"]))}
    elif r["limite"] == "attaques" and attaque(r):      # Forge compris (avant : farm seulement)
        BOT.arret = {"attaques": nombre(r["attaques"])}
    return 200, etat(BOT.n)


def api_pause(c):
    if not BOT.en_marche():
        return 409, {"erreur": "Le bot ne tourne pas."}
    BOT.pause()
    return 200, etat(BOT.n)


def api_arreter(c):
    if not BOT.en_marche():
        return 409, {"erreur": "Le bot ne tourne pas."}
    BOT.arreter(forcer=c.get("forcer") is True)
    return 200, etat(BOT.n)


def api_reglages(c):
    r = propres(c.get("reglages"))
    with VERROU:
        ecrire_json(REGLAGES, r)
    return 200, {"reglages": r}


def api_profils(c):
    nom = re.sub(r"[\x00-\x1f\x7f]", "", str(c.get("nom", ""))).strip()[:40]
    if not nom:
        return 400, {"erreur": "Donne un nom au préréglage."}
    if nom in PROFILS_INTEGRES:
        return 400, {"erreur": "Préréglage fourni avec le bot : il ne peut être ni remplacé ni supprimé."}
    with VERROU:
        p = lire_json(PROFILS, {})
        if c.get("supprimer"):
            p.pop(nom, None)
        else:
            p[nom] = propres(c.get("reglages"))
        ecrire_json(PROFILS, p)
    return 200, liste_profils()


def chemin_rapport(nom):
    """/api/fichier?nom= -> rapports/analyse_<date>.html seulement, sinon None."""
    return os.path.join(RAPPORTS, nom) if RAPPORT_HTML.fullmatch(nom) else None


def fichier_image(cat, cle):
    """ressources_jeu/images/<cat>/<cle>.png ; sinon l'ancien rangement (ressources_jeu/troupes/<id>.png).
    shortcut: ancien dossier lu tant que images_jeu.py ne l'a pas migré ; à retirer après la migration."""
    neuf = os.path.join(IMAGES_JEU, cat, cle + ".png")
    ancien = os.path.join(JEU, "troupes", cle + ".png")
    vieux = {"troupes": cle.startswith("4000"), "sorts": cle.startswith("26000"), "heros": cle.startswith("heros_")}
    return ancien if not os.path.isfile(neuf) and vieux.get(cat) and os.path.isfile(ancien) else neuf


def chemin_jeu(nom):
    """/jeu/<nom> -> (fichier de ressources_jeu/, type) ; None hors liste : les polices et images/<cat>/<clé>.png."""
    if nom in ("Supercell-Magic_5.ttf", "CCBackBeat-Light_5.ttf"):   # = ressources_jeu.POLICES
        return os.path.join(JEU, nom), "font/ttf"
    m = IMAGE_JEU.fullmatch(nom)
    return (fichier_image(m[1], m[2]), "image/png") if m else None


def image(cat, cle):
    """URL de l'image officielle si elle est là, sinon None (la page met des initiales ou rien)."""
    return f"/jeu/images/{cat}/{cle}.png" if os.path.isfile(fichier_image(cat, cle)) else None


def images_presentes():
    """{catégorie: [clés]} des images déjà récupérées (ancien rangement compris)."""
    res = {}
    for cat in CATEGORIES:
        dossier = os.path.join(IMAGES_JEU, cat)
        res[cat] = {f[:-4] for f in os.listdir(dossier) if IMAGE_JEU.fullmatch(f"images/{cat}/{f}")} \
            if os.path.isdir(dossier) else set()
    ancien = os.path.join(JEU, "troupes")
    for f in os.listdir(ancien) if os.path.isdir(ancien) else []:
        cle = f[:-4]
        cat = "troupes" if cle.startswith("4000") else "sorts" if cle.startswith("26000") else "heros"
        if re.fullmatch(r"(\d{7,8}|heros_\d+)\.png", f):
            res[cat].add(cle)
    return {cat: sorted(cles) for cat, cles in res.items()}


def rangs_heros():
    """Nom français du héros -> rang dans heroes.csv (= id des héros des codes d'armée) : images heros_<rang>.png."""
    from analyse import table
    with open(os.path.join(ICI, "donnees", "jeu", "noms_fr.json"), encoding="utf-8") as f:
        fr = json.load(f)
    return {fr.get(o["lv"][0]["TID"]): i for i, o in enumerate(table("heroes"))}


def api_compos(hdv):
    if not os.path.exists(COMPOS):
        return 200, {"compos": [], "introuvable": True}
    import compos
    liste = compos.pour_hdv(int(hdv) if hdv in HDV else 16)
    try:
        rangs = rangs_heros()
    except Exception:                                    # tables du jeu absentes : héros sans image
        rangs = {}
    for c in liste:
        for t in c["troupes"] + ([c["engin"]] if c["engin"] else []):
            t["img"] = image("troupes", str(t["id"]))
        for t in c["sorts"]:
            t["img"] = image("sorts", str(t["id"]))
        c["heros"] = [{"nom": h, "img": image("heros", f"heros_{rangs[h]}") if h in rangs else None} for h in c["heros"]]
    return 200, {"compos": liste}


def api_compo_choisir(c):
    hdv = str(c.get("hdv", ""))
    if hdv not in HDV:
        return 400, {"erreur": "HDV inconnu."}
    x, _ = compo(c.get("id"))
    if not x or not x.get("recette", "").strip():
        return 404, {"erreur": "Compo inconnue."}
    with VERROU:
        r = lire_reglages()
        r[f"compo_{hdv}"] = x["recette"].strip()[:40]
        ecrire_json(REGLAGES, r)
    return 200, {"reglages": r, "recette": r[f"compo_{hdv}"]}


def bot_ailleurs():
    """Vrai si un bot lancé hors de l'interface (LANCER_BOT.bat…) tient le port verrou de coc_bot."""
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", 47231))                     # coc_bot.PORT_VERROU ; libéré aussitôt
        return False
    except OSError:
        return True
    finally:
        s.close()


def api_compo_envoyer(c):
    if BOT.en_marche() or bot_ailleurs() or IMAGES.locked():
        return 409, {"erreur": "Arrête le bot pour envoyer une compo au jeu."}
    x, compos = compo(c.get("id"))
    if not x:
        return 404, {"erreur": "Compo inconnue."}
    preparer_appareil()
    ok, texte = compos.envoyer_au_jeu(x)                 # ne lève pas : (réussi, message en français)
    return (200, {"message": masquer(texte)}) if ok else (502, {"erreur": f"Échec : {masquer(texte)}."})


def presse_papiers():
    """Texte du presse-papiers de Windows ('' si vide, illisible ou plus de 5 Mo)."""
    try:
        import ctypes
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        u.GetClipboardData.restype = k.GlobalLock.restype = ctypes.c_void_p   # pointeurs 64 bits
        k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = [ctypes.c_void_p]
        k.GlobalSize.argtypes, k.GlobalSize.restype = [ctypes.c_void_p], ctypes.c_size_t
        if not u.OpenClipboard(None):
            return ""
        try:
            h = u.GetClipboardData(13)                   # CF_UNICODETEXT
            if not h or k.GlobalSize(h) > 5_000_000:
                return ""
            p = k.GlobalLock(h)
            if not p:
                return ""
            try:
                return ctypes.wstring_at(p)
            finally:
                k.GlobalUnlock(h)
        finally:
            u.CloseClipboard()
    except (OSError, AttributeError):                    # pas Windows
        return ""


def api_analyse(c):
    """Export JSON du presse-papiers (sinon le dernier gardé) -> schéma, ordre d'amélioration, rapport
    rapports/analyse_<date>.txt et .html (page autonome) ; « Mon HDV » mis à jour."""
    import analyse
    presse, note = presse_papiers().lstrip("\ufeff"), ""
    try:
        if '"buildings"' in presse and json.loads(presse).get("buildings"):
            os.makedirs(os.path.dirname(VILLAGE), exist_ok=True)
            with open(VILLAGE + ".tmp", "w", encoding="utf-8") as f:
                f.write(presse)
            os.replace(VILLAGE + ".tmp", VILLAGE)
            note = "Export du presse-papiers (gardé dans donnees/village.json)."
        elif os.path.exists(VILLAGE):
            quand = datetime.datetime.fromtimestamp(analyse.charger_village(VILLAGE).get("timestamp", 0))
            note = f"Pas d'export dans le presse-papiers : analyse de celui du {quand:%d/%m/%Y %H:%M}."
        else:
            return 200, {"erreur": "Le presse-papiers ne contient pas l'export du village.", "aide": AIDE_EXPORT}
        donnees = analyse.analyse_donnees(analyse.charger_village(VILLAGE))
        page = analyse.page_html(donnees)
    except Exception as e:                               # export tronqué, version du jeu inconnue…
        return 200, {"erreur": "Analyse impossible : l'export est incomplet ou d'une version du jeu inconnue.",
                     "aide": AIDE_EXPORT, "technique": masquer(f"{type(e).__name__} : {e}")}
    os.makedirs(RAPPORTS, exist_ok=True)
    base = os.path.join(RAPPORTS, f"analyse_{datetime.datetime.now():%Y-%m-%d_%H-%M}")
    for ext, contenu in ((".txt", donnees["texte"]), (".html", page)):
        with open(base + ext, "w", encoding="utf-8") as f:
            f.write(contenu)
    th = str(donnees["hdv"])
    if th in HDV:
        with VERROU:
            ecrire_json(REGLAGES, {**lire_reglages(), "hdv": th})
    html = f"rapports/{os.path.basename(base)}.html"
    return 200, {"texte": donnees["texte"], "hdv": th if th in HDV else None, "donnees": donnees,
                 "fichier_html": html, "note": f"{note} HDV {th}. Rapport : {html}"}


def api_derniere_analyse():
    """Dernier export gardé, analysé sans rien écrire : l'écran Analyse s'ouvre avec le schéma. 404 sans export."""
    if not os.path.exists(VILLAGE):
        return 404, {"erreur": "Pas encore d'export du village.", "aide": AIDE_EXPORT}
    import analyse
    try:
        v = analyse.charger_village(VILLAGE)
        donnees = analyse.analyse_donnees(v)
    except Exception as e:
        return 200, {"erreur": "Analyse impossible : l'export est incomplet ou d'une version du jeu inconnue.",
                     "aide": AIDE_EXPORT, "technique": masquer(f"{type(e).__name__} : {e}")}
    pages = sorted(f for f in os.listdir(RAPPORTS) if RAPPORT_HTML.match(f)) if os.path.isdir(RAPPORTS) else []
    th = str(donnees["hdv"])
    quand = datetime.datetime.fromtimestamp(v.get("timestamp", 0))
    return 200, {"texte": donnees["texte"], "hdv": th if th in HDV else None, "donnees": donnees,
                 "fichier_html": f"rapports/{pages[-1]}" if pages else None,
                 "note": f"Dernier export gardé, du {quand:%d/%m/%Y %H:%M}."}


def contact():
    """contact.json du vendeur : seulement les 3 clés connues, en texte."""
    c = lire_json(CONTACT, {})
    return {k: str(c.get(k, "")).strip()[:100] for k in ("discord", "discord_id", "serveur")}


def diagnostic():
    """Contrôles de l'installation, en lecture seule (jamais de toucher) ; ne lève jamais.
    [{"nom", "ok", "detail", "aide", "niveau", "technique"}] ; niveau : « installation », « bluestacks » ou
    « info ». detail en français simple ; technique (exception, chemin masqué) seulement pour le vendeur."""
    res = []

    def test(nom, niveau, fonction, aide):
        technique = ""
        try:
            ok, detail, *technique = fonction()
            technique = technique[0] if technique else ""
        except Exception as e:                           # adb bloqué, module cassé… : contrôle raté, pas planté
            ok, detail, technique = False, "contrôle impossible", f"{type(e).__name__} : {e}"
        res.append({"nom": nom, "ok": bool(ok), "detail": masquer(detail), "aide": "" if ok else aide,
                    "niveau": niveau, "technique": masquer(technique)})
        return bool(ok)

    def modules():
        import cv2, numpy
        return True, f"OpenCV {cv2.__version__}, NumPy {numpy.__version__}"

    def langues(tess):
        r = subprocess.run([tess, "--list-langs"], capture_output=True, timeout=10, creationflags=SANS_CONSOLE)
        langs = (r.stdout + r.stderr).decode(errors="ignore").split()
        return "fra" in langs, "installé" if "fra" in langs else "absent"

    def joignable():
        import ressources_jeu
        ok, detail = ressources_jeu.appareil_pret()
        return ok, "oui" if ok else "pas de réponse", detail

    def ecran():
        import ressources_jeu
        lire = lambda cmd: (ressources_jeu.adb("shell", cmd)[1].decode(errors="ignore").strip().splitlines()
                            or [""])[-1]
        taille, dpi = lire("wm size"), lire("wm density")      # « Physical size: 1600x900 », « … density: 240 »
        t, d = re.search(r"(\d+)x(\d+)\s*$", taille), re.search(r"(\d+)\s*$", dpi)
        largeur, hauteur = (t[1], t[2]) if t else ("?", "?")
        densite = d[1] if d else "?"
        return ((largeur, hauteur, densite) == ("1600", "900", "240"), f"{largeur} x {hauteur}, DPI {densite}",
                f"{taille} ; {dpi}")

    def jeu():
        import ressources_jeu
        sortie = ressources_jeu.adb("shell", f"pm path {ressources_jeu.PAQUET}")[1]
        return b"package:" in sortie, "installé" if b"package:" in sortie else "introuvable"

    def polices():
        import ressources_jeu
        manque = ressources_jeu.manquantes()
        return not manque, "présente" if not manque else "absente (police proche utilisée)"

    test("Python", "installation", lambda: (sys.version_info >= (3, 12), "Python " + sys.version.split()[0]),
         "Il faut Python 3.12 ou plus récent : lance INSTALLER.bat (il le propose), puis relance l'interface.")
    if test("OpenCV et NumPy", "installation", modules,
            "Lance INSTALLER.bat. Windows « N » : installe aussi le « Media Feature Pack » (Paramètres > Applis > "
            "Fonctionnalités facultatives)."):
        import coc_bot, ressources_jeu
        tess = coc_bot._trouver_tesseract()
        if test("Tesseract (lecture des textes du jeu)", "installation",
                lambda: (tess, "installé" if tess else "introuvable", tess or ""),
                "Installe Tesseract OCR : INSTALLER.bat le propose."):
            test("Tesseract : français", "installation", lambda: langues(tess),
                 "Relance l'installateur de Tesseract et coche « French » dans « Additional language data ».")
        preparer_appareil()
        adb = ressources_jeu.adb_exe()
        if test("ADB (liaison avec BlueStacks)", "installation", lambda: (adb, "trouvé" if adb else "introuvable",
                                                                          adb or ""),
                "Installe BlueStacks 5 (il contient ADB), ouvre-le une fois, puis clique sur « Vérifier »."):
            if test("BlueStacks joignable", "bluestacks", joignable,
                    "Ouvre BlueStacks. Si ça ne suffit pas : Aide > BlueStacks et installation > « Régler » "
                    "(ADB activé), ou choisis l'instance dans les réglages avancés."):
                test("Écran 1600 x 900, DPI 240", "bluestacks", ecran,
                     "Ferme BlueStacks, puis Aide > BlueStacks et installation > « Régler » sur ton instance.")
                test("Clash of Clans installé", "bluestacks", jeu,
                     "Installe Clash of Clans dans BlueStacks (Play Store) et connecte ton compte.")
    test("Police du jeu", "info", polices, "Aide > BlueStacks et installation > « Récupérer » (BlueStacks ouvert).")
    if not re.fullmatch(r"[\x20-\x7e]*", ICI):
        res.append({"nom": "Dossier du bot", "ok": False, "detail": "le chemin contient un accent ou un caractère "
                    "spécial", "aide": "Déplace le dossier du bot dans C:\\BotCoC, puis relance INTERFACE.bat.",
                    "niveau": "installation", "technique": masquer(ICI)})
    elif "onedrive" in ICI.lower():
        res.append({"nom": "Dossier du bot", "ok": False, "detail": "dans OneDrive (synchronisé)",
                    "aide": "Déplace le dossier du bot dans C:\\BotCoC : OneDrive bloque parfois ses fichiers.",
                    "niveau": "info", "technique": masquer(ICI)})
    return res


def api_polices(c):
    import ressources_jeu
    preparer_appareil()
    ok, texte = ressources_jeu.extraire_polices()        # ne lève pas
    return 200, {"ok": ok, "message": masquer(texte)}


def api_images_etat():
    """Images déjà récupérées et état de la récupération (section « Ressources du jeu »)."""
    presentes = images_presentes()
    return 200, {"disponible": importlib.util.find_spec("images_jeu") is not None, "en_cours": IMAGES.locked(),
                 "progres": PROGRES[0], "nombre": sum(map(len, presentes.values())),
                 "batiments": presentes["batiments"], "heros": presentes["heros"]}


def api_images(c):
    """Images officielles prises dans le jeu du joueur (images_jeu.capturer, contrat v3 §5) : en fond, bot arrêté."""
    if BOT.en_marche() or bot_ailleurs():
        return 409, {"erreur": "Arrête le bot d'abord : la récupération ouvre des écrans du jeu."}
    try:
        import images_jeu
    except ImportError:
        return 501, {"erreur": "Récupération des images : pas encore disponible dans cette version."}
    if not IMAGES.acquire(blocking=False):
        return 409, {"erreur": "Récupération des images en cours. Attends la fin (voir Journal)."}

    def progres(texte):
        PROGRES[0] = masquer(texte)
        BOT.ecrire(f"=== images : {PROGRES[0]}")

    def fond():
        try:
            preparer_appareil()
            ok, texte = images_jeu.capturer(progres=progres)
        except Exception as e:                           # jamais de serveur bloqué par un module cassé
            ok, texte = False, f"{type(e).__name__} : {e}"
        finally:
            IMAGES.release()
        PROGRES[0] = ""
        BOT.ecrire(f"=== images : {'terminé' if ok else 'échec'} - {masquer(texte)}")

    PROGRES[0] = "lancement"
    BOT.ecrire("=== images : récupération lancée (ne touche pas au jeu jusqu'à la fin)")
    threading.Thread(target=fond, daemon=True).start()
    return 200, {"message": "Récupération lancée : ne touche pas au jeu pendant 2 à 5 minutes."}


def api_bluestacks():
    """bluestacks.trouver() réduit aux champs du contrat (le fichier de BlueStacks contient des jetons du compte :
    rien d'autre ne sort), plus l'instance choisie et ce qui empêche « Régler »."""
    r = lire_reglages()
    occupe = BOT.en_marche() or bot_ailleurs() or IMAGES.locked()
    try:
        import bluestacks
    except ImportError:
        return 200, {"disponible": False, "choisie": r["instance"], "bot": occupe}
    try:
        t, ouvert = bluestacks.trouver(), bool(bluestacks.bluestacks_ouvert())
    except Exception as e:
        return 200, {"disponible": True, "installe": False, "choisie": r["instance"], "bot": occupe,
                     "erreur": "Lecture des réglages de BlueStacks impossible.",
                     "technique": masquer(f"{type(e).__name__} : {e}")}
    champs = ("nom", "port", "largeur", "hauteur", "dpi", "adb_actif")
    instances = [{k: i.get(k) for k in champs} for i in t.get("instances") or []
                 if INSTANCE.fullmatch(str(i.get("nom", "")))]
    return 200, {"disponible": True, "installe": bool(t.get("installe")), "instances": instances, "ouvert": ouvert,
                 "choisie": r["instance"], "bot": occupe}


def api_bluestacks_regler(c):
    if BOT.en_marche() or bot_ailleurs() or IMAGES.locked():
        return 409, {"erreur": "Arrête le bot d'abord."}
    try:
        import bluestacks
    except ImportError:
        return 501, {"erreur": "Réglage de BlueStacks : pas encore disponible dans cette version."}
    if bluestacks.bluestacks_ouvert():
        return 409, {"erreur": "Ferme complètement BlueStacks (aussi l'icône près de l'horloge) pour modifier "
                               "ses réglages. Rien n'a été modifié."}
    nom = str(c.get("nom", ""))
    if not INSTANCE.fullmatch(nom) or nom not in {i.get("nom") for i in bluestacks.trouver().get("instances") or []}:
        return 400, {"erreur": "Instance inconnue. Rien n'a été modifié."}
    ok, texte = bluestacks.regler_instance(nom)
    return (200, {"ok": True, "message": masquer(texte)}) if ok else (409, {"erreur": masquer(texte)})


ROUTES_POST = {"/api/demarrer": api_demarrer, "/api/pause": api_pause, "/api/arreter": api_arreter,
               "/api/reglages": api_reglages, "/api/profils": api_profils, "/api/compo/choisir": api_compo_choisir,
               "/api/compo/envoyer": api_compo_envoyer, "/api/analyse": api_analyse,
               "/api/polices": api_polices, "/api/images": api_images,
               "/api/bluestacks/regler": api_bluestacks_regler, "/api/heartbeat": lambda c: (200, {"ok": True})}


class Page(BaseHTTPRequestHandler):
    def log_message(self, *a):                           # pythonw : pas de console où écrire
        pass

    def envoyer(self, code, corps, type_="application/json; charset=utf-8", csp=CSP):
        if not isinstance(corps, bytes):
            corps = json.dumps(corps, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")      # pas de page piège qui l'encadre pour faire cliquer
        self.send_header("Content-Security-Policy", csp)
        self.end_headers()
        self.wfile.write(corps)

    def traiter(self, methode, action):
        if not autorise(methode, self.headers, JETON):
            return self.envoyer(403, {"erreur": "Accès refusé."})
        VU[0] = time.monotonic()
        try:
            action()
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass                                         # onglet fermé pendant la réponse : rien à signaler
        except Exception as e:                           # compos.json faux, adb absent… : détail dans le journal
            BOT.ecrire(f"=== erreur de l'interface ({self.path.split('?')[0]}) : "
                       f"{masquer(f'{type(e).__name__} : {e}')}")
            self.envoyer(500, {"erreur": "Une erreur est survenue (code 500). Le détail est dans le journal."})

    def do_GET(self):
        self.traiter("GET", self.get)

    def do_POST(self):
        self.traiter("POST", self.post)

    def get(self):
        url = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(url.query)
        if url.path == "/api/etat":
            self.envoyer(200, etat(int(q.get("depuis", ["0"])[0])))
        elif url.path == "/api/profils":
            self.envoyer(200, liste_profils())
        elif url.path == "/api/compos":
            self.envoyer(*api_compos(q.get("hdv", [lire_reglages()["hdv"]])[0]))
        elif url.path == "/api/analyse/derniere":
            self.envoyer(*api_derniere_analyse())
        elif url.path == "/api/diagnostic":
            self.envoyer(200, diagnostic())
        elif url.path == "/api/bluestacks":
            self.envoyer(*api_bluestacks())
        elif url.path == "/api/images":
            self.envoyer(*api_images_etat())
        elif url.path == "/api/contact":
            self.envoyer(200, contact())
        elif url.path == "/api/fichier":
            chemin = chemin_rapport(q.get("nom", [""])[0])
            if not chemin or not os.path.isfile(chemin):
                return self.envoyer(404, {"erreur": "Rapport introuvable."})
            with open(chemin, "rb") as f:
                self.envoyer(200, f.read(), TYPES[".html"], CSP_RAPPORT)
        elif url.path.startswith("/jeu/"):
            fichier = chemin_jeu(url.path[5:])
            if not fichier or not os.path.isfile(fichier[0]):
                return self.envoyer(404, {"erreur": "Absent."})   # la page prend une police proche, des initiales
            with open(fichier[0], "rb") as f:
                self.envoyer(200, f.read(), fichier[1])
        elif url.path == "/guide":
            with open(GUIDE, "rb") as f:
                self.envoyer(200, f.read(), "text/plain; charset=utf-8")
        else:
            nom = "index.html" if url.path == "/" else url.path[1:]
            if not FICHIER_WEB.fullmatch(nom):           # liste blanche avant tout accès au disque
                return self.envoyer(404, {"erreur": "Introuvable."})
            plein = os.path.join(WEB, nom)
            if not os.path.isfile(plein):
                return self.envoyer(404, {"erreur": "Introuvable."})
            with open(plein, "rb") as f:
                corps = f.read()
            ext = os.path.splitext(nom)[1]
            if ext == ".html":
                corps = corps.replace(b"{{JETON}}", JETON.encode())
            self.envoyer(200, corps, TYPES[ext])

    def post(self):
        route = ROUTES_POST.get(urllib.parse.urlsplit(self.path).path)
        if not route:
            return self.envoyer(404, {"erreur": "Introuvable."})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 <= n <= CORPS_MAX:
                return self.envoyer(413, {"erreur": "Requête trop grosse."})
            corps = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            corps = None
        if not isinstance(corps, dict):
            return self.envoyer(400, {"erreur": "Requête illisible."})
        self.envoyer(*route(corps))


class Serveur(ThreadingHTTPServer):
    allow_reuse_address = False                          # sous Windows, True laisserait 2 serveurs sur le même port


def ouvrir_fenetre():
    url = f"http://127.0.0.1:{PORT}/"
    edge = next((e for e in EDGE if os.path.exists(e)), None)
    if edge:
        subprocess.Popen([edge, f"--app={url}", "--window-size=1180,900"], creationflags=SANS_CONSOLE)
    else:
        webbrowser.open(url)


def deja_ouverte():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/profils", timeout=3) as r:
            return "profils" in json.load(r)
    except (OSError, ValueError):
        return False


def surveiller(serveur):
    """Fenêtre fermée depuis SILENCE_MAX et bot arrêté : plus rien à faire, le serveur s'arrête."""
    while True:
        time.sleep(5)
        if time.monotonic() - VU[0] > SILENCE_MAX and not BOT.en_marche() and not IMAGES.locked():
            serveur.shutdown()
            return


def polices_en_fond():
    """Police du jeu copiée depuis BlueStacks si elle manque ; silencieux (Aide > BlueStacks pour réessayer)."""
    try:
        import ressources_jeu
        preparer_appareil()
        ressources_jeu.extraire_polices()
    except Exception:
        pass


def afficher_diagnostic():
    """--diagnostic : la liste des contrôles dans la console (INSTALLER.bat)."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    res = diagnostic()
    print("\nVérification de l'installation du bot Clash of Clans\n")
    for c in res:
        print(f"  [{'OK' if c['ok'] else '!!'}] {c['nom']} : {c['detail']}")
        if c["aide"]:
            print(f"       -> {c['aide']}")
    manque = [c for c in res if not c["ok"] and c["niveau"] != "info"]
    print("\n" + ("Tout est prêt : double-clique sur INTERFACE.bat." if not manque else
                  f"{len(manque)} point(s) à régler (voir les flèches ci-dessus), puis relance ce contrôle."))
    return 0 if not manque else 1


def principal(fenetre=True):
    try:
        serveur = Serveur(("127.0.0.1", PORT), Page)     # jamais 0.0.0.0 : rien d'accessible depuis le réseau
    except OSError:
        if deja_ouverte():                               # interface déjà lancée (bot peut-être en marche)
            if fenetre:
                ouvrir_fenetre()
        elif sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, f"Le port {PORT} est pris par un autre programme.",
                                             "Bot Clash of Clans", 0x10)
        return
    threading.Thread(target=surveiller, args=(serveur,), daemon=True).start()
    threading.Thread(target=polices_en_fond, daemon=True).start()
    if fenetre:
        ouvrir_fenetre()
    serveur.serve_forever()


def table_champs():
    """Table CHAMPS de interface_web/app.js (champs lus selon village x objectif), écrite en JSON entre deux
    marqueurs pour que ce contrôle la relise telle quelle."""
    with open(os.path.join(WEB, "app.js"), encoding="utf-8") as f:
        m = re.search(r"/\*CHAMPS\*/(.*?)/\*FIN\*/", f.read(), re.S)
    return json.loads(m[1])


class Lus(dict):
    """Réglages qui notent les clés lues par arguments()."""

    def __init__(self, *a):
        super().__init__(*a)
        self.lus = set()

    def __getitem__(self, k):
        self.lus.add("recette" if k.startswith("compo_") else k)
        return super().__getitem__(k)


def verifier():
    """Contrôles sans fenêtre ni serveur."""
    assert nombre("2 000 000") == nombre("2M") == 2_000_000 and nombre("1,5M") == 1_500_000
    assert nombre("500k") == 500_000 and nombre("2 000 000") == 2_000_000
    # farm du village principal
    a = arguments(DEFAUT)
    assert a[0] == "--sans-limite" and a[-1] == "--recette=BOT EDRAG" and "--sans-recolte" not in a
    assert a[a.index("--min-noir") + 1] == "0" and a[a.index("--recherches-max") + 1] == "300"
    assert a[a.index("--murs-max") + 1] == "8" and a[a.index("--reserve-or") + 1] == "1000000"
    assert "--essai" not in a and "--amelioration" not in a and "--farmer" not in a and "--reserve-noir" not in a
    a = arguments({**DEFAUT, "limite": "duree", "heures": "1", "minutes": "30", "murs": False})
    assert a[:2] == ["--duree", "90min"] and "--sans-remparts" in a and "--reserve-or" not in a
    assert "--murs-max" not in a
    a = arguments({**DEFAUT, "limite": "attaques", "attaques": "40", "min_or": "800k"})
    assert a[:2] == ["--attaques", "40"] and a[a.index("--min-or") + 1] == "800000"
    a = arguments({**DEFAUT, "min_noir": "15k", "recolte": False, "recherches_max": "50", "murs_max": "3"})
    assert a[a.index("--min-noir") + 1] == "15000" and "--sans-recolte" in a
    assert a[a.index("--recherches-max") + 1] == "50" and a[a.index("--murs-max") + 1] == "3"
    for faux in ({"recherches_max": "0"}, {"murs_max": "0"}, {"min_noir": "beaucoup"},
                 {"limite": "duree", "heures": "0", "minutes": "0"}, {"limite": "attaques", "attaques": "0"}):
        try:
            arguments({**DEFAUT, **faux})
            raise AssertionError(faux)
        except ValueError:
            pass
    assert "--murs-max" not in arguments({**DEFAUT, "murs": False, "murs_max": "0"})   # ignoré sans remparts
    assert not any(x.startswith("--recette") for x in arguments({**DEFAUT, "hdv": "12"}))
    assert arguments({**DEFAUT, "hdv": "12", "compo_12": " FARM "})[-1] == "--recette=FARM"
    assert arguments({**DEFAUT, "compo_16": "--duree"})[-1] == "--recette=--duree"   # pas lue par le superviseur
    assert arguments({**DEFAUT, "appareil": "127.0.0.1:5565"})[-2] == "--appareil=127.0.0.1:5565"
    # amélioration du village principal : jamais d'attaque sans « farmer »
    cache = {"seuil": "beaucoup", "recherches_max": "0", "attaques": "0"}
    a = arguments({**DEFAUT, **cache, "objectif": "amelio", "murs": False, "limite": "attaques",
                   "amelio_animaux": False, "essai": True, "reserve_noir": "50k"})
    assert a[0] == "--sans-limite" and "--amelioration" in a and "--seuil" not in a and "--farmer" not in a
    assert not any(x.startswith("--recette") for x in a) and "--sans-remparts" in a and "--essai" in a
    assert "--sans-animaux" in a and "--sans-labo" not in a and a[a.index("--reserve-noir") + 1] == "50000"
    assert a[a.index("--reserve-or") + 1] == "1000000"           # réserves des améliorations, même sans remparts
    a = arguments({**DEFAUT, "objectif": "amelio", "murs": True})
    assert a.count("--reserve-or") == 1 and a[a.index("--murs-max") + 1] == "8" and "--sans-remparts" not in a
    a = arguments({**DEFAUT, "objectif": "amelio", "farmer": True, "limite": "attaques"})
    assert a[:2] == ["--attaques", "40"] and "--farmer" in a and "--seuil" in a and a[-1] == "--recette=BOT EDRAG"
    try:
        arguments({**DEFAUT, "objectif": "amelio", "reserve_noir": "plein"})
        raise AssertionError("réserve de noir fausse acceptée")
    except ValueError:
        pass
    # base des ouvriers
    a = arguments({**DEFAUT, **cache, "village": "mdo", "murs": False})
    assert a[-1] == "--mdo" and "--sans-remparts" in a and "--seuil" not in a and "--reserve-or" not in a
    a = arguments({**DEFAUT, **cache, "village": "mdo"})
    assert "--murs-mdo" in a and a[a.index("--murs-max") + 1] == "8" and "--reserve-or" not in a
    a = arguments({**DEFAUT, **cache, "village": "mdo", "objectif": "amelio", "amelio_heros": False,
                   "amelio_labo": False, "murs_max": "0"})
    assert a[-1] == "--mdo" and "--amelioration" in a and "--murs-mdo" in a and "--murs-max" not in a
    assert "--sans-labo" in a and "--sans-heros" not in a and "--reserve-noir" not in a
    a = arguments({**DEFAUT, "village": "mdo", "objectif": "amelio", "farmer": True, "limite": "attaques"})
    assert a[:2] == ["--attaques", "40"] and "--farmer" in a and "--seuil" not in a
    # événement Forge : farm du village principal + --forge ; jamais dans la base des ouvriers
    a = arguments({**DEFAUT, "objectif": "forge"})
    assert "--forge" in a and "--seuil" in a and "--murs-max" in a and a[-1] == "--recette=BOT EDRAG", a
    assert "--amelioration" not in a and "--forge-sans-commandes" not in a, a
    assert "--forge-sans-commandes" in arguments({**DEFAUT, "objectif": "forge", "forge_commandes": False})
    assert "--forge" not in arguments({**DEFAUT, "village": "mdo", "objectif": "forge"})
    assert propres({**DEFAUT, "village": "mdo", "objectif": "forge"})["objectif"] == "farm"
    assert propres({**DEFAUT, "objectif": "forge"})["objectif"] == "forge"
    assert propres({**DEFAUT, "objectif": "inconnu"})["objectif"] == "farm"
    assert propres({"seuil": "1M"})["forge_commandes"] is True             # ancien fichier sans la clé
    assert attaque({**DEFAUT, "objectif": "forge"}) and attaque(DEFAUT)    # arrêt au nombre d'attaques gardé
    assert not attaque({**DEFAUT, "objectif": "amelio"}) and attaque({**DEFAUT, "objectif": "amelio", "farmer": True})
    assert forge_info()["actif"] in (True, False)
    if forge:
        ev = forge.charger()
        utc = datetime.timezone.utc
        assert ev is not None and forge.actif(ev, datetime.datetime(2026, 12, 15, tzinfo=utc))
        assert set(forge_info()) == {"actif", "nom", "equipement", "debut", "fin"}
        actif = forge.actif
        try:                                             # hors dates : refusé avant tout (rien écrit, rien lancé)
            forge.actif = lambda ev, maintenant=None: False
            code, d = api_demarrer({"reglages": {**DEFAUT, "objectif": "forge"}})
            assert code == 400 and "pas en cours" in d["erreur"] and not BOT.en_marche(), d
        finally:
            forge.actif = actif
    else:
        print("note : forge.py absent : contrôles de l'événement Forge sautés")
    # table des champs de la page (app.js) = champs lus par arguments(), pour chaque village x objectif
    champs = table_champs()
    dependants = {k for t in champs.values() for g in t.values() for k in g}
    combinaisons = {"principal farm": ("principal", "farm", False), "principal amelio": ("principal", "amelio", False),
                    "principal amelio farmer": ("principal", "amelio", True), "mdo farm": ("mdo", "farm", False),
                    "mdo amelio": ("mdo", "amelio", False), "mdo amelio farmer": ("mdo", "amelio", True),
                    "principal forge": ("principal", "forge", False)}
    assert set(champs) == set(combinaisons), champs.keys()
    for nom, (village, objectif, farmer) in combinaisons.items():
        for murs in (True, False):
            r = Lus({**DEFAUT, "village": village, "objectif": objectif, "farmer": farmer, "murs": murs,
                     "limite": "attaques"})
            arguments(r)
            attendu = set(champs[nom]["base"]) | (set(champs[nom]["murs"]) if murs else set())
            assert r.lus & dependants == attendu, (nom, murs, r.lus & dependants ^ attendu)
    # anciens réglages (v2, clé « bot ») : migrés, mêmes arguments qu'avant
    for bot, (village, objectif, murs) in ANCIENS_BOTS.items():
        for avant in (True, False):
            p = propres({"bot": bot, "murs": avant})
            assert (p["village"], p["objectif"], p["farmer"]) == (village, objectif, False), bot
            assert p["murs"] is (avant if murs is None else murs) and "bot" not in p, bot
    a = arguments(propres({"bot": "amelio_mdo", "murs": True}))
    assert a == ["--sans-limite", "--murs-mdo", "--amelioration", "--mdo"], a
    a = arguments(propres({"bot": "farm_remparts", "seuil": "3M"}))
    assert a[a.index("--seuil") + 1] == "3000000" and "--murs-max" in a and a[-1] == "--recette=BOT EDRAG"
    assert propres({"village": "mdo"})["village"] == "mdo" and propres({"murs": False})["murs"] is False
    assert propres({"bot": "inconnu", "village": "mdo"})["village"] == "mdo"
    # réglages reçus : clés inconnues jetées, types du défaut, valeurs permises, textes courts sans contrôle
    p = propres({"seuil": 3, "murs": "false", "pirate": 1, "recolte": False, "village": "lune", "hdv": "99"})
    assert p["seuil"] == "3" and p["murs"] is False and "pirate" not in p and p["recolte"] is False
    assert p["village"] == "principal" and p["hdv"] == "16"
    assert propres({"seuil": "1M"})["murs_max"] == "8" and propres(None) == propres({}) == propres(DEFAUT)
    assert propres({"compo_16": "A\nB" + "x" * 60})["compo_16"] == "AB" + "x" * 38
    for bon in ("127.0.0.1:5565", "localhost:5555", "emulator-5554", ""):
        assert propres({"appareil": bon})["appareil"] == bon, bon
    for faux in ("1.2.3.4:5555", "127.0.0.1:5555;x", "evil.example:5555", "127.0.0.1", "emulator-55"):
        assert propres({"appareil": faux})["appareil"] == "", faux
    assert propres({"instance": "Pie64_2"})["instance"] == "Pie64_2"
    assert propres({"instance": "Pie64\n"})["instance"] == "Pie64"   # caractères de contrôle retirés d'abord
    for faux in ("a b", "é" * 3, "../x", "Pie64\"=1", "Pie64 \n=1"):
        assert propres({"instance": faux})["instance"] == "", faux
    for nom, prof in PROFILS_INTEGRES.items():
        assert set(prof) <= set(DEFAUT), nom
        arguments(propres({**DEFAUT, **prof}))
    a = arguments(propres({**DEFAUT, **PROFILS_INTEGRES["Nuit tranquille"]}))
    assert a[:2] == ["--attaques", "40"] and a[a.index("--seuil") + 1] == "2500000"
    a = arguments(propres({**DEFAUT, **PROFILS_INTEGRES["Farm élixir noir"]}))
    assert a[a.index("--min-noir") + 1] == "15000"
    # le bot accepte ce qu'on lui passe (le superviseur garde --duree/--attaques/--sans-limite pour lui)
    import coc_bot
    lire_args = lambda a: coc_bot.analyseur().parse_args(a[2:] if a[0] in ("--duree", "--attaques") else a[1:])
    p = lire_args(arguments(DEFAUT))
    assert p.recette == "BOT EDRAG" and p.seuil == 2_000_000 and not p.mdo
    nouvelles = {"--farmer", "--appareil", "--forge", "--forge-sans-commandes"}
    connues = set(coc_bot.analyseur()._option_string_actions)
    if nouvelles <= connues:
        for nom, (village, objectif, farmer) in combinaisons.items():
            for murs in (True, False):
                for essai in (True, False):
                    r = propres({**DEFAUT, "village": village, "objectif": objectif, "farmer": farmer, "murs": murs,
                                 "essai": essai, "appareil": "127.0.0.1:5565", "recolte": not essai})
                    p = lire_args(arguments(r))
                    assert p.mdo == (village == "mdo") and p.amelioration == (objectif == "amelio"), nom
                    assert p.farmer == farmer and p.essai == essai and p.appareil == "127.0.0.1:5565", nom
                    assert p.sans_recolte == essai and p.sans_remparts == (not murs), nom
                    assert p.forge == (objectif == "forge") and p.forge_sans_commandes is False, nom
    else:                                                # ajoutées en parallèle dans coc_bot.py
        print("note : coc_bot.py n'a pas encore", ", ".join(sorted(nouvelles - connues)),
              ": test des 14 combinaisons par coc_bot.analyseur() sauté")
    # listes blanches des fichiers servis
    assert chemin_jeu("Supercell-Magic_5.ttf")[1] == "font/ttf"
    assert chemin_jeu("images/troupes/4000059.png")[1] == chemin_jeu("images/heros/heros_4.png")[1] == "image/png"
    assert chemin_jeu("images/batiments/labo.png")[0] == os.path.join(IMAGES_JEU, "batiments", "labo.png")
    for faux in ("../coc_bot.py", "images/troupes/../../coc_bot.py", "images/troupes/4000059.png/x",
                 "troupes/4000059.png", "images/pnj/x.png", "images/troupes/Labo.png", "images/troupes/.png",
                 "images/heros/heros_1.png.png", "images/troupes/4000059.jpg", "x.ttf", "", "images/sorts/a-b.png",
                 "images/troupes/%2e%2e.png", "IMAGES/troupes/4000059.png", "images/troupes/4000059.png\n",
                 "images/batiments/" + "a" * 41 + ".png", "images\\troupes\\1.png"):
        assert chemin_jeu(faux) is None, faux
    for bon in ("index.html", "style.css", "app.js", "analyse.js", "analyse.css"):
        assert FICHIER_WEB.fullmatch(bon), bon
    for faux in ("%5C%5Cx%5Cs%5Ca.css", "..%5Ccoc_bot.py", "index.html::$DATA", "../interface.py", "img/x.svg",
                 "\\\\hote\\partage\\x.css", "Index.html", "a/b.js", "x.py"):
        assert not FICHIER_WEB.fullmatch(faux), faux
    assert chemin_rapport("analyse_2026-12-08_14-20.html") == os.path.join(RAPPORTS, "analyse_2026-12-08_14-20.html")
    for faux in ("../interface.py", "analyse_x.html", "session_2026.txt", "analyse_2026.html/..", "analyse_1.html\n",
                 "..\\analyse_1.html"):
        assert chemin_rapport(faux) is None, faux
    assert masquer(r"adb : C:\Users\Élodie Martin\AppData\x.exe ; d:\users\a\b") == r"adb : ~\AppData\x.exe ; ~\b"
    assert masquer(r"journal : C:\Users\joueur\Desktop\bot\rapports") == r"journal : ~\Desktop\bot\rapports"
    assert masquer("rien à cacher") == "rien à cacher"
    # diagnostic : ne lève jamais, même sans BlueStacks ; textes simples, détail technique à part
    d = diagnostic()
    assert d and all(set(c) == {"nom", "ok", "detail", "aide", "niveau", "technique"} for c in d), d
    assert {c["niveau"] for c in d} <= {"installation", "bluestacks", "info"}
    assert not any(re.search(r"(?i)[a-z]:\\users\\", c["detail"] + c["technique"]) for c in d), d
    assert set(contact()) == {"discord", "discord_id", "serveur"}
    # garde : Host, Sec-Fetch-Site, Origin, jeton
    h = {"Host": "127.0.0.1:47232"}
    assert autorise("GET", h, "j") and not autorise("POST", h, "j")
    assert autorise("GET", {**h, "Sec-Fetch-Site": "same-origin"}, "j") and autorise("GET", {**h, "Sec-Fetch-Site": "none"}, "j")
    assert not autorise("GET", {**h, "Sec-Fetch-Site": "cross-site"}, "j")
    assert not autorise("GET", {**h, "Sec-Fetch-Site": "same-site"}, "j")
    assert autorise("POST", {**h, "X-Jeton": "j", "Origin": "http://127.0.0.1:47232"}, "j")
    assert not autorise("POST", {**h, "X-Jeton": "x"}, "j") and not autorise("POST", {**h, "X-Jeton": "é"}, "j")
    assert not autorise("POST", {**h, "X-Jeton": "j", "Origin": "http://evil.example"}, "j")
    assert not autorise("POST", {**h, "X-Jeton": "j", "Origin": "null"}, "j")
    assert not autorise("GET", {"Host": "evil.example:47232"}, "j") and not autorise("GET", {}, "j")
    assert not autorise("GET", {"Host": "localhost:47232"}, "j")
    # journal circulaire : 2000 lignes gardées, reprise au bon endroit
    b = Bot()
    for i in range(2500):
        b.ecrire(f"l{i}")
    tout, n = b.depuis(0)
    assert n == 2500 and len(tout) == 2000 and tout[0] == "l500"
    assert b.depuis(2490) == ([f"l{i}" for i in range(2490, 2500)], 2500) and b.depuis(2500)[0] == []
    assert len(b.depuis(10 ** 9)[0]) == 2000                # serveur relancé : la page reprend tout
    assert os.path.isfile(os.path.join(WEB, "index.html")) and b"{{JETON}}" in open(
        os.path.join(WEB, "index.html"), "rb").read()
    print("interface : contrôles ok")


if __name__ == "__main__":
    if "--diagnostic" in sys.argv:
        sys.exit(afficher_diagnostic())
    if "--verifier" in sys.argv:
        verifier()
        sys.exit(0)
    principal(fenetre="--sans-fenetre" not in sys.argv)
