# Mioevents

Analyse de sentiment des commentaires YouTube sur des matchs de football.
Binôme : Ihssane Moutchou et Aymen Ichqarrane.

## Lancer
    cp .env.example .env     # puis remplir les valeurs
    docker compose up --build

API : http://localhost:8000/docs (envoyer l'en-tête `x-api-key`).

## Tests
    cd backend && pip install -r requirements.txt && pytest

## État
Fait : import des commentaires, stockage, accès par clé.
À faire : langue, sentiment, baseline, tableau de bord React, alerte.
