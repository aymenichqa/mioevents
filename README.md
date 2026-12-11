# Mioevents

Analyse de sentiment des commentaires YouTube sur des matchs de football.
Binôme : Ihssane Moutchou et Aymen Ichqarrane.

## Lancer
    cp .env.example .env     # puis remplir les valeurs
    docker compose up --build

Interface : http://localhost:8090
API : http://localhost:8000/docs (envoyer l'en-tête `x-api-key`).

La clé d'accès se saisit dans l'interface et reste en mémoire de l'onglet.
Elle n'est écrite dans aucun fichier et n'est pas dans l'image Docker.
L'interface n'appelle aucun service extérieur : elle sert à la démo hors ligne.

Le cache des modèles est dans le volume Docker `hf_cache`.
Un modèle déjà téléchargé n'est pas téléchargé de nouveau au build suivant.
Le premier appel qui utilise un modèle peut donc être long ; les suivants non.

## Commandes
Dans le conteneur, avec l'identifiant de l'événement :

    docker compose exec backend python -m app.pipeline.relabel --evenement <id>
    docker compose exec backend python -m app.services.spam --evenement <id>
    docker compose exec backend python -m app.services.sentiment --evenement <id>
    docker compose exec backend python -m app.services.themes --evenement <id>
    docker compose exec backend python -m app.services.annotation --evenement <id>
    docker compose exec backend python -m app.pipeline.export --evenement <id>

L'ordre compte : langue, puis spam, puis sentiment, puis thèmes, puis échantillon.
`--tout` sur le sentiment ou sur les thèmes recalcule aussi les commentaires déjà
traités.
L'échantillon s'écrit dans `data/annotation/echantillon.csv`, hors Git.
Il a six colonnes : `id`, `texte`, `annotateur_1`, `annotateur_2`, `ironie`, `doute`.
Aucune prédiction du modèle n'y figure.

## Réglages
Les modèles, les descriptions de thèmes et le seuil des thèmes sont dans
`backend/app/core/themes.json`. Le modèle de thèmes est
`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (licence Apache-2.0).
Le seuil de ton, le fuseau et le reste viennent de l'environnement, donc de `.env` :

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `SEUIL_CONFIANCE` | 0.55 | sous ce score du modèle, le commentaire est incertain |
| `FUSEAU` | Europe/Paris | fuseau d'affichage des heures |
| `PURGE_DAYS` | 30 | âge au-delà duquel les textes sont purgés |
| `MAX_PAGES` | 3 | pages de 100 commentaires par vidéo |
| `REPETITION_MIN` | 5 | répétitions du même texte pour le marquer bruit |

## Joueurs et équipes cités
Le panneau lit un dictionnaire écrit à la main, un fichier par événement :
`backend/app/core/entites/<identifiant>.json`.
Chaque nom a une liste d'alias, par exemple :

    "equipes": {"Barcelone": ["Barça", "Barca", "Barcelona"]}

La recherche ignore la casse et les accents, et ne coupe pas les mots.
Sans fichier, le panneau reste vide et le dit.
Un nom n'apparaît qu'à partir de 3 commentaires sûrs : le panneau est indicatif,
pour un seul match.

## Évaluer le modèle
Il faut une annotation complète, faite par deux personnes, dans
`data/annotation/echantillon.csv`.
La base visée doit contenir les commentaires de l'échantillon, avec leur ton.

    cd backend && ../.venv/Scripts/python ../evaluation/evaluer.py

Le script affiche l'accord de Cohen, le Macro-F1 du modèle et celui de la baseline
(lexique et emojis) pour le français et pour l'anglais, puis la courbe
confiance / précision de 0,50 à 0,90.
Tant que l'annotation est incomplète, il affiche « annotation incomplète » et
s'arrête là.

## Recharger la démo sans réimporter
`data/silver` contient les commentaires nettoyés ; `data/gold` contient les
métadonnées et le sentiment exportés par la commande `export`.
Sur une machine neuve, avec ces deux dossiers :

    docker compose exec backend python -m app.pipeline.rebuild

`--evenement <id>` limite la reconstruction à un match, `--vider` efface d'abord
ses commentaires. Sans fichier gold, la base se reconstruit sans sentiment.
Les thèmes ne sont pas dans le gold : relancer `python -m app.services.themes`.

## Tests
    cd backend && pip install -r requirements.txt && pytest

Les tests vident les tables de la base visée. Il faut donc une base dédiée, dont le nom contient « test » :
    docker compose exec -T db psql -U mio -d mio -c "create database mio_test;"
    cd backend && DATABASE_URL='postgresql+psycopg://mio:<mot de passe>@127.0.0.1:5432/mio_test' pytest

Sans `DATABASE_URL`, les tests utilisent une base SQLite temporaire.
Les tests n'appellent pas YouTube et ne téléchargent aucun modèle.

## État
Fait : import, stockage, accès par clé, langue, spam, ton des commentaires,
thèmes, termes fréquents, entités citées, statistiques, tableau de bord React,
évaluation, reconstruction de la base depuis le silver.
À faire : Laboratoire, alerte mesurée sur les vrais pics, annotation complète puis
mesures d'évaluation.

Les méthodes, les versions des modèles, le protocole et les limites sont dans
`docs/methodologie.md`. Le périmètre est dans `docs/cadrage.md`.
