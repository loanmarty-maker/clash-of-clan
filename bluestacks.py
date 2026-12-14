#!/usr/bin/env python3
"""
BlueStacks 5 : où il est installé, ses instances (écran, DPI, port adb) et le réglage d'une instance pour le bot.

Lit le registre (HKLM\\SOFTWARE\\BlueStacks_nxt : InstallDir, UserDefinedDir) et QUELQUES clés de bluestacks.conf :
bst.instance.<nom>.fb_width / fb_height / dpi / adb_port / status.adb_port et bst.enable_adb_access.
Ce fichier contient aussi des jetons de connexion et l'adresse du compte Google : on ne lit, ne renvoie et n'écrit
dans le journal que les clés ci-dessus. Les programmes (HD-Adb.exe, HD-Player.exe) viennent du registre, jamais
de bluestacks.conf (modifiable par tous les comptes Windows).

    python bluestacks.py              ce que le bot trouve : installation, instances, appareil choisi
    python bluestacks.py --verifier   contrôles (exemple de bluestacks.conf, puis le vrai, en lecture seule)
"""
import datetime, os, re, shutil, socket, subprocess, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
SANS_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)          # l'interface (pythonw) n'a pas de console
LARGEUR, HAUTEUR, DPI = 1600, 900, 240                             # l'écran sur lequel le bot est calé
PORT_VERROU = 47231                                                # = coc_bot.PORT_VERROU : bot ou capture en marche
NOM_OK = re.compile(r"[A-Za-z0-9_]{1,40}")                          # nom d'instance (Pie64, Pie64_1, Rvc64…)
_CLE = re.compile(r'\s*bst\.instance\.([A-Za-z0-9_]{1,40})\.(fb_width|fb_height|dpi|adb_port|status\.adb_port)'
                  r'\s*=\s*"?(\d{1,6})"?\s*')
_ADB_GLOBAL = re.compile(r'\s*bst\.enable_adb_access\s*=\s*"?(\d)"?\s*')
_LIGNE = re.compile(r'\s*([^=\s]+)\s*=\s*"?(.*?)"?\s*')


def _installation():
    """(dossier de BlueStacks, HD-Adb.exe, bluestacks.conf), None pour ce qui manque. Registre d'abord
    (vue 64 bits même avec un Python 32 bits), sinon les dossiers par défaut."""
    dossier = donnees = None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\BlueStacks_nxt", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            def valeur(nom):
                try:
                    v = winreg.QueryValueEx(k, nom)[0]
                except OSError:
                    return None
                return os.path.normpath(v) if isinstance(v, str) and v.strip() else None
            dossier, donnees = valeur("InstallDir"), valeur("UserDefinedDir")
    except (ImportError, OSError):
        pass
    dossier = dossier or os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "BlueStacks_nxt")
    donnees = donnees or os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "BlueStacks_nxt")
    if not os.path.isfile(os.path.join(dossier, "HD-Player.exe")):
        dossier = None
    adb = os.path.join(dossier, "HD-Adb.exe") if dossier else None
    conf = os.path.join(donnees, "bluestacks.conf")
    return dossier, (adb if adb and os.path.isfile(adb) else None), (conf if os.path.isfile(conf) else None)


def lire_conf(chemin):
    """(instances, adb_global) d'un bluestacks.conf ; ([], False) s'il est illisible.
    instances : [{"nom", "port", "largeur", "hauteur", "dpi", "adb_actif"}] dans l'ordre du fichier.
    port : status.adb_port (le port du moment) sinon adb_port. adb_actif : ADB activé dans les paramètres de
    BlueStacks, réglage commun à toutes les instances."""
    try:
        with open(chemin, "rb") as f:
            texte = f.read().decode("utf-8", "replace")
    except OSError:
        return [], False
    vus, adb_global = {}, False
    for ligne in texte.lstrip("\ufeff").splitlines():
        if m := _CLE.fullmatch(ligne):
            vus.setdefault(m[1], {})[m[2]] = int(m[3])
        elif m := _ADB_GLOBAL.fullmatch(ligne):
            adb_global = m[1] == "1"
    return [{"nom": nom, "port": c.get("status.adb_port") or c.get("adb_port") or None,
             "largeur": c.get("fb_width"), "hauteur": c.get("fb_height"), "dpi": c.get("dpi"),
             "adb_actif": adb_global} for nom, c in vus.items()], adb_global


