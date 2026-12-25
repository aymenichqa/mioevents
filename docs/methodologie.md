# Méthodologie

Ce document décrit les données, les filtres, les modèles, le protocole et les
limites. Le périmètre du projet est dans `docs/cadrage.md` ; l'installation est
dans le `README.md`.

## 1. Données

- Source : API YouTube Data v3, méthode `commentThreads.list`.
- On garde les commentaires de premier niveau, trois pages de 100 au maximum par
  vidéo, soit 300 commentaires par vidéo.
- Un événement est un match. Il regroupe ses vidéos : résumé, réactions,
  conférence de presse, rediffusion.
- Aucune identité d'auteur n'est stockée : ni nom, ni identifiant de chaîne.
- Le corpus de travail contient 4 matchs et 10 vidéos, soit 2 257 commentaires
  importés : `champions-league-2026-12-08-barcelone-manchester-city` (471),
  `champions-league-2026-12-09-real-madrid-arsenal` (765),
  `la-liga-2026-12-13-real-madrid-osasuna` (826) et
  `copa-del-rey-2026-12-17-real-madrid-real-avila` (195, une vidéo).
- Stockage en trois couches : bronze (réponses brutes de l'API, JSONL), silver
  (texte nettoyé, langue, sans doublon, Parquet), gold (agrégats sans texte,
  Parquet partitionné par jour de collecte, voir `docs/pipeline.md`).
- Le texte des commentaires est purgé après `PURGE_DAYS` jours (30 par défaut).
  Seuls les agrégats restent.

## 2. Filtres, dans l'ordre

| Étape | Règle | Effet |
| --- | --- | --- |
| Langue | français, anglais ou arabe seulement | les autres langues sont hors périmètre, sans analyse |
| Répétition | texte normalisé présent au moins 5 fois dans une vidéo | les répétitifs ne reçoivent pas de ton |
| Ton | modèle de sentiment | positif, neutre ou négatif |
| Confiance | score du modèle sous `SEUIL_CONFIANCE` (0,55) | le commentaire est **incertain** : compté à part |

Sur les 2 257 commentaires importés (chiffres du gold au 24 décembre 2026) :
134 répétitifs, 420 hors périmètre, 1 703 analysés (848 français, 553 anglais,
302 arabes), dont 1 302 sûrs et 401 incertains (23,5 %).

Les incertains ne donnent aucun point au baromètre, à la part de négatif, au
graphique horaire, aux termes, aux entités ni aux thèmes.
Les termes, les entités et les thèmes se calculent sur la même base : commentaires
sûrs, français, anglais ou arabes, non répétitifs.

## 3. Modèles et versions

| Usage | Modèle | Version logicielle | Détail |
| --- | --- | --- | --- |
| Ton des commentaires | `cardiffnlp/twitter-xlm-roberta-base-sentiment` | transformers 4.57.1, torch 2.15.0 (CPU) | multilingue, 128 tokens au maximum, lots de 16 |
| Thèmes | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | sentence-transformers 5.1.2 | 384 dimensions, licence Apache-2.0 |
| Baseline d'évaluation | lexique de mots et d'emojis, sans modèle | — | `evaluation/baseline.py` |

La carte du modèle de sentiment ne déclare aucune licence : à valider avec
l'encadrant avant la démo. Le modèle a été entraîné sur 8 langues, dont l'arabe.

Les deux modèles tournent sur le processeur. Le premier appel télécharge les
poids dans le volume Docker `hf_cache` ; les appels suivants les réutilisent.

### Thèmes

- Cinq thèmes : arbitrage, entraîneur, joueurs, tactique, diffusion.
- Chaque thème a une description en français, une en anglais et une en arabe,
  dans `backend/app/core/themes.json`.
- Chaque commentaire est encodé, puis comparé aux quinze descriptions par similarité
  cosinus. Il prend le thème dont la meilleure description est la plus proche.
- Si la meilleure similarité reste sous le seuil (0,30 par défaut), il reçoit
  « autre ». Le seuil et les descriptions se règlent dans le même fichier.
- Le seuil vient des similarités mesurées sur les 239 commentaires sûrs de la
  démo (français et anglais). La médiane est à 0,343 et le premier quartile à
  0,278. Vérifié sur le corpus complet, au seuil de 0,30, la part d'« autre »
  est 33,7 % en français, 30,4 % en anglais et 34,1 % en arabe : le seuil
  convient aux trois langues. Voici la part d'« autre » selon le seuil sur la
  démo :

  | Seuil | Part d'« autre » | Remarque |
  | --- | --- | --- |
  | 0,20 | 5,9 % | trop bas : un commentaire sur la vie privée d'un joueur devient « entraîneur » |
  | 0,25 | 18,4 % | encore des erreurs visibles à l'œil |
  | 0,30 | 35,1 % | choix retenu |
  | 0,35 | 52,3 % | trop haut : la moitié du corpus tombe dans « autre » |
- La part d'« autre » et dix exemples tirés au hasard sont affichés pour rendre le
  classement vérifiable à l'œil.

### Langue arabe

- Un texte dont la majorité des lettres est en écriture arabe reçoit la langue
  `ar` et reçoit un ton, un thème et des termes comme le français et l'anglais.
- L'arabizi (arabe écrit en lettres latines) et la darija en lettres latines
  restent `autre`, hors périmètre.
- La darija écrite en lettres arabes est comptée comme `ar` ; le modèle,
  entraîné sur l'arabe standard, peut la classer de travers.
- Les mots vides arabes sont dans `backend/app/core/stopwords.json`.
- Le modèle de sentiment a été entraîné sur 8 langues, dont l'arabe. Le modèle de
  thèmes est multilingue.

### Entités

- Les équipes, joueurs et entraîneurs viennent d'un dictionnaire écrit à la main,
  un fichier par événement : `backend/app/core/entites/<identifiant>.json`. Les
  quatre événements du corpus ont leur fichier, avec des alias en écriture arabe.
- Chaque nom a une liste d'alias : « Barcelone », « Barça », « Barca ».
- La recherche ignore la casse et les accents, et ne coupe pas les mots.
- Un nom s'affiche à partir de 3 commentaires sûrs.

## 4. Protocole d'annotation

- L'échantillon est tiré au hasard, avec la graine 2026 : 60 commentaires
  français, 60 anglais et 60 arabes, analysés et non répétitifs. Si une langue a
  moins de commentaires analysés, toutes ses lignes sont prises.
- Le fichier `data/annotation/echantillon.csv` ne contient aucune prédiction du
  modèle, ni ton, ni score : les annotateurs travaillent sans être influencés.
- **Le jeu de test v1 n'a pas été annoté par des personnes.** Faute
  d'annotateurs disponibles à ce moment-là, deux modèles de langue génératifs
  ont annoté le même échantillon à l'aveugle, sur les mêmes lots de 36 lignes :
  le premier remplit `annotateur_1`, le second `annotateur_2`. Un troisième
  passage arbitre seulement les lignes en désaccord.
- Les annotateurs utilisent les trois tons du modèle : positif, neutre,
  négatif. Le ton de référence `ton_final` est le ton majoritaire des trois.
  En cas d'égalité, `ton_final` vaut `neutre` et `doute` vaut `oui`.
- `ironie` et `doute` valent `oui` si l'un des deux premiers annotateurs a mis `oui`.
- Colonnes du fichier : `id`, `texte`, `annotateur_1`, `annotateur_2`,
  `ton_final`, `ironie`, `doute`.
- L'outil `evaluation/assembler.py` contrôle chaque réponse (format, `id`,
  doublons, lignes manquantes) avant de fusionner.
