#!/usr/bin/env python3
"""
Images officielles pour l'interface (fiches des compos, cartes de l'analyse), prises dans le jeu du joueur (son
BlueStacks) : le bot ne livre AUCUNE image de Supercell. Elles vont dans ressources_jeu/images/ (dossier local, à ne
pas partager), à leur taille d'origine, coins arrondis transparents :
    troupes/<GlobalID>.png    troupes et engins de siège (4000xxx)
    sorts/<GlobalID>.png      sorts (26000xxx)
    heros/heros_<rang>.png    héros (rang dans heroes.csv)
    batiments/<nom>.png       village principal : hdv, ouvrier, labo, forge, animalerie ; base des ouvriers (seulement
                              si le jeu y est déjà : jamais de changement de village) : mdo, ouvrier_mdo, labo_mdo

    python images_jeu.py              récupère les images (bot arrêté, jeu ouvert sur le village)
    python images_jeu.py --verifier   contrôles sans BlueStacks, sur les captures de outils/captures_test/

Chemin, en lecture seule :
  1. accueil, aucun toucher : bâtiment principal sous le badge d'expérience, icônes des ouvriers et du labo
     au-dessus de « Construire » ;
  2. « Construire » : icônes des onglets du panneau, puis sa croix. Jamais un toucher d'onglet ni de ligne (une ligne
     ouvre directement « Améliorer … au niveau N ? ») ;
  3. village principal seulement : « Combattre » -> « Modifier l'armée » -> case vide de la boîte des troupes, des
     sorts, puis des engins (ouvre la liste de choix en bas), carte de chaque héros (ouvre la fenêtre « Héros »). Sur
     chaque bouton « i » : fenêtre d'infos, icône en haut à gauche, nom dans le titre (lu par OCR, relié aux tables du
     jeu), puis RETOUR.
Seuls touchers : « Construire », la croix du panneau, « Combattre », « Modifier l'armée » (texte lu), l'onglet
« Mon armée », une case vide (vérifiée), les cartes des héros, les boutons « i » (repérés à l'image), des glissés dans
la liste, RETOUR, et les fenêtres connues du bot (coc_bot.gerer_fenetre). Jamais : une case de troupe (entraîner),
« - », corbeilles, « Améliorer » / « Booster », cases à cocher des héros, « Voir », « Combat », onglets et lignes du
panneau. Sur « Connexion perdue - Un autre appareil se connecte » : arrêt immédiat, sans toucher ni RETOUR (le joueur
joue sur un autre appareil).
"""
import json, os, re, shutil, socket, sys, time
from difflib import SequenceMatcher

import cv2
import numpy as np

import coc_bot as c

ICI = os.path.dirname(os.path.abspath(__file__))
DOSSIER = os.path.join(ICI, "ressources_jeu", "images")
ANCIEN = os.path.join(ICI, "ressources_jeu", "troupes")          # rangement d'avant (images_troupes.py)
REGLAGES = os.path.join(ICI, "interface_reglages.json")
CAPTURES = os.path.join(ICI, "outils", "captures_test")
CLE = re.compile(r"(troupes|sorts|heros|batiments)/[a-z0-9_]{1,40}")    # = chemins servis par l'interface
AUTRE = "Le jeu est ouvert sur un autre appareil : réessaie plus tard"
MODIFIER_ARMEE = (31, 780, 300, 890)              # menu « Combattre » : bouton vert « Modifier l'armée »
ONGLET_MON_ARMEE = (320, 90)
# case vide de chaque boîte de « Mon armée » : (point touché, zone qui doit être vide)
BOITES = {"troupes": ((1500, 305), (1445, 250, 1555, 360)),
          "sorts": ((1175, 530), (1120, 475, 1230, 585)),
          "engins": ((1500, 530), (1445, 475, 1555, 585))}
CARTES_HEROS = (107, 270, 432, 595)               # x des cartes des héros (touchées à y = 420)
ZONE_CHOIX = (60, 540, 1560, 870)                 # liste de choix (boutons « i » touchés seulement là)
ZONE_HEROS = (0, 140, 1200, 560)                  # fenêtre « Héros » ouverte par une carte
ZONE_ICONE = (180, 166, 254, 240)                 # fenêtre d'infos : icône en haut à gauche (74 x 74)
ZONE_CROIX_INFOS = (1350, 20, 1480, 130)          # croix de la fenêtre d'infos (celle de l'armée est à x = 1545)
PRODUCTION = {"Barracks", "Dark Barracks", "Siege Workshop", "Squad Barracks",
              "Spell Factory", "Dark Spell Factory"}