def _port_ouvert(port):
    """Une instance allumée avec ADB répond sur 127.0.0.1:<port> (simple connexion, rien n'est envoyé)."""
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.3).close()
        return True
    except OSError:
        return False


def trouver():
    """{"installe", "dossier", "adb", "conf", "instances"} ; chaque instance a en plus « en_marche » (son port
    adb répond maintenant). Ne lève pas : BlueStacks absent -> installe False et listes vides."""
    dossier, adb, conf = _installation()
    instances = lire_conf(conf)[0] if conf else []
    for i in instances:
        i["en_marche"] = bool(i["port"]) and _port_ouvert(i["port"])
    return {"installe": bool(dossier), "dossier": dossier, "adb": adb, "conf": conf, "instances": instances}


def adb_exe():
    """Le même adb pour tout le bot (deux adb de versions différentes se coupent le serveur l'un l'autre) :
    variable ADB, sinon HD-Adb.exe de BlueStacks, sinon platform-tools/ du bot, sinon adb du PATH ; None si aucun."""
    nom = "adb.exe" if os.name == "nt" else "adb"
    for p in (os.environ.get("ADB"), _installation()[1], os.path.join(ICI, "platform-tools", nom), shutil.which("adb")):
        if p and os.path.isfile(p):
            return os.path.abspath(p)
    return None


def choisir_appareil(instance=""):
    """(adb, numéro de série adb) pour le bot quand ni --appareil ni ADB_SERIAL ne sont donnés.
    instance : nom choisi dans l'interface ; "" ou inconnue = automatique : une instance allumée, en 1600x900 de
    préférence, sinon la première du fichier. Le port est relu à chaque appel (il peut changer au redémarrage de
    BlueStacks). Sans BlueStacks : 127.0.0.1:5555 (port par défaut). adb vaut None s'il est introuvable."""
    liste = [i for i in trouver()["instances"] if i["port"]]
    choisie = next((i for i in liste if i["nom"] == instance), None) if instance else None
    if not choisie:
        choisie = min(liste, key=lambda i: (not i["en_marche"], (i["largeur"], i["hauteur"]) != (LARGEUR, HAUTEUR)),
                      default=None)                                # min garde le premier à égalité
    return adb_exe(), f"127.0.0.1:{choisie['port'] if choisie else 5555}"


def bluestacks_ouvert():
    """BlueStacks est-il ouvert (une instance ou le gestionnaire d'instances) ? Dans le doute : oui."""
    if os.name != "nt":
        return False
    tasklist = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tasklist.exe")
    try:
        r = subprocess.run([tasklist, "/FO", "CSV", "/NH"], capture_output=True, timeout=15,
                           creationflags=SANS_CONSOLE)
    except (OSError, subprocess.TimeoutExpired):
        return True
    sortie = r.stdout.lower()
    return r.returncode != 0 or any(n in sortie for n in (b'"hd-player.exe"', b'"hd-multiinstancemanager.exe"'))


def _occupe():
    """Raison de ne pas toucher à bluestacks.conf maintenant, None si on peut (BlueStacks récrit ce fichier en se
    fermant : un changement fait pendant qu'il tourne serait perdu)."""
    if bluestacks_ouvert():
        return ("BlueStacks est ouvert : ferme-le complètement (fenêtres d'Android et gestionnaire d'instances), "
                "puis réessaie. Rien n'a été modifié.")
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", PORT_VERROU))                       # libéré aussitôt (comme interface.py)
    except OSError:
        return "Le bot ou la récupération des images tourne : arrête-le d'abord. Rien n'a été modifié."
    finally:
        s.close()
    return None


