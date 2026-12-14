#!/usr/bin/env python3
"""
Compos d'armée proposées pour chaque HDV (donnees/compos.json) et liens « Copier l'armée » du jeu.

    python compos.py --verifier     contrôles (données du jeu, places de l'armée, liens)

Lien d'armée : https://link.clashofclans.com/fr?action=CopyArmy&army=<code>. Ouvert sur BlueStacks, il affiche
l'écran « Copier l'armée » du jeu ; le joueur confirme lui-même dans le jeu (le bot ne touche jamais cet écran).

Format du code, décodé sur les 37 armées du « Livre de recettes » du jeu (donnees/jeu/cookbook_armies.csv) :
  u  troupes de l'armée, engins de siège compris : « 9x59-10x5 » = 9 de l'id 59, 10 de l'id 5
     (id = GlobalID - 4000000 dans characters.csv)
  s  sorts, même format (id = GlobalID - 26000000 dans spells.csv)
  i  troupes et engin du château de clan (ids de u)
  d  sorts du château de clan (ids de s)
  h  héros séparés par « - » : <rang du héros>[m<mode>][p<rang de l'animal>][e<équipement>_<équipement>]
     (rangs dans heroes.csv, pets.csv, character_items.csv ; m1 = Grand gardien en mode aérien, supposé)
Preuve : les places de u et s font exactement celles de l'HDV de chaque recette (sauf 2 recettes du jeu,
voir verifier()). Les liens générés n'ont que u et s : un héros sans équipement (« h0 » seul) n'existe dans
aucun code du jeu, il pourrait être refusé ; héros et château sont donnés en texte.
"""
import csv, json, os, re, sys

ICI = os.path.dirname(os.path.abspath(__file__))
FICHIER = os.path.join(ICI, "donnees", "compos.json")
JEU = os.path.join(ICI, "donnees", "jeu")
URL = "https://link.clashofclans.com/fr?action=CopyArmy&army="
SECTIONS = "hidus"                          # ordre des sections dans les codes du jeu
TROUPE, SORT = 4_000_000, 26_000_000        # GlobalID = base + id du lien
USAGES = ("farm", "guerre", "farm+guerre")
# ce que coc_bot.py sait jouer (modèles carte_edrag, carte_ballon, carte_rage, carte_gel + engin + héros)
JOUABLE_TROUPES = {"Électro-dragon", "Ballon"}
JOUABLE_SORTS = {"Sort de rage", "Sort de gel"}
SUPER_TROUPES_HDV = 11                      # shortcut: HDV des super troupes tiré du jeu à la main, à relire si ça change


def charger():
    with open(FICHIER, encoding="utf-8") as f:
        return json.load(f)


def pour_hdv(th, donnees=None):
    """Compos possibles à l'HDV th, celles que le bot sait jouer d'abord (ordre du fichier sinon)."""
    compos = [c for c in (donnees or charger())["compos"] if c["hdv_min"] <= int(th) <= c["hdv_max"]]
    return sorted(compos, key=lambda c: not c["jouable"])


# ---------------------------------------------------------------------------------------------------------
#  Codes d'armée
# ---------------------------------------------------------------------------------------------------------
def decoder(code):
    """Code d'armée -> {"h": [{"id", "mode", "animal", "equip"}], "u"/"s"/"i"/"d": [(nb, id)]} ; ValueError si illisible."""
    if not re.fullmatch(r"(?:[hidus][^hidus]+)+", code):
        raise ValueError(f"code d'armée illisible : {code!r}")
    armee = {}
    for lettre, corps in re.findall(r"([hidus])([^hidus]+)", code):
        if lettre in armee:
            raise ValueError(f"section « {lettre} » en double : {code!r}")
        armee[lettre] = []
        for morceau in corps.split("-"):
            if lettre == "h":
                m = re.fullmatch(r"(\d+)(?:m(\d+))?(?:p(\d+))?(?:e(\d+(?:_\d+)*))?", morceau)
                if not m:
                    raise ValueError(f"héros illisible : {morceau!r}")
                armee["h"].append({"id": int(m[1]), "mode": m[2] and int(m[2]), "animal": m[3] and int(m[3]),
                                   "equip": [int(e) for e in m[4].split("_")] if m[4] else []})
            else:
                m = re.fullmatch(r"(\d+)x(\d+)", morceau)
                if not m:
                    raise ValueError(f"« {lettre} » illisible : {morceau!r}")
                armee[lettre].append((int(m[1]), int(m[2])))
    return armee


def encoder(armee):
    """Inverse de decoder()."""
    code = ""
    for lettre in SECTIONS:
        if not armee.get(lettre):
            continue
        if lettre == "h":
            corps = [f"{h['id']}" + (f"m{h['mode']}" if h.get("mode") is not None else "")
                     + (f"p{h['animal']}" if h.get("animal") is not None else "")
                     + ("e" + "_".join(map(str, h["equip"])) if h.get("equip") else "") for h in armee["h"]]
        else:
            corps = [f"{nb}x{i}" for nb, i in armee[lettre]]
        code += lettre + "-".join(corps)
    return code


