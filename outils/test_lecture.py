#!/usr/bin/env python3
"""Non-régression de la lecture (sans BlueStacks) : python outils/test_lecture.py
Valeurs relevées à l'œil sur les captures de outils/captures_test/."""
import contextlib, datetime, io, json, os, shutil, sys, tempfile, time, types

import cv2
import numpy as np

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
import coc_bot as c  # noqa: E402
import forge  # noqa: E402
import images_troupes as it  # noqa: E402
import superviseur as sup  # noqa: E402


def img(nom):
    return cv2.imread(os.path.join(ICI, "captures_test", nom))


@contextlib.contextmanager
def avec(**remplace):
    """Remplace des noms de coc_bot le temps d'un test (fonctions qui touchent BlueStacks, sommeil…), puis les remet."""
    avant = {k: getattr(c, k) for k in remplace}
    for k, v in remplace.items():
        setattr(c, k, v)
    try:
        yield
    finally:
        for k, v in avant.items():
            setattr(c, k, v)


SANS_SOMMEIL = types.SimpleNamespace(time=time.time, sleep=lambda s: None)
REGLAGES = ("MODE", "AMELIORATION", "FARMER", "ESSAI", "MURS", "MURS_MDO", "RECETTE", "SEUIL_BUTIN", "MIN_NOIR",
            "RECOLTE", "RESERVE_OR", "RESERVE_ELIXIR", "RESERVE_NOIR", "RECHERCHES_MAX", "MURS_PAR_PASSE", "DEBUG",
            "MIN_OR", "MIN_ELIXIR", "MURS_DES_OR", "MURS_DES_ELIXIR", "AMELIO_LABO", "AMELIO_ANIMAUX", "AMELIO_HEROS",
            "FORGE", "FORGE_COMMANDES", "EV")


def options(*args):
    """Options du bot -> (mode, amélioration, farmer, essai, combat permis, remparts, remarques) ; réglages remis."""
    avant = {k: getattr(c, k) for k in REGLAGES}
    try:
        with avec(MDO_ACTIF=True):                      # code de la base des ouvriers testé même désactivé
            notes = c.regler(c.analyseur().parse_args(list(args)))
        return c.MODE, c.AMELIORATION, c.FARMER, c.ESSAI, c.attaque_permise(), c.MURS, len(notes)
    finally:
        for k, v in avant.items():
            setattr(c, k, v)


def refus(*args):
    """Code de sortie de main() pour ces options (64 = refusées, rien n'est lancé)."""
    avant, sys.argv = sys.argv, ["coc_bot.py", *args]
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            return c.main()
    finally:
        sys.argv = avant


def recherche_sans_fin(demande):
    """rechercher() avec un butin toujours illisible : rentre au village (« Terminer ») sur STOP ou après
    RECHERCHES_MAX « Suivant », sans boucler. Renvoie (résultat, touchers, « Suivant » faits)."""
    touches, suivants = [], []
    with avec(butin_stable=lambda: ("img", None), ecran=lambda i: "recherche", passer_suivant=lambda: suivants.append(1),
              garder=lambda *a, **k: "", tap=lambda *p: touches.append(p), demande_interface=lambda: demande,
              RECHERCHES_MAX=3, time=SANS_SOMMEIL):
        return c.rechercher(), touches, len(suivants)


def autre_appareil(i, deja):
    """gerer_autre_appareil() sur la capture i, deja = fois précédentes (secondes avant maintenant) : (résultat,
    touchers, fois retenues, référence des gemmes). Attente remplacée par rien."""
    touches = []
    c.VUE["autre_appareil"] = [time.time() - s for s in deja]
    c.GEMMES.ref = 698
    with avec(dormir=lambda s, f=None: None, capture=lambda: i, garder=lambda *a, **k: "", time=SANS_SOMMEIL,
              tap=lambda *p: touches.append(tuple(round(v) for v in p)), log=lambda t="": None):
        r = c.gerer_autre_appareil(i)
    res = (r, touches, len(c.VUE.pop("autre_appareil")), c.GEMMES.ref)
    c.GEMMES.ref = None
    return res


def dormir_stop():
    with avec(demande_interface=lambda: "stop"):
        return c.dormir(30)


def accents():
    """Lecture / écriture d'images dans un dossier avec accents (OpenCV seul échoue sous Windows)."""
    d = tempfile.mkdtemp(prefix="Hélène Zoë ")
    try:
        p = os.path.join(d, "é.png")
        return c.ecrire_image(p, img("n12.png")[:50, :50]) and c.lire_image(p).shape == (50, 50, 3)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def langue(texte):
    with avec(lire_texte=lambda *a, **k: texte):
        try:
            c.verifier_langue(None)
        except c.ConfigIncorrecte as e:
            return "pas en français" in str(e)


def coffre_test():
    """Coffre du bonus des étoiles : 1 toucher sur le coffre, puis « Continuer » dès qu'il s'affiche."""
    touches = []
    with avec(tap=lambda *p: touches.append(tuple(round(v) for v in p)), capture=lambda: img("coffre_continuer.png"),
              time=SANS_SOMMEIL, log=lambda t="": None):
        ok = c.coffre_etoiles(img("coffre_etoiles.png"))
    return ok, touches[0], len(touches)


# ----- événement Forge : images synthétiques, et captures forge_*.png du 10/12 -----
UTC = datetime.timezone.utc
NOIR = np.zeros((900, 1600, 3), np.uint8)
SANS_LOG = dict(log=lambda t="": None)
CARTE = {"argile": "argile x111 monnaie d'événement vous avez : 268/1000", "rune": "rune x12 vous avez : 10/250", "rune_pleine": "rune x12 vous avez : 250/250",
         "or": "or 208 572", "golem": "golem de glace x5 niv. 9", "argile_pleine": "argile x50 vous avez : 1000/1000",
         "gemme": "argile x50 1 gemme", "inconnue": "???"}


def ev_test(en_cours=True, **ecran):
    """Copie du JSON de l'événement, en cours (ou fini hier), avec ces zones « calibrées »."""
    ev = json.loads(json.dumps(forge.charger()))
    m = datetime.datetime.now(UTC) - datetime.timedelta(days=0 if en_cours else 2)
    ev["debut"], ev["fin"] = (m - datetime.timedelta(days=1)).isoformat(), (m + datetime.timedelta(days=1)).isoformat()
    ev["calibre"] = ecran.pop("calibre", True)
    ev["ecran"].update(ecran)
    return ev