# accueil : bâtiment principal sous le badge d'expérience (le bas du badge déborde un peu en haut à gauche), icônes
# des ouvriers et du labo au-dessus de « Construire » (sur la carte du village)
ACCUEIL = {"accueil": {"hdv": (44, 58, 142, 156), "ouvrier": (1434, 636, 1478, 674), "labo": (1508, 632, 1556, 676)},
           "mdo": {"mdo": (44, 58, 142, 156), "ouvrier_mdo": (1434, 636, 1478, 678),
                   "labo_mdo": (1506, 632, 1556, 678)}}
# panneau « Construire » ouvert, quel que soit l'onglet affiché : icônes des onglets (fond uni du panneau, gardées
# de préférence à celles de l'accueil)
PANNEAU = {"accueil": {"ouvrier": (1203, 808, 1243, 850), "labo": (1308, 806, 1356, 850),
                       "forge": (1404, 814, 1464, 868), "animalerie": (1525, 806, 1569, 850)},
           "mdo": {"ouvrier_mdo": (1254, 808, 1296, 850), "labo_mdo": (1470, 806, 1516, 850)}}
PROGRES = None                                    # progres(texte) de capturer() : journal de l'interface


def dire(texte):
    c.log(texte)
    if PROGRES:
        try:
            PROGRES(texte)
        except Exception:
            pass


# ---------------------------------------------------------------------------------------------------------
#  Appareil, garde « autre appareil »
# ---------------------------------------------------------------------------------------------------------
class AutreAppareil(RuntimeError):
    pass


autre_appareil = c.autre_appareil


def capture():
    """Capture de l'écran ; lève AutreAppareil sur « Connexion perdue » (plus aucun toucher ni RETOUR ensuite)."""
    img = c.capture()
    if autre_appareil(img):
        raise AutreAppareil(AUTRE)
    return img


def choisir_appareil():
    """c.DEVICE comme pour le bot : réglage « appareil » de l'interface, sinon l'instance BlueStacks du réglage
    « instance » (bluestacks.py), sinon ADB_SERIAL, sinon choix automatique (coc_bot.resoudre_appareil, qui vérifie
    le numéro et prend l'adb de BlueStacks)."""
    try:
        with open(REGLAGES, encoding="utf-8") as f:
            r = json.load(f)
    except (OSError, ValueError):
        r = {}
    r = r if isinstance(r, dict) else {}
    serie, instance = str(r.get("appareil") or "").strip(), str(r.get("instance") or "").strip()
    if not serie and instance:
        try:
            import bluestacks
            serie = bluestacks.choisir_appareil(instance)[1] or ""
        except Exception:                         # bluestacks.py absent ou BlueStacks introuvable : automatique
            pass
    c.resoudre_appareil(serie)