def regler_instance(nom, conf=None):
    """Règle l'instance « nom » pour le bot : écran 1600x900, DPI 240, ADB activé (réglage commun à toutes les
    instances). Seulement BlueStacks fermé et le bot arrêté ; copie datée de l'ancien fichier à côté de lui
    (jamais dans le dossier du bot : il contient des jetons). (réussi, message) ; ne lève jamais.
    conf : autre fichier que le vrai bluestacks.conf (contrôles)."""
    try:
        conf = conf or _installation()[2]
        if not conf:
            return False, "BlueStacks 5 introuvable : installe-le et ouvre-le une fois, puis réessaie."
        if not (isinstance(nom, str) and NOM_OK.fullmatch(nom)) or nom not in [i["nom"] for i in lire_conf(conf)[0]]:
            return False, "Instance inconnue : choisis-la dans la liste. Rien n'a été modifié."
        pourquoi = _occupe()
        if pourquoi:
            return False, pourquoi
        with open(conf, "rb") as f:
            texte = f.read().decode("utf-8", "surrogateescape")    # octets inconnus rendus tels quels
        fin = "\r\n" if "\r\n" in texte else "\n"
        voulu = {f"bst.instance.{nom}.fb_width": str(LARGEUR), f"bst.instance.{nom}.fb_height": str(HAUTEUR),
                 f"bst.instance.{nom}.dpi": str(DPI), "bst.enable_adb_access": "1",
                 f"bst.instance.{nom}.custom_resolution_selected": "0"}    # 1600x900 est une taille prévue
        facultatif = {f"bst.instance.{nom}.custom_resolution_selected"}   # pas ajouté s'il n'existe pas
        lignes, vus, change = texte.splitlines(keepends=True), set(), False
        for n, ligne in enumerate(lignes):
            corps = ligne.rstrip("\r\n")
            m = _LIGNE.fullmatch(corps)
            if m and m[1] in voulu:
                vus.add(m[1])
                if m[2] != voulu[m[1]]:
                    lignes[n] = f'{m[1]}="{voulu[m[1]]}"' + (ligne[len(corps):] or fin)
                    change = True
        manque = [k for k in voulu if k not in vus and k not in facultatif]
        if manque:
            if lignes and not lignes[-1].endswith(("\n", "\r")):
                lignes[-1] += fin
            lignes += [f'{k}="{voulu[k]}"{fin}' for k in manque]
            change = True
        if not change:
            return True, f"L'instance « {nom} » est déjà réglée : écran 1600 x 900, DPI 240, ADB activé."
        sauvegarde = f"{conf}.bot_{datetime.datetime.now():%Y%m%d_%H%M%S}.bak"
        shutil.copy2(conf, sauvegarde)
        tmp = conf + ".bot_tmp"
        with open(tmp, "wb") as f:
            f.write("".join(lignes).encode("utf-8", "surrogateescape"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, conf)
        return True, (f"Instance « {nom} » réglée : écran 1600 x 900, DPI 240, ADB activé (ADB vaut pour toutes les "
                      f"instances). Ancien réglage gardé dans {os.path.basename(sauvegarde)}, à côté de "
                      "bluestacks.conf. Tu peux rouvrir BlueStacks.")
    except Exception as e:                                       # disque, droits… : jamais d'exception
        return False, f"Réglage impossible ({e.__class__.__name__}). Rien n'a été modifié."


def conforme(i):
    """L'instance est-elle prête pour le bot (écran, DPI, ADB) ?"""
    return (i["largeur"], i["hauteur"], i["dpi"]) == (LARGEUR, HAUTEUR, DPI) and i["adb_actif"]


def resume():
    """Lignes lisibles (python bluestacks.py, INSTALLER.bat) ; jamais de valeur secrète du fichier."""
    t = trouver()
    if not t["installe"]:
        return ["BlueStacks 5 : introuvable sur ce PC (installe-le, puis ouvre-le une fois)."]
    lignes = [f"BlueStacks 5 : {t['dossier']}", f"adb : {adb_exe() or 'introuvable'}"]
    if not t["instances"]:
        lignes.append("Aucune instance trouvée dans bluestacks.conf (ouvre BlueStacks une fois).")
    for i in t["instances"]:
        lignes.append(f"  - {i['nom']} : écran {i['largeur']} x {i['hauteur']}, DPI {i['dpi']}, "
                      f"ADB {'activé' if i['adb_actif'] else 'désactivé'}, port {i['port'] or '?'}, "
                      f"{'allumée' if i['en_marche'] else 'éteinte'}"
                      + ("" if conforme(i) else "  -> à régler (Aide > BlueStacks et installation > Régler)"))
    lignes.append(f"Appareil choisi par le bot (automatique) : {choisir_appareil()[1]}")
    return lignes


def verifier():
    """Contrôles sans rien changer à BlueStacks : un faux bluestacks.conf dans un dossier temporaire, puis le
    vrai, en lecture seule."""
    exemple = ('bst.enable_adb_access="1"\r\n'
               'bst.refresh_token="JETON_SECRET"\r\n'
               'bst.instance.Pie64.adb_port="5555"\r\n'
               'bst.instance.Pie64.status.adb_port="5555"\r\n'
               'bst.instance.Pie64.fb_width="1600"\r\n'
               'bst.instance.Pie64.fb_height="900"\r\n'
               'bst.instance.Pie64.dpi="240"\r\n'
               'bst.instance.Pie64.google_account_logins="moi@exemple.fr"\r\n'
               'bst.instance.Pie64_1.adb_port=5565\r\n'                      # sans guillemets
               'bst.instance.Pie64_1.status.adb_port="5575"\r\n'             # port du moment : prioritaire
               'bst.instance.Pie64_1.fb_width="1920"\r\n'
               'bst.instance.Pie64_1.fb_height="1080"\r\n'
               'bst.instance.Pie64_1.dpi="320"\r\n'
               'bst.instance.Pie64_1.custom_resolution_selected="1"\r\n'
               'bst.instance.Pie64_1.enable_root_access="0"')                # pas de fin de ligne à la fin
    g, dossier = globals(), tempfile.mkdtemp(prefix="bot_bluestacks_")
    origines = {n: g[n] for n in ("_installation", "_port_ouvert", "_occupe")}
    adb_avant = os.environ.pop("ADB", None)
    try:
        conf = os.path.join(dossier, "bluestacks.conf")
        with open(conf, "wb") as f:
            f.write(exemple.encode())
        inst, adb_global = lire_conf(conf)
        assert adb_global and [i["nom"] for i in inst] == ["Pie64", "Pie64_1"], inst
        assert [i["port"] for i in inst] == [5555, 5575]
        assert (inst[1]["largeur"], inst[1]["hauteur"], inst[1]["dpi"]) == (1920, 1080, 320)
        assert conforme(inst[0]) and not conforme(inst[1])
        assert "moi@" not in repr(inst) and "JETON" not in repr(inst)
        assert lire_conf(os.path.join(dossier, "absent.conf")) == ([], False)

        # choix automatique : l'instance allumée d'abord, puis 1600x900, puis l'ordre du fichier
        g["_installation"] = lambda: (dossier, None, conf)
        g["_port_ouvert"] = lambda port: port == 5575
        assert choisir_appareil()[1] == "127.0.0.1:5575"
        assert choisir_appareil("Pie64")[1] == "127.0.0.1:5555"
        assert choisir_appareil("Inconnue")[1] == "127.0.0.1:5575"
        g["_port_ouvert"] = lambda port: False
        assert choisir_appareil()[1] == "127.0.0.1:5555"
        t = trouver()
        assert t["installe"] and t["conf"] == conf and not any(i["en_marche"] for i in t["instances"])
        g["_installation"] = lambda: (None, None, None)
        assert choisir_appareil() == (adb_exe(), "127.0.0.1:5555")
        os.environ["ADB"] = conf                                     # variable ADB : prioritaire si le fichier existe
        assert adb_exe() == os.path.abspath(conf)
        del os.environ["ADB"]

        # réglage : refusé si BlueStacks tourne, nom contrôlé, seules les clés voulues changent
        g["_occupe"] = lambda: "BlueStacks est ouvert"
        assert regler_instance("Pie64_1", conf) == (False, "BlueStacks est ouvert")
        g["_occupe"] = lambda: None
        assert not regler_instance('Pie64_1"\nbst.instance.Pie64_1.enable_root_access="1', conf)[0]
        assert not regler_instance("Inconnue", conf)[0] and not regler_instance(None, conf)[0]
        with open(conf, "rb") as f:
            assert f.read() == exemple.encode(), "fichier changé alors que le réglage est refusé"
        ok, texte = regler_instance("Pie64_1", conf)
        assert ok and "réglée" in texte, texte
        with open(conf, "rb") as f:
            apres = f.read().decode()
        attendu = (exemple.replace('Pie64_1.fb_width="1920"', 'Pie64_1.fb_width="1600"')
                   .replace('Pie64_1.fb_height="1080"', 'Pie64_1.fb_height="900"')
                   .replace('Pie64_1.dpi="320"', 'Pie64_1.dpi="240"')
                   .replace('custom_resolution_selected="1"', 'custom_resolution_selected="0"'))
        assert apres == attendu, apres
        sauvegardes = [f for f in os.listdir(dossier) if f.endswith(".bak")]
        assert len(sauvegardes) == 1 and not any(f.endswith(".bot_tmp") for f in os.listdir(dossier))
        with open(os.path.join(dossier, sauvegardes[0]), "rb") as f:
            assert f.read() == exemple.encode()
        ok, texte = regler_instance("Pie64_1", conf)                 # 2e fois : rien à écrire, pas de copie
        assert ok and "déjà" in texte and len([f for f in os.listdir(dossier) if f.endswith(".bak")]) == 1

        # ADB désactivé, fichier en LF, clés absentes : ajoutées à la fin, fins de ligne gardées
        lf = os.path.join(dossier, "lf.conf")
        with open(lf, "wb") as f:
            f.write(b'bst.enable_adb_access="0"\nbst.instance.Rvc64.adb_port="5585"\nbst.instance.Rvc64.dpi="160"\n')
        assert regler_instance("Rvc64", lf)[0]
        with open(lf, "rb") as f:
            assert f.read() == (b'bst.enable_adb_access="1"\nbst.instance.Rvc64.adb_port="5585"\n'
                                b'bst.instance.Rvc64.dpi="240"\nbst.instance.Rvc64.fb_width="1600"\n'
                                b'bst.instance.Rvc64.fb_height="900"\n')
    finally:
        g.update(origines)
        if adb_avant is not None:
            os.environ["ADB"] = adb_avant
        shutil.rmtree(dossier, ignore_errors=True)

    # le vrai BlueStacks de ce PC, en lecture seule
    t = trouver()
    assert set(t) == {"installe", "dossier", "adb", "conf", "instances"}
    for i in t["instances"]:
        assert set(i) == {"nom", "port", "largeur", "hauteur", "dpi", "adb_actif", "en_marche"}, i
        assert NOM_OK.fullmatch(i["nom"]) and (i["port"] is None or isinstance(i["port"], int))
    adb, serie = choisir_appareil()
    assert re.fullmatch(r"127\.0\.0\.1:\d{2,5}", serie) and (adb is None or os.path.isfile(adb))
    assert isinstance(bluestacks_ouvert(), bool)
    print("\n".join(resume()))
    print("bluestacks : contrôles OK")


if __name__ == "__main__":
    if "--verifier" in sys.argv:
        verifier()
        sys.exit(0)
    print("\n".join(resume()))
    sys.exit(0 if trouver()["installe"] else 1)