def voile():
    """Noir + bandeau rouge plein à la place du combat (overlay « Choisissez une récompense ! »)."""
    i = NOIR.copy()
    x0, y0, x1, y1 = forge.charger()["ecran"]["choix"][0]["bandeau"]
    i[y0:y1, x0:x1] = (0, 0, 255)
    return i


def cartes(*noms):
    return [forge.classer_carte(CARTE[n], forge.charger(), c.MOTS_INTERDITS) for n in noms]


def choix(textes, calibre=True, objectif_forge=True, avec_voile=True):
    """gerer_choix() sur un overlay factice : (résultat, touchers, captures gardées, journal, lectures OCR)."""
    ev = ev_test(calibre=calibre)
    z = ev["ecran"]["choix"][0]
    lus, touches, gardees, journal = [], [], [], []

    def lire(i, zone, psm=6):
        lus.append(zone)
        if zone == z["bandeau"]:
            return "choisissez une récompense !"
        return CARTE[textes[z["cartes"].index(zone)]] if zone in z["cartes"] else ""
    images = iter([voile()])                             # overlay pendant le choix, puis parti
    with avec(EV=ev, FORGE=objectif_forge, MODE="principal", capture=lambda: next(images, NOIR), lire_texte=lire,
              tap=lambda *p: touches.append(p), garder=lambda img, d, nom, *a, **k: gardees.append(nom) or "",
              time=SANS_SOMMEIL, log=journal.append, VUE={}, SESSION=c.Session()):
        r = c.gerer_choix(voile() if avec_voile else NOIR)
    return r, touches, gardees, journal, len(lus)


CMD = {"carte": [100, 300, 400, 700], "quantites": [[120, 500, 200, 540], [220, 500, 300, 540]],
       "materiaux": [[120, 450, 170, 495], [220, 450, 270, 495]], "bouton": [110, 600, 390, 690]}


def choix_reel(nom, voulus):
    """Capture réelle : (bandeau combat 0 / victoire 1, matériaux ou ressources lus, carte choisie)."""
    i, ev = img(nom), forge.charger()
    d = c.choix_affiche(i)
    k = c.lire_cartes(i, d)
    return c.EV["ecran"]["choix"].index(d), [x["nom"] and (x["nom"], x["qte"]) for x in k], forge.choisir(k, "forge", voulus, ev)


def fenetre_reelle(i):
    """Fenêtre réelle : reconnue, points, stock, commandes lues, boutons verts sûrs, commandes faisables."""
    with avec(VUE={}):
        pts, stock, cmds = c.forge_lire(i)
    return (c.fenetre_forge(i), pts, list(stock.values()), [x["lignes"] for x in cmds],
            [bool(c.bouton_vert_sur(i, ["fabriquer"], x["bouton"])) for x in cmds],
            [c.commande_faisable(x, stock) for x in cmds])


def commandes(texte_bouton, rouge=False, essai=False):
    """forge_commandes() sur une fenêtre factice (1 commande, bouton vert dans sa zone) : touchers dans la zone du
    bouton « Fabriquer »."""
    ev = ev_test(onglets=[400, 20, 1200, 90], commandes=[CMD])
    i = NOIR.copy()
    i[610:680, 130:370] = (0, 200, 0)                    # bouton vert
    if rouge:
        i[505:535, 125:195] = (115, 125, 251)            # quantité en rouge : stock insuffisant
    touches = []

    def lire(img, zone, psm=6):
        if list(zone) == ev["ecran"]["onglets"]:
            return "commandes récompenses"
        return texte_bouton if zone[1] >= 600 else ""
    with avec(EV=ev, ESSAI=essai, capture=lambda: i, lire_texte=lire, tap=lambda *p: touches.append(p),
              back=lambda: touches.append("back"), modele_present=lambda n: n == "forge_batiment",
              cherche_echelles=lambda *a, **k: (0.9, (800, 400)), forge_mat=lambda img, z: "bois",
              lire_nombre=lambda i, z, **k: 150 if list(z) in CMD["quantites"] else 1000, ocr_clair=lambda *a, **k: "",
              croix_rouge=lambda img: None, ecran=lambda img: None, attendre_ecran=lambda *a, **k: ("accueil", i),
              GEMMES=types.SimpleNamespace(verifier=lambda *a, **k: None), garder=lambda *a, **k: "",
              time=SANS_SOMMEIL, VUE={}, SESSION=c.Session(), **SANS_LOG):
        c.forge_commandes(i)
    x0, y0, x1, y1 = CMD["bouton"]
    return len([p for p in touches if p != "back" and x0 <= p[0] <= x1 and y0 <= p[1] <= y1])


def cible_forge(m, voulus, fois, objectif_forge=True):
    with avec(FORGE=objectif_forge, materiau_repere=lambda i: m, VUE={"forge_voulus": voulus}, **SANS_LOG):
        return [c.forge_cible_ok(None) for _ in range(fois)]


def attendre_t_captures(t):
    """attendre_t() pendant l'événement : captures faites (aucune avant 6 s : planning du début inchangé)."""
    n = []
    with avec(choix_actif=lambda: True, capture=lambda: n.append(1) or NOIR, gerer_choix=lambda i: False,
              time=SANS_SOMMEIL):
        c.attendre_t(time.time(), t)
    return len(n)


def forge_options(*args, ev="en_cours"):
    """regler() avec --forge : (FORGE, FORGE_COMMANDES) ou « refus » (ConfigIncorrecte, code 7) ; réglages remis."""
    with avec(**{k: getattr(c, k) for k in REGLAGES}):
        c.EV = ev_test() if ev == "en_cours" else ev
        try:
            c.regler(c.analyseur().parse_args(list(args)))
            return c.FORGE, c.FORGE_COMMANDES
        except c.ConfigIncorrecte:
            return "refus"


def bilan_forge():
    s = c.Session()
    vide = [l for l in s.resume() if l.startswith("Forge")]
    s.forge_mat["rune"] += 12
    s.forge_commandes, s.forge_points = 2, "300/4500"
    return vide, [l for l in s.resume() if l.startswith("Forge")]


