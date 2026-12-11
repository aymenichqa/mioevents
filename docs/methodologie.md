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
- L'événement de démonstration `champions-league-2026-12-08-barcelone-manchester-city`
  contient 3 vidéos et 475 commentaires importés.
- Stockage en trois couches : bronze (réponses brutes de l'API, JSONL), silver
  (texte nettoyé, langue, sans doublon, Parquet), gold (ton et thèmes, PostgreSQL
  et export JSON).
- Le texte des commentaires est purgé après `PURGE_DAYS` jours (30 par défaut).
  Seuls les agrégats restent.

## 2. Filtres, dans l'ordre

| Étape | Règle | Effet |
| --- | --- | --- |
| Langue | français ou anglais seulement | les autres langues sont hors périmètre, sans analyse |
| Répétition | texte normalisé présent au moins 5 fois dans une vidéo | les répétitifs ne reçoivent pas de ton |
| Ton | modèle de sentiment | positif, neutre ou négatif |
| Confiance | score du modèle sous `SEUIL_CONFIANCE` (0,55) | le commentaire est **incertain** : compté à part |

Sur les 475 commentaires de la démo : 80 hors périmètre, 77 répétitifs,
318 analysés, dont 239 sûrs et 79 incertains.

Les incertains ne donnent aucun point au baromètre, à la part de négatif, au
graphique horaire, aux termes, aux entités ni aux thèmes.
Les termes, les entités et les thèmes se calculent sur la même base : commentaires
sûrs, français ou anglais, non répétitifs.

## 3. Modèles et versions

| Usage | Modèle | Version logicielle | Détail |
| --- | --- | --- | --- |
| Ton des commentaires | `cardiffnlp/twitter-xlm-roberta-base-sentiment` | transformers 4.57.1, torch 2.15.0 (CPU) | multilingue, 128 tokens au maximum, lots de 16 |
| Thèmes | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | sentence-transformers 5.1.2 | 384 dimensions, licence Apache-2.0 |
| Baseline d'évaluation | lexique de mots et d'emojis, sans modèle | — | `evaluation/baseline.py` |

La licence du modèle de sentiment n'est pas encore vérifiée : à contrôler sur sa
page Hugging Face avant la démo.

Les deux modèles tournent sur le processeur. Le premier appel télécharge les
poids dans le volume Docker `hf_cache` ; les appels suivants les réutilisent.

### Thèmes

- Cinq thèmes : arbitrage, entraîneur, joueurs, tactique, diffusion.
- Chaque thème a une description en français et une en anglais, dans
  `backend/app/core/themes.json`.
- Chaque commentaire est encodé, puis comparé aux dix descriptions par similarité
  cosinus. Il prend le thème dont la meilleure description est la plus proche.
- Si la meilleure similarité reste sous le seuil (0,30 par défaut), il reçoit
  « autre ». Le seuil et les descriptions se règlent dans le même fichier.
- Le seuil vient des similarités mesurées sur les 239 commentaires sûrs de la
  démo. La médiane est à 0,343 et le premier quartile à 0,278. Voici la part
  d'« autre » selon le seuil :

  | Seuil | Part d'« autre » | Remarque |
  | --- | --- | --- |
  | 0,20 | 5,9 % | trop bas : « Adeimi va être papa ? » devient « entraîneur » |
  | 0,25 | 18,4 % | encore des erreurs visibles à l'œil |
  | 0,30 | 35,1 % | choix retenu |
  | 0,35 | 52,3 % | trop haut : la moitié du corpus tombe dans « autre » |
- La part d'« autre » et dix exemples tirés au hasard sont affichés pour rendre le
  classement vérifiable à l'œil.

### Entités

- Les équipes, joueurs et entraîneurs viennent d'un dictionnaire écrit à la main,
  un fichier par événement : `backend/app/core/entites/<identifiant>.json`.
- Chaque nom a une liste d'alias : « Barcelone », « Barça », « Barca ».
- La recherche ignore la casse et les accents, et ne coupe pas les mots.
- Un nom s'affiche à partir de 3 commentaires sûrs.

## 4. Protocole d'annotation

- L'échantillon est tiré au hasard, avec la graine 2026 : 100 commentaires
  français et 60 anglais, analysés et non répétitifs.
- Le fichier `data/annotation/echantillon.csv` ne contient aucune prédiction du
  modèle, ni ton, ni score : deux personnes annotent sans être influencées.
- Colonnes : `id`, `texte`, `annotateur_1`, `annotateur_2`, `ironie`, `doute`.
- Les deux annotateurs utilisent les trois tons du modèle : positif, neutre,
  négatif.
- Les colonnes `ironie` et `doute` servent à repérer les cas à discuter.

## 5. Évaluation

- Macro-F1 du modèle et de la baseline, séparément pour le français et l'anglais.
- Accord de Cohen entre les deux annotateurs, sur le même échantillon.
- Courbe confiance / précision, seuils de 0,50 à 0,90 par pas de 0,05, avec le
  nombre de commentaires gardés et leur couverture. Elle sert à justifier
  `SEUIL_CONFIANCE`.
- Le seuil par défaut, 0,55, vient du premier quartile des scores réels : 0,547
  sur 318 commentaires. À 0,55, 25 % des commentaires passent en incertain ; à
  0,60, 29 %.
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
- L'évaluation n'est pas encore chiffrée : l'annotation est incomplète.
