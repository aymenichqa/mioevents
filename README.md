# Mioevents

Analyse de sentiment des commentaires YouTube sur des matchs de football.
Binôme : Ihssane Moutchou et Aymen Ichqarrane.

## Installer

Trois commandes, une seule fois par machine :

    cp .env.example .env            # puis remplir DB_PASSWORD et APP_API_KEY
    docker compose up -d --build

Compose refuse de démarrer si `DB_PASSWORD` ou `APP_API_KEY` est vide.

Interface : http://localhost:8090
API : http://localhost:8000/docs (envoyer l'en-tête `x-api-key`).

La clé d'accès se saisit dans l'interface et reste en mémoire de l'onglet.
Elle n'est écrite dans aucun fichier et n'est pas dans l'image Docker.
L'interface n'appelle aucun service extérieur : elle travaille sans réseau.

### Dépendances Python : installation en ligne par défaut

- `docker compose build backend` installe `backend/requirements.txt` depuis le
  réseau, dans l'image `python:3.12-slim`.
- Option hors ligne : `bash scripts/telecharger_wheels.sh` télécharge les
  dépendances de `backend/requirements.txt` dans `wheels/`, torch compris en
  version processeur. Le téléchargement tourne dans un conteneur
  `python:3.12-slim`, la même base que l'image backend : chaque roue vise Linux
  64 bits, pas Windows. Le script refuse une roue qui ne vise pas Linux, fait
  trois essais, puis écrit `wheels/SHA256SUMS`.
- Pour construire l'image sans réseau :

      HORS_LIGNE=1 docker compose build backend

  Le build monte `wheels/`, vérifie les empreintes (`sha256sum -c`), puis installe
  avec `--no-index` : aucun paquet ne vient du réseau, et un fichier modifié fait
  échouer le build. Sans roue dans `wheels/`, le build hors ligne échoue.
- Les roues sont ignorées par Git, sauf `wheels/.gitkeep` : le dossier existe donc
  dans un clone neuf, et le build en ligne n'a pas besoin de roues. Le script
  affiche le nombre de roues et leur taille.
- Le build du frontend télécharge encore les paquets npm (`npm ci`).

Le cache des modèles est dans le volume Docker `hf_cache`.
Un modèle déjà téléchargé n'est pas téléchargé de nouveau au build suivant.
Le premier appel qui utilise un modèle peut donc être long ; les suivants non.

## Sauvegarder et restaurer la base

Avec la pile allumée :

    bash scripts/sauvegarder_base.sh
    bash scripts/restaurer_base.sh sauvegardes/mio-<date>.dump

La sauvegarde lit la base et ne la modifie pas. Elle écrit un fichier `pg_dump`
au format custom dans `sauvegardes/`, dossier ignoré par Git, et vérifie que
`pg_restore` sait le relire.

La restauration refuse un fichier vide ou illisible, puis demande de taper `oui`.
Elle remplace tout le contenu de la base `mio`.

## Reconstruire la base depuis data/silver

`data/silver` contient les commentaires nettoyés ; `data/gold` contient les
métadonnées et le sentiment exportés par la commande `export`.

    docker compose exec backend python -m app.pipeline.rebuild

`--evenement <id>` limite la reconstruction à un match, `--vider` efface d'abord
ses commentaires. `--vider` exige `--evenement`. La commande affiche le nom de la
base ; sur une base dont le nom ne contient pas « test », `--vider` exige aussi
`--autoriser-base-reelle`, après une sauvegarde. Sans fichier gold, la base se
reconstruit sans sentiment. Les thèmes ne sont pas dans le gold : relancer
`python -m app.services.themes`. La purge affiche le nom de la base et refuse une base réelle sans
`--autoriser-base-reelle`, après une sauvegarde.

## Machine neuve

1. Cloner le dépôt, puis `cp .env.example .env` et remplir `DB_PASSWORD` et
   `APP_API_KEY`.
2. Copier `data/silver`, et `data/gold` s'il existe : `data/` est ignoré par Git.
3. Lancer `docker compose up -d --build`.
4. Lancer `rebuild`, puis `themes` (voir ci-dessus).
5. Ouvrir http://localhost:8090 et vérifier que l'événement apparaît avec son
   nombre de commentaires.

Sans réseau : lancer d'abord `bash scripts/telecharger_wheels.sh`, puis
`HORS_LIGNE=1 docker compose build backend`, puis `docker compose up -d`.
Le premier appel qui utilise un modèle le télécharge dans `hf_cache`.
Le build du frontend (`npm ci`) demande le réseau. Le backend n'en a besoin
qu'en mode en ligne, qui est le mode par défaut.

## Pipeline

Une seule commande enchaîne toutes les étapes d'un événement :

    docker compose exec backend python -m app.pipeline.run --evenement <id>

`--etapes import,silver,ton` limite le travail à certaines étapes. Chaque étape
affiche ce qu'elle lit, ce qu'elle écrit, le nombre de lignes et sa durée.
La commande ne supprime rien, ne touche qu'un événement et peut être relancée
sans doublon. Le schéma et le tableau des étapes sont dans `docs/pipeline.md`.

## Commandes

Chaque étape reste disponible seule, dans le conteneur, avec l'identifiant de
l'événement :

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
Aucune prédiction du modèle n'y figure. Il prend jusqu'à 60 commentaires par
langue : français, anglais et arabe.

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
La commande suivante se lance à la racine, avec la pile Docker allumée :

    docker compose run --rm -v "$(pwd)/evaluation:/app/evaluation:ro" backend python /app/evaluation/evaluer.py

Sans Docker, il faut donner la base :

    cd backend && DATABASE_URL='postgresql+psycopg://mio:<mot de passe>@127.0.0.1:5432/mio' ../.venv/Scripts/python ../evaluation/evaluer.py

Le script affiche l'accord de Cohen, le Macro-F1 du modèle et celui de la baseline
(lexique et emojis) pour le français, l'anglais et l'arabe, puis la courbe
confiance / précision de 0,50 à 0,90.
Tant que l'annotation est incomplète, il affiche « annotation incomplète » et
s'arrête là.

## Tests

Les tests vident les tables de la base visée. Il faut donc une base dédiée, dont le nom contient « test » :

    docker compose exec -T db psql -U mio -d mio -c "create database mio_test;"

Avec la pile Docker allumée, dans le conteneur (les tests sont montés depuis
`backend/tests` et `evaluation/`, hors image) :

    docker compose exec -T backend sh -c 'DATABASE_URL="${DATABASE_URL%/*}/mio_test" pytest'

Sans Docker :

    cd backend && pip install -r requirements.txt && pytest
    cd backend && DATABASE_URL='postgresql+psycopg://mio:<mot de passe>@127.0.0.1:5432/mio_test' pytest

Sans `DATABASE_URL`, les tests utilisent une base SQLite temporaire.
Les tests n'appellent pas YouTube et ne téléchargent aucun modèle.

## État

Fait : import, stockage, accès par clé, langue (français, anglais, arabe),
spam, ton des commentaires, thèmes, termes fréquents, entités citées,
statistiques, tableau de bord React, reconstruction de la base depuis le silver,
script d'évaluation, build Docker en ligne et hors ligne.
Le corpus de travail contient 3 événements en français, anglais et arabe :
2 130 commentaires importés, 1 558 analysés (805 fr, 455 en, 298 ar).
À faire : Laboratoire, alerte mesurée sur les vrais pics, annotation complète
puis mesures d'évaluation.

Les méthodes, les versions des modèles, le protocole et les limites sont dans
`docs/methodologie.md`. Le périmètre est dans `docs/cadrage.md`.