# ---------------------------------------------------------------------------------------------------------
#  Lecture des images (sans toucher à rien)
# ---------------------------------------------------------------------------------------------------------
def boutons_info(img, zone=(0, 0, 1600, 900)):
    """Boutons « i » bleus (carré bleu, « i » blanc vertical au centre) : [(x, y)] de haut en bas, de gauche à droite."""
    x0, y0, x1, y1 = zone
    z = img[y0:y1, x0:x1]
    hsv = cv2.cvtColor(z, cv2.COLOR_BGR2HSV)
    bleu = ((hsv[..., 0] >= 95) & (hsv[..., 0] <= 118) & (hsv[..., 1] > 60) & (hsv[..., 2] > 120))
    # 3 x 3 seulement : en 5 x 5 le « i » du Prince gargouille (bleu lui aussi) se collait à son portrait
    bleu = cv2.morphologyEx(bleu.astype(np.uint8) * 255, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    blanc = z.min(axis=2) > 200
    n, _, st, _ = cv2.connectedComponentsWithStats(bleu)
    res = []
    for k in range(1, n):
        x, y, w, h, _ = st[k]
        if not (20 <= w <= 48 and 20 <= h <= 48 and 0.75 < w / h < 1.33):
            continue
        b = blanc[y:y + h, x:x + w]
        ys, xs = np.nonzero(b[2:-2, 2:-2])
        if len(xs) < 15:
            continue
        # le « i » : trait blanc plus haut que large, centré
        if (ys.max() - ys.min() + 1 > 0.45 * h and xs.max() - xs.min() + 1 < 0.4 * w
                and abs(xs.mean() + 2 - w / 2) < 0.15 * w and 0.05 < b.mean() < 0.35):
            res.append((x0 + x + w // 2, y0 + y + h // 2))
    return sorted(res, key=lambda p: (round(p[1] / 40), p[0]))


def fenetre_infos(img):
    """Fenêtre d'infos d'une troupe / d'un héros ouverte (sa croix rouge en haut à droite) ?"""
    x0, y0, x1, y1 = ZONE_CROIX_INFOS
    return c.croix_rouge(img[y0:y1, x0:x1]) is not None


def bouton_modifier(img):
    """Menu « Combattre » : centre du bouton vert « Modifier l'armée » (en bas à gauche, texte lu) ou None."""
    for (x, y, w, h, centre) in c.boutons_verts(img):
        texte = c.nom_simple(c.ocr_clair(img, (x + w * 0.3, y, x + w, y + h), psm=6))
        if (x >= MODIFIER_ARMEE[0] - 10 and y >= MODIFIER_ARMEE[1] and x + w <= MODIFIER_ARMEE[2]
                and y + h <= MODIFIER_ARMEE[3] and ("modifier" in texte or "armee" in texte)):
            return centre                                 # lu « Modifier l'aRnMée » : un des deux mots suffit
    return None


def armee_ouverte(img):
    return c.cherche(img, "armee_mon_armee", zone=(150, 40, 520, 140), seuil=0.85) is not None


def armee_libre(img):
    """Écran de l'armée sans rien par-dessus (liste de choix, fenêtre : sa croix rouge est alors assombrie)."""
    return armee_ouverte(img) and c.croix_rouge(img[30:140, 1490:1600]) is not None


def case_vide(img, zone):
    """Case de « Mon armée » sans icône : fond brun sombre (une icône est claire)."""
    x0, y0, x1, y1 = zone
    return cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)[..., 2].mean() < 120


def titre(img):
    """Nom lu dans le titre « Barbare Niveau 9 », « Golem météorique (verrouillé) », « Amélioration de votre
    Championne royale au Niveau 43 » (en cours d'amélioration). « Niveau » lu parfois « \\iveau »."""
    return nom_titre(c.ocr_clair(img, c.ZONE_TITRE))


def nom_titre(t):
    t = re.sub(r"^.*?\bvotre\s+", "", t, flags=re.I)
    return re.split(r"\S?iveau|\s+au\b|[({\[]|verrouill", t, flags=re.I)[0].strip()


def arrondi(bgr):
    """Image BGRA à coins arrondis transparents (rayon : 1/7 du petit côté), taille d'origine."""
    h, w = bgr.shape[:2]
    r = min(h, w) // 7
    alpha = np.zeros((h, w), np.uint8)
    cv2.rectangle(alpha, (r, 0), (w - 1 - r, h - 1), 255, -1)
    cv2.rectangle(alpha, (0, r), (w - 1, h - 1 - r), 255, -1)
    for cx in (r, w - 1 - r):
        for cy in (r, h - 1 - r):
            cv2.circle(alpha, (cx, cy), r, 255, -1, cv2.LINE_AA)
    return np.dstack([bgr, alpha])


def icone(img):
    """Icône de la fenêtre d'infos (74 x 74, BGRA)."""
    x0, y0, x1, y1 = ZONE_ICONE
    return arrondi(img[y0:y1, x0:x1])


def decoupe(img, zone):
    """Morceau de l'écran (BGRA arrondi), ou None si la zone est unie (rien d'affiché là)."""
    x0, y0, x1, y1 = zone
    z = img[y0:y1, x0:x1]
    return arrondi(z) if z.size and z.std() > 12 else None


_CATALOGUE = {}


def catalogue():
    """Nom français simplifié -> clés d'image : GlobalID des troupes / sorts qu'on peut former, heros_<rang>."""
    if not _CATALOGUE:
        from analyse import table
        with open(os.path.join(ICI, "donnees", "jeu", "noms_fr.json"), encoding="utf-8") as f:
            fr = json.load(f)
        for nom_table in ("characters", "spells"):
            for o in table(nom_table):
                l = o["lv"][0]
                nom = fr.get(l.get("TID"))
                if (nom and l.get("ProductionBuilding") in PRODUCTION and l.get("Deprecated") != "TRUE"
                        and l.get("DisableProduction") != "TRUE"):
                    _CATALOGUE.setdefault(c.nom_simple(nom), []).append(l["GlobalID"])
        for i, o in enumerate(table("heroes")):
            nom = fr.get(o["lv"][0].get("TID"))
            if nom:
                _CATALOGUE.setdefault(c.nom_simple(nom), []).append(f"heros_{i}")
    return _CATALOGUE


def identifier(nom):
    """Nom lu (OCR un peu flou toléré) -> clés d'image ([] si rien d'assez proche)."""
    lu = c.nom_simple(nom)
    if len(lu) < 3:
        return []
    score, cle = max((SequenceMatcher(None, lu, k).ratio(), k) for k in catalogue())
    return catalogue()[cle] if score >= 0.8 else []


def categorie(cle):
    """Clé d'un catalogue -> dossier : heros_<rang> -> heros, 26000xxx -> sorts, 4000xxx -> troupes."""
    return "heros" if cle.startswith("heros_") else "sorts" if cle.startswith("26") else "troupes"


# ---------------------------------------------------------------------------------------------------------
#  Navigation
# ---------------------------------------------------------------------------------------------------------
def attendre(test, delai=4.0, pas=0.4):
    """Capture jusqu'à test(img) vrai : img, ou None au bout du délai."""
    fin = time.time() + delai
    while True:
        img = capture()
        if test(img):
            return img
        if time.time() > fin:
            return None
        time.sleep(pas)


def aller_accueil(delai=90):
    """Écran d'accueil (village principal ou MDO) : (écran, img). Fenêtres connues du bot fermées, RETOUR sur un écran
    connu (armée, menu…) ; écran inconnu (chargement après « Recharger le jeu ») : attendu 15 s avant RETOUR."""
    fin, inconnu = time.time() + delai, time.time()
    while time.time() < fin:
        img = capture()
        e = c.ecran(img)
        if e in ("accueil", "mdo"):
            return e, img
        if c.gerer_fenetre(e, img):
            inconnu = time.time()
            continue
        if e or time.time() - inconnu > 15:
            c.back()
            inconnu = time.time()
        time.sleep(1.5)
    raise RuntimeError("écran du village introuvable : ouvre le village dans le jeu, puis relance")


def lire_infos(x, y):
    """Touche le « i » en (x, y), lit la fenêtre d'infos puis la ferme (RETOUR) : (nom, icône, capture) ou None."""
    c.tap(x, y)
    img = attendre(fenetre_infos, 4)
    if img is None:
        dire(f"  « i » en ({x}, {y}) : pas de fenêtre d'infos")
        return None
    # la fenêtre s'ouvre en zoomant et l'icône d'une troupe arrive après (case grise) : icône en couleur et immobile
    x0, y0, x1, y1 = ZONE_ICONE
    avant, fin, prete = None, time.time() + 5, False
    while not prete and time.time() < fin:
        time.sleep(0.3)
        img = capture()
        z = img[y0:y1, x0:x1].astype(int)
        prete = avant is not None and icone_prete(img, avant)
        avant = z
    nom, ico = titre(img), icone(img)
    c.back()
    if attendre(lambda i: not fenetre_infos(i), 4) is None:
        c.back()
        if attendre(lambda i: not fenetre_infos(i), 4) is None:
            raise RuntimeError("la fenêtre d'infos ne se ferme pas")
    if not prete:
        dire(f"  « {nom} » : icône pas affichée à temps, ignorée")
        return None
    return nom, ico, img


def icone_prete(img, avant):
    """Icône de la fenêtre d'infos affichée : en couleur (la case d'attente est grise) et comme sur la capture
    d'avant (avant : même zone, en int)."""
    x0, y0, x1, y1 = ZONE_ICONE
    z = img[y0:y1, x0:x1]
    return (np.abs(z.astype(int) - avant).mean() < 3
            and cv2.cvtColor(z, cv2.COLOR_BGR2HSV)[..., 1].mean() > 60)


def empreinte(gris, x, y):
    """Morceau 80 x 60 de la case à gauche du « i » (bord de l'écran : complété en noir)."""
    return cv2.copyMakeBorder(gris, 100, 100, 100, 100, cv2.BORDER_CONSTANT)[y + 100:y + 160,
                                                                             x + 100:x + 180].astype(np.float32)


def meme(a, b):
    return cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0, 0] > 0.9


class Recolte:
    def __init__(self):
        self.images, self.inconnus = {}, []          # « catégorie/clé » -> image BGRA

    def ajouter(self, res):
        if not res:
            return
        nom, ico, img = res
        cles = identifier(nom)
        if not cles:
            self.inconnus.append(nom)
            dire(f"  ? « {nom} » : nom inconnu, image ignorée (capture dans a_verifier/)")
            c.garder(img, c.A_VERIFIER_DIR, "troupe_inconnue")
            return
        for k in cles:
            self.images[f"{categorie(k)}/{k}"] = ico
        dire(f"  {nom} -> {', '.join(cles)}")

    def decouper(self, img, zones):
        for cle, zone in zones.items():
            ico = decoupe(img, zone)
            if ico is None:
                dire(f"  bâtiment {cle} : rien à l'écran, passé")
                continue
            self.images[f"batiments/{cle}"] = ico
            dire(f"  bâtiment {cle}")


def lire_panneau(rec, e):
    """« Construire » -> icônes des onglets -> croix du panneau. Aucun toucher d'onglet ni de ligne."""
    c.tap(*c.CONSTRUIRE)
    if attendre(c.panneau_ouvert, 10) is None:            # BlueStacks parfois lent (vu le 09/12 : ouvert après 13 s)
        dire("  panneau « Construire » pas ouvert : icônes des onglets passées")
        if aller_accueil(delai=30)[0] != e:               # panneau ouvert en retard : fermé par gerer_fenetre
            raise RuntimeError("écran inattendu après « Construire »")
        return
    time.sleep(0.8)                                       # fin du glissement du panneau
    img = capture()
    if not c.panneau_ouvert(img):
        raise RuntimeError("panneau « Construire » refermé tout seul")
    rec.decouper(img, PANNEAU[e])
    c.tap(*c.PANNEAU_X)
    if attendre(lambda i: c.ecran(i) == e, 5) is None:
        raise RuntimeError("panneau « Construire » pas refermé")


def parcourir_liste(rec, quoi):
    """Liste de choix ouverte : chaque « i » une fois (empreinte de la case), puis glissé vers la gauche."""
    vus, avant = [], None
    for _ in range(15):
        img = capture()
        gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        for x, y in boutons_info(img, ZONE_CHOIX):
            emp = empreinte(gris, x - 100, y + 20)
            if any(meme(v, emp) for v in vus):
                continue
            vus.append(emp)
            rec.ajouter(lire_infos(x, y))
        x0, y0, x1, y1 = ZONE_CHOIX
        petit = cv2.resize(gris[y0:y1, x0:x1], (150, 40)).astype(int)
        if avant is not None and np.abs(petit - avant).mean() < 2:
            break                                         # bout de la liste
        avant = petit
        c.glisser(1300, 800, 600, 800, 1500)              # lent : pas d'élan (≈ 800 px de défilement)
        time.sleep(1.2)
    dire(f"  {quoi} : {len(vus)} cases lues")


def fermer_jusqua(test, essais=3):
    """RETOUR jusqu'à test(img) : img ou None."""
    for _ in range(essais):
        capture()                                         # « Connexion perdue » : arrêt avant le RETOUR
        c.back()
        img = attendre(test, 3)
        if img is not None:
            return img
    return None


def aller_armee():
    """Accueil du village principal -> « Combattre » -> « Modifier l'armée » -> onglet « Mon armée »."""
    c.tap(*c.COMBATTRE)
    if attendre(lambda i: c.ecran(i) == "menu", 6) is None:
        raise RuntimeError("le menu « Combattre » ne s'est pas ouvert")
    img = attendre(lambda i: bouton_modifier(i) is not None, 4)   # le menu glisse encore un peu après son titre
    if img is None:
        raise RuntimeError("bouton « Modifier l'armée » introuvable dans le menu « Combattre »")
    c.tap(*bouton_modifier(img))
    if attendre(armee_libre, 6) is None:
        raise RuntimeError("l'écran de l'armée ne s'est pas ouvert")
    c.tap(*ONGLET_MON_ARMEE)
    time.sleep(1.2)


def lire_boites(rec):
    for quoi, (point, zone) in BOITES.items():
        img = capture()
        if not armee_libre(img):
            raise RuntimeError(f"écran de l'armée pas dans l'état attendu avant les {quoi}")
        if not case_vide(img, zone):
            dire(f"  {quoi} : pas de case vide dans la boîte (armée pleine de types différents) -> passés")
            continue
        c.tap(*point)
        if attendre(lambda i: len(boutons_info(i, ZONE_CHOIX)) > 0, 4) is None:
            dire(f"  {quoi} : liste de choix pas ouverte -> passés")
            continue
        parcourir_liste(rec, quoi)
        if fermer_jusqua(armee_libre) is None:
            raise RuntimeError(f"liste des {quoi} pas refermée")


def lire_heros(rec):
    """Carte de chaque héros -> fenêtre « Héros » : son « i » et ceux des héros libres (déjà lus : sautés)."""
    lus = []
    for x in CARTES_HEROS:
        if not armee_libre(capture()):
            raise RuntimeError("écran de l'armée pas dans l'état attendu avant les héros")
        c.tap(x, 420)
        img = attendre(lambda i: len(boutons_info(i, ZONE_HEROS)) > 0, 3)
        if img is None:
            if attendre(armee_libre, 2) is None:          # carte vide ou verrouillée : rien ne doit être ouvert
                raise RuntimeError("écran inattendu après la carte d'un héros")
            continue
        gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        for bx, by in boutons_info(img, ZONE_HEROS):
            # même héros d'une carte à l'autre : même portrait à gauche du « i »
            emp = empreinte(gris, bx - 80, by - 5)
            if any(meme(v, emp) for v in lus):
                continue
            lus.append(emp)
            rec.ajouter(lire_infos(bx, by))
        if fermer_jusqua(armee_libre) is None:
            raise RuntimeError("fenêtre des héros pas refermée")


# ---------------------------------------------------------------------------------------------------------
#  Enregistrement
# ---------------------------------------------------------------------------------------------------------
def ecrire(cle, img):
    """ressources_jeu/images/<catégorie>/<clé>.png (imencode : chemin Windows avec accents accepté)."""
    assert CLE.fullmatch(cle), cle
    chemin = os.path.join(DOSSIER, *cle.split("/")) + ".png"
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "wb") as f:
        f.write(cv2.imencode(".png", img)[1].tobytes())


