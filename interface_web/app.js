// Page de l'interface (v3) : 5 écrans (Bot, Compos, Analyse, Journal, Aide), réglages gardés tout seuls,
// état du bot, BlueStacks, images officielles prises dans le jeu du joueur, assistant du premier lancement.
"use strict";

const JETON = document.querySelector('meta[name="jeton"]').content;
const $ = (s, e = document) => e.querySelector(s);
const $$ = (s, e = document) => [...e.querySelectorAll(s)];
const LIEN = "https://link.clashofclans.com/fr?action=CopyArmy&army=";
const USAGES = {farm: "Farm", guerre: "Guerre", "farm+guerre": "Farm + guerre"};
const ECRANS = ["bot", "compos", "analyse", "journal", "aide"];
const ANCIENS_ONGLETS = ["attaque", "amelioration", "session", "remparts", "profils"];
const ANCIENNES_AIDES = {bots: "bot", installation: "bluestacks"};
// champs lus par arguments(r) (interface.py) pour chaque village x objectif ; « murs » : lus en plus quand la case
// des remparts est cochée. interface.py --verifier relit ce JSON et le compare à arguments() : à garder identiques.
const CHAMPS = /*CHAMPS*/{
  "principal farm": {"base": ["attaques", "min_elixir", "min_noir", "min_or", "recette", "recherches_max", "seuil"],
    "murs": ["murs_des_elixir", "murs_des_or", "murs_max", "reserve_elixir", "reserve_or"]},
  "principal amelio": {"base": ["amelio_animaux", "amelio_heros", "amelio_labo", "farmer", "reserve_elixir",
    "reserve_noir", "reserve_or"], "murs": ["murs_des_elixir", "murs_des_or", "murs_max"]},
  "principal amelio farmer": {"base": ["amelio_animaux", "amelio_heros", "amelio_labo", "attaques", "farmer",
    "min_elixir", "min_noir", "min_or", "recette", "recherches_max", "reserve_elixir", "reserve_noir", "reserve_or",
    "seuil"], "murs": ["murs_des_elixir", "murs_des_or", "murs_max"]},
  "mdo farm": {"base": ["attaques"], "murs": ["murs_max"]},
  "mdo amelio": {"base": ["amelio_labo", "farmer"], "murs": []},
  "mdo amelio farmer": {"base": ["amelio_labo", "attaques", "farmer"], "murs": []},
  "principal forge": {"base": ["attaques", "forge_commandes", "min_elixir", "min_noir", "min_or", "recette",
    "recherches_max", "seuil"], "murs": ["murs_des_elixir", "murs_des_or", "murs_max", "reserve_elixir", "reserve_or"]}
}/*FIN*/;
const AVANCES = ["seuil", "min_or", "min_elixir", "min_noir", "recherches_max", "reserve_or", "reserve_elixir",
  "reserve_noir", "murs_des_or", "murs_des_elixir", "murs_max", "recolte", "instance", "appareil"];
const APPAREIL = /^((127\.0\.0\.1|localhost):\d{4,5}|emulator-\d{4})?$/;   // = APPAREIL de interface.py
const IMPORTANT = /ESSAI|gemmes|Bilan|erreur|arrêt|autre appareil|===|FORGE/i;
const GEMMES = /arrêt de sécurité/i;                     // coc_bot (ArretSecurite) et superviseur (code 4)
const AUTRE_APPAREIL = /autre appareil/i;                // coc_bot : fenêtre « Connexion perdue »
const MOTS = {arrete: ["■", "Arrêté"], marche: ["●", "En marche"], pause: ["⏸", "En pause"],
  arret: ["…", "Arrêt en cours"], deconnecte: ["×", "Interface déconnectée"]};

let n = 0, lignes = [], charge = false, dernier = null, defaut = {}, minuterieSauve = null, profils = [];
let enMarche = false, imagesEnCours = false, progresImages = "", arretDemandeA = 0, motPrecedent = "";
let diag = null, diagHeure = null, diagEnCours = null, bs = null, bsMessage = null, images = null, compos = [];
let compoIntrouvable = false, retourRessources = null, phraseAnnoncee = "";
let forgeEtat = {actif: false}, forgeCle = "";            // etat().forge : événement en cours, nom, dates

/* ---------- outils ---------- */
async function api(chemin, corps) {
  const options = corps === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json", "X-Jeton": JETON}, body: JSON.stringify(corps)};
  let r;
  try {
    r = await fetch(chemin, options);
  } catch (e) {
    throw new Error("L'interface ne répond plus. Relance INTERFACE.bat.");
  }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) {
    const err = new Error(d.erreur || `Une erreur est survenue (code ${r.status}). Le détail est dans le journal.`);
    err.donnees = d;
    throw err;
  }
  return d;
}

function el(tag, props = {}, ...enfants) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.includes("-")) e.setAttribute(k, v === true ? "" : v);
    else e[k] = v;
  }
  e.append(...enfants.flat().filter(x => x !== null && x !== undefined && x !== false));
  return e;
}

// même règle que nombre() dans interface.py : « 2 000 000 », « 2M », « 1,5M », « 500k »
function nombre(texte) {
  const t = String(texte).trim().toLowerCase().replace(/[\s\u00a0\u202f]/g, "").replace(/,/g, ".");
  const m = /^(\d+(?:\.\d+)?)([km]?)$/.exec(t);
  return m ? Math.round(parseFloat(m[1]) * {"": 1, k: 1e3, m: 1e6}[m[2]]) : null;
}
const fmt = v => v.toLocaleString("fr-FR");

function duree(ms) {
  const min = Math.floor(ms / 60000);
  if (min < 1) return "moins d'1 min";
  const h = Math.floor(min / 60);
  return h ? `${h} h${min % 60 ? " " + (min % 60) + " min" : ""}` : `${min} min`;
}

function alerte(texte) {
  $("#alerte-texte").textContent = texte;
  $("#alerte").hidden = false;
}
$("#alerte-fermer").addEventListener("click", () => { $("#alerte").hidden = true; });

// message de réussite près de sa cause, 6 s (ou plus), jamais le seul endroit où le résultat se voit
function succes(sel, contenu, ms = 6000) {
  const z = typeof sel === "string" ? $(sel) : sel;
  z.replaceChildren(...[].concat(contenu));
  clearTimeout(z.minuterie);
  z.minuterie = setTimeout(() => z.replaceChildren(), ms);
}

// boîte de confirmation : résout « oui », « non » ou null (Échap)
function confirmer({titre, texte, oui, non = "Annuler", danger = false}) {
  const d = $("#confirmation");
  $("#conf-titre").textContent = titre;
  $("#conf-texte").textContent = texte;
  $("#conf-oui").textContent = oui;
  $("#conf-oui").className = "bouton " + (danger ? "danger" : "principal");
  $("#conf-non").textContent = non;
  d.returnValue = "";
  d.showModal();
  $("#conf-non").focus();
  return new Promise(res => d.addEventListener("close", () => res(d.returnValue || null), {once: true}));
}
$("#conf-oui").addEventListener("click", () => $("#confirmation").close("oui"));
$("#conf-non").addEventListener("click", () => $("#confirmation").close("non"));

