# Bot Clash of Clans (BlueStacks 5) : notes du développeur

> **Bot non officiel, non affilié à Supercell. L'utilisation d'un bot est contraire aux conditions d'utilisation de Supercell : risque de bannissement du compte.**

Ce fichier est pour le développement. Les acheteurs suivent `GUIDE_INSTALLATION.md` (livré dans le zip, pas ce
fichier).

Cible : Windows 10/11, BlueStacks 5 (n'importe quel dossier, instance ou port adb), écran de l'instance 1600 x 900
DPI 240, jeu en français. Dépendances : bibliothèque standard + `opencv-python` + `numpy` + Tesseract (langue `fra`).

## Fichiers

| Fichier | Rôle |
|---|---|
| `coc_bot.py` | le bot : capture, toucher, modèles (`modeles/`), `ecran()`, OCR, attaque, remparts, amélioration, base des ouvriers, garde des gemmes |
| `superviseur.py` | relance le bot (et le jeu) s'il s'arrête tout seul ; `--duree`, `--attaques`, `--sans-limite` ; les autres options passent au bot |
| `interface.py` + `interface_web/` | la fenêtre : petit serveur sur `127.0.0.1:47232` (jeton + contrôle Host/Origin), ouverte dans Edge `--app` |
| `bluestacks.py` | installation, instances, adb et réglage d'une instance BlueStacks (voir plus bas) |
| `ressources_jeu.py` | copie les polices du jeu depuis l'appareil du joueur vers `ressources_jeu/` |
| `images_jeu.py` | copie les images officielles (troupes, sorts, héros, bâtiments) depuis l'écran du jeu du joueur vers `ressources_jeu/images/<cat>/<clé>.png` |
| `analyse.py` | analyse du compte depuis l'export JSON du village (`donnees/jeu/` = tables du jeu 19.32.4) |
| `compos.py` + `donnees/compos.json` | compos proposées par HDV et liens d'armée |
| `INSTALLER.bat`, `INTERFACE.bat`, `LANCER_BOT.bat` | installation, fenêtre, lancement sans fenêtre (ASCII + CRLF obligatoires) |
| `outils/test_lecture.py` | tests hors ligne sur `outils/captures_test/` |
| `outils/construire_version.py` | construit le zip de vente (voir « Livraison ») |
| `images_troupes.py` | ancien nom de `images_jeu.py` (redirection), à supprimer quand plus rien ne l'importe |

Créés à l'usage, jamais livrés (`.gitignore`) : `interface_reglages.json`, `interface_profils.json`,
`donnees/village.json`, `ressources_jeu/`, `rapports/`, `captures/`, `a_verifier/`, `versions/`.

## Modèle de l'interface (contrat v3)

Réglages (`interface_reglages.json`) : `village` (`principal` | `mdo`), `objectif` (`farm` | `amelio`), cases `murs`,
`farmer` (seulement avec `amelio`), `essai`, `amelio_labo`, `amelio_animaux`, `amelio_heros`, `recolte` ; nombres
`reserve_or`, `reserve_elixir`, `reserve_noir`, `murs_des_or`, `murs_des_elixir`, `murs_max`, `seuil`, `min_or`,
`min_elixir`, `min_noir`, `recherches_max` ; limite `limite` (`aucune` | `duree` | `attaques`), `heures`, `minutes`,
`attaques` ; `hdv`, `compo_10` … `compo_17` ; `instance` (nom BlueStacks, `""` = automatique), `appareil` (adresse
adb, `""` = automatique). Les anciens fichiers (`bot` = `farm_remparts` | `farm` | `mdo` | `mdo_remparts` |
`amelio` | `amelio_mdo`) sont repris.

`arguments(r)` dans `interface.py` :

| Village + objectif | Options passées |
|---|---|
| principal + farm | réglages d'attaque + `--recette` de l'HDV + (murs ? réserves, seuils, `--murs-max` : `--sans-remparts`) |
| principal + amelio | `--amelioration` + réserves + `--sans-labo/animaux/heros` (+ `--farmer` + réglages d'attaque + recette) + (murs ? remparts : `--sans-remparts`) |
| mdo + farm | `--mdo` (+ `--murs-mdo --murs-max` si murs) |
| mdo + amelio | `--mdo --amelioration` (+ `--farmer`) (+ `--murs-mdo` si murs) |
| toujours | `--essai`, `--sans-recolte`, `--appareil`, limites du superviseur |

## Options de la ligne de commande

`LANCER_BOT.bat [options]` = `superviseur.py [options]`. Sans `--duree` / `--attaques` / `--sans-limite`, le
superviseur demande la limite (Entrée ou 30 s sans réponse = sans limite).

| Option | Effet | Défaut |
|---|---|---|
| `--duree 2h` / `--attaques 40` / `--sans-limite` | (superviseur) limite de la session | question |
| `--seuil 2500000` | or + élixir minimum pour attaquer | 2 000 000 |
| `--min-or N` / `--min-elixir N` / `--min-noir N` | minimum par ressource pour attaquer (noir illisible = village passé) | 0 |
| `--recherches-max N` | « Suivant » d'affilée avant de rentrer au village | 300 |
| `--recette "BOT EDRAG"` | recette sauvegardée à activer une fois avant d'attaquer | armée laissée telle quelle |
| `--reserve-or N` / `--reserve-elixir N` | jamais mis dans les remparts | 1 000 000 |
| `--murs-des-or N` / `--murs-des-elixir N` | remparts seulement quand la ressource atteint ce seuil | 0 |
| `--murs-max N` | remparts au plus par passage au village | 8 |
| `--sans-remparts` | jamais de remparts | remparts |
| `--sans-recolte` | jamais de récolte (bulles, charrette) | toutes les 15 min |
| `--mdo` | base des ouvriers au lieu du village principal | village principal |
| `--murs-mdo` | (avec `--mdo`) remparts de la base des ouvriers avec son or et son élixir | non |
| `--amelioration` | lance les améliorations (ouvriers, labo, animalerie, puis remparts si permis) ; sans `--farmer`, n'attaque jamais | farm |
| `--farmer` | (avec `--amelioration`) attaque en boucle et fait le passage d'amélioration à chaque retour au village ; avec `--mdo` : combats et amélioration de la base des ouvriers | non |
| `--sans-labo` / `--sans-animaux` / `--sans-heros` | (avec `--amelioration`) pas de recherche / d'animal / de héros | tout |
| `--reserve-noir N` | (avec `--amelioration`) élixir noir jamais dépensé | 0 |
| `--essai` | navigue et lit tout, ne touche jamais le bouton final qui dépense ; en attaque, s'arrête avant le 1er combat | non |
| `--appareil 127.0.0.1:5565` | adresse adb de l'appareil (prioritaire sur `ADB_SERIAL` et la détection) | automatique |

Variables d'environnement : `ADB` (adb à utiliser), `ADB_SERIAL` (appareil), `TESSERACT` (tesseract.exe).

Codes de sortie du bot : 0 limite atteinte, 2 arrêt (le superviseur relance), 3 BlueStacks injoignable (relance
après 30 s), 4 arrêt de sécurité gemmes (pas de relance), 5 un autre bot tourne déjà, 130 Ctrl+C. Un seul bot à la
fois (verrou sur le port 47231, partagé avec la récupération des images et « Envoyer au jeu »).

## BlueStacks (`bluestacks.py`)

- `trouver()` -> `{"installe", "dossier", "adb", "conf", "instances": [{"nom", "port", "largeur", "hauteur", "dpi",
  "adb_actif", "en_marche"}]}`. Registre `HKLM\SOFTWARE\BlueStacks_nxt` (`InstallDir`, `UserDefinedDir`, vue 64 bits),
  puis `bluestacks.conf`. `port` = `status.adb_port` (port du moment) sinon `adb_port`.
- `adb_exe()` : variable `ADB`, sinon `HD-Adb.exe` de BlueStacks, sinon `platform-tools/` du bot, sinon le PATH. Un seul
  adb pour tous les processus : deux adb de versions différentes se coupent le serveur.
- `choisir_appareil(instance="")` -> `(adb, "127.0.0.1:<port>")` : l'instance demandée, sinon une instance allumée
  (en 1600 x 900 de préférence), sinon la première ; port relu à chaque appel.
- `bluestacks_ouvert()` : `HD-Player.exe` ou le gestionnaire d'instances tourne (dans le doute : oui).
- `regler_instance(nom, conf=None)` -> `(ok, message)` : refusé si BlueStacks est ouvert ou si le bot / la capture
  tourne ; nom contrôlé (`[A-Za-z0-9_]{1,40}` et présent dans le fichier) ; copie `bluestacks.conf.bot_<date>.bak` à
  côté du fichier ; écrit seulement `fb_width`, `fb_height`, `dpi`, `custom_resolution_selected` de l'instance et
  `bst.enable_adb_access` (commun à toutes les instances) ; fins de ligne gardées ; écriture atomique.
- `bluestacks.conf` contient des jetons et l'adresse du compte Google : seules les clés ci-dessus sont lues, jamais
  journalisées ni renvoyées telles quelles. Les programmes viennent du registre, jamais de ce fichier (modifiable par
  tous les comptes Windows).
- `python bluestacks.py` affiche ce qui est trouvé ; `--verifier` teste sur un faux fichier, puis lit le vrai sans le
  modifier.

## Contrôles

```
python outils/test_lecture.py            lecture des captures de test (hors ligne)
python bluestacks.py --verifier
python interface.py --verifier
python analyse.py --verifier
python compos.py --verifier
python images_jeu.py --verifier
python outils/construire_version.py --verifier
python interface.py --diagnostic         ce qu'INSTALLER.bat affiche à la fin
```

## Livraison

`python outils/construire_version.py` construit `versions/BotCoC_<date>.zip` (dossier `BotCoC/`, `VERSION.txt`,
`SHA256SUMS.txt`) à partir d'une liste blanche, et affiche l'empreinte SHA-256 du zip à publier sur le Discord.
Il refuse de construire si un fichier interdit passe (réglages, `village.json`, rapports, captures, `ressources_jeu/`,
`outils/`, polices, `.bak`…), si un texte contient le tag joueur de `donnees/village.json`, un tag joueur ou le nom
d'utilisateur Windows du PC, ou si un `.bat` n'est pas en ASCII + CRLF. Il signale (sans refuser) le prénom du vendeur
dans les textes, un `contact.json` vide et les fichiers tirés du jeu. `--verifier` relit le dernier zip : liste,
exclusions, empreintes.

Avant de vendre :

- remplir `contact.json` (`discord`, `discord_id`, `serveur`) ;
- **fichiers tirés du jeu** : `modeles/` (découpes de l'écran du jeu, chiffres de sa police) et `donnees/jeu/`
  (tables décodées de l'APK) sont nécessaires au bot et partent dans le zip. Ce sont des fichiers de Supercell :
  décision à prendre en connaissance de cause (les tables pourraient être extraites de l'APK du joueur au premier
  lancement, comme les polices ; les modèles, non, tant que le bot ne sait pas naviguer sans eux) ;
- jamais de `platform-tools/` de Google (redistribution interdite) : le bot utilise `HD-Adb.exe` de BlueStacks.

**Version sans Python (plus tard)** : pas faite. Ni PyInstaller ni le paquet « embeddable » de Python ne sont sur ce PC.
Piste retenue : Python 3.12 « embeddable » (python.org, signé, redistribuable) dans `python/`, avec numpy et
`opencv-python-headless` aux versions testées dans `python/Lib/site-packages`, et les `.bat` qui appellent
`python\pythonw.exe`. PyInstaller est déconseillé : exécutable non signé (SmartScreen, Smart App Control),
`sys.executable` relancé par `interface.py` et `superviseur.py`, dossiers de données perdus en mode « onefile ».
Tesseract reste à installer à part (sa copie portable embarque des bibliothèques GPL/LGPL).

## Ce que le bot ne fait jamais

Gemmes, Magasin, « Booster », « Améliorer l'armée », super troupe « Activer », « Combat classé », les « + » des gemmes
et du bouclier, Pass or et offres payantes, objets magiques (potions, livres, marteaux, anneaux de rempart),
« Terminer maintenant » avec gemmes, chat et demandes du clan, paramètres du jeu ; à la notation : « PLUS TARD »
seulement. Il ne touche que des boutons reconnus (modèles) ou des boutons verts dont le texte est sur une liste, et
vérifie titre, prix et monnaie avant tout « Confirmer ». Gemmes en baisse : arrêt de sécurité sans relance. Compte
ouvert sur un autre appareil : attente d'au moins 10 min avant de recharger le jeu.

## Limites connues

- Toutes les positions sont mesurées en 1600 x 900 (DPI 240) : `regler_instance()` ou le réglage à la main.
- Le jeu doit être en français (modèles et textes lus).
- Le bonus d'étoiles et le trésor du château ne sont pas récupérés ; le château n'est pas rempli automatiquement.