def migrer():
    """Une fois : ressources_jeu/troupes/ (images_troupes.py) -> images/troupes|sorts|heros/, puis dossier supprimé
    s'il est vide. Une image déjà rangée au nouvel endroit est gardée."""
    if not os.path.isdir(ANCIEN):
        return
    for f in os.listdir(ANCIEN):
        m = re.fullmatch(r"(\d{7,8}|heros_\d+)\.png", f)
        if not m:
            continue
        dest = os.path.join(DOSSIER, categorie(m[1]), f)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if os.path.exists(dest):
            os.remove(os.path.join(ANCIEN, f))
        else:
            os.replace(os.path.join(ANCIEN, f), dest)
    try:
        os.rmdir(ANCIEN)
    except OSError:
        pass                                              # autre chose dedans : laissé


def capturer(progres=None):
    """Récupère les images dans le jeu du joueur (bot arrêté) : (réussi, message) ; ne lève jamais.
    progres(texte) reçoit chaque étape et chaque image (journal de l'interface)."""
    global PROGRES
    PROGRES = progres
    verrou = socket.socket()
    try:
        verrou.bind(("127.0.0.1", c.PORT_VERROU))      # le bot ne peut pas démarrer pendant ce temps
    except OSError:
        verrou.close()
        return False, "Le bot tourne : arrête-le d'abord (la récupération navigue dans le jeu)."
    rec, gemmes, erreur, village, rentrer = Recolte(), None, None, None, True
    try:
        migrer()
        choisir_appareil()
        c.connecter()
        dire(f"Images du jeu ({c.DEVICE}) : ne touche pas au jeu jusqu'à la fin")
        village, img = aller_accueil()
        if village == "accueil":
            gemmes = c.lire_nombre_vote(img, c.ZONES_ACCUEIL["gemmes"])
        dire("Bâtiments : écran d'accueil")
        rec.decouper(img, ACCUEIL[village])
        dire("Bâtiments : onglets du panneau « Construire »")
        lire_panneau(rec, village)
        if village == "accueil":
            dire("Troupes, sorts et héros : écran de l'armée")
            aller_armee()
            lire_boites(rec)
            lire_heros(rec)
    except AutreAppareil:
        erreur, rentrer = AUTRE, False                    # plus aucun toucher : le joueur est sur l'autre appareil
    except c.TelephoneAbsent as e:
        erreur, rentrer = f"BlueStacks injoignable ({e}). Ouvre BlueStacks et le jeu, puis réessaie", False
    except Exception as e:                                # écran inattendu : on rentre au village quand même
        erreur = str(e)
    if rentrer:
        try:
            dire("Retour à l'accueil")
            e, img = aller_accueil(delai=40)
            if gemmes is not None and e == "accueil":
                apres = c.lire_nombre_vote(img, c.ZONES_ACCUEIL["gemmes"])
                if apres is not None and apres < gemmes:
                    dire(f"  ! gemmes lues {apres} (avant {gemmes}) : à vérifier dans le jeu")
        except AutreAppareil:
            erreur = erreur or AUTRE
        except Exception as e:
            erreur = erreur or str(e)
    verrou.close()
    try:
        for cle, img in rec.images.items():
            ecrire(cle, img)
    except OSError as e:
        erreur = erreur or f"écriture impossible dans ressources_jeu/images/ ({e})"
    compte = {k: sum(cle.startswith(k + "/") for cle in rec.images)
              for k in ("troupes", "sorts", "heros", "batiments")}
    texte = (f"{len(rec.images)} images enregistrées dans ressources_jeu/images/ (troupes {compte['troupes']}, "
             f"sorts {compte['sorts']}, héros {compte['heros']}, bâtiments {compte['batiments']})")
    if village == "mdo":
        texte += " ; troupes, sorts et héros : relance depuis le village principal"
    if rec.inconnus:
        texte += f" ; {len(rec.inconnus)} noms non reconnus ({', '.join(rec.inconnus[:5])})"
    if erreur:
        return False, f"Arrêt : {erreur}. " + texte
    return len(rec.images) > 0, texte


