#!/usr/bin/env python3
"""
Construit la version à vendre : versions/BotCoC_<date>.zip, avec SEULEMENT ce dont l'acheteur a besoin.

Liste blanche (INCLURE) : rien d'autre ne part. Jamais : réglages et profils de l'interface, village.json, rapports,
captures, a_verifier, ressources_jeu (polices et images prises dans le jeu du joueur), outils/ (captures de test),
__pycache__, versions/, .impeccable/, platform-tools/ (adb de Google : redistribution interdite).
Refuse aussi de construire si un fichier contient le tag joueur de village.json, un tag joueur, le nom d'utilisateur
Windows de ce PC, ou si un .bat n'est pas en ASCII + CRLF (cmd.exe casse les étiquettes en LF).

Le zip contient un dossier BotCoC/ avec VERSION.txt (numéro de version) et SHA256SUMS.txt (empreinte de chaque
fichier). L'empreinte du zip lui-même est affichée : publie-la sur le Discord pour que les acheteurs repèrent une
copie modifiée.

    python outils/construire_version.py                 construit versions/BotCoC_<date>.zip
    python outils/construire_version.py --verifier      contrôles des règles + relecture du dernier zip de versions/
    python outils/construire_version.py --verifier Z    idem sur le zip Z
"""
import datetime, glob, hashlib, io, os, re, sys, zipfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSIONS = os.path.join(RACINE, "versions")
DOSSIER_ZIP = "BotCoC"

INCLURE = ["coc_bot.py", "forge.py", "superviseur.py", "interface.py", "bluestacks.py", "ressources_jeu.py", "images_jeu.py",
           "analyse.py", "compos.py", "INSTALLER.bat", "INTERFACE.bat", "LANCER_BOT.bat", "GUIDE_INSTALLATION.md",
           "contact.json", "interface_web/*.html", "interface_web/*.css", "interface_web/*.js",
           "interface_web/img/*.svg", "interface_web/img/*.png", "donnees/compos.json", "donnees/evenement_forge.json",
           "donnees/jeu/*.csv",
           "donnees/jeu/*.json", "modeles/*.png", "modeles/chiffres/*.png"]
OBLIGATOIRES = {"coc_bot.py", "forge.py", "superviseur.py", "interface.py", "bluestacks.py", "ressources_jeu.py", "images_jeu.py",
                "analyse.py", "compos.py", "INSTALLER.bat", "INTERFACE.bat", "LANCER_BOT.bat", "GUIDE_INSTALLATION.md",
                "contact.json", "interface_web/index.html", "donnees/compos.json",
                "donnees/evenement_forge.json"}
# deuxième barrière, au cas où la liste blanche s'élargirait un jour
INTERDIT = re.compile(r"(^|/)(ressources_jeu|rapports|captures|a_verifier|captures_test|outils|__pycache__|versions"
                      r"|\.impeccable|platform-tools)/|(^|/)(village[^/]*\.json|interface_(reglages|profils)\.json"
                      r"(\.tmp)?|bluestacks\.conf[^/]*)$|\.(ttf|otf|bak|tmp|pyc|log)$", re.I)
TEXTE = (".py", ".bat", ".md", ".json", ".html", ".css", ".js", ".svg", ".csv", ".txt")
# tag joueur : # + 8-9 caractères de l'alphabet des tags, avec au moins une lettre (pas une couleur CSS)
TAG = re.compile(r"#(?=[0289]*[PYLQGRJCUV])[0289PYLQGRJCUV]{8,9}(?![0-9A-Z])")
# fichiers tirés du jeu, nécessaires au bot : Supercell, à assumer en connaissance de cause (voir README)
TIRES_DU_JEU = re.compile(r"^(modeles|donnees/jeu)/")
NOTICE = ("Bot non officiel, non affilié à Supercell. L'utilisation d'un bot est contraire aux conditions "
          "d'utilisation de Supercell : risque de bannissement du compte.")


def fichiers():
    """Chemins relatifs (avec /) de la liste blanche, triés, sans doublon."""
    vus = set()
    for motif in INCLURE:
        for p in glob.glob(os.path.join(RACINE, motif)):
            if os.path.isfile(p):
                vus.add(os.path.relpath(p, RACINE).replace(os.sep, "/"))
    return sorted(vus)


