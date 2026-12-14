#!/usr/bin/env python3
"""
Superviseur du bot Clash of Clans (lancé par LANCER_BOT.bat).

1. Demande une limite : une durée (« 2h », « 1h30 », « 90min ») ou un nombre d'attaques (« 40 »).
   30 s pour répondre ; Entrée seule ou rien = pas de limite (toute la nuit, jusqu'à Ctrl+C).
2. Lance coc_bot.py et le relance tout seul s'il s'arrête de lui-même (blocage, jeu qui ne revient pas,
   erreur imprévue) : courte attente, le jeu est fermé et relancé, et la limite continue de compter
   depuis le début de la session. Garde-fou : 5 relances en 10 min -> arrêt définitif.
3. Pas de relance non plus : gemmes en baisse (code 4, arrêt de sécurité), compte joué sur un autre appareil
   (code 6), installation ou réglage à corriger (code 7 : écran, DPI, langue, Tesseract…), options invalides (64).
4. Pendant la session, Windows ne se met pas en veille et l'écran reste allumé (comme un lecteur
   vidéo) ; tout redevient normal dès que le superviseur se ferme.

Utilisation :  LANCER_BOT.bat                 (pose la question)
               LANCER_BOT.bat --duree 2h      (pas de question)
               LANCER_BOT.bat --attaques 40   (pas de question)
               LANCER_BOT.bat --sans-limite   (pas de question)
Les autres options sont passées au bot (ex. --seuil 2500000 --reserve-or 2000000).
"""
import datetime, json, os, re, subprocess, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
RAPPORTS = os.path.join(ICI, "rapports")
ATTENTE_REPONSE = 30          # s pour répondre à la question de départ
RELANCES_MAX, FENETRE_RELANCES = 5, 600     # 5 relances en 10 min au plus
ATTENTE_RELANCE = 10          # s avant de relancer le bot
_JOURNAL = None


def log(texte):
    ligne = f"{datetime.datetime.now():%H:%M:%S} [superviseur] {texte}"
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


def lire_limite(texte):
    """« 2h », « 1h30 », « 90min », « 90 m », « 1.5h » -> (secondes, None) ; « 40 » -> (None, 40 attaques) ;
    « » -> (None, None) ; illisible -> ValueError."""
    t = texte.strip().lower().replace(" ", "").replace(",", ".")
    if not t:
        return None, None
    if t.isdigit():
        return None, int(t)
    m = re.fullmatch(r"(\d+(?:\.\d+)?)h(?:(\d+)(?:min|mn|m)?)?", t)
    if m:
        return float(m.group(1)) * 3600 + int(m.group(2) or 0) * 60, None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(?:min|mn|m)", t)
    if m:
        return float(m.group(1)) * 60, None
    raise ValueError(texte)


def demander(question, delai):
    """Ligne tapée au clavier, ou "" si rien dans le délai (Windows : msvcrt ; sinon input)."""
    print(question, end="", flush=True)
    try:
        import msvcrt
    except ImportError:
        return input()
    fin, texte = time.time() + delai, ""
    while time.time() < fin:
        if msvcrt.kbhit():
            c = msvcrt.getwch()
            if c in "\r\n":
                print(flush=True)
                return texte
            if c == "\x03":
                raise KeyboardInterrupt
            if c == "\b":
                if texte:
                    texte = texte[:-1]
                    print("\b \b", end="", flush=True)
                continue
            texte += c
            print(c, end="", flush=True)
            fin = max(fin, time.time() + 10)          # on laisse finir de taper
        else:
            time.sleep(0.05)
    print("  (pas de réponse)", flush=True)
    return texte