- Le rapport dit que ce jeu de test est annoté automatiquement et donne le taux
  de désaccord. Un contrôle humain de 20 lignes (11 %) est préparé dans
  `data/annotation/envoi/controle_humain_a_remplir.csv` : une personne du binôme
  annote sans voir `ton_final`, puis on compare (accord, kappa, lignes
  différentes).

### Annotation humaine du jeu d'entraînement

- La page Annoter propose des commentaires réels, français, anglais ou arabes,
  non répétitifs, **hors jeu de test** : les 180 identifiants de
  `echantillon.csv` ne sont jamais proposés, et l'entraînement refuse de
  démarrer si l'un d'eux s'y trouve.
- Le ton du modèle n'est jamais affiché : l'annotation se fait à l'aveugle.
- Chaque annotateur (1 ou 2) donne positif, neutre ou négatif, et peut cocher
  ironie ou doute. Les commentaires déjà lus par l'autre annotateur passent en
  premier, pour maximiser les doubles annotations ; sans langue choisie, la
  langue la moins annotée passe en premier.
- Un commentaire est **retenu** quand les deux annotateurs donnent le même ton.
  Le bilan affiche l'accord brut et le kappa de Cohen entre les deux personnes.
- Les annotations sont liées aux commentaires : la purge à 30 jours les retire
  avec les textes. L'entraînement doit donc avoir lieu avant.

## 4 bis. Ajustement du modèle de ton

- Départ : `cardiffnlp/twitter-xlm-roberta-base-sentiment`, mêmes trois classes.
- Séparation stratifiée par langue et par ton : 15 % des commentaires retenus
  servent à choisir la meilleure époque ; un groupe de moins de 4 commentaires
  reste entièrement en entraînement.
- Entraînement : AdamW, montée linéaire du taux sur 10 % des pas, poids de
  classes inverses de leur fréquence, écrêtage du gradient, 128 tokens.
- Choix de l'époque : la moins de fautes graves en validation, puis le meilleur
  Macro-F1.
- **Garde-fou** : le modèle n'est accepté que s'il fait moins de fautes graves
  que le modèle actuel sur le jeu de test v1, sans baisse du Macro-F1 global, et
  sans hausse des fautes graves dans aucune langue. Une **faute grave** est un
  positif lu négatif ou un négatif lu positif : c'est l'erreur qui fausse le
  baromètre.