def secrets_locaux():
    """Textes qui ne doivent jamais partir : tag du village de ce PC, nom d'utilisateur Windows."""
    mots = []
    try:
        import json
        with open(os.path.join(RACINE, "donnees", "village.json"), encoding="utf-8") as f:
            tag = json.load(f).get("tag")
        if isinstance(tag, str) and len(tag) > 3:
            mots.append(tag)
    except (OSError, ValueError, AttributeError):
        pass
    nom = os.environ.get("USERNAME") or os.path.basename(os.path.expanduser("~"))
    if len(nom) >= 3:
        mots.append(nom)
    return mots


def controler(contenus, secrets):
    """(erreurs, avertissements) pour {chemin relatif: octets}. Erreur = construction refusée."""
    erreurs, avert = [], []
    for nom in sorted(OBLIGATOIRES - set(contenus)):
        erreurs.append(f"{nom} : obligatoire, absent")
    motifs = [re.compile(r"(?<![A-Za-z0-9])" + re.escape(s) + r"(?![A-Za-z0-9])", re.I) for s in secrets]
    kelvin, tires = [], 0
    for nom, octets in contenus.items():
        if INTERDIT.search(nom):
            erreurs.append(f"{nom} : fichier interdit dans une version")
        if TIRES_DU_JEU.match(nom):
            tires += 1
        if not nom.lower().endswith(TEXTE):
            continue
        texte = octets.decode("utf-8", "replace")
        if nom.endswith(".bat"):
            if not octets.isascii():
                erreurs.append(f"{nom} : caractères non ASCII (cmd.exe les affiche mal)")
            if octets.replace(b"\r\n", b"").count(b"\n"):
                erreurs.append(f"{nom} : fins de ligne LF (il faut CRLF, sinon les « goto » cassent)")
        for s, m in zip(secrets, motifs):
            for n, ligne in enumerate(texte.splitlines(), 1):
                if m.search(ligne):
                    erreurs.append(f"{nom}:{n} : donnée personnelle ({s!r})")
        if not nom.startswith("donnees/jeu/"):                 # tables du jeu : pas de tag joueur, faux positifs
            for n, ligne in enumerate(texte.splitlines(), 1):
                if TAG.search(ligne):
                    erreurs.append(f"{nom}:{n} : ressemble à un tag joueur ({TAG.search(ligne)[0]})")
        kelvin += [f"{nom}:{n}" for n, l in enumerate(texte.splitlines(), 1) if "kelvin" in l.lower()]
    if kelvin:
        avert.append(f"prénom « Kelvin » dans {len(kelvin)} ligne(s) : {', '.join(kelvin[:8])}"
                     + (" …" if len(kelvin) > 8 else "") + " (à reformuler en « tu »)")
    if tires:
        avert.append(f"{tires} fichiers tirés du jeu (modeles/, donnees/jeu/) : nécessaires au bot, mais ce sont "
                     "des fichiers de Supercell (voir README, « Livraison »)")
    try:
        import json
        if "contact.json" in contenus and not any(json.loads(contenus["contact.json"]).values()):
            avert.append("contact.json est vide : la page Contact de l'interface sera vide")
    except ValueError:
        erreurs.append("contact.json : JSON invalide")
    return erreurs, avert


def construire():
    noms = fichiers()
    contenus = {}
    for nom in noms:
        with open(os.path.join(RACINE, nom), "rb") as f:
            contenus[nom] = f.read()
    erreurs, avert = controler(contenus, secrets_locaux())
    for nom in noms:
        print(f"  + {nom}  ({len(contenus[nom]):,} o)".replace(",", " "))
    for a in avert:
        print("ATTENTION :", a)
    if erreurs:
        print("\nVersion REFUSÉE, à corriger d'abord :")
        print("\n".join("  - " + e for e in erreurs))
        return 1
    maintenant = datetime.datetime.now()
    version = f"{maintenant:%Y.%m.%d.%H%M}"
    contenus["VERSION.txt"] = (f"BotCoC version {version}\r\nConstruite le {maintenant:%d/%m/%Y à %H:%M}\r\n"
                               f"\r\n{NOTICE}\r\n").encode("utf-8")
    contenus["SHA256SUMS.txt"] = "".join(f"{hashlib.sha256(contenus[n]).hexdigest()}  {n}\n"
                                         for n in sorted(contenus)).encode()
    os.makedirs(VERSIONS, exist_ok=True)
    chemin = os.path.join(VERSIONS, f"BotCoC_{maintenant:%Y-%m-%d_%H%M}.zip")
    tmp = chemin + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for nom in sorted(contenus):
            z.writestr(f"{DOSSIER_ZIP}/{nom}", contenus[nom])
    os.replace(tmp, chemin)
    with open(chemin, "rb") as f:
        empreinte = hashlib.sha256(f.read()).hexdigest()
    print(f"\nVersion {version} : {len(contenus)} fichiers -> {chemin}")
    print(f"SHA-256 du zip (à publier sur le Discord) : {empreinte}")
    return 0