def code_compo(compo):
    """Code du lien d'une compo : troupes + engin (section u) et sorts (section s)."""
    u = [(t["nb"], t["id"] - TROUPE) for t in compo["troupes"]]
    if compo.get("engin"):
        u.append((1, compo["engin"]["id"] - TROUPE))
    return encoder({"u": u, "s": [(s["nb"], s["id"] - SORT) for s in compo["sorts"]]})


def lien_armee(compo):
    return URL + code_compo(compo)


def envoyer_au_jeu(compo):
    """Ouvre le lien sur BlueStacks : le jeu montre « Sauvegarder » (choix de la recette à remplacer), le joueur choisit lui-même.
    -> (ok, message) ; ne lève jamais d'exception (appelé par l'interface)."""
    try:
        import coc_bot                                   # importer coc_bot ne lance rien
        if not re.fullmatch(r"[a-z0-9_-]+", code_compo(compo)):   # passe par le shell d'Android : ni ' ni ; ni espace
            return False, "code d'armée invalide (donnees/compos.json abîmé ?)"
        coc_bot.connecter()
        # adb shell repasse la commande au shell d'Android : sans guillemets, le « & » de l'URL la couperait
        sortie = coc_bot.adb("shell", "am", "start", "-a", "android.intent.action.VIEW",
                             "-d", f"'{lien_armee(compo)}'", timeout=20)
        if "Error" in sortie or "Exception" in sortie:
            return False, f"le jeu n'a pas pu ouvrir le lien : {sortie.strip()[:200]}"
        return True, f"« {compo['nom']} » ouverte dans le jeu : le jeu montre « Sauvegarder », choisir soi-même la recette à remplacer (ou fermer)"
    except Exception as e:
        return False, f"BlueStacks injoignable ({e})"


# ---------------------------------------------------------------------------------------------------------
#  Contrôles
# ---------------------------------------------------------------------------------------------------------
def capacites(th):
    """Places de l'armée à l'HDV th : bâtiments au plus haut niveau permis par cet HDV (données du jeu)."""
    from analyse import table, num, niveau_max, comptes_hdv
    n, bat = comptes_hdv(th), {o["name"]: o for o in table("buildings")}

    def places(nom, colonne):
        lv = niveau_max(bat[nom], "TownHallLevel", th)
        return int(n.get(nom) or 0) * num(bat[nom]["lv"][lv - 1][colonne]) if lv else 0
    return {"troupes": places("Army Camp", "HousingSpace"),
            "sorts": places("Spell Factory", "HousingSpaceAlt") + places("Dark Spell Factory", "HousingSpaceAlt"),
            "engins": places("Siege Workshop", "HousingSpaceSiege")}