- Minimum : 300 commentaires retenus. Sous ce volume, la commande refuse.
- Chaque essai écrit `models/<version>/fiche.json` (données, réglages, mesures,
  décision et raisons) et une ligne dans `models/registre.json`. Les poids ne
  sont pas dans Git.

## 5. Évaluation

- Macro-F1 du modèle et de la baseline, séparément pour le français, l'anglais et l'arabe.
- Accord de Cohen entre les deux annotateurs, sur le même échantillon.
- Courbe confiance / précision, seuils de 0,50 à 0,90 par pas de 0,05, avec le
  nombre de commentaires gardés et leur couverture. Elle sert à justifier
  `SEUIL_CONFIANCE`.
- Le seuil par défaut, 0,55, vient du premier quartile des scores réels : 0,555
  sur les 1 558 commentaires analysés au moment du choix (trois matchs). À 0,55,
  24 % des commentaires passaient en incertain ; à 0,60, 30 %. Sur le corpus
  actuel de quatre matchs, la part d'incertains est de 23,5 %.
- Tant que deux annotateurs n'ont pas rempli toutes les lignes, le script affiche
  « annotation incomplète » et ne donne aucune mesure. Un Macro-F1 partiel ne
  prouve rien.

Commande : `MSYS_NO_PATHCONV=1 docker compose run --rm -v "$(pwd -W)/evaluation:/app/evaluation:ro" backend python /app/evaluation/evaluer.py`
(ou `cd backend && ../.venv/Scripts/python ../evaluation/evaluer.py` avec une
base de test qui contient les commentaires de l'échantillon).

### Résultats de l'échantillon v1

Mesures du 16 décembre 2026, référence = `ton_final`. Détail et courbe dans
`docs/evaluation/resultats_v1.md`.

| Langue | Lignes | Macro-F1 modèle | Macro-F1 baseline | Kappa entre les deux annotateurs |
| --- | --- | --- | --- | --- |
| fr | 60 | 0,471 | 0,415 | 0,673 |
| en | 60 | 0,762 | 0,350 | 0,892 |
| ar | 60 | 0,508 | 0,279 | 0,786 |

Accord brut entre les deux annotateurs : 155 lignes sur 180 (86,1 %) ; kappa
global 0,792. Le modèle fait mieux que la baseline dans les trois langues. Il est
nettement plus faible en français et en arabe qu'en anglais.

Fautes graves du modèle actuel (positif lu négatif ou l'inverse), mesurées par
`evaluation/evaluer.py` : 11,7 % sur l'ensemble, 20 % en français, 5 % en
anglais, 10 % en arabe ; Macro-F1 global 0,604. C'est la référence que le modèle
entraîné doit battre.

Ces annotations sont automatiques : le kappa mesure l'accord entre deux
annotateurs automatiques, pas entre deux personnes.

### Moment le plus négatif

- Le gold compte les commentaires par heure. Pour la tranche affichée (une
  heure par défaut), une tranche n'est jugée qu'à partir de `ALERTE_MIN`
  commentaires sûrs (20) : sous ce volume, une part de négatif ne veut rien dire.
- La tranche retenue est celle dont la part de négatif est la plus haute ;
  l'alerte s'affiche au-delà de `ALERTE_PART` (40 %).
- L'explication vient du gold : le thème qui concentre le plus de négatifs hors
  « autre », les termes et les noms cités dans au moins deux commentaires
  négatifs de la tranche (`moments.parquet`), et la vidéo la plus touchée.
- Sur le corpus actuel, trois matchs sur quatre ont une tranche jugée et en
  alerte ; le match de Coupe du Roi n'atteint jamais 20 commentaires sûrs dans
  une heure.

## 6. Limites

- Un match par événement. La vue Saison compare les matchs, mais quatre matchs
  ne suffisent pas à parler d'une tendance.
- 300 commentaires au maximum par vidéo, et seulement le premier niveau.
- Le modèle mesure le ton du texte, pas l'avis envers un club.
- L'ironie et l'argot du football sont mal gérés.
- Le dictionnaire d'entités est écrit à la main : il dépend de la personne qui le
  remplit. Le panneau est donc indicatif, pour un seul match.
- Les thèmes sont une liste fermée de cinq sujets : tout le reste tombe dans
  « autre », et la part d'« autre » mesure ce manque.
- La darija écrite en lettres arabes est comptée comme arabe et peut être mal classée.
- L'évaluation repose sur un petit échantillon (180 lignes, 60 par langue),
  annoté automatiquement. Le contrôle humain de 20 lignes est prévu ; sans lui,
  l'accord mesuré ne dit rien sur des annotateurs humains.
- Le corpus public de robustesse n'est pas encore téléchargé ni évalué.
- Les résultats de la v1 ne valent que pour ce corpus et ces trois premiers matchs.
