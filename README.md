# Mioevents

Analyse de sentiment des commentaires YouTube sur des matchs de football.
Binôme : Ihssane Moutchou et Aymen Ichqarrane.

## Lancer
    cp .env.example .env     # puis remplir les valeurs
    docker compose up --build

API : http://localhost:8000/docs (envoyer l'en-tête `x-api-key`).

Le cache des modèles est dans le volume Docker `hf_cache`.
Un modèle déjà téléchargé n'est pas téléchargé de nouveau au build suivant.

## Commandes
Dans le conteneur, avec l'identifiant de l'événement :

    docker compose exec backend python -m app.pipeline.relabel --evenement <id>
    docker compose exec backend python -m app.services.spam --evenement <id>
    docker compose exec backend python -m app.services.sentiment --evenement <id>
    docker compose exec backend python -m app.services.annotation --evenement <id>

L'ordre compte : langue, puis spam, puis sentiment, puis échantillon à annoter.
L'échantillon s'écrit dans `data/annotation/echantillon.csv`, hors Git.

## Tests
    cd backend && pip install -r requirements.txt && pytest

Les tests vident les tables de la base visée. Il faut donc une base dédiée, dont le nom contient « test » :
    docker compose exec -T db psql -U mio -d mio -c "create database mio_test;"
    cd backend && DATABASE_URL='postgresql+psycopg://mio:<mot de passe>@127.0.0.1:5432/mio_test' pytest

Sans `DATABASE_URL`, les tests utilisent une base SQLite temporaire.

## État
Fait : import, stockage, accès par clé, langue, spam, sentiment, statistiques par événement.
À faire : thèmes, Laboratoire, tableau de bord React, alerte.