def verifier():
    from analyse import table, num, niveau_max
    with open(os.path.join(JEU, "noms_fr.json"), encoding="utf-8") as f:
        fr = json.load(f)
    perso = {num(o["lv"][0]["GlobalID"]): o["lv"][0] for o in table("characters")}
    sorts = {num(o["lv"][0]["GlobalID"]): o["lv"][0] for o in table("spells")}
    heros = {fr[o["lv"][0]["TID"]]: num(o["lv"][0]["RequiredTownHallLevel"]) for o in table("heroes")}
    nb_heros, nb_animaux = len(table("heroes")), len(table("pets"))
    bat = {o["name"]: o for o in table("buildings")}
    d = charger()
    cap = {int(k): v for k, v in d["capacites"].items()}
    assert cap == {th: capacites(th) for th in range(10, 18)}, "capacites != données du jeu"

    def places(liste, table_):
        return sum(x["nb"] * num(table_[x["id"]]["HousingSpace"]) for x in liste)

    # 1) le décodeur relit tous les codes du Livre de recettes, à l'identique, avec des ids qui existent
    with open(os.path.join(JEU, "cookbook_armies.csv"), encoding="utf-8") as f:
        livre = list(csv.DictReader(f))[1:]
    pleines = 0
    for r in livre:
        a = decoder(r["ArmyCode"])
        assert encoder(a) == r["ArmyCode"], r["Name"]
        for lettre, base, table_ in (("u", TROUPE, perso), ("i", TROUPE, perso), ("s", SORT, sorts), ("d", SORT, sorts)):
            assert all(base + i in table_ for _, i in a.get(lettre, [])), (r["Name"], lettre)
        assert all(h["id"] < nb_heros and (h["animal"] is None or h["animal"] < nb_animaux)
                   for h in a.get("h", [])), r["Name"]
        th = int(r["MaxRequiredTownHallLevel"])
        u = places([{"nb": nb, "id": TROUPE + i} for nb, i in a["u"]
                    if perso[TROUPE + i]["ProductionBuilding"] != "Siege Workshop"], perso)
        pleines += u == cap[th]["troupes"]
        # Moose_MassDragons (HDV 11) porte le code d'une armée HDV 16 : erreur du jeu, pas du décodeur
        assert u <= cap[th]["troupes"] or r["Name"] == "CA_TH11_Moose_MassDragons", r["Name"]
        assert places([{"nb": nb, "id": SORT + i} for nb, i in a["s"]], sorts) <= cap[th]["sorts"], r["Name"]
    assert pleines >= len(livre) - 2, pleines           # u = exactement les places de l'HDV : décodage juste

    # 2) chaque compo : schéma, ids du jeu, noms français, déblocage à l'HDV mini, places, lien
    def niveau(nom, th):
        return niveau_max(bat[nom], "TownHallLevel", th) if nom in bat else 0
    ids = set()
    for c in d["compos"]:
        q = c.get("id", "?")
        assert re.fullmatch(r"[a-z0-9_]+", q) and q not in ids, q
        ids.add(q)
        assert set(c) >= {"nom", "hdv_min", "hdv_max", "usage", "troupes", "sorts", "engin", "heros", "chateau",
                          "strategie", "jouable", "recette", "lien"}, q
        assert 10 <= c["hdv_min"] <= c["hdv_max"] <= 17 and c["usage"] in USAGES and c["troupes"], q
        assert all(isinstance(c[k], str) and c[k] for k in ("nom", "chateau", "strategie", "recette", "lien")), q
        assert isinstance(c["jouable"], bool) and all(isinstance(h, str) for h in c["heros"]), q
        th0 = c["hdv_min"]
        for t in c["troupes"] + ([c["engin"]] if c["engin"] else []):
            l = perso.get(t["id"])
            assert l and fr.get(l["TID"]) == t["nom"] and t.get("nb", 1) > 0, (q, t)
            assert niveau(l["ProductionBuilding"], th0) >= num(l["BarrackLevel"]), (q, t["nom"], "pas débloqué")
            assert l["EnabledBySuperLicence"] != "TRUE" or th0 >= SUPER_TROUPES_HDV, (q, t["nom"])
        assert not c["engin"] or perso[c["engin"]["id"]]["ProductionBuilding"] == "Siege Workshop", q
        for s in c["sorts"]:
            l = sorts.get(s["id"])
            assert l and fr.get(l["TID"]) == s["nom"] and s["nb"] > 0, (q, s)
            assert niveau(l["ProductionBuilding"], th0) >= num(l["SpellForgeLevel"]), (q, s["nom"], "pas débloqué")
        assert all(heros.get(h, 99) <= th0 for h in c["heros"]), (q, c["heros"])
        for th in range(c["hdv_min"], c["hdv_max"] + 1):
            assert places(c["troupes"], perso) <= cap[th]["troupes"], (q, th, "troupes")
            assert places(c["sorts"], sorts) <= cap[th]["sorts"], (q, th, "sorts")
            assert (1 if c["engin"] else 0) <= cap[th]["engins"], (q, th, "engin")
        joue = ({t["nom"] for t in c["troupes"]} <= JOUABLE_TROUPES and {s["nom"] for s in c["sorts"]} <= JOUABLE_SORTS)
        assert c["jouable"] == joue, (q, "jouable")
        assert c["lien"] == code_compo(c), (q, "lien")
        a, engin = decoder(c["lien"]), [(1, c["engin"]["id"] - TROUPE)] if c["engin"] else []
        assert a["u"] == [(t["nb"], t["id"] - TROUPE) for t in c["troupes"]] + engin, (q, "lien relu")
        assert a["s"] == [(s["nb"], s["id"] - SORT) for s in c["sorts"]], (q, "lien relu")
        assert lien_armee(c) == URL + c["lien"], q

    # 3) au moins 4 compos par HDV, une jouable par le bot dès l'HDV 11, jouables en tête
    for th in range(10, 18):
        p = pour_hdv(th, d)
        assert len(p) >= 4, (th, len(p))
        assert th < 11 or p[0]["jouable"], (th, "aucune compo jouable")
        assert [x["jouable"] for x in p] == sorted((x["jouable"] for x in p), reverse=True), th
    # 4) HDV 16 : la recette de référence, à l'identique
    k = [c for c in pour_hdv(16, d) if c["recette"] == "BOT EDRAG"][0]
    assert [(t["nom"], t["nb"]) for t in k["troupes"]] == [("Électro-dragon", 9), ("Ballon", 10)], k["troupes"]
    assert [(s["nom"], s["nb"]) for s in k["sorts"]] == [("Sort de rage", 4), ("Sort de gel", 3)], k["sorts"]
    assert k["engin"]["nom"] == "Broyeur de pierres" and k["heros"] == [
        "Roi des barbares", "Reine des archères", "Championne royale", "Prince gargouille", "Grand gardien"]
    print("compos : contrôles ok")


if __name__ == "__main__":
    if "--verifier" in sys.argv:
        verifier()
        sys.exit(0)
    print(__doc__)
    sys.exit(1)