# ---------------------------------------------------------------------------------------------------------
#  Contrôles hors ligne
# ---------------------------------------------------------------------------------------------------------
def verifier():
    lire = lambda nom: cv2.imread(os.path.join(CAPTURES, nom))
    # boutons « i » : liste des troupes (armée pleine : cases grises), sorts, engins, fenêtre des héros
    choix = boutons_info(lire("troupes_choix_plein.png"), ZONE_CHOIX)
    assert len(choix) == 18 and any(abs(x - 985) < 3 and abs(y - 569) < 3 for x, y in choix)   # « i » du Barbare
    gris = cv2.cvtColor(lire("troupes_choix_plein.png"), cv2.COLOR_BGR2GRAY)
    emps = [empreinte(gris, x - 100, y + 20) for x, y in choix] + [empreinte(gris, -30, 860)]   # bord : pas d'erreur
    assert all(e.shape == (60, 80) for e in emps) and sum(meme(emps[0], e) for e in emps) == 1
    assert len(boutons_info(lire("troupes_choix_sorts.png"), ZONE_CHOIX)) == 17
    assert len(boutons_info(lire("troupes_choix_engins.png"), ZONE_CHOIX)) == 5
    assert len(boutons_info(lire("troupes_heros_choix.png"), ZONE_HEROS)) == 4
    assert len(boutons_info(lire("troupes_heros_choix_mp.png"), ZONE_HEROS)) == 4   # « i » collé au portrait bleu
    # rien de pris pour un « i » ailleurs (icônes bleues de l'armée, livre de recettes, fenêtre d'infos)
    for nom in ("troupes_mon_armee.png", "troupes_livre_recettes.png", "troupes_info_barbare.png"):
        assert boutons_info(lire(nom)) == [], nom
    m = bouton_modifier(lire("troupes_menu_combattre.png"))
    assert m and 100 < m[0] < 150 and 830 < m[1] < 870, m
    assert bouton_modifier(lire("troupes_mon_armee.png")) is None
    # écran de l'armée, cases vides des boîtes (armée de test : 2 troupes, 2 sorts, 1 engin)
    armee = lire("troupes_mon_armee.png")
    assert armee_libre(armee) and not armee_ouverte(lire("troupes_info_barbare.png"))
    assert not any(armee_libre(lire(n)) for n in ("troupes_choix_plein.png", "troupes_heros_choix.png",
                                                  "troupes_info_heros.png"))
    assert all(case_vide(armee, z) for _, z in BOITES.values())
    assert not case_vide(armee, (700, 250, 815, 360)) and not case_vide(armee, (1272, 475, 1388, 585))
    # fenêtres d'infos : titre -> clé d'image -> dossier, icône 74 x 74 sans agrandissement
    for nom, cle, cat in (("troupes_info_barbare.png", "4000000", "troupes"),
                          ("troupes_info_sort.png", "26000000", "sorts"), ("troupes_info_heros.png", "heros_0", "heros"),
                          ("troupes_info_verrouille.png", "4000177", "troupes"),
                          ("troupes_info_amelioration.png", "heros_4", "heros")):
        img = lire(nom)
        assert fenetre_infos(img), nom
        assert cle in identifier(titre(img)), (nom, titre(img), identifier(titre(img)))
        assert categorie(cle) == cat and CLE.fullmatch(f"{cat}/{cle}")
        ico = icone(img)
        assert ico.shape == (74, 74, 4) and ico[0, 0, 3] == 0 and ico[37, 37, 3] == 255
        assert np.array_equal(ico[..., :3], img[166:240, 180:254])
    for nom in ("troupes_mon_armee.png", "troupes_choix_plein.png", "troupes_heros_choix.png"):
        assert not fenetre_infos(lire(nom)), nom
    # icône affichée (en couleur, immobile) ; case grise d'attente : pas encore
    img = lire("troupes_info_barbare.png")
    x0, y0, x1, y1 = ZONE_ICONE
    assert icone_prete(img, img[y0:y1, x0:x1].astype(int))
    img[y0:y1, x0:x1] = 160
    assert not icone_prete(img, img[y0:y1, x0:x1].astype(int))
    assert decoupe(img, ZONE_ICONE) is None                       # zone unie : pas d'image
    # bâtiments : accueil (0 toucher) et onglets du panneau, sur l'écran attendu, ni unis ni vides
    for nom, ecr, zones in (("amelio_accueil_0sur6.png", "accueil", ACCUEIL["accueil"]),
                            ("mdo_accueil_1sur3.png", "mdo", ACCUEIL["mdo"]),
                            ("amelio_panneau_haut.png", None, PANNEAU["accueil"]),
                            ("amelio_labo_liste.png", None, PANNEAU["accueil"]),
                            ("amelio_familiers.png", None, PANNEAU["accueil"]),
                            ("mdo_panneau_haut.png", None, PANNEAU["mdo"])):
        img = lire(nom)
        assert (c.ecran(img) == ecr) if ecr else c.panneau_ouvert(img), nom
        for cle, (x0, y0, x1, y1) in zones.items():
            ico = decoupe(img, (x0, y0, x1, y1))
            assert ico is not None and ico.shape == (y1 - y0, x1 - x0, 4), (nom, cle)
            assert CLE.fullmatch(f"batiments/{cle}"), cle
    # même icône d'onglet quel que soit l'onglet affiché (onglet actif plus clair : 0,77 à 1 mesuré)
    g = lambda nom, z: cv2.cvtColor(lire(nom)[z[1]:z[3], z[0]:z[2]], cv2.COLOR_BGR2GRAY).astype(np.float32)
    for cle, z in PANNEAU["accueil"].items():
        a = g("amelio_panneau_haut.png", z)
        assert all(cv2.matchTemplate(a, g(n, z), cv2.TM_CCOEFF_NORMED)[0, 0] > 0.7
                   for n in ("amelio_labo_liste.png", "amelio_familiers.png")), cle
    # « Connexion perdue / Un autre appareil » : capture() lève avant tout toucher ou RETOUR, même pendant le retour
    autre = lire("autre_appareil.png")
    assert autre_appareil(autre) and not any(autre_appareil(lire(n)) for n in (
        "amelio_accueil_0sur6.png", "mdo_accueil_1sur3.png", "troupes_mon_armee.png", "inactivite.png"))
    touches = []
    vrais = (c.capture, c.tap, c.back, c.glisser)
    c.capture, c.tap, c.back, c.glisser = (lambda: autre.copy(), lambda *a: touches.append(a),
                                           lambda *a: touches.append(a), lambda *a: touches.append(a))
    try:
        for f in (aller_accueil, lambda: fermer_jusqua(armee_libre), lambda: lire_panneau(Recolte(), "accueil")):
            try:
                f()
                raise AssertionError("pas d'arrêt sur « autre appareil »")
            except AutreAppareil as e:
                assert str(e) == AUTRE
        # lire_panneau touche « Construire » d'abord (écran d'accueil vérifié avant) : rien d'autre ensuite
        assert touches == [c.CONSTRUIRE], touches
    finally:
        c.capture, c.tap, c.back, c.glisser = vrais
    # rangement : clés -> dossiers ; migration de l'ancien dossier (sans écraser une image déjà rangée)
    import tempfile
    global DOSSIER, ANCIEN
    vrai = DOSSIER, ANCIEN
    with tempfile.TemporaryDirectory() as t:
        DOSSIER, ANCIEN = os.path.join(t, "images"), os.path.join(t, "troupes")
        try:
            os.makedirs(ANCIEN)
            os.makedirs(os.path.join(DOSSIER, "troupes"))
            for f in ("4000000.png", "26000098.png", "heros_4.png", "4000008.png"):
                open(os.path.join(ANCIEN, f), "w").write("ancien")
            open(os.path.join(DOSSIER, "troupes", "4000008.png"), "w").write("nouveau")
            migrer()
            assert not os.path.exists(ANCIEN)
            assert sorted(os.listdir(DOSSIER)) == ["heros", "sorts", "troupes"]
            assert open(os.path.join(DOSSIER, "troupes", "4000008.png")).read() == "nouveau"
            assert os.listdir(os.path.join(DOSSIER, "sorts")) == ["26000098.png"]
            ecrire("batiments/labo", np.zeros((4, 4, 4), np.uint8))
            assert cv2.imread(os.path.join(DOSSIER, "batiments", "labo.png"), cv2.IMREAD_UNCHANGED).shape == (4, 4, 4)
            for faux in ("../x", "batiments/Labo", "autre/labo", "troupes/4000000.png"):
                try:
                    ecrire(faux, np.zeros((4, 4, 4), np.uint8))
                    raise RuntimeError(faux)
                except AssertionError:
                    pass
        finally:
            DOSSIER, ANCIEN = vrai
    # chaque troupe / sort / engin des compos se retrouve à partir de son nom français
    with open(os.path.join(ICI, "donnees", "compos.json"), encoding="utf-8") as f:
        compos = json.load(f)["compos"]
    for cp in compos:
        for t in cp["troupes"] + cp["sorts"] + ([cp["engin"]] if cp["engin"] else []):
            assert str(t["id"]) in identifier(t["nom"]), t
        for h in cp["heros"]:
            assert identifier(h) and identifier(h)[0].startswith("heros_"), h
    lus = ("DRagonN \\iveau 10", "Amélioration de votRe SORT de RéSURReCTION au",   # OCR en direct (08/12)
           "BRigade BarbaRres et arcHèRes Niveau 1", "Golem météorique (verrouillé)")
    assert [nom_titre(t) for t in lus] == ["DRagonN", "SORT de RéSURReCTION", "BRigade BarbaRres et arcHèRes",
                                           "Golem météorique"]
    assert identifier("DRagonN") == ["4000008"] and identifier("SORT de RéSURReCTION") == ["26000098"]
    assert identifier("Roi des barbares") == ["heros_0"] and identifier("Barbare") == ["4000000"]
    assert identifier("Électro-dragon") == ["4000059"] and identifier("xx") == []
    print("images_jeu : contrôles OK")


if __name__ == "__main__":
    if "--verifier" in sys.argv:
        verifier()
        sys.exit(0)
    ok, texte = capturer()
    print(texte)
    sys.exit(0 if ok else 1)