def relire(chemin):
    """Liste le zip et vérifie : un seul dossier BotCoC/, rien d'interdit, empreintes justes, mêmes règles."""
    with zipfile.ZipFile(chemin) as z:
        noms = z.namelist()
        for info in z.infolist():
            print(f"  {info.file_size:>10,}  {info.filename}".replace(",", " "))
        assert all(n.startswith(DOSSIER_ZIP + "/") and ".." not in n for n in noms), "chemin hors de BotCoC/"
        contenus = {n[len(DOSSIER_ZIP) + 1:]: z.read(n) for n in noms if not n.endswith("/")}
    sommes = contenus.pop("SHA256SUMS.txt").decode().splitlines()
    assert "VERSION.txt" in contenus, "VERSION.txt absent"
    attendu = {l.split("  ", 1)[1]: l.split("  ", 1)[0] for l in sommes}
    assert set(attendu) == set(contenus), "SHA256SUMS.txt ne liste pas exactement les fichiers du zip"
    for nom, h in attendu.items():
        assert hashlib.sha256(contenus[nom]).hexdigest() == h, f"{nom} : empreinte fausse"
    erreurs, avert = controler(contenus, secrets_locaux())
    for a in avert:
        print("ATTENTION :", a)
    assert not erreurs, "\n".join(erreurs)
    print(f"{os.path.basename(chemin)} : {len(contenus) + 1} fichiers, exclusions et empreintes OK")


def verifier(chemin=None):
    for bon in ("coc_bot.py", "interface_web/index.html", "modeles/chiffres/0_a.png", "donnees/jeu/heroes.csv"):
        assert not INTERDIT.search(bon), bon
    for mauvais in ("rapports/session.txt", "captures/x.png", "a_verifier/y.png", "outils/captures_test/v.json",
                    "ressources_jeu/images/troupes/4000000.png", "donnees/village.json", "interface_reglages.json",
                    "interface_profils.json.tmp", "__pycache__/a.pyc", ".impeccable/hook.cache.json",
                    "platform-tools/adb.exe", "x/Supercell-Magic_5.ttf", "bluestacks.conf.bot_1.bak", "versions/a.zip"):
        assert INTERDIT.search(mauvais), mauvais
    for tag in ("#8C2J90PJG", "#PYLQGRJC"):
        assert TAG.search(f"joueur {tag}."), tag
    for couleur in ("#2b1d00", "#FFC61A", "#00000000", "#3b332e"):
        assert not TAG.search(couleur), couleur
    base = {n: b"x" for n in OBLIGATOIRES} | {"contact.json": b'{"discord": "moi"}',
                                              "INSTALLER.bat": b"@echo off\r\necho ok\r\n"}
    assert controler(base, ["#8C2J90PJG", "bob"]) == ([], [])
    erreurs, avert = controler(base | {"INTERFACE.bat": b"@echo off\necho \xc3\xa9\r\n",
                                       "coc_bot.py": b"# C:\\Users\\Bob\\x\n# #8C2J90PJG\n# Kelvin\n# bobine\n",
                                       "rapports/a.txt": b"", "contact.json": b'{"discord": ""}'},
                               ["#8C2J90PJG", "bob"])
    assert len(erreurs) == 6 and len(avert) == 2, (erreurs, avert)   # ASCII, LF, bob, tag (x2 règles), rapports
    print("règles de la version : OK")
    if not chemin:
        zips = sorted(glob.glob(os.path.join(VERSIONS, "BotCoC_*.zip")), key=os.path.getmtime)
        if not zips:
            print("aucune version dans versions/ : lance d'abord python outils/construire_version.py")
            return
        chemin = zips[-1]
    relire(chemin)


if __name__ == "__main__":
    if "--verifier" in sys.argv:
        reste = [a for a in sys.argv[1:] if a != "--verifier"]
        verifier(reste[0] if reste else None)
        sys.exit(0)
    sys.exit(construire())