def garde_test(libres, murs=True, absents=0):
    """ameliorer_onglet("ouvriers") avec libres ouvriers libres : (résultat, liste des améliorations parcourue ?).
    Remparts voulus et pas finis : 1 ouvrier gardé, donc rien de lancé avec un seul libre."""
    vus = []
    with avec(ouvrir_onglet=lambda o: NOIR, lire_nombre=lambda *a, **k: libres, pages_liste=lambda: vus.append(1) or [],
              reserves=lambda o: {}, MURS=murs, ESSAI=False, VUE={"murs_absents": absents}, **SANS_LOG):
        return c.ameliorer_onglet("ouvriers", {})[0], bool(vus)


def assistants_test(essai=False):
    """affecter_assistants() : apprenti libre (bulle « Disponible »), assistant du labo occupé ; captures du 10/12 :
    fenêtre de l'apprenti, confirmation, fenêtre après. Renvoie (affectations, touchers, journal)."""
    touches, journal = [], []
    ecrans = iter([img("assistant_apprenti.png"), img("assistant_confirmer.png"), img("assistant_apres.png")])
    onglets = {"ouvriers": img("assistant_disponible.png"), "labo": img("assistant_occupe.png")}
    with avec(ouvrir_onglet=lambda o: onglets[o], capture=lambda: next(ecrans), back=lambda: touches.append("back"),
              tap=lambda *p: touches.append(tuple(round(v) for v in p)), garder=lambda *a, **k: "", ESSAI=essai,
              time=SANS_SOMMEIL, log=journal.append):
        return c.affecter_assistants(), touches, journal


