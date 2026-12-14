"""Événement d'assemblage (« Forge », 10-22/12/2026) : dates, lecture des cartes de choix, priorités, boutons sûrs.

Fonctions pures, sans adb : importé par coc_bot.py et par interface.py. cv2 / numpy ne sont importés que dans
part_rouge (l'interface reste légère). Tout ce qui dépend de l'écran réel est dans donnees/evenement_forge.json
(zone null = pas encore calibrée) ; tant que "calibre" est false, le bot observe sans toucher.
"""
import datetime, json, os, re

FICHIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "donnees", "evenement_forge.json")
MATERIAUX = ("bois", "pierre", "argile", "rune")      # ordre de la barre d'inventaire

# « 268/1000 », « 268 / 1 000 » (espaces des milliers tolérés)
_NOMBRE = r"\d+(?:[ .  ]\d{3})*"
_FRACTION = re.compile(rf"(?<!\d)({_NOMBRE})\s*/\s*({_NOMBRE})(?!\d)")


def charger(chemin=FICHIER):
    """Description de l'événement (JSON) ; None si absent ou illisible (on fait alors comme s'il n'existait pas)."""
    try:
        with open(chemin, encoding="utf-8") as f:
            ev = json.load(f)
        for k in ("debut", "fin"):
            if datetime.datetime.fromisoformat(ev[k]).tzinfo is None:
                return None                          # date sans fuseau : comparaison impossible
        ev["ecran"], ev["mots"], ev["materiaux"]     # clés obligatoires
        return ev
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def actif(ev, maintenant=None):
    """L'événement est-il en cours (debut <= maintenant < fin) ?"""
    if not ev:
        return False
    m = maintenant or datetime.datetime.now(datetime.timezone.utc)
    return datetime.datetime.fromisoformat(ev["debut"]) <= m < datetime.datetime.fromisoformat(ev["fin"])


def date_locale(iso):
    """« 2026-12-10T08:00:00+00:00 » -> « 10/12 09:00 » (heure du PC)."""
    return f"{datetime.datetime.fromisoformat(iso).astimezone():%d/%m %H:%M}"


def part_rouge(img, zone):
    """Part des pixels rouges vifs dans zone (même masque que la croix rouge du bot)."""
    import cv2, numpy as np
    x0, y0, x1, y1 = (int(v) for v in zone)
    z = img[max(0, y0):y1, max(0, x0):x1]
    if z.size == 0:
        return 0.0
    hsv = cv2.cvtColor(z, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return float((((h <= 8) | (h >= 170)) & (s > 140) & (v > 120)).mean())


def voile_choix(img, ev):
    """1er filtre, sans OCR : disposition {"bandeau", "cartes", "tap"} dont le bandeau rouge « Choisissez une
    récompense ! » est (peut-être) affiché, sinon None. Il est plus bas à la victoire qu'en combat."""
    return next((d for d in (ev["ecran"].get("choix") or [] if ev else []) if part_rouge(img, d["bandeau"]) > 0.3), None)


def lire_fraction(texte):
    """« vous avez : 1 000/1 000 » -> (1000, 1000) ; None sans fraction."""
    m = _FRACTION.search(texte or "")
    if not m:
        return None
    return tuple(int(re.sub(r"\D", "", g)) for g in m.groups())


def interdit(texte, interdits):
    """Un mot interdit en début de mot (« gemmes » oui, « chevaucheur » ne contient pas « eur »)."""
    return any(re.search(r"(?<![a-zà-ÿ])" + re.escape(m), texte) for m in interdits)


def classer_carte(texte, ev, interdits=()):
    """Texte OCR d'une carte de choix -> {"cat": "materiau"|"ressource"|"troupes"|None, "nom", "qte", "plein",
    "interdit"}."""
    # « x180 » se lit « xi80 » ; « 200 838 » se lit « 200:838 »
    t = re.sub(r"(?<=\d):(?=\d{3})", " ", re.sub(r"\bx+[il|](?=\d)", "x1", (texte or "").lower()))
    res = {"cat": None, "nom": None, "qte": None, "plein": False, "interdit": interdit(t, interdits)}
    f = _FRACTION.search(t)
    if f:
        a, b = lire_fraction(f[0])
        res["plein"] = a >= b
        t = t[:f.start()] + " " + t[f.end():]          # « Vous avez : a/b » n'est pas la quantité gagnée
    nombres = [int(re.sub(r"\D", "", n)) for n in re.findall(_NOMBRE, t)]
    res["qte"] = max(nombres) if nombres else None
    noms = [m for m in ev["materiaux"] if re.search(rf"\b{re.escape(m)}\b", t)]
    if noms or any(m in t for m in ev["mots"]["materiau"]):
        res.update(cat="materiau", nom=noms[0] if noms else None)
    elif "élixir noir" in t or "elixir noir" in t:
        res.update(cat="ressource", nom="noir")
    elif "élixir" in t or "elixir" in t:
        res.update(cat="ressource", nom="elixir")
    elif re.search(r"\bor\b", t):
        res.update(cat="ressource", nom="or")
    elif "niv" in t:
        res["cat"] = "troupes"
    return res


def voulus(commandes, stock):
    """Matériaux dont la somme demandée par les commandes ouvertes dépasse le stock (stock inconnu = 0)."""
    besoin = {}
    for c in commandes:
        for m, q in c.items():
            besoin[m] = besoin.get(m, 0) + q
    stock = stock or {}
    return {m for m, q in besoin.items() if q > (stock.get(m) or 0)}


def rang(carte, objectif, voulus_, ev):
    """Rang d'une carte (plus petit = meilleur) ; None si inconnue ou interdite.
    forge : rune voulue 1, matériau voulu 2, rune 3, autre matériau 4, ressource 5, troupes 6, matériau plein 7
    (voulu : il en manque pour les commandes du jour).
    farm  : ressource 1, matériau 2, troupes 3, matériau plein 4."""
    cat = carte["cat"]
    if cat is None or carte["interdit"]:
        return None
    if cat == "materiau" and carte["plein"]:
        return 7 if objectif == "forge" else 4
    if objectif != "forge":
        return {"ressource": 1, "materiau": 2, "troupes": 3}[cat]
    if cat == "materiau":
        rare = ev["materiaux"].get(carte["nom"], {}).get("rare")
        if carte["nom"] in voulus_:
            return 1 if rare else 2
        return 3 if rare else 4
    return 5 if cat == "ressource" else 6


def choisir(cartes, objectif, voulus_, ev):
    """Index de la meilleure carte (égalité : la plus grande quantité) ; None si aucune n'est reconnue ou si une
    carte contient un mot interdit (overlay pas digne de confiance : aucun toucher)."""
    if any(c["interdit"] for c in cartes):
        return None
    notes = [(r, -(c["qte"] or 0), i) for i, c in enumerate(cartes)
             if (r := rang(c, objectif, voulus_, ev)) is not None]
    return min(notes)[2] if notes else None


def bouton_sur(texte, mots, interdits):
    """Bouton à toucher : un des mots, AUCUN chiffre (prix en gemmes), aucun mot interdit."""
    t = (texte or "").lower()
    if any(ch.isdigit() for ch in t) or any(m in t for m in interdits):
        return False
    return any(m in t for m in mots)