def pas_de_veille():
    """Windows ne se met pas en veille et garde l'écran allumé tant que ce processus vit (BlueStacks
    s'arrêterait avec le PC). Rien n'est changé dans les réglages : tout revient à la fermeture."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001 | 0x00000002)
    except Exception:
        pass


def option(args, nom):
    """Valeur de « nom valeur » ou « nom=valeur » retirée de args ; None si absente ; ValueError si sans valeur."""
    for i, a in enumerate(args):
        if a == nom:
            if i + 1 >= len(args):
                raise ValueError(f"{nom} sans valeur")
            v = args[i + 1]
            del args[i:i + 2]
            return v
        if a.startswith(nom + "="):
            del args[i]
            return a[len(nom) + 1:]
    return None


def attaques_faites(etat):
    try:
        with open(etat, encoding="utf-8") as f:
            return int(json.load(f).get("attaques", 0))
    except (OSError, ValueError):
        return 0


def main():
    global _JOURNAL
    for flux in (sys.stdout, sys.stderr):                    # console en cp1252 / cp850 : jamais d'UnicodeEncodeError
        if flux is not None and hasattr(flux, "reconfigure"):
            flux.reconfigure(errors="replace")
    args = sys.argv[1:]
    os.makedirs(RAPPORTS, exist_ok=True)
    debut = time.time()
    horodatage = f"{datetime.datetime.now():%Y-%m-%d_%H-%M-%S}"
    _JOURNAL = os.path.join(RAPPORTS, f"superviseur_{horodatage}.txt")
    etat = os.path.join(RAPPORTS, f"etat_session_{horodatage}.json")

    for f in ("PAUSE", "STOP"):                    # restés d'une session d'avant : pause ou arrêt au 1er tour
        try:
            os.remove(os.path.join(RAPPORTS, f))
        except OSError:
            pass
    try:
        duree, attaques = option(args, "--duree"), option(args, "--attaques")
        if duree is not None:
            duree = lire_limite(duree + "min" if duree.strip().isdigit() else duree)[0]   # « 40 » : 40 min
            if not duree:
                raise ValueError("--duree vide")
        if attaques is not None:
            attaques = int(attaques)
    except ValueError as e:
        print(f"Option invalide ({e}) : exemples --duree 2h, --duree 90min, --attaques 40")
        return 64
    sans_limite = "--sans-limite" in args
    if sans_limite:
        args.remove("--sans-limite")
    if duree is None and attaques is None and not sans_limite:
        print("Bot Clash of Clans - Ctrl+C pour arrêter")
        for _ in range(3):
            try:
                duree, attaques = lire_limite(demander(
                    f"Durée (ex. 2h, 90min) ou nombre d'attaques (ex. 40) ? Entrée = sans limite "
                    f"[{ATTENTE_REPONSE} s] : ", ATTENTE_REPONSE))
                break
            except ValueError as e:
                print(f"  « {e} » : pas compris (exemples : 2h, 1h30, 90min, 40)")
    fin = debut + duree if duree else None
    limite = []
    if duree:
        limite.append(f"{duree / 60:.0f} min (fin à {datetime.datetime.fromtimestamp(fin):%H:%M})")
    if attaques:
        limite.append(f"{attaques} attaques")
    log(f"session lancée, limite : {', '.join(limite) or 'aucune'} — journal du bot dans rapports/session_*.txt")
    pas_de_veille()

    relances, relancer_jeu, code = [], False, None
    try:
        while True:
            cmd = [sys.executable, os.path.join(ICI, "coc_bot.py"), "--etat", etat] + args
            if fin:
                cmd += ["--fin", str(fin)]
            if attaques:
                cmd += ["--attaques", str(attaques)]
            if relancer_jeu:
                cmd.append("--relancer-jeu")
            p = subprocess.Popen(cmd, cwd=ICI)
            try:
                code = p.wait()
            except KeyboardInterrupt:
                try:
                    p.wait(timeout=20)        # le bot reçoit aussi le Ctrl+C et fait son bilan
                except (subprocess.TimeoutExpired, KeyboardInterrupt):
                    p.kill()
                raise
            fait = attaques_faites(etat)
            reste = f"{(time.time() - debut) / 60:.0f} min de session, {fait} attaques"
            if code == 0:
                quoi = "arrêt demandé" if os.path.exists(os.path.join(RAPPORTS, "STOP")) else "limite atteinte"
                log(f"{quoi} : fin de la session ({reste})")
                break
            if code == 4:
                log(f"!!! arrêt de sécurité (gemmes en baisse) : pas de relance ({reste})")
                break
            if code == 6:
                log(f"compte joué sur un autre appareil (4 fois en 2 h) : pas de relance ({reste})")
                break
            if code == 7:
                log(f"installation ou réglage à corriger (voir le journal du bot) : pas de relance ({reste})")
                break
            if code == 64:
                log("options invalides (voir le journal du bot) : pas de relance")
                break
            if code == 5:
                log("un autre bot tourne déjà (autre fenêtre LANCER_BOT ?) : celui-ci s'arrête")
                break
            if code == 130:
                log(f"arrêt demandé (Ctrl+C) ({reste})")
                break
            if (fin and time.time() >= fin) or (attaques and fait >= attaques):
                log(f"limite atteinte : pas de relance ({reste})")
                break
            maintenant = time.time()
            relances = [t for t in relances if maintenant - t < FENETRE_RELANCES] + [maintenant]
            if len(relances) > RELANCES_MAX:
                log(f"! {RELANCES_MAX} relances en {FENETRE_RELANCES // 60} min : arrêt définitif ({reste})")
                break
            raison = {2: "le bot s'est arrêté (blocage ou jeu qui ne revient pas)",
                      3: "BlueStacks injoignable"}.get(code, f"le bot a quitté sur une erreur (code {code})")
            log(f"{raison} -> relance dans {ATTENTE_RELANCE} s, jeu relancé (relance "
                f"{len(relances)}/{RELANCES_MAX} sur {FENETRE_RELANCES // 60} min ; {reste})")
            time.sleep(ATTENTE_RELANCE if code != 3 else 30)
            relancer_jeu = code != 3
    except KeyboardInterrupt:
        log("arrêt demandé (Ctrl+C)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
