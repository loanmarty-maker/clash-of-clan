/* Schéma de l'analyse du compte : chiffres clés, progression par catégorie, planning des améliorations
   (diagramme de Gantt en SVG : une ligne par ouvrier, labo, animalerie) et rapport texte.
   window.dessinerAnalyse(element, donnees) ; donnees = analyse.analyse_donnees(). Sans bibliothèque ni fichier
   externe : le même fichier sert dans l'interface et dans la page autonome (analyse.page_html). */
(function () {
  "use strict";
  const JOUR = 86400000;
  const HAUT_AXE = 30, HAUT_LIGNE = 36, HAUT_BAS = 28, MARGE_AVANT = 2 * JOUR;
  // couleur claire (haut du bloc), normale, foncée (bas)
  const COULEURS = {
    "Héros": ["#fff0a0", "#f5c400", "#c98a00"],
    "Armée": ["#f0b0f5", "#c45ad6", "#8a2c9c"],
    "Défense": ["#ffa58f", "#e04a33", "#a82616"],
    "Pièges": ["#e2e2e2", "#a3a3a3", "#6b6b6b"],
    "Ressources": ["#c6f57a", "#6fbf22", "#3f7a12"],
    "Murs": ["#e6dcc6", "#b5a383", "#7d6c4f"],
    "Labo": ["#a8dcff", "#3b93d8", "#1f5e96"],
    "Animaux": ["#ffd29a", "#f08a24", "#b25410"],
  };
  const CATEGORIES = Object.keys(COULEURS);
  const MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
  // ressource -> [classe, mot] : une pastille de texte, jamais une imitation d'icône du jeu
  const RESSOURCES = { "or": ["or", "or"], "élixir": ["elixir", "élixir"], "noir": ["noir", "élixir noir"] };
  let compteur = 0;                                   // identifiants SVG uniques si le schéma est dessiné 2 fois

  const esc = (s) => String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const date = (t) => new Date(t).toLocaleDateString("fr-FR");
  const nombre = (n) => n.toLocaleString("fr-FR");
  function duree(ms) {
    const j = ms / JOUR;
    if (j < 1) return Math.max(1, Math.round(j * 24)) + " h";
    return (Math.round(j * 10) / 10).toLocaleString("fr-FR") + " j";
  }

  // « or 384,9 M » -> pastille « or » puis le montant
  function montant(l) {
    const [mot, ...reste] = l.split(" "), res = RESSOURCES[mot];
    return res ? `<span class="ana-montant"><span class="ana-puce ${res[0]}">${res[1]}</span>${esc(reste.join(" "))}</span>`
      : `<span class="ana-montant">${esc(l)}</span>`;
  }

  // image officielle du bâtiment (prise dans le jeu du joueur, fournie par l'interface) ; sinon rien
  function icone(nom) {
    const url = window.imagesAnalyse && window.imagesAnalyse[nom];
    return url ? `<img class="ana-icone" src="${esc(url)}" alt="" width="24" height="24">` : "";
  }

  function cartes(d) {
    return d.resume.map((c) => {
      let valeur = esc(c.valeur);
      if (c.icone === "ressources") valeur = c.valeur.split("\n").map(montant).join("");   // une ligne par ressource
      return `<div class="ana-carte">
        <span class="ana-carte-titre">${icone(c.icone)}${esc(c.titre)}</span>
        <span class="ana-carte-valeur${c.icone === "ressources" ? " lignes" : ""}">${valeur}</span>
        <span class="ana-carte-detail">${esc(c.detail)}</span>
      </div>`;
    }).join("");
  }

  function barres(d) {
    return d.progression.map((p) => {
      const pc = p.total ? Math.floor(p.fait / p.total * 100) : 100;
      const [clair, normal, fonce] = COULEURS[p.categorie] || COULEURS["Pièges"];
      return `<div class="ana-barre">
        <span class="ana-barre-nom"><i class="ana-pastille-cat" style="background:${normal}"></i>${esc(p.categorie)}</span>
        <div class="ana-piste-barre" role="progressbar" aria-label="${esc(p.categorie)}" aria-valuemin="0"
             aria-valuemax="${p.total}" aria-valuenow="${p.fait}">
          <div class="ana-rempli${pc >= 100 ? " plein" : ""}"
               style="width:${pc}%;background:linear-gradient(${clair},${normal} 55%,${fonce})"></div>
          <span class="ana-chiffres">${nombre(p.fait)} / ${nombre(p.total)} niveaux · ${pc} %</span>
        </div>
      </div>`;
    }).join("");
  }

  // les 10 prochaines améliorations à lancer, toutes files mêlées
  function actions(d) {
    const t0 = Date.parse(d.maintenant);
    return d.prochaines.map((p, i) => {
      const t1 = Date.parse(p.debut), t2 = Date.parse(p.fin), [, normal] = COULEURS[p.categorie] || COULEURS["Pièges"];
      const quand = t1 - t0 < 60000 ? `<span class="ana-pastille vert">Maintenant</span>`
        : `dans ${duree(t1 - t0)} <small>(${date(t1).slice(0, 5)})</small>`;
      return `<tr>
        <td class="ana-rang">${i + 1}</td>
        <td><span class="ana-qui ${p.qui === "Labo" ? "labo" : p.qui === "Animalerie" ? "animalerie" : ""}">${esc(p.qui)}</span></td>
        <td class="ana-quoi"><i class="ana-pastille-cat" style="background:${normal}" title="${esc(p.categorie)}" role="img" aria-label="${esc(p.categorie)}"></i>
          <b>${esc(p.nom)}</b> <span class="ana-niv">${esc(p.niveau)}</span></td>
        <td class="ana-quand">${quand}</td>
        <td>${p.prix.split(", ").map(montant).join(" ")}</td>
        <td class="ana-duree">${duree(t2 - t1)}</td>
      </tr>`;
    }).join("");
  }

  // ---------- planning ----------
  function bornes(d) {
    const t0 = Date.parse(d.maintenant);
    let fin = d.fin_hdv ? Date.parse(d.fin_hdv) : t0;
    for (const l of d.lignes) for (const t of l.taches) fin = Math.max(fin, Date.parse(t.fin));
    return { debut: t0 - MARGE_AVANT, t0, fin: fin + 3 * JOUR, hdv: d.fin_hdv ? Date.parse(d.fin_hdv) : null };
  }

  const niveaux = (t) => t.niveau.split("→").map((x) => x.trim());

  // niveaux d'un même objet qui se suivent sur une ligne : une seule étiquette (« Prince gargouille 70 → 80 »,
  // « Bombe ×3 11 → 12 » pour plusieurs exemplaires)
  function suites(taches) {
    const r = [];
    for (const t of taches) {
      const [de, a] = niveaux(t), t1 = Date.parse(t.debut), t2 = Date.parse(t.fin), der = r[r.length - 1];
      if (der && !t.en_cours && !der.en_cours && der.nom === t.nom && Math.abs(t1 - der.t2) < 60000) {
        der.chaine = der.chaine && de === der.a;
        Object.assign(der, { a, t2, n: der.n + 1 });
      } else {
        r.push({ nom: t.nom, de, a, t1, t2, n: 1, chaine: true, en_cours: t.en_cours });
      }
    }
    return r;
  }

  // largeur réelle du texte des étiquettes (même police que .ana-etiquette) : les noms ne débordent pas du bloc
  const ctx = document.createElement("canvas").getContext("2d");
  const mesure = (txt) => { ctx.font = "700 11.5px 'Segoe UI', Tahoma, sans-serif"; return ctx.measureText(txt).width; };

  function etiquette(s, largeur) {
    const nom = s.nom + (s.chaine ? "" : ` ×${s.n}`);
    for (const txt of [`${nom} ${s.de} → ${s.a}`, nom, `→ ${s.a}`, s.a]) {
      if (mesure(txt) + 10 <= largeur) return txt;
    }
    return "";
  }

  function gantt(d, pxJour, id) {
    const b = bornes(d);
    const X = (t) => Math.round((t - b.debut) / JOUR * pxJour * 10) / 10;
    const W = Math.ceil(X(b.fin)) + 70, H = HAUT_AXE + d.lignes.length * HAUT_LIGNE + HAUT_BAS;
    const bas = H - HAUT_BAS;
    const s = [];
    // dégradés par catégorie et hachures des améliorations déjà lancées
    s.push("<defs>");
    CATEGORIES.forEach((c, i) => {
      const [clair, normal, fonce] = COULEURS[c];
      s.push(`<linearGradient id="ana${id}-${i}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${clair}"/>` +
             `<stop offset=".5" stop-color="${normal}"/><stop offset="1" stop-color="${fonce}"/></linearGradient>`);
    });
    s.push(`<pattern id="ana${id}-h" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">` +
           `<rect width="3.5" height="8" fill="#fff" fill-opacity=".45"/></pattern></defs>`);
    // fond des lignes et bandeau des mois
    d.lignes.forEach((l, i) => {
      s.push(`<rect x="0" y="${HAUT_AXE + i * HAUT_LIGNE}" width="${W}" height="${HAUT_LIGNE}" fill="${i % 2 ? "#f4efe6" : "#fffdf9"}"/>`);
    });
    s.push(`<rect x="0" y="0" width="${W}" height="${HAUT_AXE}" fill="#3b332e"/>`);
    s.push(`<rect x="0" y="${bas}" width="${W}" height="${HAUT_BAS}" fill="#efe7da"/>`);
    // semaines (si assez de place), puis mois
    if (pxJour >= 5) {
      const lundi = new Date(b.debut); lundi.setHours(0, 0, 0, 0);
      lundi.setDate(lundi.getDate() + ((8 - lundi.getDay()) % 7 || 7));
      for (let t = lundi.getTime(); t < b.fin; t += 7 * JOUR) {
        s.push(`<line x1="${X(t)}" y1="${HAUT_AXE}" x2="${X(t)}" y2="${bas}" stroke="#8a7a6a" stroke-opacity=".25"/>`);
      }
    }
    // mois : un trait à chaque début de mois ; noms sans chevauchement (un sur deux, trois… si serré),
    // l'année sur le premier nom de chaque année
    const m = new Date(b.debut); m.setHours(0, 0, 0, 0); m.setDate(1);
    let libre = 0, annee = null;
    for (; m.getTime() < b.fin; m.setMonth(m.getMonth() + 1)) {
      const x = Math.max(0, X(m.getTime()));
      if (x > 0) s.push(`<line x1="${x}" y1="0" x2="${x}" y2="${bas}" stroke="#5c4d40" stroke-opacity=".5" stroke-dasharray="3 3"/>`);
      const nom = MOIS[m.getMonth()] + (m.getFullYear() !== annee ? " " + m.getFullYear() : "");
      const w = nom.length * 7.5;
      if (x + 6 >= libre && x + 6 + w <= W - 4) {
        s.push(`<text class="ana-mois" x="${x + 6}" y="20">${nom}</text>`);
        libre = x + 6 + w + 14;
        annee = m.getFullYear();
      }
    }
    // aujourd'hui
    const xa = X(b.t0);
    s.push(`<line x1="${xa}" y1="${HAUT_AXE}" x2="${xa}" y2="${bas + 6}" stroke="#d4381f" stroke-width="2.5"/>`);
    // tâches (blocs) ; les étiquettes vont dans textes, posées par-dessus le trait de l'HDV
    const textes = [];
    d.lignes.forEach((l, i) => {
      const y = HAUT_AXE + i * HAUT_LIGNE + 5, h = HAUT_LIGNE - 10;
      let xFin = 0;
      for (const t of l.taches) {
        const t1 = Date.parse(t.debut), t2 = Date.parse(t.fin);
        const x = X(t1), w = Math.max(2, X(t2) - x);
        const ci = Math.max(0, CATEGORIES.indexOf(t.categorie));
        const infos = `${t.nom} ${t.niveau} (${t.categorie})\n` +
          (t.en_cours ? `Déjà lancé : fini le ${date(t2)}` : `Du ${date(t1)} au ${date(t2)}`) + ` (${duree(t2 - t1)})`;
        s.push(`<g class="ana-tache"><title>${esc(infos)}</title>` +
          `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="5" fill="url(#ana${id}-${ci})" stroke="#1d120a" stroke-width="1.5"/>` +
          (t.en_cours ? `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="5" fill="url(#ana${id}-h)"/>` : "") + "</g>");
        xFin = Math.max(xFin, x + w);
      }
      for (const su of suites(l.taches)) {
        const x = X(su.t1), txt = etiquette(su, Math.max(2, X(su.t2) - x));
        if (txt) textes.push(`<text class="ana-etiquette" x="${x + 5}" y="${y + h / 2 + 4}">${esc(txt)}</text>`);
      }
      if (l.reste) textes.push(`<text class="ana-reste" x="${xFin + 6}" y="${y + HAUT_LIGNE / 2}">+${l.reste} autres</text>`);
    });
    // HDV suivant possible, puis repères du bas
    const repere = (x, texte, fond, encre) => {
      const w = mesure(texte) + 16, x0 = Math.min(Math.max(2, x - w / 2), W - w - 2);
      return `<rect x="${x0}" y="${bas + 5}" width="${w}" height="19" rx="9.5" fill="${fond}" stroke="#000" stroke-width="2"/>` +
        `<text class="ana-marque" x="${x0 + w / 2}" y="${bas + 18.5}" text-anchor="middle" fill="${encre}">${esc(texte)}</text>`;
    };
    if (b.hdv !== null) {
      const xh = X(b.hdv);
      s.push(`<line x1="${xh}" y1="${HAUT_AXE}" x2="${xh}" y2="${bas + 6}" stroke="#000" stroke-width="4.5"/>` +
             `<line x1="${xh}" y1="${HAUT_AXE}" x2="${xh}" y2="${bas + 6}" stroke="#f5c400" stroke-width="2.5" stroke-dasharray="7 4"/>`);
    }
    s.push(...textes);
    if (b.hdv !== null) s.push(repere(X(b.hdv), `HDV ${d.hdv + 1} possible · ${date(b.hdv)}`, "#f5c400", "#3a2612"));
    s.push(repere(xa, "Aujourd'hui", "#d4381f", "#fff"));
    const fins = d.lignes.map((l) => l.taches.length ? `${l.piste} jusqu'au ${date(Date.parse(l.taches[l.taches.length - 1].fin))}` : `${l.piste} libre`);
    const resume = `Planning des améliorations : ${fins.join(", ")}.` +
      (b.hdv !== null ? ` HDV ${d.hdv + 1} possible le ${date(b.hdv)}.` : "") + " Détail complet dans le rapport texte.";
    return `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(resume)}">${s.join("")}</svg>`;
  }

  function legende(d) {
    const vues = new Set(), enCours = d.lignes.some((l) => l.taches.some((t) => t.en_cours));
    d.lignes.forEach((l) => l.taches.forEach((t) => vues.add(t.categorie)));
    return CATEGORIES.filter((c) => vues.has(c)).map((c) => {
      const [clair, normal, fonce] = COULEURS[c];
      return `<li><i class="ana-pastille-cat" style="background:linear-gradient(${clair},${normal} 55%,${fonce})"></i>${esc(c)}</li>`;
    }).join("") + (enCours ? `<li><i class="hachure"></i>déjà lancé</li>` : "");
  }

  window.dessinerAnalyse = function (el, d) {
    const id = ++compteur;
    const t0 = Date.parse(d.maintenant);
    const age = d.date_export ? (t0 - Date.parse(d.date_export)) / JOUR : 0;
    const nb = d.lignes.reduce((n, l) => n + l.taches.length, 0);
    el.innerHTML = `<div class="ana">
      <p class="ana-entete">
        <span class="ana-pastille">HDV ${esc(d.hdv)}</span>
        ${d.date_export ? `<span>Export du village : ${date(Date.parse(d.date_export))} à ${new Date(Date.parse(d.date_export)).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}</span>` : ""}
        ${age > 1 ? `<span class="ana-pastille alerte">Export vieux de ${Math.floor(age)} j : refais l'export pour un résultat à jour</span>` : ""}
      </p>
      <div class="ana-cartes">${cartes(d)}</div>
      <div class="ana-duo">
        <section class="ana-bloc">
          <h3 class="ana-titre">Progression à l'HDV ${esc(d.hdv)} <small>niveaux faits / max à cet HDV</small></h3>
          <div class="ana-barres">${barres(d)}</div>
        </section>
        <section class="ana-bloc">
          <h3 class="ana-titre">Prochaines actions <small>à lancer dans cet ordre</small></h3>
          ${(d.prochaines || []).length ? `<div class="ana-actions-defile" tabindex="0" aria-label="Prochaines actions"><table class="ana-actions">
            <thead><tr><th scope="col">#</th><th scope="col">Qui</th><th scope="col">Amélioration</th>
              <th scope="col">Quand</th><th scope="col">Prix</th><th scope="col">Durée</th></tr></thead>
            <tbody>${actions(d)}</tbody>
          </table></div>` : `<p class="ana-vide">Rien à lancer : tout est au max à cet HDV.</p>`}
        </section>
      </div>
      <section class="ana-bloc">
        <h3 class="ana-titre">Planning des améliorations <small>ouvriers relancés dès qu'ils finissent, sans gemmes ni potions</small></h3>
        ${nb ? `<div class="ana-outils">
          <ul class="ana-legende">${legende(d)}</ul>
          <div class="ana-zoom" role="group" aria-label="Zoom du planning">
            <button type="button" class="ana-bouton" data-vue="hdv" aria-pressed="true">Jusqu'à l'HDV ${esc(d.hdv + 1)}</button>
            <button type="button" class="ana-bouton" data-vue="tout" aria-pressed="false">Tout le planning</button>
            <button type="button" class="ana-bouton gris" data-zoom="0.67" aria-label="Dézoomer">−</button>
            <button type="button" class="ana-bouton gris" data-zoom="1.5" aria-label="Zoomer">+</button>
          </div>
        </div>
        <div class="ana-gantt">
          <div class="ana-noms" aria-hidden="true">
            <div style="height:${HAUT_AXE}px">Qui ?</div>
            ${d.lignes.map((l) => `<div class="${/^Labo/.test(l.piste) ? "labo" : /^Animal/.test(l.piste) ? "animalerie" : ""}" style="height:${HAUT_LIGNE}px">${esc(l.piste)}</div>`).join("")}
            <div style="height:${HAUT_BAS}px"></div>
          </div>
          <div class="ana-defile" tabindex="0" aria-label="Planning, défilement horizontal"></div>
        </div>
        <p class="ana-note">Passe la souris sur un bloc pour voir le détail et les dates. Blocs hachurés : améliorations déjà lancées.</p>`
        : `<p class="ana-vide">Plus rien à améliorer à cet HDV : tu peux passer à l'HDV ${esc(d.hdv + 1)}.</p>`}
      </section>
      <details class="ana-bloc ana-texte">
        <summary>Rapport texte (ordre conseillé, coûts détaillés)</summary>
        <pre>${esc(d.texte || "")}</pre>
      </details>
    </div>`;
    if (!nb) return;

    const defile = el.querySelector(".ana-defile");
    const b = bornes(d);
    const largeur = () => (defile.clientWidth || 1000) - 80;
    const ajuste = (fin) => Math.min(30, Math.max(1, largeur() / ((fin - b.debut) / JOUR)));
    let px = ajuste(b.hdv !== null ? b.hdv + 4 * JOUR : b.fin);
    const dessine = () => { defile.innerHTML = gantt(d, px, id); };
    dessine();
    el.querySelectorAll(".ana-zoom button").forEach((bt) => bt.addEventListener("click", () => {
      const centre = (defile.scrollLeft + defile.clientWidth / 2) / defile.scrollWidth;
      if (bt.dataset.vue) {
        px = ajuste(bt.dataset.vue === "hdv" && b.hdv !== null ? b.hdv + 4 * JOUR : b.fin);
      } else {
        px = Math.min(40, Math.max(0.5, px * Number(bt.dataset.zoom)));
      }
      el.querySelectorAll(".ana-zoom [data-vue]").forEach((x) => x.setAttribute("aria-pressed", String(x === bt)));
      dessine();
      defile.scrollLeft = bt.dataset.vue ? 0 : centre * defile.scrollWidth - defile.clientWidth / 2;
    }));
  };

  // à l'impression, le rapport texte est déplié
  window.addEventListener("beforeprint", () => document.querySelectorAll("details.ana-texte").forEach((x) => { x.open = true; }));
})();
