# Journal des changements

## v3.1 — 10/12/2026 — Événement Forge

- Nouvel objectif **Événement Forge** (village principal, du 10/12 09:00 au 22/12 09:00, heure de Paris) : un farm complet qui vise les matériaux d'assemblage de la Hache tempétueuse. Hors des dates, l'objectif est grisé et le démarrage est refusé.
- Choix de récompense en combat : rune d'abord, puis le matériau qui manque aux commandes. En « Farmer » pendant l'événement, la fenêtre est aussi gérée, avec l'or et l'élixir d'abord.
- Bâtiment d'événement toutes les 30 min (case à cocher) : collecte, les 4 commandes gratuites du jour, récompenses gratuites.
- Recherche de village : un village dont le matériau ne sert pas aux commandes est passé (4 fois d'affilée au plus).
- Carte « Événement Forge » sur l'écran Bot : points, matériaux gagnés, commandes validées, choix non faits. Nouvelle page d'aide « Événement Forge » et préréglage « Forge (événement) ».
- `python coc_bot.py --calibrer-forge` : captures des écrans de l'événement pour le réglage, sans aucun toucher. Avant ce réglage, le bot observe seulement (aucune récompense ni bouton de l'événement touché).
- Garde-fous : jamais le Pass d'assemblage, jamais « Actualiser » ni un prix en gemmes, jamais « Échanger » ni « Demander » avec le clan, jamais « Combat classé ».

## v3 — 09/12/2026

### Modes du bot
- Moins de modes : **Village** (principal ou base des ouvriers) × **Objectif** (Farmer ou Améliorer), plus des cases à cocher :
  « Améliorer les remparts avec le surplus », « Attaquer aussi pour payer les améliorations » (Améliorer seulement), « Mode essai ».
- Nouvelle option `--farmer` : avec `--amelioration`, le bot attaque et fait un passage d'amélioration (ouvriers, labo, animaux, puis remparts) à chaque retour au village.
- Nouvelle option `--appareil 127.0.0.1:<port>` pour choisir l'instance BlueStacks ; sinon détection automatique.
- Les anciens réglages (« bot » = farm_remparts, amelio, mdo...) sont repris automatiquement.

### Sécurité
- Fenêtre « Connexion perdue - Un autre appareil se connecte » : le bot ne touche plus rien et attend 10 min, puis 30 et 60 min ; à la 4e fois en 2 h, il s'arrête (code 6).
- Recherche de village : STOP, pause, fin de session et maximum de « Suivant » vérifiés à chaque tour.
- Mode essai : aucun combat, aucun « Confirmer » qui dépense, y compris sur la base des ouvriers.
- Gemmes relues juste après chaque « Confirmer » : arrêt immédiat si elles baissent.
- Codes de sortie clairs (0 fin, 2 blocage, 3 BlueStacks injoignable, 4 gemmes, 5 bot déjà lancé, 6 compte joué ailleurs, 7 installation à corriger, 64 options invalides).

### Corrections vues en vrai
- Bateau de la base des ouvriers reconnu même quand la vue est zoomée.
- Butin « x2 » (chiffres jaunes) lu correctement pendant les événements.
- Attaque possible sans ballons dans l'armée (ouverture aux électro-dragons).

### BlueStacks et installation
- Nouveau module `bluestacks.py` : trouve BlueStacks 5 (n'importe quel dossier, instance ou port) et son HD-Adb.
- Bouton « Régler » dans l'interface : 1600 x 900, DPI 240 et ADB, BlueStacks fermé, avec une sauvegarde de l'ancien réglage.
- Au démarrage, le bot vérifie Tesseract (français), l'écran 1600 x 900 et le DPI 240 ; message en français sinon.
- `INSTALLER.bat` et `GUIDE_INSTALLATION.md` réécrits pour les acheteurs.

### Interface
- Nouvelle interface : écrans Bot, Compos, Analyse, Journal, Aide (10 pages), et assistant du premier lancement en 5 étapes (premier lancement en mode essai).
- Images officielles prises dans le jeu du joueur (`images_jeu.py`, rangées dans `ressources_jeu/images/`) ; plus aucune image dessinée à la main.
- Alertes lues à voix haute pour les lecteurs d'écran, sélection visible autrement que par la couleur.

### Livraison
- `outils/construire_version.py` construit `versions/BotCoC_<date>.zip` à partir d'une liste blanche, avec empreintes SHA-256, sans fichiers personnels ni ressources prises dans le jeu.
