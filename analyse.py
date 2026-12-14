#!/usr/bin/env python3
"""
Analyse du compte : ordre d'amélioration (ouvriers, labo, animalerie) et date de passage à l'HDV suivant.

Entrée : l'export JSON du village. Dans le jeu : Profil > onglet « Paramètres » > « Paramètres supplémentaires »
> « Exporter les données du village en format JSON » > « Copier » (BlueStacks copie dans le presse-papiers
de Windows). Données du jeu : donnees/jeu/*.csv, décodés de l'APK (version VERSION_JEU).

    python analyse.py donnees/village.json      (ou le bouton « Analyser le compte » de l'interface)

Le planning suppose que chaque ouvrier relance une amélioration dès qu'il a fini, sans potion, sans
boost du Pass or ni apprenti : c'est le temps minimal réaliste.
"""
import csv, datetime, heapq, json, os, sys
from collections import Counter

ICI = os.path.dirname(os.path.abspath(__file__))
JEU = os.path.join(ICI, "donnees", "jeu")
VERSION_JEU = "19.32.4 (APK décodé le 05/12/2026)"
JOUR = 86400
# butin moyen d'une attaque du bot à 100 % (résultats des 04-05/12) ; shortcut: constantes mesurées à la main,
# à recalculer depuis rapports/ si la compo ou la ligue change beaucoup
BUTIN_ATTAQUE = {"Gold": 2_000_000, "Elixir": 2_000_000, "DarkElixir": 12_000}
RESSOURCE_FR = {"Gold": "or", "Elixir": "élixir", "DarkElixir": "noir"}
# troupes et sorts de l'attaque du bot (recette BOT EDRAG) : recherchés en premier
COMPO_BOT = {"Electro Dragon", "Balloon", "Rage", "Freeze", "Stone Slammer"}
# animaux les plus utiles en attaque d'abord ; les autres ensuite, les plus courts d'abord
ANIMAUX_PRIORITE = ["Electro Owl", "Unicorn", "Frosty", "Phoenix", "Spirit Fox", "Angry Jelly", "LASSI",
                    "Mighty Yak", "Sneezy", "Poison Lizard", "Diggy"]
HORS_PLANNING = {"Wall", "Town Hall", "Crafting Station", "BOBs Hut", "Helper Hut"}
RANG_CLASSE = {"Army": 1, "Defense": 2, "Worker": 3, "Resource": 4}   # héros = 0, pièges = 3
# catégories du schéma (couleurs du planning, barres de progression) ; la cabane d'ouvrier tire à l'HDV 14+
CATEGORIES = ["Héros", "Armée", "Défense", "Pièges", "Ressources", "Murs", "Labo", "Animaux"]
CATEGORIE_CLASSE = {"Army": "Armée", "Defense": "Défense", "Worker": "Défense", "Resource": "Ressources"}
LAB, ANIMALERIE, HALL_HEROS, CABANE, CABANE_BOB = 1000007, 1000068, 1000071, 1000015, 1000064


def table(nom):
    """CSV du jeu -> [{"name", "lv": [ligne niveau 1, niveau 2…]}] (cellule vide = valeur de la ligne d'avant)."""
    with open(os.path.join(JEU, nom + ".csv"), encoding="utf-8") as f:
        lignes = list(csv.reader(f))
    entete, objets, avant = lignes[0], [], {}
    for r in lignes[2:]:
        if not any(r):
            continue
        if r[0]:
            objets.append({"name": r[0], "lv": []})
            avant = {}
        cur = {k: (v if v != "" else avant.get(k, "")) for k, v in zip(entete, r)}
        objets[-1]["lv"].append(cur)
        avant = cur
    return objets