ATTENDU = [
    # remparts cochés : 1 ouvrier gardé pour eux (héros compris) tant que la liste montre des remparts
    ("n12.png", lambda i: [garde_test(1), garde_test(2), garde_test(1, murs=False), garde_test(1, absents=2),
                           garde_test(0, murs=False)],
     [("rien", False), ("rien", True), ("rien", True), ("rien", True), ("rien", False)]),
    ("n12.png", lambda i: [c.passage_farmer(True, o, 0, 60, 1) for o in (1, 2)], [False, True]),
    # assistants (10/12, HDV 11) : bulle « Disponible », boutons « Assigner » (lus « ASSigNEeR », jamais le
    # « Améliorer 500 » en gemmes du bas), « Confirmer » de la confirmation, plus de bouton après
    ("assistant_disponible.png", lambda i: (c.assistant_libre(i), c.assistant_libre(img("assistant_occupe.png"))),
     (True, False)),
    ("assistant_apprenti.png", lambda i: ("ouvrier" in c.ocr_clair(i, c.ZONE_TITRE_ASSISTANT).lower(),
                                          [y for y, _ in c.boutons_assigner(i)], c.confirmer_assistant(i)),
     (True, [350, 435, 520, 605], None)),
    ("assistant_labo.png", lambda i: ("labo" in c.ocr_clair(i, c.ZONE_TITRE_ASSISTANT).lower(),
                                      [(y, [round(v) for v in b]) for y, b in c.boutons_assigner(i)]),
     (True, [(350, [1345, 373])])),
    ("assistant_confirmer.png", lambda i: [round(v) for v in c.confirmer_assistant(i)], [812, 714]),
    ("assistant_apres.png", lambda i: (c.boutons_assigner(i), c.confirmer_assistant(i)), ([], None)),
    ("assistant_apprenti.png", lambda i: assistants_test(),
     (1, [(1060, 377), (1345, 373), (812, 714), (1414, 78)], ["ASSISTANT : Apprenti ouvrier -> Reine des archères"])),
    ("assistant_apprenti.png", lambda i: assistants_test(essai=True),
     (0, [(1060, 377), (1414, 78)], ["  ESSAI : aurait affecté Apprenti ouvrier -> Reine des archères"])),
    ("coffre_etoiles.png", lambda i: coffre_test(), (True, (790, 460), 2)),
    ("n05.png", lambda i: c.coffre_etoiles(i), False),                     # pas de coffre : aucun toucher
    ("animalerie_bloquee.png", lambda i: "bloquez" in c.lire_texte(i, (1180, 430, 1595, 530)), True),
    ("n05.png", lambda i: c.lire_butin(i), {"or": 898226, "elixir": 1056724}),
    ("butin_neige.png", lambda i: c.lire_butin(i), {"or": 214073, "elixir": 255333}),
    ("butin_neige2.png", lambda i: c.lire_butin(i), {"or": 862225, "elixir": 807810}),
    ("butin_x2.png", lambda i: c.lire_butin(i), {"or": 679526, "elixir": 3395032}),   # chiffres jaunes (x2)
    # neige collée aux chiffres : à chaque seuil, le bon nombre ou None, jamais un faux nombre
    ("butin_neige2.png", lambda i: {c.lire_nombre(i, c.ZONES_BUTIN["elixir"], s) for s in range(170, 245, 5)}
     <= {None, 807810}, True),
    ("butin_neige.png", lambda i: {c.lire_nombre(i, c.ZONES_BUTIN["elixir"], s) for s in range(170, 245, 5)}
     <= {None, 255333}, True),
    ("n12.png", lambda i: c.ressources(i), {"or": 7916352, "elixir": 6007797, "noir": 54786, "gemmes": 844}),
    ("n12.png", lambda i: c.ouvriers_libres(i), 2),
    ("panneau_apres_rempart.png", lambda i: {k: v for k, v in c.ressources(i, zones=c.ZONES_PANNEAU).items()
                                             if k in ("or", "elixir")}, {"or": 3935973, "elixir": 5928299}),
    ("m07.png", lambda i: [p for p, _ in c.rangees_rempart(i)], [5000000, 4000000]),
    ("m07.png", lambda i: {k: v[1] for k, v in c.boutons_mur(i).items()}, {"or": 4000000, "elixir": 4000000}),
    ("s34.png", lambda i: (c.monnaie(i, (1185, 772, 1248, 830)), c.lire_nombre(i, (1008, 780, 1188, 820))),
     ("elixir", 4000000)),
    ("g31.png", lambda i: c.lire_nombre(i, c.ZONE_POURCENT, couleur="vert", pourcent=True), 58),
    ("g31.png", lambda i: {k: c.lire_nombre(i, z, milliers=False) for k, z in c.ZONES_BONUS.items()},
     {"or": 286000, "elixir": 286000, "noir": 2024}),
    ("resultat_100.png", lambda i: c.lire_nombre(i, c.ZONE_POURCENT, couleur="vert", pourcent=True), 100),
    ("resultat_100.png", lambda i: {k: c.lire_nombre(i, z) for k, z in c.ZONES_GAINS.items()},
     {"or": 2451193, "elixir": 2980189, "noir": 15183}),
    ("resultat_100.png", lambda i: c.lire_nombre(i, c.ZONES_BONUS["or"], milliers=False), 325000),
    ("resultat_1777099.png", lambda i: {k: c.lire_nombre(i, z) for k, z in c.ZONES_GAINS.items()},
     {"or": 1777099, "elixir": 1056150, "noir": 11327}),
    ("resultat_1777099.png", lambda i: {k: c.lire_nombre(i, z, milliers=False) for k, z in c.ZONES_BONUS.items()},
     {"or": 325000, "elixir": 325000, "noir": 2300}),
    ("m07.png", lambda i: c.ecran(i), "panneau"),
    ("s34.png", lambda i: c.ecran(i), "confirmer_mur"),
    ("g29.png", lambda i: c.ecran(i), "combat"),
    # troupes posées (combat repris en route) contre recherche sans « Suivant » visible
    ("g29.png", lambda i: c.troupes_posees(i), True),
    ("n05.png", lambda i: c.troupes_posees(i), False),
    ("butin_neige.png", lambda i: c.troupes_posees(i), False),
    ("butin_neige2.png", lambda i: c.troupes_posees(i), False),
    # nuages du début de recherche : barre grise mais blanche, « Terminer la bataille » visible -> pas de combat
    ("nuages_debut_recherche.png", lambda i: (c.ecran(i), c.troupes_posees(i)), ("combat", False)),
    ("combat_cartes_vides.png", lambda i: c.troupes_posees(i), True),
    # engin de siège : carte après les troupes (Slammer vide « ! » ici, modèle raté), Slammer reconnu tel quel,
    # troupe d'événement après les ballons, pas d'engin
    ("barre_blimp.png", lambda i: c.choisir_siege(c.lire_barre(i)).get("siege"), (428, 815)),
    ("n05.png", lambda i: c.choisir_siege({"ballon": (293, 815), "extra": (412, 815), "mp": (682, 815),
                                           "cc": []}).get("siege"), (547, 815)),
    ("n05.png", lambda i: "siege" in c.choisir_siege(c.lire_barre(i)), False),
    ("n05.png", lambda i: "siege" in c.choisir_siege({"ballon": (293, 815), "mp": (428, 815), "cc": []}), False),
    # Grand gardien (carte avec bouton sol/air) : reconnu, et l'engin vide juste avant reste trouvé
    ("barre_gw.png", lambda i: {k: v[0] for k, v in c.choisir_siege(c.lire_barre(i)).items() if k != "cc"},
     {"edrag": 172, "ballon": 293, "siege": 428, "mp": 562, "bk": 684, "gw": 806, "rage": 940, "gel": 1061}),
    ("n05.png", lambda i: "gw" in c.lire_barre(i), False),
    # recettes sauvegardées : noms lus à côté du crayon (bouton « Utiliser » d'Armée 5 coupé par le bord)
    ("recettes_liste.png", lambda i: [c.nom_simple(c.lire_texte(i, (x + 20, y - 18, x + 520, y + 18), psm=7))
                                      for _, (x, y) in sorted(c.cherche_tous(i, "recette_crayon", (40, 120, 200, 880),
                                                                             seuil=0.85), key=lambda t: t[1][1])],
     ["armee3", "botedrag", "armees5"]),
    ("recettes_liste.png", lambda i: [round(b[4][1]) for b in c.boutons_verts(i) if b[4][0] > 1380][::3],
     [245, 547]),
    # base des ouvriers : village reconnu (haches sur « Combattre »), fenêtre « Lancer l'attaque », cartes à
    # poser (petit bouton vert), combat en cours (cadre « Dégâts généraux »), fin, bateau du village principal
    ("mdo_bb7.png", lambda i: c.ecran(i), "mdo"),
    ("mdo_v1.png", lambda i: c.ecran(i), "accueil"),
    ("mdo_bb1.png", lambda i: c.bouton_vert_texte(i, "trouver") is not None, True),
    ("mdo_bb4_avant.png", lambda i: c.mdo_cartes_a_poser(i), [160, 304, 430, 556, 684, 810, 936]),
    ("mdo_bb5_0.png", lambda i: (c.mdo_cartes_a_poser(i), c.cherche(i, "mdo_degats", zone=(1280, 580, 1600, 700),
                                                                   seuil=0.85) is not None), ([], True)),
    ("mdo_bb6_29.png", lambda i: c.bouton_vert_texte(i, "rentrer", "trouver")[1], "rentrer"),
    ("mdo_v1.png", lambda i: [round(v) for v in c.cherche_echelles(i, "bateau_bulle", (200, 110, 1420, 620))[1]],
     [554, 413]),
    # bateau de la MDO : icône visible après le glissé vers la gauche, cachée sous « Magasin » sinon (x > 1420)
    ("mdo_bateau_visible.png", lambda i: [round(v) for v in c.cherche_echelles(i, "bateau_bulle",
                                                                                (200, 110, 1420, 620))[1]], [1366, 357]),
    ("mdo_bateau_sous_magasin.png", lambda i: c.cherche_echelles(i, "bateau_bulle", (200, 110, 1420, 620),
                                                                 seuil=0.8, echelles=c.ECHELLES_BATEAU), None),
    # vue zoomée après un passage d'amélioration : icône ~1,3x (zone élargie : ici l'icône est en bas)
    ("mdo_bateau_zoome.png", lambda i: [round(v) for v in c.cherche_echelles(
        i, "bateau_bulle", (200, 110, 1420, 770), seuil=0.8, echelles=c.ECHELLES_BATEAU)[1]], [797, 704]),
    ("mdo_bb7.png", lambda i: sorted(n for n in ("mdo_bulle_or", "mdo_bulle_elixir")
                                     if c.cherche_echelles(i, n, (150, 55, 1430, 720), seuil=0.85)),
     ["mdo_bulle_elixir", "mdo_bulle_or"]),
    ("mdo_bb7.png", lambda i: c.lire_nombre_vote(i, c.ZONES_ACCUEIL["noir"]), 742),   # gemmes en MDO
    # mode amélioration (08/12, HDV 16, 0/6 ouvriers, labo et animalerie occupés) : compteurs de l'accueil et des
    # onglets du panneau, panneau ouvert quel que soit l'onglet, lignes (prix blanc payable, rouge = None, icône),
    # noms lus, fenêtre « Améliorer votre … au niveau N ? » (or, élixir rouge, noir, noir rouge), ordre d'analyse.py
    ("amelio_accueil_0sur6.png", lambda i: (c.ecran(i), c.ouvriers_libres(i), c.lire_nombre(i, c.ZONE_LABO, premier=True),
                                            c.panneau_ouvert(i)), ("accueil", 0, 0, False)),
    ("amelio_panneau_ouvriers.png", lambda i: (c.ecran(i), c.panneau_ouvert(i),
                                               [c.lire_nombre(i, c.ZONES_ONGLETS[k], premier=True)
                                                for k in ("ouvriers", "labo", "animaux")]),
     ("panneau", True, [0, 0, 0])),
    ("amelio_labo_liste.png", lambda i: (c.ecran(i), c.panneau_ouvert(i)), (None, True)),
    ("amelio_panneau_ouvriers.png", lambda i: c.lignes_liste(i),
     [(378, None, "elixir"), (448, 16000000, "or"), (562, None, "elixir"), (633, None, "elixir"), (704, None, "elixir")]),
    ("amelio_panneau_bas.png", lambda i: c.lignes_liste(i),
     [(105, None, "elixir"), (176, 5500000, "or"), (247, 5000000, "or"), (318, None, "elixir"), (389, 4200000, "or"),
      (460, 4000000, "or"), (532, None, "noir"), (603, None, "noir"), (674, None, "noir"), (745, None, "noir")]),
    ("amelio_panneau_milieu.png", lambda i: [c.nom_ligne(i, y, "ouvriers") for y, _, _ in c.lignes_liste(i)],
     ["etablidedefenses", "foreusedelixirnoir", "tourdesorciers", "etablidedefenses", "etablidedefenses",
      "etablidedefenses", "cabanedouvrier", "tourabombes", "teslacamouflee"]),
    ("amelio_labo_liste.png", lambda i: [(c.nom_ligne(i, y, "labo"), p, m) for y, p, m in c.lignes_liste(i)],
     [("sortderesurrection", None, None), ("bouliste", 100000, "noir"), ("casernedesiege", None, "elixir"),
      ("chevaucheurdecochon", 95000, "noir"), ("sortsquelettique", 75000, "noir"), ("valkyrie", 70000, "noir"),
      ("gargouille", 60000, "noir"), ("sortdempoisonnement", 35000, "noir"), ("golem", 18500, "noir")]),
    ("amelio_labo_milieu.png", lambda i: [c.nom_ligne(i, y, "labo") for y, _, _ in c.lignes_liste(i)],
     ["sorciere", "druide", "lancebuches", "catapultedesprits", "cavalieresylvestre", "chevaucheurdedragon", "dragon",
      "sortdefoudre", "sortderappel"]),
    ("amelio_familiers.png", lambda i: [(c.nom_ligne(i, y, "animaux"), p) for y, p, _ in c.lignes_liste(i)],
     [("pablo", None), ("medusecolerique", None), ("renardspirituel", None), ("lassi", 50000),
      ("electrochouette", None), ("flocon", 100000), ("lezardletal", 60000)]),
    ("amelio_confirmer_or.png", lambda i: [(c.nom_simple(f["nom"]), f["niveau"], f["prix"], f["monnaie"])
                                           for f in [c.fenetre_amelioration(i)]], [("extracteurdelixir", 17, 4200000, "or")]),
    ("amelio_confirmer_heros_rouge.png", lambda i: [(c.nom_simple(f["nom"]), f["niveau"], f["prix"], f["monnaie"])
                                                    for f in [c.fenetre_amelioration(i)]], [("grandgardien", 68, None, "elixir")]),
    ("amelio_confirmer_noir.png", lambda i: [(c.nom_simple(f["nom"]), f["niveau"], f["prix"], f["monnaie"])
                                             for f in [c.fenetre_amelioration(i)]], [("chevaucheurdecochon", 11, 95000, "noir")]),
    ("labo_confirmer_rouge.png", lambda i: [(c.nom_simple(f["nom"]), f["niveau"], f["prix"], f["monnaie"])
                                            for f in [c.fenetre_amelioration(i)]], [("molossedelave", 7, None, "noir")]),
    # titre lu « Niveau Î16 » (essai en direct du 08/12) : bruit toléré
    ("amelio_confirmer_tour_sorciers.png", lambda i: [(f["niveau"], f["prix"], f["monnaie"])
                                                      for f in [c.fenetre_amelioration(i)]], [(16, 8000000, "or")]),
    ("n12.png", lambda i: c.fenetre_amelioration(i), None),
    # « Il y a quelqu'un ? » (déconnecté pour inactivité) : boutons du village encore reconnus sous le voile
    ("inactivite.png", lambda i: c.ecran(i), "inactif"),
    # charrette à butin sélectionnée, or plein : « Récupérer » une fois, puis vue comme l'accueil (plus de boucle)
    ("charrette_pleine.png", lambda i: [c.ecran(i), c.VUE.update(charrette=c.time.time()) or c.ecran(i),
                                        c.VUE.pop("charrette") and None], ["charrette", "accueil", None]),
    ("amelio_panneau_ouvriers.png", lambda i: c.fenetre_amelioration(i), None),
    ("n12.png", lambda i: [c.priorites()[o][k][0] for o, k in (
        ("ouvriers", "grandgardien"), ("ouvriers", "caserne"), ("ouvriers", "tourdesorciers"), ("ouvriers", "bombe"),
        ("ouvriers", "minedor"), ("ouvriers", "hoteldeville"), ("ouvriers", "etablidedefenses"), ("ouvriers", "rempart"),
        ("labo", "electrodragon"), ("labo", "sortdegel"), ("labo", "golem"))], [0, 1, 2, 3, 4, None, None, None, 0, 0, 1]),
    # base des ouvriers, mode amélioration et --murs-mdo (08/12, MDO 10, 1/3 ouvriers, labo astral libre) : compteurs,
    # panneau à 2 onglets (sans enclume), lignes et noms (« Mine » seul), remparts (boutons or / élixir, jamais l'anneau
    # bleu), fenêtre « Améliorer au niveau N ? » (bouton vert placé selon l'objet), croix de la fenêtre (pas du panneau)
    ("mdo_accueil_1sur3.png", lambda i: (c.ecran(i), c.ouvriers_libres(i), c.lire_nombre(i, c.ZONE_LABO, premier=True),
                                         c.panneau_ouvert(i), {k: c.ressources(i)[k] for k in ("or", "elixir")}),
     ("mdo", 1, 1, False, {"or": 476950, "elixir": 3172866})),
    ("mdo_panneau_haut.png", lambda i: (c.ecran(i), c.panneau_ouvert(i), [c.lire_nombre(i, c.ZONES_ONGLETS[k], premier=True)
                                                                         for k in ("mdo_ouvriers", "mdo_labo")]),
     ("panneau", True, [1, 1])),
    ("mdo_labo_liste.png", lambda i: (c.ecran(i), c.panneau_ouvert(i)), (None, True)),
    ("mdo_panneau_haut.png", lambda i: [(c.nom_ligne(i, y, "mdo_ouvriers"), p, m) for y, p, m in c.lignes_liste(i)][1:],
     [("mine", 250000, "or"), ("machinedecombat", None, "elixir"), ("helicodecombat", None, "elixir"), ("mine", 80000, "or"),
      ("piegearessort", 30000, "or"), ("mine", 25000, "or")]),
    ("mdo_labo_liste.png", lambda i: [(c.nom_ligne(i, y, "mdo_labo"), p) for y, p, _ in c.lignes_liste(i)][:6],
     [("charretteacanon", 2600000), ("ballonlivreur", 2400000), ("betagargouille", 2300000), ("geantboxeur", 2300000),
      ("bombardier", 2200000), ("archeresfurtives", 2100000)]),
    ("mdo_panneau_remparts.png", lambda i: sorted(p for p, _ in c.rangees_rempart(i)), [150000, 240000]),
    ("mdo_rempart_boutons.png", lambda i: {k: v[1] for k, v in c.boutons_mur(i).items()}, {"or": 400000, "elixir": 400000}),
    ("mdo_rempart_or_seul.png", lambda i: {k: v[1] for k, v in c.boutons_mur(i).items()}, {"or": 150000}),
    ("mdo_confirmer_rempart_elixir.png", lambda i: [(f["niveau"], f["prix"], f["monnaie"]) for f in [c.mdo_fenetre(i)]],
     [(7, 400000, "elixir")]),
    ("mdo_confirmer_rempart_or.png", lambda i: [(f["niveau"], f["prix"], f["monnaie"]) for f in [c.mdo_fenetre(i)]],
     [(7, 400000, "or")]),
    ("mdo_confirmer_mine_or.png", lambda i: [(f["niveau"], f["prix"], f["monnaie"]) for f in [c.mdo_fenetre(i)]],
     [(8, 250000, "or")]),
    ("mdo_confirmer_machine_rouge.png", lambda i: [(f["niveau"], f["prix"], f["monnaie"]) for f in [c.mdo_fenetre(i)]],
     [(29, None, "elixir")]),
    ("mdo_labo_confirmer.png", lambda i: [(f["niveau"], f["prix"], f["monnaie"], [round(v) for v in c.croix_rouge(i[:, :1450])])
                                          for f in [c.mdo_fenetre(i)]], [(13, 2100000, "elixir", [1318, 71])]),
    # même fenêtre en direct : le vert clair du bouton passait pour de l'or (icône « or » lue, refusée sans valider)
    ("mdo_labo_confirmer_2.png", lambda i: [(f["niveau"], f["prix"], f["monnaie"]) for f in [c.mdo_fenetre(i)]],
     [(13, 2100000, "elixir")]),
    ("mdo_panneau_haut.png", lambda i: c.mdo_fenetre(i), None),
    ("n12.png", lambda i: [c.priorites()[o][k][0] for o, k in (
        ("mdo_ouvriers", "machinedecombat"), ("mdo_ouvriers", "laboratoireastral"), ("mdo_ouvriers", "megatesla"),
        ("mdo_ouvriers", "mine"), ("mdo_ouvriers", "minedor"), ("mdo_ouvriers", "rempart"),
        ("mdo_ouvriers", "maisondesouvriers"), ("mdo_labo", "archeresfurtives"))], [0, 1, 2, 3, 4, None, None, 0]),
    # « Connexion perdue : un autre appareil se connecte » par-dessus le village : pas l'accueil (pause, pas de toucher)
    ("autre_appareil.png", lambda i: c.ecran(i), None),
    # images des troupes (images_troupes.py) : boutons « i » de la liste de choix (armée pleine : cases grises),
    # titre de la fenêtre d'infos -> GlobalID / héros, troupe verrouillée
    ("troupes_choix_plein.png", lambda i: len(it.boutons_info(i, it.ZONE_CHOIX)), 18),
    ("troupes_info_barbare.png", lambda i: (it.fenetre_infos(i), it.identifier(it.titre(i))), (True, ["4000000"])),
    ("troupes_info_heros.png", lambda i: it.identifier(it.titre(i)), ["heros_0"]),
    # « un autre appareil se connecte » : titre (modèle), texte (modèle et Tesseract, image passée par stdin),
    # « RECHARGER » ; jamais vus sur le village (le bouton « RECHARGER » de l'inactivité est à la même place)
    ("autre_appareil.png", lambda i: (c.autre_appareil(i), c.autre_appareil_confirme(i),
                                      "appareil" in c.lire_texte(i, (400, 400, 1210, 460), psm=7),
                                      [round(v) for v in c.cherche(i, "connexion_recharger", zone=(380, 480, 700, 570),
                                                                   seuil=0.85)[1]]), (True, True, True, [480, 526])),
    ("n12.png", lambda i: (c.autre_appareil(i), c.autre_appareil_confirme(i)), (False, False)),
    ("inactivite.png", lambda i: c.autre_appareil(i), False),
    # attente : 10 min sans toucher puis RECHARGER ; 30 et 60 min si ça revient en 2 h ; la 4e fois, arrêt sans toucher
    ("autre_appareil.png", lambda i: autre_appareil(i, []), (None, [(480, 526)], 1, None)),
    ("autre_appareil.png", lambda i: autre_appareil(i, [3 * 3600, 300, 100]), (None, [(480, 526)], 4, None)),
    ("autre_appareil.png", lambda i: autre_appareil(i, [600, 300, 100]), ("autre_appareil", [], 3, 698)),
    ("n12.png", lambda i: [c.attente_autre_appareil([time.time() - s for s in v], time.time())
                           for v in ([], [100], [5000, 100], [7000, 5000, 100], [8000])], [600, 1800, 3600, None, 600]),
    # options : --farmer seulement avec --amelioration ; aucun combat en essai ni en amélioration sans --farmer
    ("n12.png", lambda i: [options(*a) for a in ([], ["--amelioration"], ["--amelioration", "--farmer"], ["--farmer"],
                                                 ["--essai"], ["--amelioration", "--farmer", "--essai"],
                                                 ["--mdo", "--amelioration", "--farmer", "--murs-mdo", "--sans-remparts"])],
     [("principal", False, False, False, True, True, 0), ("principal", True, False, False, False, True, 0),
      ("principal", True, True, False, True, True, 0), ("principal", False, False, False, True, True, 1),
      ("principal", False, False, True, False, True, 0), ("principal", True, True, True, False, True, 0),
      ("mdo", True, True, False, True, False, 0)]),
    ("n12.png", lambda i: [c.analyseur().parse_args(a).appareil for a in (
        [], ["--appareil", "127.0.0.1:5565"], ["--appareil=emulator-5554"], ["--recette=--duree"])],
     [None, "127.0.0.1:5565", "emulator-5554", None]),
    ("n12.png", lambda i: [refus(*a) for a in (["--appareil", "1.2.3.4:5555"], ["--appareil", "127.0.0.1:5555;id"],
                                               ["--inconnue"], ["--seuil", "beaucoup"])], [64, 64, 64, 64]),
    ("n12.png", lambda i: [c.port_appareil(s) for s in ("127.0.0.1:5565", "emulator-5554", "", "1.2.3.4")],
     [5565, 5555, None, None]),
    # farmer : passage au 1er arrêt à l'accueil après un combat, s'il y a un ouvrier ou le labo libre (ou 30 min)
    ("n12.png", lambda i: [c.passage_farmer(*a) for a in (
        (False, 2, 1, 9999), (True, 0, 0, 60), (True, 1, 0, 60), (True, 0, 1, 60), (True, None, 0, 60),
        (True, 0, 0, c.AMELIO_PAUSE))], [False, False, True, True, True, True]),
    # recherche au butin illisible : STOP et le maximum de « Suivant » sont vus (avant : boucle sans fin)
    ("n12.png", lambda i: recherche_sans_fin("stop"), ("abandon", [c.TERMINER], 0)),
    ("n12.png", lambda i: recherche_sans_fin(None), ("abandon", [c.TERMINER], 4)),
    # attentes longues (autre appareil, maintenance, BlueStacks) : STOP et fin de session les coupent
    ("n12.png", lambda i: [c.dormir(0.01), c.dormir(30, time.time() - 1), dormir_stop()], [None, "limite", "stop"]),
    ("n12.png", lambda i: (langue("attack! shop build"), langue("combattre construire")), (True, False)),
    ("n12.png", lambda i: accents(), True),
    # superviseur : --duree / --attaques retirées des options du bot (« = » accepté, une recette « --duree » reste)
    ("n12.png", lambda i: (lambda a: (sup.option(a, "--duree"), sup.option(a, "--attaques"), a))(
        ["--duree", "2h", "--mdo", "--recette=--duree", "--attaques=40"]), ("2h", "40", ["--mdo", "--recette=--duree"])),
    ("n12.png", lambda i: c.masquer(os.path.join(os.path.expanduser("~"), "bot", "x.txt")), os.path.join("~", "bot", "x.txt")),
    # ----- événement Forge (10-22/12) : lecture des cartes de choix, priorités, boutons sûrs, garde-fous -----
    ("n12.png", lambda i: [{k: v for k, v in x.items() if v not in (None, False)}
                           for x in cartes("argile", "or", "golem", "rune_pleine", "gemme")],
     [{"cat": "materiau", "nom": "argile", "qte": 111}, {"cat": "ressource", "nom": "or", "qte": 208572},
      {"cat": "troupes", "qte": 9}, {"cat": "materiau", "nom": "rune", "qte": 12, "plein": True},
      {"cat": "materiau", "nom": "argile", "qte": 50, "interdit": True}]),
    ("n12.png", lambda i: [forge.classer_carte(t, forge.charger())["qte"] for t in (
        "xi21 pierre monnaie d'événement vous'avez:4/1000", "200:838 or", "xx54 rune vous avez: 0/250")], [121, 200838, 54]),
    # un nom de troupe en « -eur » n'est pas le mot interdit « eur »
    ("n12.png", lambda i: forge.classer_carte("chevaucheur de cochon x3 niv. 11", forge.charger(),
                                              c.MOTS_INTERDITS)["interdit"], False),
    ("n12.png", lambda i: [forge.choisir(cartes(*n), o, v, forge.charger()) for o, v, n in (
        ("forge", {"argile"}, ("argile", "or", "golem")), ("forge", set(), ("argile", "rune", "or")),
        ("forge", set(), ("argile_pleine", "or", "golem")), ("farm", set(), ("argile", "or", "golem")),
        ("farm", set(), ("argile", "golem")), ("forge", set(), ("inconnue", "inconnue", "inconnue")),
        ("forge", set(), ("argile", "gemme", "or")))], [0, 1, 1, 1, 0, None, None]),
    ("n12.png", lambda i: (forge.voulus([{"bois": 150, "rune": 50}], {"bois": 175, "rune": 0}),
                           forge.voulus([{"bois": 150, "rune": 50}], None)), ({"rune"}, {"bois", "rune"})),
    ("n12.png", lambda i: [forge.bouton_sur(t, ["fabriquer"], c.MOTS_INTERDITS) for t in (
        "fabriquer", "actualiser 25", "fabriquer 53", "53", "échanger", "achetez le pass d'assemblage", "débloquer")],
     [True, False, False, False, False, False, False]),
    ("n12.png", lambda i: (forge.lire_fraction("vous avez : 1 000/1 000"), forge.lire_fraction("268 / 1000"),
                           forge.lire_fraction("x111")), ((1000, 1000), (268, 1000), None)),
    ("n12.png", lambda i: [forge.actif(forge.charger(), datetime.datetime(2026, 12, j, h, m, s, tzinfo=UTC))
                           for j, h, m, s in ((10, 7, 59, 59), (10, 8, 0, 0), (22, 7, 59, 0), (22, 8, 0, 0))]
     + [forge.actif(None)], [False, True, True, False, False]),
    ("n12.png", lambda i: [bool(forge.voile_choix(*a)) for a in ((voile(), forge.charger()), (NOIR, forge.charger()),
                                                                (voile(), None))], [True, False, False]),
    ("n12.png", lambda i: choix_reel("forge_choix_combat.png", {"argile"}), (0, [("argile", 180), ("or", 304220), None], 0)),
    ("n12.png", lambda i: [choix_reel("forge_choix_victoire.png", v) for v in ({"pierre", "rune"}, {"pierre"}, set())],
     [(1, [("argile", 309), ("pierre", 279), ("rune", 54)], k) for k in (2, 1, 2)]),
    ("forge_fenetre.png", fenetre_reelle,
     (True, (0, 4500), [0, 1, 0, 0],
      [[("pierre", 110, True), ("argile", 130, True)], [("argile", 110, True), ("pierre", 120, True)],
       [("argile", 150, True), ("bois", 250, True)], [("pierre", 160, True), ("rune", 50, True)]],
      [True] * 4, [False] * 4)),
    ("forge_fenetre2.png", lambda i: (fenetre_reelle(i)[2], [[r for _, _, r in l] for l in fenetre_reelle(i)[3]]),
     ([0, 4, 180, 54], [[True, False], [False, True], [False, True], [True, False]])),
    ("forge_recherche.png", lambda i: (c.materiau_repere(i), c.fenetre_forge(i), c.lire_barre(i).get("dd")),
     ("argile", False, (677, 815))),                     # dd : Duc draconique
    ("forge_village.png", lambda i: [round(v) for v in c.cherche_echelles(
        i, "forge_batiment", forge.charger()["ecran"]["zone_batiment"])[1]], [520, 236]),
    # aucun faux overlay sur les captures connues (village, recherche, combat, résultats, fenêtres)
    ("n12.png", lambda i: [n for n in sorted(os.listdir(os.path.join(ICI, "captures_test"))) if n.endswith(".png")
                           and not n.startswith("forge_choix") and forge.voile_choix(img(n), forge.charger())], []),
    # overlay : JSON pas calibré -> aucun toucher, capture gardée ; Forge -> rune ; farm -> or ; pas de voile -> pas d'OCR
    ("n12.png", lambda i: choix(["argile", "rune", "or"], calibre=False)[:4],
     (True, [], ["forge_choix"], ["  FORGE choix : aucun (observation, JSON pas calibré)"])),
    ("n12.png", lambda i: choix(["argile", "rune", "or"])[:4], (True, [(803, 430)], [], ["  FORGE choix : rune +12"])),
    ("n12.png", lambda i: choix(["argile", "rune", "or"], objectif_forge=False)[:4],
     (True, [(1120, 430)], [], ["  FORGE choix : or +208572"])),
    ("n12.png", lambda i: choix(["argile", "gemme", "or"])[:3], (True, [], ["forge_choix"])),
    ("n12.png", lambda i: choix(["argile", "rune", "or"], avec_voile=False), (False, [], [], [], 0)),
    # commandes : « Fabriquer » touché seulement s'il est sûr (jamais « Actualiser 25 »), rien si rouge ou en essai
    ("n12.png", lambda i: [commandes("fabriquer") > 0, commandes("actualiser 25"), commandes("fabriquer", rouge=True),
                           commandes("fabriquer", essai=True)], [True, 0, 0, 0]),
    ("n12.png", lambda i: (cible_forge("argile", {"argile"}, 1), cible_forge("bois", {"argile"}, 5),
                           cible_forge("rune", {"argile"}, 1), cible_forge("bois", {"argile"}, 1, False)),
     ([True], [False, False, False, False, True], [True], [True])),
    ("n12.png", lambda i: (c.materiau_repere(i), [attendre_t_captures(t) for t in (2.5, 3.5, 6)]), (None, [0, 0, 1])),
    ("n12.png", lambda i: [forge_options(*a) for a in (["--forge"], ["--forge", "--forge-sans-commandes"], [],
                                                       ["--forge", "--mdo"], ["--forge", "--amelioration"], ["--mdo"])]
     + [forge_options("--forge", ev=ev_test(en_cours=False)), forge_options("--forge", ev=None)],
     [(True, True), (True, False), (False, True), "refus", "refus", "refus", "refus", "refus"]),
    ("n12.png", lambda i: bilan_forge(),
     ([], ["Forge : bois +0, pierre +0, argile +0, rune +12 ; commandes : 2 ; choix sans tap : 0 ; points : 300/4500"])),
]

erreurs = 0
for nom, f, voulu in ATTENDU:
    lu = f(img(nom))
    ok = lu == voulu
    erreurs += not ok
    print(f"{'ok ' if ok else 'ERR'} {nom:28} {lu}" + ("" if ok else f"   (attendu {voulu})"))
print(f"{len(ATTENDU) - erreurs}/{len(ATTENDU)} bons")
sys.exit(1 if erreurs else 0)
