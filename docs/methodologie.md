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
- Le corpus de travail contient 3 événements, 3 vidéos chacun, soit 2 130
  commentaires importés : `champions-league-2026-12-08-barcelone-manchester-city`
  (475), `champions-league-2026-12-09-real-madrid-arsenal` (792) et
  `la-liga-2026-12-13-real-madrid-osasuna` (863).
- Stockage en trois couches : bronze (réponses brutes de l'API, JSONL), silver
  (texte nettoyé, langue, sans doublon, Parquet), gold (ton et thèmes, PostgreSQL
  et export JSON).
- Le texte des commentaires est purgé après `PURGE_DAYS` jours (30 par défaut).
  Seuls les agrégats restent.

## 2. Filtres, dans l'ordre

| Étape | Règle | Effet |
| --- | --- | --- |
| Langue | français, anglais ou arabe seulement | les autres langues sont hors périmètre, sans analyse |
| Répétition | texte normalisé présent au moins 5 fois dans une vidéo | les répétitifs ne reçoivent pas de ton |
| Ton | modèle de sentiment | positif, neutre ou négatif |
| Confiance | score du modèle sous `SEUIL_CONFIANCE` (0,55) | le commentaire est **incertain** : compté à part |

Sur les 2 130 commentaires importés : 120 répétitifs, 452 hors périmètre,
1 558 analysés (805 français, 455 anglais, 298 arabes), dont 1 184 sûrs et
374 incertains. Chaque événement a ses comptes par langue dans
`docs/rapport/sections/donnees.tex`.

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
  | 0,20 | 5,9 % | trop bas : « Adeimi va être papa ? » devient « entraîneur » |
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
  trois événements du corpus ont leur fichier, avec des alias en écriture arabe.
- Chaque nom a une liste d'alias : « Barcelone », « Barça », « Barca ».
- La recherche ignore la casse et les accents, et ne coupe pas les mots.
- Un nom s'affiche à partir de 3 commentaires sûrs.

## 4. Protocole d'annotation

- L'échantillon est tiré au hasard, avec la graine 2026 : 60 commentaires
  français, 60 anglais et 60 arabes, analysés et non répétitifs. Si une langue a
  moins de commentaires analysés, toutes ses lignes sont prises.
- Le fichier `data/annotation/echantillon.csv` ne contient aucune prédiction du
  modèle, ni ton, ni score : deux personnes annotent sans être influencées.
- Colonnes : `id`, `texte`, `annotateur_1`, `annotateur_2`, `ironie`, `doute`.
- Les deux annotateurs utilisent les trois tons du modèle : positif, neutre,
  négatif.
- Les colonnes `ironie` et `doute` servent à repérer les cas à discuter.

## 5. Évaluation

- Macro-F1 du modèle et de la baseline, séparément pour le français, l'anglais et l'arabe.
- Accord de Cohen entre les deux annotateurs, sur le même échantillon.
- Courbe confiance / précision, seuils de 0,50 à 0,90 par pas de 0,05, avec le
  nombre de commentaires gardés et leur couverture. Elle sert à justifier
  `SEUIL_CONFIANCE`.
- Le seuil par défaut, 0,55, vient du premier quartile des scores réels : 0,555
  sur les 1 558 commentaires analysés. À 0,55, 24 % des commentaires passent en
  incertain ; à 0,60, 30 %.
- Tant que deux personnes n'ont pas annoté toutes les lignes, le script affiche
  « annotation incomplète » et ne donne aucune mesure. Un Macro-F1 partiel ne
  prouve rien.

Commande : `cd backend && ../.venv/Scripts/python ../evaluation/evaluer.py`
(base de test qui contient les commentaires de l'échantillon).

## 6. Limites

- Un seul match par événement. Rien n'agrège plusieurs matchs.
- 300 commentaires au maximum par vidéo, et seulement le premier niveau.
- Le modèle mesure le ton du texte, pas l'avis envers un club.
- L'ironie et l'argot du football sont mal gérés.
- Le dictionnaire d'entités est écrit à la main : il dépend de la personne qui le
  remplit. Le panneau est donc indicatif, pour un seul match.
- Les thèmes sont une liste fermée de cinq sujets : tout le reste tombe dans
  « autre », et la part d'« autre » mesure ce manque.
- La darija écrite en lettres arabes est comptée comme arabe et peut être mal classée.
- L'évaluation n'est pas encore chiffrée : l'annotation est incomplète.
