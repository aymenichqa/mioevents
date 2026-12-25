# Mioevents

Le pouls des supporters, commentaire par commentaire.

Mioevents lit les commentaires YouTube publiés sur les vidéos d'un match de
football, mesure leur ton (positif, neutre, négatif), repère de quoi parlent les
supporters et prévient quand le négatif monte. La plateforme vise les community
managers de clubs et les créateurs de contenu football.

Projet de fin d'année du binôme Ihssane Moutchou et Aymen Ichqarrane.

![CI](https://github.com/aymenichqa/mioevents/actions/workflows/ci.yml/badge.svg)

## Ce que fait l'application

| Page | Pour qui, pour quoi |
| --- | --- |
| **Événements** | Créer un match, lui ajouter ses vidéos YouTube, importer et analyser les commentaires en un clic, avec une barre de progression. Gérer un match : modifier son nom, sa compétition ou sa date, retirer une vidéo (les chiffres sont recalculés), supprimer le match après avoir tapé son nom. |
| **Tableau de bord** | Pour un match : baromètre, part de négatif, évolution heure par heure, **moment le plus négatif expliqué** (thème, mots, joueurs, vidéo), termes, joueurs cités, thèmes, comparaison des vidéos, négatifs à traiter en priorité. |
| **Saison** | Les matchs comparés entre eux, et la réputation de chaque joueur d'un match à l'autre. |
| **Laboratoire** | Taper un commentaire et voir chaque étape : nettoyage, langue, trois scores de ton, similarité avec chaque thème, termes comptés. Rien n'est enregistré. |
| **Annoter** | Annoter à deux, à l'aveugle, des commentaires réels pour constituer le jeu d'entraînement du modèle. |

Le périmètre et ses choix sont dans [`docs/cadrage.md`](docs/cadrage.md), la
méthode et les limites dans [`docs/methodologie.md`](docs/methodologie.md),
l'architecture dans [`docs/c4.md`](docs/c4.md) et le pipeline dans
[`docs/pipeline.md`](docs/pipeline.md). Le rapport et les comptes rendus hebdomadaires se lisent en PDF dans
[`docs/pdf/`](docs/pdf/) (sources LaTeX dans [`docs/rapport/`](docs/rapport/) et
[`docs/comptes-rendus/`](docs/comptes-rendus/)).

## Installer et lancer

Il faut Docker Desktop. Une seule fois par machine :

    cp .env.example .env            # remplir DB_PASSWORD, APP_API_KEY et YOUTUBE_API_KEY
    docker compose up -d --build

Compose refuse de démarrer si `DB_PASSWORD` ou `APP_API_KEY` est vide.

- Interface : http://localhost:8090
- API et sa documentation : http://localhost:8000/docs (en-tête `x-api-key`)

La clé d'accès se saisit dans l'interface et reste en mémoire de l'onglet : elle
n'est écrite dans aucun fichier et n'est pas dans l'image Docker. Les modèles sont
téléchargés au premier appel dans le volume `hf_cache`, puis réutilisés.

## Données : bronze, silver, gold

    data/bronze/<match>/<vidéo>/<jour>.jsonl          réponses brutes de l'API, sans auteur
    data/silver/<match>/<vidéo>.parquet               textes nettoyés, langue, sans doublon
    data/gold/<match>/collecte=<jour>/*.parquet       agrégats, sans aucun texte
    data/gold/<match>/evenement.json                  le match et ses vidéos
    data/gold/journal.jsonl                           une ligne par écriture du gold

Les règles de YouTube imposent de supprimer les textes au bout de 30 jours. La
purge retire les textes de la base, du bronze et du silver, et fige les
partitions gold concernées : le tableau de bord et la vue Saison restent
complets après la purge. Le détail est dans `docs/pipeline.md`.

## Commandes utiles

Toutes se lancent dans le conteneur :

    docker compose exec backend python -m app.pipeline.run --evenement <id>      # tout le pipeline
    docker compose exec backend python -m app.pipeline.run --evenement <id> --etapes ton,themes,gold
    docker compose exec backend python -m app.pipeline.gold --evenement <id>     # réécrire le gold
    docker compose exec backend python -m app.pipeline.purge                     # purge à 30 jours
    docker compose exec backend python -m app.pipeline.rebuild --evenement <id>  # base depuis le silver
    docker compose exec backend python -m app.modele.entrainer --version mio-v1  # entraîner le modèle

Les commandes qui suppriment (`purge`, `rebuild --vider`, `supprimer_evenement`)
affichent le nom de la base et refusent une base réelle sans
`--autoriser-base-reelle`, à donner seulement après une sauvegarde.

### Sauvegarder et restaurer la base

    bash scripts/sauvegarder_base.sh
    bash scripts/restaurer_base.sh sauvegardes/mio-<date>.dump

La restauration demande de taper `oui` et remplace tout le contenu de la base.

### Machine neuve

1. Cloner le dépôt, copier `.env.example` en `.env` et le remplir.
2. Copier `data/silver` et `data/gold` depuis l'autre machine : `data/` n'est pas dans Git.
3. `docker compose up -d --build`, puis `rebuild` pour chaque match.

Sans réseau : `bash scripts/telecharger_wheels.sh`, puis
`HORS_LIGNE=1 docker compose build backend`.

## Améliorer le modèle de ton

1. **Annoter** : sur la page Annoter, chaque membre du binôme choisit son numéro
   et donne le ton de commentaires réels, sans voir celui du modèle. Les 180
   commentaires du jeu de test ne sont jamais proposés.
2. **Retenir** : un commentaire entre dans le jeu d'entraînement quand les deux
   annotateurs donnent le même ton. Le bilan affiche l'accord et le kappa.
3. **Entraîner** à partir de 300 commentaires retenus :

       docker compose exec backend python -m app.modele.entrainer --version mio-v1

4. **Décider** : le nouveau modèle n'est accepté que s'il fait moins de fautes
   graves (positif lu négatif, ou l'inverse) sur le jeu de test, sans baisse du
   Macro-F1 ni hausse des fautes graves dans une langue. La décision et ses raisons
   sont écrites dans `models/<version>/fiche.json` et `models/registre.json`.
5. **Activer** : écrire `SENTIMENT_MODEL=/app/models/mio-v1` dans `.env`, lancer
   `docker compose up -d backend`, puis pour chaque match recalculer le ton et le gold :

       docker compose exec backend python -m app.services.sentiment --evenement <id> --tout
       docker compose exec backend python -m app.pipeline.gold --evenement <id>

   Les partitions gold déjà figées gardent l'ancien modèle ; le tableau de bord
   affiche les modèles utilisés.

Les annotations partent avec les textes au bout de 30 jours : l'entraînement doit
se faire avant.

## Réglages

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `SEUIL_CONFIANCE` | 0.55 | sous ce score, le commentaire est incertain et sort du baromètre |
| `ALERTE_PART` | 40 | part de négatif (en %) qui déclenche l'alerte d'une tranche |
| `ALERTE_MIN` | 20 | commentaires sûrs minimum pour juger une tranche |
| `FUSEAU` | Europe/Paris | fuseau d'affichage des heures |
| `PURGE_DAYS` | 30 | âge au-delà duquel les textes sont purgés |
| `MAX_PAGES` | 3 | pages de 100 commentaires lues par vidéo |
| `REPETITION_MIN` | 5 | répétitions du même texte pour le marquer bruit |
| `SENTIMENT_MODEL` | cardiffnlp/twitter-xlm-roberta-base-sentiment | modèle de ton actif |

Les thèmes et leur seuil sont dans `backend/app/core/themes.json`, les joueurs et
équipes de chaque match dans `backend/app/core/entites/<match>.json`.

## Tests

    cd backend && pip install -r requirements.txt && pytest

Sans `DATABASE_URL`, les tests utilisent une base SQLite temporaire. Sur
PostgreSQL, il faut une base dont le nom contient « test » (les tests vident les
tables) :

    docker compose exec -T db psql -U mio -d mio -c "create database mio_test;"
    docker compose exec -T backend sh -c 'DATABASE_URL="${DATABASE_URL%/*}/mio_test" pytest'

Les tests n'appellent pas YouTube et ne téléchargent aucun modèle. La CI GitHub
Actions (`.github/workflows/ci.yml`) lance les tests sur PostgreSQL, construit
l'interface et les deux images Docker à chaque push sur `main`.

## Évaluer le modèle

    MSYS_NO_PATHCONV=1 docker compose run --rm -v "$(pwd -W)/evaluation:/app/evaluation:ro" backend python /app/evaluation/evaluer.py

(sous Linux ou macOS, `$(pwd)` au lieu de `$(pwd -W)`). Le script donne l'accord
entre annotateurs, le Macro-F1 du modèle et de la baseline par langue, les fautes
graves et la courbe confiance / précision. Résultats : `docs/evaluation/resultats_v1.md`.

## État au 24 décembre 2026

- 4 matchs, 10 vidéos, 2 257 commentaires importés, 1 703 analysés
  (848 en français, 553 en anglais, 302 en arabe).
- 99 tests automatiques verts, sur SQLite et sur PostgreSQL.
- Modèle de ton actuel sur le jeu de test v1 (180 commentaires) : Macro-F1 0,604,
  dont 0,471 en français, 0,762 en anglais et 0,508 en arabe ; 11,7 % de fautes
  graves. Le jeu de test v1 a été annoté automatiquement par des modèles de
  langue, pas par des personnes : voir `docs/methodologie.md`.
- À faire : annotation humaine à deux (300 commentaires retenus), entraînement et
  décision sur le modèle mio-v1, nouveaux matchs.
