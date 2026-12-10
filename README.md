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

## Commandes
Dans le conteneur, avec l'identifiant de l'événement :

    docker compose exec backend python -m app.pipeline.relabel --evenement <id>
    docker compose exec backend python -m app.services.spam --evenement <id>
    docker compose exec backend python -m app.services.sentiment --evenement <id>
    docker compose exec backend python -m app.services.annotation --evenement <id>
    docker compose exec backend python -m app.pipeline.export --evenement <id>

L'ordre compte : langue, puis spam, puis sentiment, puis échantillon à annoter.
`--tout` sur le sentiment recalcule aussi les commentaires déjà étiquetés.
L'échantillon s'écrit dans `data/annotation/echantillon.csv`, hors Git.
Il a six colonnes : `id`, `texte`, `annotateur_1`, `annotateur_2`, `ironie`, `doute`.
Aucune prédiction du modèle n'y figure.

## Recharger la démo sans réimporter
`data/silver` contient les commentaires nettoyés ; `data/gold` contient les
métadonnées et le sentiment exportés par la commande `export`.
Sur une machine neuve, avec ces deux dossiers :

    docker compose exec backend python -m app.pipeline.rebuild

`--evenement <id>` limite la reconstruction à un match, `--vider` efface d'abord
ses commentaires. Sans fichier gold, la base se reconstruit sans sentiment.

## Tests
    cd backend && pip install -r requirements.txt && pytest

Les tests vident les tables de la base visée. Il faut donc une base dédiée, dont le nom contient « test » :
    docker compose exec -T db psql -U mio -d mio -c "create database mio_test;"
    cd backend && DATABASE_URL='postgresql+psycopg://mio:<mot de passe>@127.0.0.1:5432/mio_test' pytest

Sans `DATABASE_URL`, les tests utilisent une base SQLite temporaire.

## État
Fait : import, stockage, accès par clé, langue, spam, ton des commentaires,
statistiques, tableau de bord React, termes fréquents, reconstruction de la base
depuis le silver.
Le seuil de confiance se règle par `SEUIL_CONFIANCE` (0,55 par défaut), le fuseau
d'affichage par `FUSEAU` (Europe/Paris par défaut). Dans Docker, ces deux valeurs
se mettent dans `.env`.
À faire : thèmes, Laboratoire, alerte mesurée sur les vrais pics, évaluation.
