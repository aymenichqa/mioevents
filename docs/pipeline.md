# Pipeline

Une seule commande enchaîne toutes les étapes d'un événement :

    docker compose exec backend python -m app.pipeline.run --evenement <id>

`--etapes` limite le travail à certaines étapes, séparées par des virgules :

    docker compose exec backend python -m app.pipeline.run \
      --evenement <id> --etapes import,silver,ton

L'ordre reste toujours celui du schéma, même si la liste est donnée dans un autre
ordre. Les étapes inconnues sont refusées avant tout travail.

## Schéma

```mermaid
flowchart LR
    A[API YouTube] --> B[import]
    B -->|data/bronze| C[bronze]
    C -->|contrôle| D[silver]
    D -->|data/silver| E[langue]
    E --> F[repetition]
    F --> G[ton]
    G --> H[incertitude]
    H --> I[themes]
    I --> J[export gold]
    D -->|commentaires| K[(base)]
    G --> K
    I --> K
    K -->|data/gold| J
```

## Étapes

| Étape | Entrée | Sortie | Commande | Test |
| --- | --- | --- | --- | --- |
| `import` | vidéos en base, API YouTube | `data/bronze/<événement>/<vidéo>/<jour>.jsonl` | `--etapes import` | `test_import_continue_et_sans_doublon` |
| `bronze` | fichiers bronze | rien (contrôle pages, commentaires, doublons) | `--etapes bronze` | `test_bronze_sans_auteur` |
| `silver` | bronze, texte nettoyé | `data/silver/<événement>/<vidéo>.parquet` et table `comment` | `--etapes silver` | `test_silver_dedoublonne` |
| `langue` | textes silver et en base | colonne `langue`, fichiers silver | `--etapes langue` | `test_langue_et_nettoyage` |
| `repetition` | commentaires en base | colonne `repetitif` | `--etapes repetition` | `test_mark_repetitive_par_video` |
| `ton` | commentaires fr et en sans ton | colonnes `sentiment` et `sentiment_score` | `--etapes ton` | `test_label_comments_ecrit_en_base` |
| `incertitude` | ton et score en base | rien (compte sous `SEUIL_CONFIANCE`) | `--etapes incertitude` | `test_incertitude_suit_le_seuil` |
| `themes` | commentaires analysés sans thème | colonne `theme` | `--etapes themes` | `test_assign_ecrit_le_theme` |
| `export` | base de l'événement | `data/gold/<événement>.json` | `--etapes export` | `test_reconstruction_depuis_silver` |

Les modèles de ton et de thèmes sont chargés seulement quand il reste des
commentaires à traiter. Le premier appel peut donc être long.

## Reprise sans doublon

- `import` remplace le fichier bronze du jour : relancer ne garde pas deux copies
  des mêmes pages.
- `silver` fusionne par identifiant de commentaire.
- `ton` et `themes` ne traitent que les commentaires sans résultat.
- `export` réécrit le fichier gold de l'événement.

Relancer la commande complète donne donc les mêmes totaux, sans doublon.

## Protection des bases

- `--evenement` est obligatoire : la commande ne peut pas toucher tous les
  événements par erreur.
- Un identifiant inconnu est refusé avant la première étape.
- Aucune étape ne supprime de ligne ni de fichier.
- Les tests automatiques refusent une base dont le nom ne contient pas « test ».
- Sur la base réelle, les étapes qui écrivent se lancent avec l'accord du binôme.
- `rebuild --vider` exige `--evenement`, affiche le nom de la base, et refuse une
  base réelle sans `--autoriser-base-reelle`.
- `purge` affiche le nom de la base avant de purger.

## Supprimer un événement vide

Une fiche créée par erreur se retire avec :

    docker compose exec backend python -m app.pipeline.supprimer_evenement \
      --evenement <id>

La commande affiche le nom de la base, puis refuse un événement qui a des
vidéos ou des commentaires. Sur une base dont le nom ne contient pas « test »,
il faut ajouter `--autoriser-base-reelle`, et seulement après une sauvegarde.
Elle ne supprime jamais de données collectées.