def num(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return 0


def par_id(objets):
    return {num(o["lv"][0]["GlobalID"]): o for o in objets}


def niveau_max(o, colonne, limite):
    """Plus haut niveau dont l'exigence (colonne de la ligne du niveau) est <= limite."""
    return max([i + 1 for i, l in enumerate(o["lv"]) if num(l.get(colonne)) <= limite] or [0])


def comptes_hdv(th):
    """Nombre de chaque bâtiment autorisé à l'HDV th (townhall_levels : cellule vide = HDV précédent)."""
    with open(os.path.join(JEU, "townhall_levels.csv"), encoding="utf-8") as f:
        lignes = list(csv.reader(f))
    cur = {}
    for r in lignes[2:]:
        cur.update({h: x for h, x in zip(lignes[0], r) if x != ""})
        if r[0] == str(th):
            return cur
    return cur


def jours(s):
    return f"{s / JOUR:.1f} j".replace(".", ",")


def gros(n):
    for div, u in ((1e9, " Md"), (1e6, " M"), (1e3, " k")):
        if n >= div:
            return f"{n / div:.1f}".replace(".", ",").replace(",0", "") + u
    return str(int(n))


def cout_txt(cout):
    return ", ".join(f"{RESSOURCE_FR.get(r, r)} {gros(q)}" for r, q in sorted(cout.items()) if q) or "-"


class Chaine:
    """Suite de niveaux d'un même objet (un bâtiment, un héros, une recherche) : un niveau à la fois."""
    def __init__(self, nom, de, rang, file, cat=""):
        self.nom, self.de, self.rang, self.file, self.cat = nom, de, rang, file, cat
        self.taches = []          # [(niveau atteint, secondes, {ressource: coût}, exigence (gid, niveau) ou None)]
        self.en_cours = 0         # secondes restantes de l'amélioration lancée (déjà payée)
        self.dispo = 0.0
        self.heros, self.gid = False, None
        self.debut = self.fin = None
        self.fait = []            # niveaux planifiés : [(niveau, secondes, coût)]
        self.debuts = []          # date de lancement (secondes) de chaque niveau de fait

    @property
    def a(self):
        return self.taches[-1][0] if self.taches else self.de

    def reste(self):
        return sum(t[1] for t in self.taches)


def charger_village(chemin):
    with open(chemin, encoding="utf-8-sig") as f:
        v = json.load(f)
    if "buildings" not in v or "heroes" not in v:
        raise ValueError("ce n'est pas un export de village Clash of Clans")
    for cle in ("buildings", "traps", "units", "siege_machines", "spells", "pets", "heroes"):
        v[cle] = [e for e in v.get(cle, []) if "lvl" in e]   # l'établi (modules) n'a pas de niveau : hors planning
    return v


def analyser(v, heros_max=None):
    """Export JSON -> dict (hdv, ouvriers, chaînes planifiées par file, fin de chaque file, coûts, remparts)."""
    noms = json.load(open(os.path.join(JEU, "noms_fr.json"), encoding="utf-8"))
    fr = lambda o: noms.get(o["lv"][0].get("TID"), o["name"])
    B, T = par_id(table("buildings")), par_id(table("traps"))
    H, C, S, P = table("heroes"), par_id(table("characters")), par_id(table("spells")), table("pets")
    niveaux = Counter()
    for e in v["buildings"]:
        niveaux[e["data"]] = max(niveaux[e["data"]], e["lvl"])
    th = next(e["lvl"] for e in v["buildings"] if e["data"] == 1000001)
    nb = comptes_hdv(th)
    ouvriers = sum(e.get("cnt", 1) for e in v["buildings"] if e["data"] == CABANE) \
        + any(e["data"] == CABANE_BOB for e in v["buildings"])
    chaines = []
    progres = {k: [0, 0] for k in CATEGORIES}              # catégorie -> [niveaux faits, niveaux max à cet HDV]

    def suite(nom, lvl, rang, file, timer, cat, mx, gid=None, heros=False):
        """Chaîne des niveaux à venir. Une amélioration déjà lancée (payée) devient sa propre petite chaîne,
        la suite attend sa fin. Renvoie (chaîne, niveau de départ de la suite)."""
        progres[cat][0] += min(lvl, mx)
        progres[cat][1] += mx
        if timer:
            a = Chaine(nom, lvl, rang, file, cat)
            a.gid, a.heros, a.en_cours = gid, heros, timer
            a.taches.append((lvl + 1, timer, {}, None))
            chaines.append(a)
            lvl += 1
        c = Chaine(nom, lvl, rang, file, cat)
        c.gid, c.heros, c.dispo = gid, heros, float(timer)
        return c, lvl

    # --- bâtiments et pièges : la ligne L donne le temps, le coût et l'HDV du niveau L
    def batiments(objets, liste, rang_fixe=None, cat_fixe=None):
        inst = {}
        for e in liste:
            inst.setdefault(e["data"], []).extend([(e["lvl"], e.get("timer", 0))] * e.get("cnt", 1))
        for gid, o in objets.items():
            l0 = o["lv"][0]
            if (o["name"] in HORS_PLANNING or l0.get("VillageType") == "1"
                    or "TRUE" in (l0.get("EnabledByCalendar", "").upper(), l0.get("Disabled", "").upper())):
                continue                                    # base des ouvriers, objets d'événement ou retirés
            voulu = num(nb.get(o["name"], 0))
            if o["name"] == "Cannon":                       # 2 canons fusionnés = 1 canon à ricochet
                voulu -= 2 * num(nb.get("Ricochet Cannon", 0))
            if o["name"] == "Archer Tower":
                voulu -= 2 * num(nb.get("Multi Archer Tower", 0))
            eux = inst.get(gid, [])
            mx = niveau_max(o, "TownHallLevel", th)
            rang = rang_fixe if rang_fixe is not None else RANG_CLASSE.get(l0.get("BuildingClass"), 3)
            cat = cat_fixe or CATEGORIE_CLASSE.get(l0.get("BuildingClass"), "Armée")
            for k in range(max(voulu, len(eux))):
                lvl, timer = eux[k] if k < len(eux) else (0, 0)
                c, lvl = suite(fr(o), lvl, rang, "ouvriers", timer, cat, mx, gid=gid)
                for L in range(lvl + 1, mx + 1):
                    l = o["lv"][L - 1]
                    s = (num(l.get("BuildTimeD")) * JOUR + num(l.get("BuildTimeH")) * 3600
                         + num(l.get("BuildTimeM")) * 60 + num(l.get("BuildTimeS")))
                    c.taches.append((L, s, {l.get("BuildResource", "Gold"): num(l.get("BuildCost"))}, None))
                if c.taches:
                    chaines.append(c)

    batiments(B, v["buildings"])
    batiments(T, v["traps"], rang_fixe=3, cat_fixe="Pièges")

    # --- héros : exigences sur la ligne L = pour avoir L ; temps et coût sur la ligne L = L -> L+1
    for e in v["heroes"]:
        o = H[e["data"] - 28000000]
        mx = niveau_max(o, "RequiredTownHallLevel", th)
        c, lvl = suite(fr(o), e["lvl"], 0, "ouvriers", e.get("timer", 0), "Héros", mx, heros=True)
        for L in range(lvl, mx):
            l, suiv = o["lv"][L - 1], o["lv"][L]
            c.taches.append((L + 1, num(l.get("UpgradeTimeH")) * 3600,
                             {l.get("UpgradeResource", "DarkElixir"): num(l.get("UpgradeCost"))},
                             (HALL_HEROS, num(suiv.get("RequiredHeroTavernLevel")))))
        if c.taches:
            chaines.append(c)

    # --- labo et animalerie : exigence (labo) sur la ligne L = pour avoir L ; temps et coût sur la ligne L
    lab_max = niveau_max(B[LAB], "TownHallLevel", th)
    ani_max = niveau_max(B[ANIMALERIE], "TownHallLevel", th)

    def recherches(objets, liste, batiment, bat_max, file, rang):
        for e in liste:
            o = objets(e["data"])
            mx = niveau_max(o, "LaboratoryLevel", bat_max)
            c, lvl = suite(fr(o), e["lvl"], rang(o), file, e.get("timer", 0),
                           "Labo" if file == "labo" else "Animaux", mx)
            for L in range(lvl, mx):
                l, suiv = o["lv"][L - 1], o["lv"][L]
                s = num(l.get("UpgradeTimeH")) * 3600 + num(l.get("UpgradeTimeM")) * 60
                c.taches.append((L + 1, s, {l.get("UpgradeResource", "Elixir"): num(l.get("UpgradeCost"))},
                                 (batiment, num(suiv.get("LaboratoryLevel")))))
            if c.taches:
                chaines.append(c)

    recherches(lambda d: C[d], v["units"] + v["siege_machines"], LAB, lab_max, "labo",
               lambda o: 0 if o["name"] in COMPO_BOT else 2)
    recherches(lambda d: S[d], v["spells"], LAB, lab_max, "labo",
               lambda o: 0 if o["name"] in COMPO_BOT else 1)
    recherches(lambda d: P[d % 1000000], v["pets"], ANIMALERIE, ani_max, "animalerie",
               lambda o: ANIMAUX_PRIORITE.index(o["name"]) if o["name"] in ANIMAUX_PRIORITE else 99)

    # --- planning des ouvriers, puis labo et animalerie (qui attendent parfois un niveau de bâtiment)
    fin_niveau = {}                                         # (gid, niveau) -> date où il est atteint
    for gid, lvl in niveaux.items():
        for L in range(1, lvl + 1):
            fin_niveau[(gid, L)] = 0.0
    fins = {"ouvriers": planifier([c for c in chaines if c.file == "ouvriers"], ouvriers, fin_niveau,
                                  heros_max=heros_max, plus_long_d_abord=True)}
    for file in ("labo", "animalerie"):
        fins[file] = planifier([c for c in chaines if c.file == file], 1, fin_niveau, plus_long_d_abord=False)

    cout = {f: Counter() for f in fins}
    for c in chaines:
        for _, _, co in c.fait:
            cout[c.file].update(co)
        c.a_fin = max([lvl for lvl, _, _ in c.fait] + [c.de + (1 if c.en_cours else 0)])

    # --- remparts (hors planning : le bot les fait avec le surplus)
    mur = B[1000010]
    mur_max = niveau_max(mur, "TownHallLevel", th)
    murs = Counter()
    for e in v["buildings"]:
        if e["data"] == 1000010:
            murs[e["lvl"]] += e.get("cnt", 1)
    murs_cout = sum(n * sum(num(mur["lv"][L - 1].get("BuildCost")) for L in range(lvl + 1, mur_max + 1))
                    for lvl, n in murs.items())
    progres["Murs"] = [sum(min(lvl, mur_max) * n for lvl, n in murs.items()), sum(murs.values()) * mur_max]
    return {"hdv": th, "ouvriers": ouvriers, "chaines": chaines, "fins": fins, "cout": cout, "progres": progres,
            "lab_max": lab_max, "ani_max": ani_max, "murs": murs, "mur_max": mur_max, "murs_cout": murs_cout,
            "export": datetime.datetime.fromtimestamp(v.get("timestamp", 0)) if v.get("timestamp") else None}


def planifier(chaines, n, fin_niveau, heros_max=None, plus_long_d_abord=True):
    """Ordonnancement glouton : à chaque file libre, la chaîne prête de meilleur rang (puis la plus longue
    pour les ouvriers — le plus long d'abord raccourcit le total —, la plus courte pour le labo). Les
    améliorations déjà lancées occupent une file jusqu'à leur fin. Renvoie la date de fin de la file."""
    libres = [0.0] * n
    heros_finis = []                                        # fins des niveaux de héros en cours
    for c in chaines:
        if c.en_cours:
            i = min(range(n), key=lambda k: libres[k])
            c.debut = 0.0
            libres[i] = c.dispo = c.fin = float(c.en_cours)
            if c.heros:
                heros_finis.append(c.dispo)
            if c.gid:
                fin_niveau[(c.gid, c.taches[0][0])] = c.dispo
            c.taches.pop(0)
    heapq.heapify(libres)
    fin = max(libres) if chaines else 0.0
    while True:
        t = heapq.heappop(libres)
        restantes = [c for c in chaines if c.taches]
        if not restantes:
            break

        def pret(c):
            req = c.taches[0][3]
            if req and req[1] and fin_niveau.get(req, float("inf")) > max(t, c.dispo):
                return fin_niveau.get(req, float("inf"))
            return c.dispo

        heros_actifs = sum(1 for f in heros_finis if f > t)
        prets = [c for c in restantes if pret(c) <= t and not (c.heros and heros_max and heros_actifs >= heros_max)]
        if not prets:
            prochain = [pret(c) for c in restantes if pret(c) > t] + [f for f in heros_finis if f > t]
            prochain = [p for p in prochain if p < float("inf")]
            if not prochain:                                # exigence jamais atteinte : on laisse tomber
                for c in restantes:
                    c.taches.clear()
                break
            heapq.heappush(libres, min(prochain))
            continue
        c = min(prets, key=lambda c: (c.rang, -c.reste() if plus_long_d_abord else c.reste()))
        lvl, s, co, _req = c.taches.pop(0)
        if c.debut is None:
            c.debut = t
        c.fait.append((lvl, s, co))
        c.debuts.append(t)
        c.dispo = c.fin = t + s
        if c.heros:
            heros_finis.append(c.dispo)
        if c.gid:
            fin_niveau[(c.gid, lvl)] = min(fin_niveau.get((c.gid, lvl), float("inf")), c.dispo)
        fin = max(fin, c.dispo)
        heapq.heappush(libres, c.dispo)
    return fin


LIMITE = {"Gold": "l'or", "Elixir": "l'élixir", "DarkElixir": "le noir"}


def attaques(cout):
    """(nombre d'attaques du bot à 100 % pour payer cout, ressource qui limite le plus ou None)."""
    n = {res: cout[res] / BUTIN_ATTAQUE[res] for res in BUTIN_ATTAQUE if cout[res]}
    res = max(n, key=n.get) if n else None
    return n.get(res, 0), res


def rapport(r, maintenant=None):
    """Texte du rapport (français)."""
    maintenant = maintenant or datetime.datetime.now()
    date = lambda s: f"{maintenant + datetime.timedelta(seconds=s):%d/%m/%Y}"
    L = []
    if r["export"]:
        age = (maintenant - r["export"]).total_seconds() / JOUR
        L.append(f"Export du village : {r['export']:%d/%m/%Y %H:%M}"
                 + (f"  (il y a {age:.0f} j : refais l'export pour un résultat à jour)" if age > 1 else ""))
    f = r["fins"]
    L += [f"Données du jeu : {VERSION_JEU}", "",
          f"HDV {r['hdv']} — {r['ouvriers']} ouvriers, labo max {r['lab_max']}, animalerie max {r['ani_max']}",
          "",
          "RÉSUMÉ",
          f"  Bâtiments + héros au max : {jours(f['ouvriers'])} -> le {date(f['ouvriers'])}",
          f"  => passage à l'HDV {r['hdv'] + 1} conseillé vers le {date(f['ouvriers'])}",
          f"     (si chaque ouvrier est relancé dès qu'il finit ; ni potions, ni Pass or, ni apprenti)",
          f"  Labo : {jours(f['labo'])} de recherches -> le {date(f['labo'])}",
          f"  Animalerie : {jours(f['animalerie'])} -> le {date(f['animalerie'])}",
          f"  Le labo et l'animalerie continuent à l'HDV {r['hdv'] + 1} : ne pas les attendre pour passer.",
          ""]
    if "ouvriers_2heros" in r:
        L += [f"  Variante : au plus 2 héros en amélioration (4 héros gardés pour attaquer) -> "
              f"{jours(r['ouvriers_2heros'])} (le {date(r['ouvriers_2heros'])})", ""]
    total = Counter()
    for cle in ("ouvriers", "labo", "animalerie"):
        total.update(r["cout"][cle])
    L.append("COÛT RESTANT (hors remparts)")
    for cle, titre in (("ouvriers", "ouvriers"), ("labo", "labo"), ("animalerie", "animalerie")):
        L.append(f"  {titre:11} {cout_txt(r['cout'][cle])}")
    for titre, cout in (("Total", total), (f"Pour l'HDV {r['hdv'] + 1} (ouvriers seuls)", r["cout"]["ouvriers"])):
        n, res = attaques(cout)
        if res:
            L.append(f"  {titre} : {cout_txt(cout)} -> environ {n:.0f} attaques du bot à 100 % "
                     f"({LIMITE[res]} limite le plus)")
    a_faire = sum(n for lvl, n in r["murs"].items() if lvl < r["mur_max"])
    L.append(f"  Remparts : {a_faire} sous le niveau {r['mur_max']} (sur {sum(r['murs'].values())}), "
             f"{gros(r['murs_cout'])} d'or ou d'élixir")
    L.append("")

    def liste(file, titre, ordre):
        cs = sorted([c for c in r["chaines"] if c.file == file and c.debut is not None], key=ordre)
        L.append(titre)
        groupes = []                                       # mêmes objets, mêmes niveaux : une ligne « xN »
        for c in cs:
            cle = (c.nom, c.de, c.a_fin)
            if groupes and groupes[-1][0] == cle:
                groupes[-1][1].append(c)
            else:
                groupes.append((cle, [c]))
        for i, ((nom, de, a), g) in enumerate(groupes, 1):
            n = f" x{len(g)}" if len(g) > 1 else ""
            cout = Counter()
            for c in g:
                for lvl, s, co in c.fait:
                    cout.update(co)
            temps = sum(c.en_cours + sum(s for _, s, _ in c.fait) for c in g)
            if g[0].en_cours:
                quoi = f"en cours, fini dans {jours(max(c.en_cours for c in g))}"
            else:
                quoi = ("à construire, " if de == 0 else "") + f"{jours(temps)} de travail, {cout_txt(cout)}"
            L.append(f"  {i:3}. J+{g[0].debut / JOUR:<4.0f} {nom}{n} {de} -> {a}  [{quoi}]")
        L.append("")

    liste("ouvriers", f"ORDRE DES OUVRIERS (lancer dans cet ordre ; J+ = jour de lancement)",
          lambda c: (c.debut, c.rang))
    liste("labo", "ORDRE DU LABO (troupes et sorts de l'attaque du bot d'abord, puis les plus courts)",
          lambda c: c.debut)
    liste("animalerie", "ORDRE DE L'ANIMALERIE", lambda c: c.debut)
    return "\n".join(L)


def analyse_complete(v, maintenant=None):
    r = analyser(v)
    r["ouvriers_2heros"] = analyser(v, heros_max=2)["fins"]["ouvriers"]
    return rapport(r, maintenant)


def analyse_donnees(v, maintenant=None):
    """Export JSON -> données du schéma de l'interface (analyse.js) : chiffres clés, progression par catégorie,
    planning par ouvrier / labo / animalerie (dates ISO) et texte du rapport. Sérialisable en JSON."""
    maintenant = (maintenant or datetime.datetime.now()).replace(microsecond=0)
    r = analyser(v)
    r["ouvriers_2heros"] = analyser(v, heros_max=2)["fins"]["ouvriers"]
    iso = lambda s: (maintenant + datetime.timedelta(seconds=s)).isoformat()
    date = lambda s: f"{maintenant + datetime.timedelta(seconds=s):%d/%m/%Y}"
    f, hdv = r["fins"], r["hdv"]
    total = sum((r["cout"][k] for k in f), Counter())
    n, res = attaques(total)
    n_hdv, _ = attaques(r["cout"]["ouvriers"])
    resume = [
        {"titre": f"HDV {hdv + 1} possible le", "valeur": date(f["ouvriers"]), "icone": "ouvriers",
         "detail": f"{jours(f['ouvriers'])} de travail des {r['ouvriers']} ouvriers (bâtiments et héros au max)"},
        {"titre": "Labo", "valeur": jours(f["labo"]), "icone": "labo",
         "detail": f"fini le {date(f['labo'])} ; il continue après l'HDV {hdv + 1}"},
        {"titre": "Animalerie", "valeur": jours(f["animalerie"]), "icone": "animalerie",
         "detail": f"finie le {date(f['animalerie'])}"},
        {"titre": "Ressources à gagner", "icone": "ressources",
         "valeur": "\n".join(f"{RESSOURCE_FR[k]} {gros(total[k])}" for k in BUTIN_ATTAQUE if total[k]) or "rien",
         "detail": "ouvriers + labo + animalerie, hors remparts"},
        {"titre": "Attaques du bot", "icone": "attaques", "valeur": f"≈ {n:.0f}",
         "detail": (f"à 100 % pour tout payer ({LIMITE[res]} limite le plus) ; {n_hdv:.0f} pour l'HDV {hdv + 1}"
                    if res else "rien à payer")},
    ]

    # planning : chaque niveau planifié (et chaque amélioration déjà lancée) devient une tâche datée
    taches = {k: [] for k in f}
    for c in r["chaines"]:
        if c.en_cours:
            taches[c.file].append((0.0, float(c.en_cours), c, c.de, True, {}))
        taches[c.file] += [(d, d + s, c, lvl - 1, False, co) for d, (lvl, s, co) in zip(c.debuts, c.fait)]
    # prochaines actions : les 10 premières améliorations à lancer (déjà lancées exclues), toutes files mêlées
    ordre_file = {"ouvriers": 0, "labo": 1, "animalerie": 2}
    a_lancer = sorted((t for k in f for t in taches[k] if not t[4]),
                      key=lambda t: (t[0], ordre_file[t[2].file], t[2].rang))
    prochaines = [{"qui": {"ouvriers": "Ouvrier", "labo": "Labo", "animalerie": "Animalerie"}[c.file],
                   "nom": c.nom, "niveau": f"{de} → {de + 1}", "debut": iso(d), "fin": iso(fin),
                   "categorie": c.cat, "prix": cout_txt(co)} for d, fin, c, de, _, co in a_lancer[:10]]
    lignes = []
    for file, nb, nom in (("ouvriers", r["ouvriers"], "Ouvrier {}"), ("labo", 1, "Labo"),
                          ("animalerie", 1, "Animalerie")):
        libres, pistes = [0.0] * nb, [[] for _ in range(nb)]
        for t in sorted(taches[file], key=lambda t: (t[0], t[1])):
            # planifier() ne garde que les dates : on rend chaque tâche à l'ouvrier libéré le plus tard
            # avant son lancement (il enchaîne), jamais plus de nb tâches en même temps
            i = max((k for k in range(nb) if libres[k] <= t[0]), key=libres.__getitem__, default=None)
            i = min(range(nb), key=libres.__getitem__) if i is None else i
            libres[i] = t[1]
            pistes[i].append(t)
        for k, p in enumerate(pistes):
            lignes.append({"piste": nom.format(k + 1), "reste": max(0, len(p) - 60), "taches": [
                {"nom": c.nom, "niveau": f"{de} → {de + 1}", "debut": iso(d), "fin": iso(fin),
                 "categorie": c.cat, "en_cours": ec} for d, fin, c, de, ec, _ in p[:60]]})
    return {"hdv": hdv, "date_export": r["export"].isoformat() if r["export"] else None,
            "maintenant": maintenant.isoformat(), "fin_hdv": iso(f["ouvriers"]), "resume": resume,
            "progression": [{"categorie": k, "fait": a, "total": b} for k, (a, b) in r["progres"].items() if b],
            "prochaines": prochaines, "lignes": lignes, "texte": rapport(r, maintenant)}


def page_html(d):
    """Page HTML autonome (CSS, JS et données dans le fichier, rien d'externe) : la même vue que l'interface,
    imprimable. Les fichiers viennent de interface_web/analyse.css et analyse.js."""
    def lire(nom):
        with open(os.path.join(ICI, "interface_web", nom), encoding="utf-8") as fic:
            return fic.read()
    donnees = json.dumps(d, ensure_ascii=False).replace("<", "\\u003c")   # rien ne peut fermer le <script>
    titre = f"Analyse du compte - HDV {int(d['hdv'])}"
    # polices du jeu de l'utilisateur (ressources_jeu.py) : lien relatif depuis rapports/, jamais copiées dans la
    # page (elle peut être partagée) ; sans elles, police proche
    polices = ('@font-face { font-family: "Supercell-Magic"; src: url("../ressources_jeu/Supercell-Magic_5.ttf"); }\n'
               if os.path.isfile(os.path.join(ICI, "ressources_jeu", "Supercell-Magic_5.ttf")) else "")
    return (f'<!DOCTYPE html>\n<html lang="fr">\n<head>\n<meta charset="utf-8">\n<title>{titre}</title>\n'
            f'<style>\n{polices}{lire("analyse.css")}</style>\n</head>\n<body class="ana-page">\n'
            f'<h1 class="ana-h1">{titre}</h1>\n<main id="ana"></main>\n'
            f'<p class="ana-pied">Bot non officiel, non affilié à Supercell. L\'utilisation d\'un bot est contraire '
            f'aux conditions d\'utilisation de Supercell : risque de bannissement du compte.</p>\n'
            f'<script>\n{lire("analyse.js")}</script>\n'
            f'<script>dessinerAnalyse(document.getElementById("ana"), {donnees});</script>\n</body>\n</html>\n')


def verifier():
    """Contrôle sur l'export du 05/12/2026 (HDV 16, 6 ouvriers ; estimation faite à la main ce jour-là : 83 j)."""
    v = charger_village(os.path.join(ICI, "outils", "captures_test", "village_2026-12-05.json"))
    r = analyser(v)
    assert r["hdv"] == 16 and r["ouvriers"] == 6 and r["lab_max"] == 14, r
    assert 83 * JOUR < r["fins"]["ouvriers"] < 84 * JOUR, r["fins"]["ouvriers"] / JOUR
    assert analyser(v, heros_max=2)["fins"]["ouvriers"] > r["fins"]["ouvriers"]
    assert not [c for c in r["chaines"] if c.de == 0 and "Piège" in c.nom], "piège d'événement planifié"
    for c in r["chaines"]:                                   # niveaux planifiés à la suite, sans trou
        lv = [lvl for lvl, _, _ in c.fait]
        assert lv == list(range(c.de + 1, c.de + 1 + len(lv))), (c.nom, c.de, lv)
    assert r["cout"]["ouvriers"]["DarkElixir"] > 5_000_000

    # données du schéma : sur l'export de test (toutes les files occupées) et sur l'export du joueur s'il existe
    joueur = os.path.join(ICI, "donnees", "village.json")
    for chemin in [os.path.join(ICI, "outils", "captures_test", "village_2026-12-05.json")] \
            + ([joueur] if os.path.exists(joueur) else []):
        v = charger_village(chemin)
        d = analyse_donnees(v, datetime.datetime(2026, 12, 8, 12, 0))
        assert json.loads(json.dumps(d)) == d, "pas sérialisable en JSON"
        assert set(d) == {"hdv", "date_export", "maintenant", "fin_hdv", "resume", "progression", "prochaines",
                          "lignes", "texte"}, sorted(d)
        assert 1 <= len(d["prochaines"]) <= 10, d["prochaines"]
        avant = d["maintenant"]
        for p in d["prochaines"]:                            # dans l'ordre de lancement, rien de déjà lancé
            assert set(p) == {"qui", "nom", "niveau", "debut", "fin", "categorie", "prix"}, p
            assert all(isinstance(x, str) for x in p.values()) and p["categorie"] in CATEGORIES, p
            assert avant <= p["debut"] <= p["fin"] and p["prix"] != "-", p
            avant = p["debut"]
        assert isinstance(d["hdv"], int) and isinstance(d["texte"], str) and 4 <= len(d["resume"]) <= 6
        assert d["texte"] == analyse_complete(v, datetime.datetime(2026, 12, 8, 12, 0))
        assert all(isinstance(x[k], str) for x in d["resume"] for k in ("titre", "valeur", "detail"))
        assert d["progression"] and all(p["categorie"] in CATEGORIES and 0 <= p["fait"] <= p["total"]
                                        for p in d["progression"]), d["progression"]
        h = analyser(v)
        assert [l["piste"] for l in d["lignes"]] == [f"Ouvrier {k}" for k in range(1, h["ouvriers"] + 1)] \
            + ["Labo", "Animalerie"]
        assert any(l["taches"] for l in d["lignes"])
        for l in d["lignes"]:
            assert isinstance(l["reste"], int) and len(l["taches"]) <= 60
            fin_avant = d["maintenant"]
            for t in l["taches"]:                            # dans l'ordre, sans chevauchement sur une piste
                assert t["categorie"] in CATEGORIES and isinstance(t["en_cours"], bool), t
                assert fin_avant <= t["debut"] <= t["fin"], (l["piste"], t)
                fin_avant = t["fin"]
        if not any(l["reste"] for l in d["lignes"]):        # toutes les tâches des ouvriers sont sur le schéma
            assert max(t["fin"] for l in d["lignes"][:-2] for t in l["taches"]) == d["fin_hdv"]
        page = page_html(d)
        assert "http" not in page.lower() and "dessinerAnalyse(" in page and "</script>" not in d["texte"]
        assert json.dumps(d["lignes"][0]["taches"][0]["nom"], ensure_ascii=False) in page, "données absentes"
    d = analyse_donnees(charger_village(os.path.join(ICI, "outils", "captures_test", "village_2026-12-05.json")))
    assert all(l["taches"] for l in d["lignes"]), "une piste vide sur l'export de test"
    print("analyse : contrôles ok")


if __name__ == "__main__":
    if "--verifier" in sys.argv:
        verifier()
        sys.exit(0)
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    print(analyse_complete(charger_village(sys.argv[1])))
