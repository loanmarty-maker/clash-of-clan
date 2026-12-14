# Guide d'installation du bot Clash of Clans

> **Bot non officiel, non affilié à Supercell. L'utilisation d'un bot est contraire aux conditions d'utilisation de Supercell : risque de bannissement du compte.**

Suis les étapes dans l'ordre. Compte 20 à 30 minutes la première fois. **« Tu dois voir »** te dit si l'étape a marché.

---

## 1. Ce qu'il te faut

- Un PC sous **Windows 10 ou 11**, avec Internet.
- **BlueStacks 5** (gratuit, site officiel de BlueStacks). N'importe quelle instance convient : le bot la trouve seul.
- **Clash of Clans** installé dans BlueStacks, connecté à ton compte, **en français**.
- Le reste (Python, OpenCV, NumPy, Tesseract) : `INSTALLER.bat` s'en occupe et demande toujours avant d'installer.

---

## 2. Décompresser le bot

1. **Clic droit** sur le fichier `.zip` > **Propriétés** > coche **« Débloquer »** (si la case existe) > **OK**.
2. **Clic droit** sur le `.zip` > **Extraire tout…** > écris **`C:\`** > **Extraire**.
   - Évite le Bureau et « Documents » (souvent synchronisés par OneDrive), « Program Files », et les noms de dossier
     avec des accents.
   - Tu dois voir : un dossier `C:\BotCoC` avec `INSTALLER.bat`, `INTERFACE.bat` et `GUIDE_INSTALLATION.md`.
3. Ne lance rien depuis l'intérieur du `.zip` : toujours depuis le dossier extrait.

---

## 3. Installer ce qu'il faut

Windows peut afficher **« Windows a protégé votre ordinateur »** : clique sur **Informations complémentaires**, puis
**Exécuter quand même** (le bot n'est pas signé).

1. Double-clique sur **`INSTALLER.bat`**. Une fenêtre noire fait 4 étapes :
   1. **Python** : s'il manque, tape **O** puis Entrée pour l'installer. Ensuite **ferme la fenêtre et relance
      `INSTALLER.bat`**.
   2. **OpenCV et NumPy** : installés tout seuls (il faut Internet).
   3. **Tesseract** (lecture des textes du jeu) : s'il manque, tape **O**. Si la **langue française** manque, la
      fenêtre explique quoi faire : relancer l'installateur de Tesseract et cocher **« French »**, ou copier le
      fichier `fra.traineddata` dans le dossier qu'elle affiche.
   4. **Vérification** : une liste de lignes **[OK]** ou **[!!]**.
2. Une ligne **[!!]** ? Fais ce qu'elle dit, puis relance `INSTALLER.bat` (c'est rapide la 2e fois).

---

## 4. Préparer BlueStacks

1. Installe **BlueStacks 5** et ouvre-le une fois.
2. Dans BlueStacks, ouvre le **Play Store**, installe **Clash of Clans** et connecte ton compte (Supercell ID).
3. Dans le jeu : **Paramètres** > **Langue** > **Français**.
   - Tu dois voir : « Combattre », « Construire »… en français.
4. **Ferme complètement BlueStacks** (aussi l'icône près de l'horloge), puis double-clique sur **`INTERFACE.bat`**.
5. Va dans **Aide** > **BlueStacks et installation**. Le tableau liste tes instances BlueStacks.
   - Une instance marquée **×** (écran, DPI ou ADB) : clique sur **« Régler »** puis confirme. Le bot règle
     l'écran en **1600 x 900**, le **DPI à 240** et **active ADB**. Il garde une copie datée de l'ancien réglage.
   - ADB est un réglage commun : il s'active pour toutes tes instances.
6. Rouvre BlueStacks et Clash of Clans, puis clique sur **« Vérifier »**.
   - Tu dois voir : toutes les lignes cochées.

Tu préfères régler à la main ? Dans BlueStacks : **Paramètres** > **Affichage** : **1600 x 900**, DPI **240** ;
**Paramètres** > **Avancé** : active **« Android Debug Bridge (ADB) »**. Enregistre, puis redémarre BlueStacks.

Plusieurs instances ? Laisse **« Automatique »** : le bot prend celle qui est allumée. Sinon, choisis-la dans le
tableau (colonne « Utiliser ») ou dans **Bot** > **Réglages avancés** > **Instance BlueStacks**.

---

## 5. Premier lancement

À la première ouverture, `INTERFACE.bat` montre un **assistant en 5 étapes** (tu peux le passer, et le relancer
depuis **Aide** > **Démarrage rapide**) :

1. **Bienvenue** : ce que fait le bot et l'avertissement.
2. **Ton ordinateur** : la vérification de l'installation.
3. **BlueStacks** : le tableau des instances et le bouton **« Régler »** (voir étape 4).
4. **Images du jeu** (facultatif) : **« Récupérer »** copie la police et les images des troupes, sorts, héros et
   bâtiments depuis **ton** jeu. Bot arrêté, ne touche pas au jeu pendant 2 à 5 minutes. Sans elles, l'interface
   affiche des initiales.
5. **Premier essai** : **« Lancer l'essai »**. En mode essai, le bot fait son tour sans rien dépenser.
   - Tu dois voir : la carte **État** passe à **« En marche »** et la carte **Activité** se remplit.

---

## 6. La recette « BOT EDRAG » (attaques au village principal)

Le bot attaque avec la recette **« BOT EDRAG »** (électro-dragons + ballons, HDV 11 ou plus). Crée-la une fois :

1. Bot arrêté, écran **Compos** : choisis **Mon HDV**.
2. Sur **« Électro-dragons + ballons »**, clique sur **« Envoyer au jeu »**.
   - Tu dois voir, dans BlueStacks : l'écran **« Sauvegarder »** des recettes du jeu.
3. Dans le jeu, choisis **toi-même** l'emplacement de recette à remplacer.
4. Renomme la recette exactement **BOT EDRAG** (crayon à côté du nom).
5. Dans l'interface, clique sur **« Utiliser »** sur cette compo.

Héros et château se choisissent dans le jeu. Le bot ne « booste » rien et n'achète rien.

---

## 7. Choisir ce que fait le bot

Écran **Bot** : choisis le **Village** et l'**Objectif**.

| | Farmer | Améliorer |
|---|---|---|
| **Village principal** | Attaque en boucle pour gagner or, élixir et élixir noir. | Lance les améliorations dès qu'un ouvrier, le labo ou l'animalerie est libre. |
| **Base des ouvriers** | Attaque en boucle dans la base des ouvriers (prend le bateau si besoin). | Lance les améliorations de la base des ouvriers. |

Options (cases à cocher) :

- **Améliorer les remparts avec le surplus** : l'or et l'élixir en trop vont dans les remparts (une réserve est
  toujours gardée).
- **Attaquer aussi pour payer les améliorations** (objectif Améliorer) : le bot attaque en boucle et lance les
  améliorations à chaque retour au village.
- **Mode essai : ne rien dépenser** : coche-le la première fois.

Les autres réglages sont dans **Réglages avancés** (en bas de l'écran Bot). Le **Résumé** dit en une phrase ce que le
bot va faire.

---

## 8. Tous les jours

1. Ouvre BlueStacks, puis Clash of Clans (sur ton village).
2. Double-clique sur `INTERFACE.bat`, vérifie le Résumé, clique sur **Démarrer**.
3. **Ne touche plus au jeu** pendant que le bot tourne. **Pause** quand tu veux jouer, **Arrêter** pour finir
   (le combat en cours se termine d'abord).

Fermer la fenêtre n'arrête pas le bot : rouvre `INTERFACE.bat` pour le retrouver.
Si tu ouvres ton compte sur un autre appareil (téléphone), le bot le voit et **attend au moins 10 minutes** avant
de recharger le jeu. Pour jouer longtemps ailleurs, arrête le bot.

---

## 9. Mettre à jour le bot

1. **Arrête** le bot et ferme la fenêtre.
2. Extrais la nouvelle version dans le même dossier et remplace les fichiers. Tes fichiers personnels ne sont pas
   dans le `.zip`, ils restent : `interface_reglages.json`, `interface_profils.json`, `donnees/village.json`,
   `ressources_jeu/`, `rapports/`.
3. Relance `INSTALLER.bat`, puis `INTERFACE.bat`.

---

## 10. Problèmes fréquents

| Problème | Solution |
|---|---|
| « BlueStacks n'est pas prêt » / « injoignable » | Ouvre BlueStacks et le jeu. **Aide** > **BlueStacks et installation** > **Vérifier**. Une instance avec **×** : ferme BlueStacks, **Régler**, rouvre-le. |
| Le bot ne trouve pas BlueStacks | Installe **BlueStacks 5** (pas une autre version), ouvre-le une fois, puis **Vérifier**. |
| Plusieurs instances BlueStacks | Choisis la bonne dans le tableau (colonne « Utiliser »), ou laisse « Automatique » et n'en ouvre qu'une. |
| Le bot touche à côté des boutons | L'instance doit être en **1600 x 900, DPI 240** : bouton **Régler** (BlueStacks fermé). |
| Le bot ne comprend pas les fenêtres du jeu | Jeu en **français** ; Tesseract avec la langue française (relance `INSTALLER.bat`). |
| « Un autre appareil se connecte à ce village » | Ton compte est ouvert ailleurs. Le bot attend au moins 10 min, sans rien toucher. Ferme le jeu sur l'autre appareil ou arrête le bot. |
| Arrêt de sécurité « gemmes » | Le bot a vu tes gemmes baisser et s'est arrêté. Vérifie le jeu avant de relancer. |
| Le bot n'attaque pas avec la bonne armée | La recette **BOT EDRAG** doit exister dans le jeu sous ce nom exact (étape 6). |
| La fenêtre du bot ne s'ouvre pas | Relance `INSTALLER.bat` et lis les lignes **[!!]**. |
| « Ce dossier n'est pas complet » | Tu as lancé un `.bat` depuis le `.zip` : refais l'étape 2. |

Pour demander de l'aide : écran **Journal** > **« Copier »**, et colle-le dans ton message. Ajoute une capture
d'écran du jeu si besoin.

---

## 11. Ce qu'il ne faut PAS partager

- `ressources_jeu/` : police et images copiées depuis **ton** jeu (elles appartiennent à Supercell) ;
- `donnees/village.json` : l'export de ton village (avec ton tag joueur) ;
- `rapports/`, `captures/`, `a_verifier/` : journaux et captures de ton village (sauf le journal demandé pour une aide) ;
- `interface_reglages.json`, `interface_profils.json` : tes réglages ;
- le fichier de réglages de BlueStacks (`bluestacks.conf`) et ses copies `.bak` : ils contiennent les accès à ton
  compte Google.

Ne donne **jamais** ton mot de passe, ton Supercell ID ou un code de connexion, à personne. Personne du support n'en
a besoin.

---

## 12. Avertissement

**Bot non officiel, non affilié à Supercell. L'utilisation d'un bot est contraire aux conditions d'utilisation de
Supercell : risque de bannissement du compte.** Le bot ne dépense jamais de gemmes et n'achète rien, mais tu
l'utilises à tes risques.

---

## 13. Contact

Dans la fenêtre du bot : **Aide** > **Contact** (Discord). Décris ton problème et colle le journal (écran
**Journal** > **« Copier »**).