/* ---------- écrans ---------- */
function aller(focus) {
  let h = decodeURIComponent(location.hash.slice(1));
  if (ANCIENS_ONGLETS.includes(h)) {
    $("#avances").open = true;
    h = "bot";
    history.replaceState(null, "", "#bot");
  } else if (h.startsWith("aide-")) {
    const p = h.slice(5);
    h = "aide/" + (ANCIENNES_AIDES[p] || p);
    history.replaceState(null, "", "#" + h);
  }
  let [ecran, page] = h.split("/");
  if (!ECRANS.includes(ecran)) ecran = "bot";
  for (const s of $$(".ecran")) s.hidden = s.dataset.ecran !== ecran;
  for (const a of $$(".nav a")) {
    if (a.dataset.nav === ecran) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  if (ecran === "aide") pageAide(page, focus);
  else if (focus) $(ecran === "bot" ? "#t-faire" : `#e-${ecran} h1`).focus();   // h1 de Bot invisible : focus sur un titre vu
  if (ecran === "compos") chargerCompos();
  if (ecran === "journal") dessinerJournal(true);
}
window.addEventListener("hashchange", () => aller(true));

function pageAide(nom, focus) {
  const pages = $$(".page-aide");
  if (!pages.some(p => p.dataset.page === nom)) nom = "demarrage";
  for (const p of pages) p.hidden = p.dataset.page !== nom;
  for (const a of $$("#pages-aide a")) {
    if (a.dataset.page === nom) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  $("#choix-aide").value = nom;
  if (focus) $(`.page-aide[data-page="${nom}"] h1`).focus();
  if (nom === "contact") chargerContact();
  if (nom === "bluestacks" && !diag && !diagEnCours) verifierTout();
}
$("#choix-aide").append(...$$("#pages-aide a").map(a => new Option(a.textContent, a.dataset.page)));
$("#choix-aide").addEventListener("change", ev => { location.hash = "#aide/" + ev.target.value; });

/* ---------- réglages ---------- */
function lire() {
  const r = {};
  for (const e of $$("[data-cle]")) {
    if (e.type === "radio") { if (e.checked) r[e.dataset.cle] = e.value; }
    else if (e.type === "checkbox") r[e.dataset.cle] = e.checked;
    else r[e.dataset.cle] = e.value;
  }
  return r;
}

function remplir(r) {
  for (const e of $$("[data-cle]")) {
    const k = e.dataset.cle;
    if (!(k in r)) continue;
    if (e.type === "radio") e.checked = e.value === r[k];
    else if (e.type === "checkbox") e.checked = !!r[k];
    else {
      if (e.tagName === "SELECT" && ![...e.options].some(o => o.value === String(r[k]))) e.append(new Option(r[k], r[k]));
      e.value = r[k];
    }
  }
  majChamps();
  phraseAnnoncee = $("#resume").textContent;
}

const combinaison = r => `${r.village} ${r.objectif}` + (r.objectif === "amelio" && r.farmer ? " farmer" : "");
const visibles = r => {
  const t = CHAMPS[combinaison(r)] || CHAMPS["principal farm"];
  return new Set([...t.base, ...(r.murs ? t.murs : [])]);
};
const utile = e => !e.closest("[hidden]");
const recetteCourante = () => ($("#compo_" + $("#hdv").value) || {value: ""}).value.trim();

// ce qui ne sert pas au choix village x objectif est caché et pas vérifié (même table que arguments())
function majChamps() {
  let r = lire();
  const radioForge = $('input[name="objectif"][value="forge"]');
  radioForge.disabled = !forgeEtat.actif || r.village === "mdo";
  if (r.village === "mdo" && r.objectif === "forge") {   // = propres() : pas d'événement dans la base des ouvriers
    $('input[name="objectif"][value="farm"]').checked = true;
    r = lire();
  }
  $("#forge-dates").textContent = !forgeEtat.debut ? "Événement indisponible."
    : forgeEtat.actif ? `Du ${forgeEtat.debut} au ${forgeEtat.fin}.`
    : `Pas en cours : du ${forgeEtat.debut} au ${forgeEtat.fin}.`;
  if (r.village === "mdo" && forgeEtat.actif) $("#forge-dates").textContent += " Village principal seulement.";
  const vis = visibles(r), mdo = r.village === "mdo";
  if (r.limite === "attaques" && !vis.has("attaques")) {
    $("#limite").value = "aucune";
    r = lire();
    $("#aide-limite").textContent = "Le bot n'attaque pas : arrêt au nombre d'attaques indisponible.";
  } else if (r.limite !== "aucune") {
    $("#aide-limite").textContent = "";
  }
  for (const e of $$("[data-champ]")) {
    e.hidden = !vis.has(e.dataset.champ);
    if (e.tagName === "OPTION") e.disabled = e.hidden;
  }
  for (const g of $$("[data-groupe]")) g.hidden = !$$("[data-champ]", g).some(e => !e.hidden);
  $("#g-amelio").hidden = r.objectif !== "amelio";
  $("#nom-labo").textContent = mdo ? "Labo des étoiles" : "Laboratoire";
  $("#z-duree").hidden = r.limite !== "duree";
  $("#z-attaques").hidden = r.limite !== "attaques";
  const ro = nombre(r.reserve_or), re = nombre(r.reserve_elixir);
  $("#aide-murs").textContent = mdo ? "Avec l'or et l'élixir de la base des ouvriers."
    : `Garde au moins ${ro === null ? r.reserve_or : fmt(ro)} d'or et ${re === null ? r.reserve_elixir : fmt(re)} `
      + "d'élixir (modifiable dans Réglages avancés).";
  $("#aide-murs-max").textContent = mdo ? "Payés avec l'or et l'élixir de la base des ouvriers, jamais avec des gemmes."
    : "Payés avec l'or et l'élixir du village, jamais avec des gemmes.";
  for (const p of $$(".puce")) {
    p.setAttribute("aria-pressed", String(nombre(p.dataset.valeur) === nombre($("#" + p.dataset.puce).value)));
  }
  $("#b-demarrer").textContent = r.essai ? "Démarrer l'essai" : "Démarrer";
  $("#puce-essai").hidden = !r.essai;
  for (const i of $$("#autres-hdv [data-hdv]")) i.hidden = i.dataset.hdv === r.hdv;
  if (document.activeElement !== $("#recette")) $("#recette").value = recetteCourante();
  $("#resume").textContent = phrase(r);
  ligneRecette(r);
  $$("[data-nombre]").forEach(verifier);
  verifierAppareil();
  const modifies = AVANCES.filter(k => k in defaut && differe(r[k], defaut[k])).length;
  $("#compteur").textContent = modifies ? `${modifies} modifié${modifies > 1 ? "s" : ""}` : "";
}

function differe(a, b) {
  if (typeof b === "boolean") return a !== b;
  const x = nombre(a), y = nombre(b);
  return x !== null && y !== null ? x !== y : String(a).trim() !== String(b).trim();
}

function texteDuree(r) {
  const h = nombre(r.heures) || 0, m = nombre(r.minutes) || 0;
  return h ? `${h} h${m ? " " + m : ""}` : `${m} min`;
}

// phrase « Le bot va… » (Résumé)
function phrase(r) {
  const mdo = r.village === "mdo", amelio = r.objectif === "amelio", farmer = amelio && r.farmer;
  let t;
  if (r.objectif === "forge" && !mdo) {
    t = "Le bot attaque en boucle et prend d'abord les matériaux d'assemblage (rune en priorité)"
      + (r.forge_commandes ? ", valide les commandes gratuites toutes les 30 min" : "")
      + (r.murs ? ", met le surplus d'or et d'élixir dans les remparts" : "");
  } else if (!amelio) {
    t = mdo ? "Le bot attaque en boucle dans la base des ouvriers" + (r.murs ? ", puis met le surplus dans les remparts" : "")
      : "Le bot attaque en boucle au village principal"
        + (r.murs ? ", puis met le surplus d'or et d'élixir dans les remparts" : " et garde tout le butin");
  } else {
    const quoi = ["bâtiments"];
    if (!mdo && r.amelio_heros) quoi.push("héros");
    if (r.amelio_labo) quoi.push(mdo ? "labo des étoiles" : "laboratoire");
    if (!mdo && r.amelio_animaux) quoi.push("animalerie");
    t = `Le bot lance les améliorations ${mdo ? "dans la base des ouvriers" : "au village principal"} (${quoi.join(", ")})`
      + (farmer ? ", et attaque pour gagner les ressources" : ", sans attaquer");
  }
  const attaque = !amelio || farmer;
  t += r.limite === "duree" ? `, pendant ${texteDuree(r)}`
    : r.limite === "attaques" && attaque ? `, pendant ${r.attaques} attaques`
    : ", jusqu'à ce que tu cliques sur « Arrêter »";
  t += ".";
  if (amelio && r.murs) t += " Le surplus va dans les remparts.";
  if (r.essai) t += " Mode essai : rien n'est dépensé.";
  if (r.objectif === "forge" && !forgeEtat.actif) t += " L'événement Forge n'est pas en cours : le démarrage sera refusé.";
  return t;
}

function ligneRecette(r) {
  const z = $("#ligne-recette"), recette = recetteCourante();
  if (z.hidden) return;
  const lien = el("a", {href: "#compos", textContent: recette ? "Changer" : "Choisir"});
  z.replaceChildren(recette ? `Recette : « ${recette} » (HDV ${r.hdv}) · ` : "Recette : aucune, le bot attaque avec l'armée déjà prête · ", lien);
}

function verifier(e) {
  const v = nombre(e.value), min = Number(e.dataset.min || 0), aide = $("#" + e.id + "-aide");
  let faute = "";
  if (utile(e)) {
    if (v === null) faute = "× Écris un nombre, par exemple 2 000 000, 2M, 1,5M ou 500k.";
    else if (v < min) faute = `× Au moins ${min}.`;
    else if (e.id === "minutes" && v === 0 && nombre($("#heures").value) === 0) faute = "× Choisis une durée d'au moins 1 minute.";
  }
  e.setAttribute("aria-invalid", String(!!faute));
  if (aide) {
    aide.dataset.base = aide.dataset.base || aide.className;   // « aide » : écho « = 2 000 000 » ; « faute » : erreur seule
    aide.textContent = faute || (aide.dataset.base !== "aide" || v === null || v < 1000 ? "" : "= " + fmt(v));
    aide.className = faute ? "faute" : aide.dataset.base;
  }
  return !faute;
}

function verifierAppareil() {
  const e = $("#appareil"), ok = APPAREIL.test(e.value.trim());
  e.setAttribute("aria-invalid", String(!ok));
  $("#appareil-aide").textContent = ok ? "" : "× Écris une adresse comme 127.0.0.1:5565, ou laisse vide.";
  return ok;
}

function sauver() {
  clearTimeout(minuterieSauve);
  return api("/api/reglages", {reglages: lire()})
    .catch(() => alerte("Réglages non enregistrés. Réessaie ; si ça continue, relance l'interface."));
}

function change() {
  majChamps();
  clearTimeout(minuterieSauve);
  minuterieSauve = setTimeout(sauver, 600);
}

document.addEventListener("input", ev => {
  const e = ev.target;
  if (!e.dataset || !e.dataset.cle) return;
  change();
  if (e.id === "hdv") { $("#hdv-aide").textContent = ""; chargerCompos(); }
  if (e.id === "instance") synchroInstances();
  if (/^compo_/.test(e.dataset.cle) && !$("#e-compos").hidden) dessinerCompos();
});

// le Résumé n'est pas une zone « live » (elle parlerait à chaque frappe) : annoncé ici, une fois par vrai changement
document.addEventListener("change", ev => {
  if (!ev.target.dataset || !ev.target.dataset.cle || $("#resume").textContent === phraseAnnoncee) return;
  phraseAnnoncee = $("#resume").textContent;
  $("#annonce").textContent = phraseAnnoncee;
});

$("#recette").addEventListener("input", () => {
  const champ = $("#compo_" + $("#hdv").value);
  if (!champ) return;
  champ.value = $("#recette").value;
  change();
  dessinerCompos();
});

for (const p of $$(".puce")) {
  p.addEventListener("click", () => {
    const champ = $("#" + p.dataset.puce);
    champ.value = p.dataset.valeur;
    champ.dispatchEvent(new Event("input", {bubbles: true}));
  });
}

$("#avances").open = localStorage.getItem("avances_ouverts") === "1";
$("#avances").addEventListener("toggle", () => localStorage.setItem("avances_ouverts", $("#avances").open ? "1" : "0"));

$("#b-defaut").addEventListener("click", async () => {
  if (await confirmer({titre: "Remettre les réglages avancés par défaut ?",
    texte: "Village, objectif et options ne changent pas.", oui: "Remettre par défaut"}) !== "oui") return;
  remplir(Object.fromEntries(AVANCES.map(k => [k, defaut[k]])));
  synchroInstances();
  sauver();
});

// recettes des autres HDV (on garde la sienne en changeant d'HDV)
$("#autres-hdv").append(...Array.from({length: 8}, (_, i) => {
  const h = String(10 + i);
  return el("div", {className: "champ", "data-hdv": h},
    el("label", {htmlFor: "compo_" + h, textContent: `Recette pour l'HDV ${h}`}),
    el("input", {id: "compo_" + h, type: "text", maxLength: 40, "data-cle": "compo_" + h}));
}));

for (const i of $$("#autres-hdv input")) i.setAttribute("list", "noms-recettes");

/* ---------- état du bot ---------- */
function afficherEtat(d) {
  const mot = !d ? "deconnecte" : !d.en_marche ? "arrete" : d.arret_demande ? "arret" : d.pause ? "pause" : "marche";
  const [glyphe, texte] = MOTS[mot];
  $("#pastille").className = "pastille " + mot;
  $("#pastille").replaceChildren(el("span", {"aria-hidden": "true", textContent: glyphe}), " " + texte);
  $("#etat-mot").className = "etat-mot " + mot;
  $("#etat-mot .glyphe").textContent = glyphe;
  $("#etat-texte").textContent = texte;
  if (mot !== motPrecedent) {
    if (motPrecedent) $("#annonce").textContent = "Bot : " + texte.toLowerCase();
    if (mot === "arret") arretDemandeA = Date.now();
    motPrecedent = mot;
  }
  $("#b-demarrer").hidden = mot !== "arrete";
  $("#b-pause").hidden = $("#b-arreter").hidden = !(mot === "marche" || mot === "pause");
  $("#b-pause").textContent = mot === "pause" ? "Reprendre" : "Pause";
  $("#b-encours").hidden = mot !== "arret";
  const depuis = $("#etat-depuis"), arret = $("#etat-arret");
  if (d && d.en_marche && d.debut) {
    depuis.hidden = false;
    depuis.textContent = "Depuis " + duree(Date.now() - d.debut * 1000);
    arret.hidden = false;
    arret.textContent = "Arrêt prévu : " + (d.arret && d.arret.fin ? "dans " + duree(Math.max(0, d.arret.fin * 1000 - Date.now()))
      : d.arret && d.arret.attaques ? `après ${d.arret.attaques} attaques` : "aucun");
  } else {
    depuis.hidden = !(d && dernier);
    if (dernier) depuis.textContent = `Dernière session : ${dernier.debut}, ${dernier.minutes ? duree(dernier.minutes * 60000) : "moins d'1 min"}`;
    arret.hidden = true;
  }
  signal(d, mot);
  const marche = !!(d && d.en_marche);
  if (marche !== enMarche) {
    enMarche = marche;
    $("#raison-envoyer").hidden = !enMarche;
    $("#note-marche").hidden = !enMarche;
    majAssistant();
    for (const b of $$(".b-envoyer")) b.disabled = enMarche;
    rendreRessources();
    rendreBlueStacks();
  }
  const enCours = !!(d && d.images_en_cours);
  const progres = (lignes.filter(l => l.startsWith("=== images : ")).pop() || "").slice(13);
  if (enCours !== imagesEnCours || (enCours && progres !== progresImages)) {
    const fini = imagesEnCours && !enCours;
    imagesEnCours = enCours;
    progresImages = progres;
    rendreRessources();
    if (fini) chargerImages().then(() => { if (!$("#e-compos").hidden) chargerCompos(); });
  }
}

// une seule alerte à la fois, la plus importante d'abord
function signal(d, mot) {
  const z = $("#signal"), actions = [];
  let texte = "", grave = false, annoncer = false, gemmes = false;
  const depuisDemarrage = lignes.slice(lignes.map(l => l.startsWith("=== démarrage")).lastIndexOf(true) + 1);
  const autre = [...lignes].reverse().find(l => AUTRE_APPAREIL.test(l));
  if (!d) {
    texte = "L'interface ne répond plus. Le bot continue peut-être. Relance INTERFACE.bat pour le retrouver.";
    grave = annoncer = true;
  } else if (depuisDemarrage.some(l => GEMMES.test(l))) {
    texte = "Arrêt de sécurité : tes gemmes ont baissé. Vérifie le jeu avant de relancer.";
    grave = gemmes = true;
    actions.push(el("a", {className: "bouton petit", href: "#journal", textContent: "Voir le journal"}));
  } else if (d.en_marche && autre && recente(autre, 15)) {
    texte = "Ton compte est ouvert sur un autre appareil. Le bot attend au moins 10 min avant de recharger le jeu.";
    annoncer = true;
  } else if (!d.en_marche && diag && pasPret()) {
    const c = pasPret();
    texte = `BlueStacks n'est pas prêt : ${c.nom.toLowerCase()} (${c.detail}).`;
    actions.push(el("a", {className: "bouton petit", href: "#aide/bluestacks", textContent: "Régler"}));
  } else if (mot === "pause") {
    texte = "La pause commence après le combat en cours. « Reprendre » relance le bot.";
  } else if (mot === "arret") {
    texte = "Le bot s'arrête après le combat en cours.";
    if (Date.now() - arretDemandeA > 10000) {
      const b = el("button", {type: "button", className: "lien danger", textContent: "Forcer l'arrêt"});
      b.addEventListener("click", forcerArret);
      actions.push(b);
    }
  }
  const cle = texte + "|" + actions.length;
  if (z.dataset.cle === cle) return;                     // pas de réécriture chaque seconde (focus, lecteurs d'écran)
  z.dataset.cle = cle;
  z.hidden = !texte;
  z.className = "signal" + (grave ? " grave" : "");
  $("#signal-texte").textContent = texte;
  $("#signal-actions").replaceChildren(...actions);
  $("#signal-actions").hidden = !actions.length;
  if (annoncer) $("#annonce").textContent = texte;
  $("#signal-alerte").textContent = gemmes ? texte : "";      // role=alert : arrêt gemmes lu tout de suite, une fois
}

// ligne « HH:MM:SS … » écrite il y a moins de `minutes`
function recente(ligne, minutes) {
  const m = /^(\d\d):(\d\d):(\d\d)/.exec(ligne);
  if (!m) return false;
  const t = new Date();
  t.setHours(+m[1], +m[2], +m[3], 0);
  let ecart = Date.now() - t.getTime();
  if (ecart < 0) ecart += 86400000;
  return ecart < minutes * 60000;
}

// lignes techniques cachées dans la carte Activité (chemins, réglages de démarrage) ; le Journal garde tout
const TECHNIQUE = /^(adb :|BlueStacks : device|remparts :|mode |Bot Clash|\[superviseur\]|=== démarrage|Ressources : \{)|[A-Z]:\\/;

// premier contrôle bloquant du dernier diagnostic (null : tout va bien)
const pasPret = () => (diag || []).find(c => !c.ok && c.niveau !== "info") || null;

function ajouter(nouvelles) {
  if (!nouvelles.length) return;
  lignes.push(...nouvelles);
  if (lignes.length > 2000) lignes = lignes.slice(-2000);
  const recentes = lignes.filter(l => l.trim() && !/^[\s=-]+$/.test(l)
    && !TECHNIQUE.test(l.replace(/^\d\d:\d\d:\d\d\s*/, ""))).slice(-6);
  $("#activite").replaceChildren(...recentes.map(l => {
    const m = /^(\d\d:\d\d:\d\d) ?(.*)$/.exec(l);
    return m ? el("li", {}, el("span", {className: "heure", textContent: m[1]}), el("span", {textContent: m[2].trim()}))
             : el("li", {className: "aide", textContent: l});
  }));
  majForge();
  if (!$("#e-journal").hidden) dessinerJournal(false);
}

// carte Forge : lignes « FORGE … » du bot depuis le dernier démarrage (formats du contrat, spec Forge §1.3)
function majForge() {
  const depuis = lignes.slice(lignes.map(l => l.startsWith("=== démarrage")).lastIndexOf(true) + 1);
  const mat = {bois: 0, pierre: 0, argile: 0, rune: 0};
  let commandes = 0, sansChoix = 0, points = null, vu = false;
  for (const l of depuis) {
    if (!l.includes("FORGE")) continue;
    vu = true;
    let m = /FORGE choix : (bois|pierre|argile|rune) \+(\d+)/.exec(l);
    if (m) mat[m[1]] += Number(m[2]);
    if (/FORGE choix : aucun/.test(l)) sansChoix++;
    m = /FORGE commandes : \+(\d+) \(total (\d+)\) ; points (\d+|\?)\/(\d+)/.exec(l);
    if (m) { commandes = Number(m[2]); points = [m[3], Number(m[4])]; }
  }
  $("#carte-forge").hidden = !forgeEtat.actif && !vu;
  $("#t-forge").textContent = forgeEtat.equipement || "Événement Forge";
  const base = points ? points[1] : 4500, p = points && points[0] !== "?" ? Number(points[0]) : null;
  $("#forge-points").textContent = `Points : ${p === null ? "?" : fmt(p)} / ${fmt(base)}`;
  $("#forge-barre").max = base;
  $("#forge-barre").value = p || 0;
  $("#forge-barre").hidden = p === null;
  $("#forge-mat").textContent = "Matériaux gagnés : " + Object.entries(mat).map(([k, v]) => `${k} ${fmt(v)}`).join(", ");
  $("#forge-cmd").textContent = `Commandes validées : ${commandes}`;
  $("#forge-sans").textContent = `Choix non faits : ${sansChoix}`;
  $("#forge-sans-aide").hidden = !sansChoix;
}

function dessinerJournal(enBasForce) {
  const j = $("#journal"), enBas = enBasForce || j.scrollTop + j.clientHeight >= j.scrollHeight - 30;
  const important = $('input[name="filtre-journal"]:checked').value === "important";
  const vues = important ? lignes.filter(l => IMPORTANT.test(l)) : lignes;
  j.textContent = vues.length ? vues.join("\n") : "Rien pour l'instant. Le journal se remplit dès que tu cliques sur « Démarrer ».";
  if (enBas) j.scrollTop = j.scrollHeight;
}

async function sonder() {
  try {
    const d = await api("/api/etat?depuis=" + n);
    if (d.n < n) lignes = [];                           // serveur relancé : journal repris depuis le début
    forgeEtat = d.forge || {actif: false};
    if (JSON.stringify(forgeEtat) !== forgeCle) {        // l'événement commence ou finit, page ouverte
      forgeCle = JSON.stringify(forgeEtat);
      if (charge) { majChamps(); majForge(); }
    }
    if (!charge) {
      charge = true;
      defaut = d.defaut || {};
      dernier = d.derniere || null;
      remplir(d.reglages);
      majForge();
      if (!$("#e-compos").hidden) chargerCompos();
      chargerProfils();
      if (d.premier) ouvrirAssistant();
    }
    ajouter(d.lignes);
    if (!lignes.length && !$("#activite").children.length) {
      $("#activite").replaceChildren(el("li", {className: "aide", textContent:
        "Rien pour l'instant. Le journal se remplit dès que tu cliques sur « Démarrer »."}));
    }
    n = d.n;
    afficherEtat(d);
  } catch (e) {
    afficherEtat(null);
  }
}

/* ---------- commandes ---------- */
async function demarrer() {
  majChamps();
  const faux = [...$$("[data-nombre]").filter(utile).filter(e => !verifier(e)), ...(verifierAppareil() ? [] : [$("#appareil")])][0];
  if (faux) {
    if ($("#avances").contains(faux)) $("#avances").open = true;
    faux.focus();
    alerte("Un réglage n'est pas compris : corrige la case marquée en rouge.");
    return;
  }
  const c = pasPret();
  if (c) {
    const choix = await confirmer({titre: "BlueStacks n'est pas prêt",
      texte: `${c.nom} : ${c.detail}. ${c.aide}`, oui: "Démarrer quand même", non: "Vérifier"});
    if (choix === "non") { location.hash = "#aide/bluestacks"; verifierTout(); }
    if (choix !== "oui") return;
  }
  $("#alerte").hidden = true;
  const essai = $("#essai").checked;
  try {
    afficherEtat(await api("/api/demarrer", {reglages: lire()}));
    succes("#etat-retour", essai ? "Bot démarré en mode essai : rien n'est dépensé." : "Bot démarré.");
  } catch (e) {
    alerte(e.message);
  }
}
$("#b-demarrer").addEventListener("click", demarrer);
$("#b-pause").addEventListener("click", () => api("/api/pause", {}).then(afficherEtat, e => alerte(e.message)));
$("#b-arreter").addEventListener("click", () => api("/api/arreter", {}).then(afficherEtat, e => alerte(e.message)));

async function forcerArret() {
  if (await confirmer({titre: "Forcer l'arrêt ?", oui: "Forcer l'arrêt", danger: true,
    texte: "Le bot s'arrête tout de suite, même en plein combat. Le combat en cours peut être perdu."}) !== "oui") return;
  api("/api/arreter", {forcer: true}).then(afficherEtat, e => alerte(e.message));
}

/* ---------- compos ---------- */
// « Électro-dragon » -> « ÉD », « Sort de rage » -> « Ra » : jeton neutre quand l'image du jeu manque
function initiales(nom) {
  const mots = nom.split(/[\s-]+/).filter(m => !/^(de|des|du|la|le|les|d'|l'|sort)$/i.test(m));
  const lettres = mots.length > 1 ? mots[0][0] + mots[1][0] : (mots[0] || nom).slice(0, 2);
  return lettres[0].toUpperCase() + lettres.slice(1);
}

function jeton(nom, nomeEcrit) {
  return el("span", {className: "jeton", textContent: initiales(nom), role: nomeEcrit ? null : "img",
    "aria-label": nomeEcrit ? null : nom, "aria-hidden": nomeEcrit ? "true" : null});
}

// image officielle (si récupérée) ou initiales ; nomEcrit : le nom est déjà écrit à côté
function visuel(x, nomEcrit) {
  const nom = x.nom + (x.nb && !nomEcrit ? ` ×${x.nb}` : "");
  if (!x.img) return jeton(nom, nomEcrit);
  const i = el("img", {className: "icone", src: x.img, alt: nomEcrit ? "" : nom, width: 28, height: 28});
  i.addEventListener("error", () => i.replaceWith(jeton(nom, nomEcrit)));
  return i;
}

async function chargerCompos() {
  const hdv = $("#hdv").value, liste = $("#liste-compos");
  let d;
  try {
    d = await api("/api/compos?hdv=" + encodeURIComponent(hdv));
  } catch (e) {
    liste.replaceChildren(el("li", {className: "vide", textContent: e.message}));
    return;
  }
  if (hdv !== $("#hdv").value) return;                 // HDV changé entre-temps
  compos = d.compos || [];
  compoIntrouvable = !!d.introuvable;
  const noms = [...new Set(compos.map(c => (c.recette || "").trim()).filter(Boolean))];
  $("#noms-recettes").replaceChildren(...noms.map(x => new Option(x, x)));
  dessinerCompos();
}

function dessinerCompos() {
  const hdv = $("#hdv").value, recette = recetteCourante(), liste = $("#liste-compos");
  const nbJ = compos.filter(c => c.jouable).length;
  $("#f-jouables").textContent = `Jouables par le bot (${nbJ})`;
  $("#f-toutes").textContent = `Toutes (${compos.length})`;
  let f = $('input[name="filtre"]:checked');
  if (!f) {
    f = $(`input[name="filtre"][value="${nbJ ? "jouables" : "toutes"}"]`);
    f.checked = true;
  }
  const rang = c => (c.recette && c.recette.trim() === recette ? 0 : c.jouable ? 1 : 2);
  const vues = compos.filter(c => f.value === "toutes" || c.jouable)
    .sort((a, b) => rang(a) - rang(b) || a.nom.localeCompare(b.nom, "fr"));
  let vide = "";
  if (compoIntrouvable) vide = "La liste des compos est introuvable (fichier donnees/compos.json). Réinstalle le bot ou contacte le vendeur.";
  else if (!compos.length) vide = "Aucune compo proposée pour cet HDV.";
  else if (!vues.length) vide = `Le bot ne sait jouer aucune compo pour l'HDV ${hdv}. Affiche « Toutes » pour voir les conseils à jouer à la main.`;
  liste.replaceChildren(...(vide ? [el("li", {className: "vide", textContent: vide})] : vues.map(c => ligneCompo(c, hdv, recette))));
  const sansImage = compos.length && compos.every(c => [...c.troupes, ...c.sorts].every(x => !x.img));
  $("#bandeau-images").hidden = !sansImage || localStorage.getItem("bandeau_images") === "masque";
  $("#raison-envoyer").hidden = !enMarche;
}
$("#filtre").addEventListener("change", dessinerCompos);
$("#b-bandeau-fermer").addEventListener("click", () => {
  localStorage.setItem("bandeau_images", "masque");
  $("#bandeau-images").hidden = true;
});
$("#b-images-compos").addEventListener("click", recupererImages);

function ligneCompo(c, hdv, recette) {
  const utilisee = !!c.recette && c.recette.trim() === recette;
  const armee = [...c.troupes, ...(c.engin ? [c.engin] : []), ...c.sorts];
  const statut = utilisee ? el("span", {className: "statut utilisee", textContent: "✓ Utilisée"})
    : c.jouable ? el("span", {className: "statut jouable", textContent: "✓ Jouable"})
    : el("span", {className: "statut conseil", textContent: "Conseil"});
  const icones = el("ul", {className: "icones", "aria-label": "Armée"}, armee.slice(0, 8).map(x =>
    el("li", {}, visuel(x, false), x.nb ? el("span", {className: "nb", "aria-hidden": "true", textContent: "×" + x.nb}) : null)),
    armee.length > 8 ? el("li", {className: "plus", textContent: `+${armee.length - 8}`}) : null);
  const actions = el("div", {className: "actions"});
  if (c.jouable && !utilisee && c.recette) {
    const u = el("button", {type: "button", className: "bouton principal petit", textContent: "Utiliser",
      "aria-label": `Utiliser ${c.nom}`});
    u.addEventListener("click", () => utiliserCompo(c, hdv));
    actions.append(u);
  }
  const envoyer = el("button", {type: "button", className: "bouton petit b-envoyer", textContent: "Envoyer au jeu",
    disabled: enMarche, "aria-label": `Envoyer ${c.nom} au jeu`});
  envoyer.addEventListener("click", () => envoyerCompo(c));
  actions.append(envoyer);
  const idDet = "det-" + c.id;
  const chevron = el("button", {type: "button", className: "bouton petit chevron", textContent: "Détails", "aria-expanded": "false",
    "aria-controls": idDet, "aria-label": `Détails : ${c.nom}`});
  const details = el("div", {className: "compo-details", id: idDet, hidden: true});
  chevron.addEventListener("click", () => {
    const ouvert = chevron.getAttribute("aria-expanded") !== "true";
    chevron.setAttribute("aria-expanded", String(ouvert));
    if (ouvert && !details.children.length) details.append(...detailsCompo(c));
    details.hidden = !ouvert;
  });
  return el("li", {className: "compo"},
    el("div", {className: "compo-ligne"}, statut, el("span", {className: "compo-nom", textContent: c.nom, title: c.nom}),
      el("span", {className: "usage", textContent: USAGES[c.usage] || c.usage}), icones,
      actions, chevron),
    details);
}

function tuiles(liste, etiquette) {
  return el("ul", {className: "tuiles", "aria-label": etiquette}, liste.map(x =>
    el("li", {}, visuel(x, true), el("span", {textContent: (x.nb ? x.nb + " × " : "") + x.nom}))));
}

function copier(texte, zone, quoi) {
  navigator.clipboard.writeText(texte).then(() => succes(zone, `${quoi} copié.`),
    () => alerte("Copie impossible : sélectionne le texte, puis Ctrl+C."));
}

function detailsCompo(c) {
  const retour = el("p", {className: "retour succes", role: "status"});
  const r = [tuiles([...c.troupes, ...(c.engin ? [c.engin] : []), ...c.sorts], "Armée")];
  if (c.heros.length) r.push(el("p", {}, el("b", {textContent: "Héros : "})), tuiles(c.heros, "Héros"));
  if (c.chateau) r.push(el("p", {}, el("b", {textContent: "Château : "}), c.chateau));
  if (c.strategie) r.push(el("p", {}, el("b", {textContent: "Stratégie : "}), c.strategie));
  if (c.recette) {
    const b = el("button", {type: "button", className: "bouton petit", textContent: "Copier le nom"});
    b.addEventListener("click", () => copier(c.recette, retour, "Nom de la recette"));
    r.push(el("p", {className: "lien-armee"}, `Nom de la recette dans le jeu : « ${c.recette} »`, b));
  }
  if (c.lien) {
    const champ = el("input", {type: "text", readOnly: true, value: LIEN + c.lien, "aria-label": "Lien d'armée"});
    const b = el("button", {type: "button", className: "bouton petit", textContent: "Copier"});
    b.addEventListener("click", () => copier(champ.value, retour, "Lien d'armée"));
    r.push(el("div", {className: "lien-armee"}, el("span", {className: "etiquette", textContent: "Lien d'armée"}), champ, b));
  }
  r.push(retour);
  return r;
}

async function utiliserCompo(c, hdv) {
  await sauver();
  try {
    const d = await api("/api/compo/choisir", {hdv, id: c.id});
    $("#compo_" + hdv).value = d.recette;
    $("#recette").value = d.recette;
    majChamps();
    dessinerCompos();
    succes("#compos-retour", [`HDV ${hdv} : le bot activera la recette « ${d.recette} ». Elle doit exister dans le jeu `
      + "sous ce nom exact. ", el("a", {href: "#aide/compos", textContent: "Comment la créer ?"})], 12000);
  } catch (e) {
    alerte(e.message);
  }
}

async function envoyerCompo(c) {
  if (await confirmer({titre: `Envoyer « ${c.nom} » au jeu ?`, oui: "Envoyer au jeu",
    texte: "Le jeu ouvre l'écran « Sauvegarder » des recettes. Tu choisis toi-même la recette à remplacer, puis tu la "
      + `renommes « ${c.recette || "BOT EDRAG"} ». La croix ferme sans rien changer.`}) !== "oui") return;
  try {
    succes("#compos-retour", (await api("/api/compo/envoyer", {id: c.id})).message, 12000);
  } catch (e) {
    alerte(e.message);
  }
}

/* ---------- préréglages ---------- */
function resumeCourt(r) {
  const t = [r.village === "mdo" ? "Base des ouvriers" : "Village principal",
    r.objectif === "amelio" ? "Améliorer" : r.objectif === "forge" ? "Événement Forge" : "Farmer"];
  if (r.objectif === "amelio" && r.farmer) t.push("attaque aussi");
  if ("murs" in r) t.push(r.murs ? "remparts" : "sans remparts");
  if (r.village !== "mdo" && (r.objectif !== "amelio" || r.farmer) && r.seuil) t.push(`butin ≥ ${r.seuil}`);
  if (r.min_noir && nombre(r.min_noir)) t.push(`noir ≥ ${r.min_noir}`);
  if (r.limite === "attaques") t.push(`${r.attaques} attaques`);
  else if (r.limite === "duree") t.push(texteDuree(r));
  if (r.essai) t.push("essai");
  return t.join(" · ");
}

async function chargerProfils(d) {
  try {
    profils = (d || await api("/api/profils")).profils;
  } catch (e) {
    alerte(e.message);
    return;
  }
  const propres = profils.filter(p => !p.integre).length;
  $("#liste-profils").replaceChildren(...profils.map(p => {
    const charger = el("button", {type: "button", className: "bouton petit", textContent: "Charger", "aria-label": `Charger ${p.nom}`});
    charger.addEventListener("click", () => chargerProfil(p));
    let suppr = null;
    if (!p.integre) {
      suppr = el("button", {type: "button", className: "bouton danger petit", textContent: "Supprimer", "aria-label": `Supprimer ${p.nom}`});
      suppr.addEventListener("click", async () => {
        if (await confirmer({titre: `Supprimer le préréglage « ${p.nom} » ?`, texte: "Cette action est définitive.",
          oui: "Supprimer", danger: true}) !== "oui") return;
        try { chargerProfils(await api("/api/profils", {nom: p.nom, supprimer: true})); }
        catch (e) { alerte(e.message); }
      });
    }
    return el("li", {}, el("span", {}, el("span", {className: "nom", textContent: p.nom}),
      p.integre ? el("span", {className: "puce-neutre", textContent: "fourni"}) : null),
      el("span", {className: "actions"}, charger, suppr),
      el("span", {className: "resume-p", textContent: resumeCourt({...defaut, ...p.reglages})}));
  }), ...(propres ? [] : [el("li", {className: "aide", textContent: "Aucun préréglage à toi. Règle le bot, puis enregistre-le ici."})]));
}

function chargerProfil(p) {
  const avant = lire();
  remplir({...avant, ...p.reglages});
  synchroInstances();
  sauver();
  const annuler = el("button", {type: "button", className: "lien", textContent: "Annuler"});
  annuler.addEventListener("click", () => {
    remplir(avant);
    synchroInstances();
    sauver();
    succes("#profil-retour", "Réglages d'avant remis.");
  });
  succes("#profil-retour", [`Préréglage « ${p.nom} » chargé. `, annuler], 15000);
}

$("#b-profil").addEventListener("click", async () => {
  const champ = $("#profil-nom"), nom = champ.value.trim(), faute = $("#profil-aide");
  faute.textContent = "";
  champ.setAttribute("aria-invalid", "false");
  if (!nom) {
    faute.textContent = "× Donne un nom au préréglage.";
    champ.setAttribute("aria-invalid", "true");
    champ.focus();
    return;
  }
  if (profils.some(p => p.nom === nom && !p.integre) && await confirmer({titre: `Remplacer le préréglage « ${nom} » ?`,
    texte: "Ses réglages seront remplacés par les réglages actuels.", oui: "Remplacer"}) !== "oui") return;
  try {
    chargerProfils(await api("/api/profils", {nom, reglages: lire()}));
    champ.value = "";
    succes("#profil-retour", `Préréglage « ${nom} » enregistré.`);
  } catch (e) {
    faute.textContent = "× " + e.message;
    champ.setAttribute("aria-invalid", "true");
  }
});

/* ---------- analyse ---------- */
let analyseCourante = null;
function montrerAnalyse(d) {
  analyseCourante = d;
  if (d.donnees && window.dessinerAnalyse) {
    window.imagesAnalyse = imagesBatiments();
    window.dessinerAnalyse($("#analyse-vue"), d.donnees);
  }
  const nom = d.fichier_html && d.fichier_html.split("/").pop(), lien = $("#b-rapport");
  lien.hidden = !nom;
  if (nom) lien.href = "/api/fichier?nom=" + encodeURIComponent(nom);
}

function erreurAnalyse(d) {
  const z = $("#analyse-erreur");
  z.hidden = false;
  z.replaceChildren(el("div", {},
    el("p", {textContent: d.erreur}),
    d.aide ? el("p", {textContent: d.aide, style: "margin-top:4px"}) : null,
    d.technique ? el("details", {}, el("summary", {textContent: "Détail technique"}), el("code", {textContent: d.technique})) : null));
}

$("#b-analyse").addEventListener("click", async () => {
  const b = $("#b-analyse"), note = $("#analyse-note");
  b.disabled = true;
  b.setAttribute("aria-busy", "true");
  b.textContent = "Analyse…";
  $("#analyse-erreur").hidden = true;
  try {
    const d = await api("/api/analyse", {});
    if (d.erreur) erreurAnalyse(d);
    else {
      note.textContent = d.note;
      montrerAnalyse(d);
      if (d.hdv) {
        $("#hdv").value = d.hdv;
        $("#hdv-aide").textContent = "Trouvé par l'analyse du compte.";
        majChamps();
      }
    }
  } catch (e) {
    erreurAnalyse({erreur: e.message});
  } finally {
    b.disabled = false;
    b.removeAttribute("aria-busy");
    b.textContent = "Analyser le compte";
  }
});

/* ---------- vérification, BlueStacks, ressources du jeu ---------- */
function diagnostic() {
  return diagEnCours || (diagEnCours = api("/api/diagnostic").then(d => { diag = d; }, e => {
    diag = [{nom: "Vérification", ok: false, detail: e.message, aide: "", niveau: "installation", technique: ""}];
  }).finally(() => {
    diagEnCours = null;
    diagHeure = new Date();
    rendrePanneaux();
    majCarteBS();
    $("#badge-aide").hidden = !pasPret();
  }));
}

function chargerBS() {
  return api("/api/bluestacks").then(d => { bs = d; }, e => { bs = {disponible: true, erreur: e.message}; })
    .finally(() => { listeInstances(); rendreBlueStacks(); majCarteBS(); });
}

function chargerImages() {
  return api("/api/images").then(d => { images = d; }, () => { images = null; })
    .finally(() => {
      decorer();
      rendreRessources();
      if (analyseCourante && imagesBatiments().ouvriers) montrerAnalyse(analyseCourante);
    });
}

let verifEnCours = null;
function verifierTout() {
  if (verifEnCours) return verifEnCours;
  for (const b of $$("[data-verifier], #b-verifier-bot")) { b.disabled = true; b.textContent = "Vérification…"; }
  diag = null;
  rendrePanneaux();
  verifEnCours = Promise.all([diagnostic(), chargerBS(), chargerImages()]).finally(() => {
    verifEnCours = null;
    for (const b of $$("[data-verifier], #b-verifier-bot")) { b.disabled = false; b.textContent = "Vérifier"; }
    const h = diagHeure.toLocaleTimeString("fr-FR", {hour: "2-digit", minute: "2-digit"});
    for (const z of $$("[data-verifie]")) z.textContent = `Vérifié à ${h}`;
  });
  return verifEnCours;
}
for (const b of $$("[data-verifier], #b-verifier-bot")) b.addEventListener("click", verifierTout);

function ligneVerif(c) {
  const genre = c.ok ? "oui" : c.niveau === "info" ? "info" : "non";
  return el("li", {className: genre},
    el("span", {className: "glyphe", "aria-hidden": "true", textContent: c.ok ? "✓" : genre === "info" ? "i" : "×"}),
    el("div", {className: "corps"},
      el("span", {}, el("span", {className: "nom", textContent: c.nom}), el("span", {className: "invisible", textContent: c.ok ? " : bon" : " : à régler"}),
        " : " + c.detail),
      c.aide ? el("span", {className: "aide", textContent: c.aide}) : null,
      !c.ok && c.technique ? el("details", {}, el("summary", {textContent: "Détail technique"}), el("code", {textContent: c.technique})) : null));
}

// replaceChildren sans les vides (null, false) : un « null » s'écrirait en texte
const remplacer = (z, ...x) => z.replaceChildren(...x.flat().filter(v => v !== null && v !== undefined && v !== false));
const attente = texte => el("p", {className: "aide", textContent: texte});

function rendrePanneaux() {
  for (const z of $$('[data-panneau="ordinateur"]')) {
    if (!diag) { z.replaceChildren(attente("Vérification en cours…")); continue; }
    const rangs = diag.filter(c => c.niveau === "installation" || c.nom === "Dossier du bot");
    const ok = rangs.every(c => c.ok);
    remplacer(z, el("ul", {className: "verif"}, rangs.map(ligneVerif)),
      ok ? el("p", {className: "succes", style: "margin-top:8px", textContent: "Tout est installé."}) : null);
  }
  rendreBlueStacks();
  rendreRessources();
  majAssistant();
}

const instanceOk = i => i.largeur === 1600 && i.hauteur === 900 && i.dpi === 240 && i.adb_actif;

function rendreBlueStacks() {
  for (const [k, z] of $$('[data-panneau="bluestacks"]').entries()) {
    const contenu = [];
    if (!bs) contenu.push(attente("Lecture des réglages de BlueStacks…"));
    else if (!bs.disponible) contenu.push(attente("Réglage de BlueStacks : pas encore disponible dans cette version."));
    else if (bs.erreur) contenu.push(el("p", {textContent: bs.erreur}),
      bs.technique ? el("details", {}, el("summary", {textContent: "Détail technique"}), el("code", {textContent: bs.technique})) : null);
    else if (!bs.installe) contenu.push(el("p", {textContent: "BlueStacks 5 n'est pas trouvé sur ce PC. Installe BlueStacks 5, "
      + "ouvre-le une fois, puis clique sur « Vérifier »."}));
    else contenu.push(...tableInstances(k));
    if (diag) {
      const rangs = diag.filter(c => c.niveau === "bluestacks");
      if (rangs.length) contenu.push(el("ul", {className: "verif", style: "margin-top:12px"}, rangs.map(ligneVerif)));
    }
    if (bsMessage) contenu.push(el("p", {className: bsMessage.erreur ? "faute" : "succes", role: bsMessage.erreur ? "alert" : "status",
      style: "margin-top:8px", textContent: bsMessage.texte}));
    remplacer(z, ...contenu);
  }
}

function tableInstances(k) {
  const choisie = $("#instance").value, occupe = enMarche || bs.bot, ferme = !bs.ouvert;
  const ligne = (valeur, cellules) => el("tr", {},
    el("td", {}, el("input", {type: "radio", name: "inst-" + k, value: valeur, checked: choisie === valeur,
      "data-instance": true, "aria-label": valeur ? `Utiliser l'instance ${valeur}` : "Choix automatique de l'instance"})),
    ...cellules);
  const aRegler = (bs.instances || []).filter(i => !instanceOk(i));
  const rangs = [ligne("", [el("td", {colSpan: 6, textContent: "Automatique : la première instance où ADB est activé."})])];
  for (const i of bs.instances || []) {
    const ecranOk = i.largeur === 1600 && i.hauteur === 900;
    let action = el("span", {className: "succes", textContent: "Prête"});
    if (!instanceOk(i)) {
      action = el("button", {type: "button", className: "bouton principal petit", textContent: "Régler",
        disabled: occupe || !ferme, "aria-label": `Régler l'instance ${i.nom}`});
      action.addEventListener("click", () => reglerInstance(i.nom));
    }
    rangs.push(ligne(i.nom, [el("th", {scope: "row", textContent: i.nom}),
      el("td", {textContent: `${i.largeur ?? "?"} x ${i.hauteur ?? "?"} ${ecranOk ? "✓" : "×"}`}),
      el("td", {textContent: `${i.dpi ?? "?"} ${i.dpi === 240 ? "✓" : "×"}`}),
      el("td", {textContent: i.adb_actif ? "activé ✓" : "désactivé ×"}),
      el("td", {textContent: i.port ? `127.0.0.1:${i.port}` : "—"}), el("td", {}, action)]));
  }
  const table = el("table", {className: "tableau"}, el("caption", {textContent: "Instances BlueStacks trouvées"}),
    el("thead", {}, el("tr", {}, ["Utiliser", "Nom", "Écran", "DPI", "ADB", "Adresse", "Action"].map(t => el("th", {scope: "col", textContent: t})))),
    el("tbody", {}, rangs));
  const r = [el("div", {className: "defile-x"}, table)];
  if (aRegler.length && (occupe || !ferme)) r.push(el("p", {className: "aide", style: "margin-top:8px", textContent: occupe ? "Arrête le bot d'abord."
    : "Ferme complètement BlueStacks (aussi l'icône près de l'horloge) pour modifier ses réglages."}));
  return r;
}

document.addEventListener("change", ev => {
  if (!ev.target.matches("[data-instance]")) return;
  const v = ev.target.value, s = $("#instance");
  if (![...s.options].some(o => o.value === v)) s.append(new Option(v, v));
  s.value = v;
  synchroInstances();
  change();
});

function synchroInstances() {
  for (const x of $$("[data-instance]")) x.checked = x.value === $("#instance").value;
}

function listeInstances() {
  const s = $("#instance"), v = s.value;
  const noms = (bs && bs.instances || []).map(i => i.nom);
  s.replaceChildren(new Option("Automatique (recommandé)", ""), ...[...new Set([...noms, v].filter(Boolean))].map(x => new Option(x, x)));
  s.value = v;
}

async function reglerInstance(nom) {
  if (await confirmer({titre: `Régler l'instance « ${nom} » ?`, oui: "Régler l'instance",
    texte: "Le bot va modifier le fichier de réglages de BlueStacks pour cette instance : écran 1600 x 900, DPI 240, "
      + "ADB activé. Une copie de sauvegarde datée est faite avant. L'écran des autres instances ne change pas ; "
      + "l'ADB, lui, vaut pour toutes les instances."}) !== "oui") return;
  try {
    await api("/api/bluestacks/regler", {nom});
    bsMessage = {texte: `Instance « ${nom} » réglée. Ouvre BlueStacks, lance Clash of Clans, puis clique sur « Vérifier ».`};
  } catch (e) {
    bsMessage = {texte: e.message, erreur: true};
  }
  chargerBS();
}

function rendreRessources() {
  const police = (diag || []).find(c => c.nom === "Police du jeu");
  for (const z of $$('[data-panneau="ressources"]')) {
    const policeOk = !!(police && police.ok), nb = images ? images.nombre : null;
    let bPolice = null;
    if (police && !police.ok) {                          // pas de bouton tant que la vérification n'a pas répondu
      bPolice = el("button", {type: "button", className: "bouton petit", textContent: "Récupérer", "aria-label": "Récupérer la police du jeu"});
      bPolice.addEventListener("click", recupererPolice);
    }
    const verbe = nb ? "Mettre à jour" : "Récupérer";
    const bImages = el("button", {type: "button", className: "bouton petit", "aria-label": `${verbe} les images du jeu`,
      textContent: imagesEnCours ? "Récupération en cours…" : verbe, disabled: imagesEnCours || enMarche || (images && !images.disponible)});
    bImages.addEventListener("click", recupererImages);
    remplacer(z, el("ul", {className: "verif"},
      el("li", {className: policeOk ? "oui" : "info"},
        el("span", {className: "glyphe", "aria-hidden": "true", textContent: policeOk ? "✓" : "i"}),
        el("div", {className: "corps"}, el("span", {}, el("span", {className: "nom", textContent: "Police du jeu"}),
          " : " + (police ? police.detail : "…")), bPolice ? el("span", {}, bPolice) : null)),
      el("li", {className: nb ? "oui" : "info"},
        el("span", {className: "glyphe", "aria-hidden": "true", textContent: nb ? "✓" : "i"}),
        el("div", {className: "corps"},
          el("span", {}, el("span", {className: "nom", textContent: "Images des troupes, sorts, héros et bâtiments"}),
            " : " + (nb === null ? "…" : nb ? `${nb} images` : "aucune image")),
          imagesEnCours ? el("span", {className: "aide", textContent: "Récupération : " + (progresImages || "lancement")}) : null,
          enMarche && !imagesEnCours ? el("span", {className: "aide", textContent: "Arrête le bot d'abord : la récupération ouvre des écrans du jeu."}) : null,
          images && !images.disponible ? el("span", {className: "aide", textContent: "Récupération des images : pas encore disponible dans cette version."}) : null,
          el("span", {}, bImages)))),
      retourRessources ? el("p", {className: retourRessources.erreur ? "faute" : "succes", style: "margin-top:8px",
        role: retourRessources.erreur ? "alert" : "status", textContent: retourRessources.texte}) : null,
      el("p", {className: "aide", style: "margin-top:8px", textContent: "Ces fichiers viennent de ton propre jeu. Rien de Supercell "
        + "n'est livré avec le bot. Ne partage pas le dossier ressources_jeu."}));
  }
}

async function recupererPolice() {
  try {
    const d = await api("/api/polices", {});
    retourRessources = {texte: d.message, erreur: !d.ok};
    const police = (diag || []).find(c => c.nom === "Police du jeu");
    if (police && d.ok) Object.assign(police, {ok: true, detail: "présente", aide: ""});
    if (d.ok) {                                          // la police sert tout de suite, sans recharger la page
      const f = new FontFace("CoC Titre", `url(/jeu/Supercell-Magic_5.ttf?${Date.now()})`);
      f.load().then(x => document.fonts.add(x), () => {});
    }
  } catch (e) {
    retourRessources = {texte: e.message, erreur: true};
  }
  rendreRessources();
}

async function recupererImages() {
  if (await confirmer({titre: "Récupérer les images du jeu ?", oui: "Récupérer",
    texte: "Le bot doit être arrêté. La récupération ouvre des écrans du jeu sans rien acheter ni lancer. "
      + "Ne touche pas au jeu pendant 2 à 5 minutes."}) !== "oui") return;
  try {
    retourRessources = {texte: (await api("/api/images", {})).message};
  } catch (e) {
    retourRessources = {texte: e.message, erreur: true};
  }
  rendreRessources();
}

// images officielles de bâtiments (décor : image si présente, sinon rien)
function imagesBatiments() {
  const b = new Set(images && images.batiments || []), url = c => (b.has(c) ? `/jeu/images/batiments/${c}.png` : null);
  return {ouvriers: url("ouvrier"), labo: url("labo"), animalerie: url("animalerie"), hdv: url("hdv")};
}

function decorer() {
  for (const z of $$("[data-img]")) {
    const [cat, cle] = z.dataset.img.split("/");
    const ok = images && (images[cat] || []).includes(cle);
    z.hidden = !ok;
    if (ok && !z.firstChild) {
      const i = el("img", {src: `/jeu/images/${cat}/${cle}.png`, alt: "", width: 24, height: 24});
      i.addEventListener("error", () => { z.hidden = true; });
      z.append(i);
    }
  }
}

function majCarteBS() {
  const z = $("#bs-ligne");
  if (!diag) { z.textContent = "Vérification…"; return; }
  const c = diag.find(x => !x.ok && (x.niveau === "bluestacks" || /^ADB/.test(x.nom)));
  if (c) {
    z.replaceChildren(el("span", {className: "faute", textContent: "× "}), `${c.nom} : ${c.detail}`);
    return;
  }
  const ecran = diag.find(x => /^Écran/.test(x.nom));
  const inst = bs && (bs.choisie || ((bs.instances || []).find(i => i.adb_actif) || {}).nom);
  z.replaceChildren(el("span", {className: "succes", textContent: "✓ "}), "Prêt" + (inst ? ` : instance « ${inst} »` : "")
    + (ecran ? `, ${ecran.detail}` : ""));
}

/* ---------- contact ---------- */
async function chargerContact() {
  const zone = $("#contact-liste");
  let c = {};
  try { c = await api("/api/contact"); } catch (e) { /* vide : « bientôt disponible » */ }
  const rangs = [["Discord", c.discord], ["Identifiant Discord", c.discord_id], ["Serveur Discord", c.serveur]].filter(([, v]) => v);
  if (!rangs.length) {
    zone.replaceChildren(el("p", {textContent: "Contact : bientôt disponible."}));
    return;
  }
  zone.replaceChildren(...rangs.map(([nom, v]) => {
    const b = el("button", {type: "button", className: "bouton petit", textContent: "Copier", "aria-label": `Copier ${nom}`});
    b.addEventListener("click", () => copier(v, "#contact-retour", nom));
    return el("div", {className: "contact-ligne"}, el("span", {className: "etiquette", textContent: nom}), el("code", {textContent: v}), b);
  }));
}

/* ---------- journal ---------- */
for (const r of $$('input[name="filtre-journal"]')) r.addEventListener("change", () => dessinerJournal(true));
$("#b-copier-journal").addEventListener("click", () => {
  navigator.clipboard.writeText($("#journal").textContent).then(
    () => succes("#journal-retour", "Journal copié : colle-le dans ton message au vendeur."),
    () => alerte("Copie impossible : sélectionne le texte du journal, puis Ctrl+C."));
});
$("#b-fin-journal").addEventListener("click", () => { const j = $("#journal"); j.scrollTop = j.scrollHeight; j.focus(); });

/* ---------- assistant du premier lancement ---------- */
const TITRES = ["Bienvenue", "Ton ordinateur", "BlueStacks", "Images du jeu", "Premier essai"];
let etape = 1;

function ouvrirAssistant() {
  etape = 1;
  const r = lire();
  $(`input[name="as-village"][value="${r.village}"]`).checked = true;
  // pas de Forge dans l'assistant (événement de 12 jours) : Farmer à la place
  ($(`input[name="as-objectif"][value="${r.objectif}"]`) || $('input[name="as-objectif"][value="farm"]')).checked = true;
  $("#assistant").showModal();
  montrerEtape();
}

function choixAssistant() {
  return {...lire(), village: $('input[name="as-village"]:checked').value,
    objectif: $('input[name="as-objectif"]:checked').value, essai: true};
}

function montrerEtape() {
  for (const d of $$("#assistant [data-etape]")) d.hidden = Number(d.dataset.etape) !== etape;
  $("#as-progres").textContent = `Étape ${etape} sur 5`;
  $("#as-titre").textContent = TITRES[etape - 1];
  $("#as-retour").hidden = etape === 1;
  $("#as-autre").textContent = "Terminer sans lancer";
  if ((etape === 2 || etape === 3) && !diag && !diagEnCours) verifierTout();
  majAssistant();
  $("#as-titre").focus();
}

function majAssistant() {
  if (!$("#assistant").open) return;
  const joignable = (diag || []).find(c => c.nom === "BlueStacks joignable");
  $("#as-suivant").textContent = etape === 1 ? "J'ai compris"
    : etape === 3 && !(joignable && joignable.ok) ? "Continuer quand même"
    : etape === 4 && !(images && images.nombre) ? "Plus tard"
    : etape === 5 ? (enMarche ? "Terminer" : "Lancer l'essai") : "Continuer";
  $("#as-autre").hidden = etape !== 5 || enMarche;       // bot déjà lancé : « Terminer » suffit
  $("#as-resume").textContent = phrase(choixAssistant());
}

function appliquerAssistant() {
  const c = choixAssistant();
  $(`input[name="village"][value="${c.village}"]`).checked = true;
  $(`input[name="objectif"][value="${c.objectif}"]`).checked = true;
  $("#essai").checked = true;
  majChamps();
}

$("#as-suivant").addEventListener("click", async () => {
  if (etape < 5) { etape++; montrerEtape(); return; }
  appliquerAssistant();
  await sauver();
  $("#assistant").close();
  if (!enMarche) demarrer();                             // bot déjà lancé : les choix servent au prochain démarrage
});
$("#as-retour").addEventListener("click", () => { etape--; montrerEtape(); });
$("#as-autre").addEventListener("click", () => { appliquerAssistant(); $("#assistant").close(); });
$("#as-passer").addEventListener("click", () => $("#assistant").close());
$("#assistant").addEventListener("close", () => sauver());   // réglages écrits : l'assistant ne revient plus tout seul
$("#assistant").addEventListener("change", majAssistant);
$("#b-relancer-assistant").addEventListener("click", ouvrirAssistant);

/* ---------- démarrage de la page ---------- */
aller(false);
rendrePanneaux();
sonder();
setInterval(sonder, 1000);
api("/api/analyse/derniere").then(montrerAnalyse, () => {});   // 404 : pas encore d'export
verifierTout();                                                 // une fois par ouverture ; puis « Vérifier »
chargerContact();
api("/api/heartbeat", {}).catch(() => {});
setInterval(() => api("/api/heartbeat", {}).catch(() => {}), 5000);   // sans ça, le serveur s'arrête (fenêtre fermée)
