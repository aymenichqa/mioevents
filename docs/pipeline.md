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
    I --> J[gold]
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
| `ton` | commentaires fr, en et ar sans ton | colonnes `sentiment` et `sentiment_score` | `--etapes ton` | `test_label_comments_ecrit_en_base` |
| `incertitude` | ton et score en base | rien (compte sous `SEUIL_CONFIANCE`) | `--etapes incertitude` | `test_incertitude_suit_le_seuil` |
| `themes` | commentaires analysés sans thème | colonne `theme` | `--etapes themes` | `test_assign_ecrit_le_theme` |
| `gold` | base de l'événement | `data/gold/<événement>/collecte=<jour>/*.parquet`, `evenement.json`, `journal.jsonl` | `--etapes gold` | `test_partition_par_jour_de_collecte_sans_texte`, `test_purge_fige_le_gold_et_le_tableau_de_bord_reste` |

Les modèles de ton et de thèmes sont chargés seulement quand il reste des
commentaires à traiter. Le premier appel peut donc être long.

## Reprise sans doublon

- `import` remplace le fichier bronze du jour : relancer ne garde pas deux copies
  des mêmes pages.
- `silver` fusionne par identifiant de commentaire.
- `ton` et `themes` ne traitent que les commentaires sans résultat.
- `gold` réécrit les partitions encore vivantes ; une partition figée n'est jamais réécrite.

Relancer la commande complète donne donc les mêmes totaux, sans doublon.

## Analyse depuis l'interface

Le bouton « Importer et analyser » de la page Événements lance l'import, puis les
étapes `repetition`, `ton`, `themes` et `gold` dans un fil de fond de l'API, une
transaction par étape. L'interface suit l'avancement (`GET /events/<id>/analyse`)
et ouvre le tableau de bord à la fin. Une seule analyse tourne à la fois par
match : une seconde demande reçoit le code 409.

## Couche gold

    data/gold/<match>/
        evenement.json                 le match et ses vidéos
        collecte=AAAA-MM-JJ/           une partition par jour de collecte
            ton.parquet                commentaires par heure, vidéo, langue, thème et classe
            termes.parquet             termes, avec leurs commentaires et leurs négatifs
            entites.parquet            noms cités, avec leurs commentaires et leurs négatifs
            moments.parquet            par heure : termes et noms des commentaires négatifs
            couverture.parquet         par vidéo : volume, période, modèles et seuil
            etiquettes.parquet         ton, score et thème par identifiant de commentaire
    data/gold/journal.jsonl            une ligne par écriture du gold

- Aucun fichier gold ne contient de texte de commentaire.
- La classe d'un commentaire suit cet ordre : `repetitif`, `hors_perimetre`
  (langue autre que fr, en, ar), `non_analyse`, `incertain` (score sous
  `SEUIL_CONFIANCE`), puis `positif`, `neutre` ou `negatif`.
- Le tableau de bord, la vue Saison et le moment le plus négatif se calculent
  depuis le gold. Seules les listes d'exemples (négatifs prioritaires, thème
  « autre ») lisent la base, tant que les textes y sont.
- `moments.parquet` sert à expliquer un pic : dans la tranche la plus négative,
  quels mots et quels noms reviennent dans les commentaires négatifs.

### Purge et partitions figées

- La purge retire, au-delà de `PURGE_DAYS` jours, les textes de la base, les
  fichiers bronze et silver, les annotations de ces commentaires, et
  `etiquettes.parquet` des partitions gold de ces jours.
- Une partition sans `etiquettes.parquet` est **figée** : ses agrégats ne sont
  plus jamais réécrits.
- Une partition non figée dont le jour n'a plus de commentaire en base est
  retirée : ses commentaires ont changé de jour de collecte.
- Pour qu'une vidéo réimportée ne soit pas comptée deux fois, les commentaires
  publiés avant le dernier commentaire d'une partition figée de la même vidéo
  sont écartés des agrégats.
- L'écriture du gold refuse une base qui n'a pas tous les commentaires du silver :
  sinon elle retirerait des partitions encore valables.

Vérification faite sur une copie complète de la base et des
données : après une purge totale, chaque chiffre des quatre tableaux de bord est
resté identique, et aucun texte n'est présent dans le gold.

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

## Gérer un match depuis l'interface

Dans la page Événements, le bouton « Gérer » d'une ligne ouvre la fiche du match :

- **Modifier** (`PATCH /events/{id}`) : nom affiché, compétition et date, en base et
  dans `evenement.json`. L'identifiant reste le même, car il nomme le dossier gold et
  le dictionnaire des joueurs. Un champ vide ou de plus de 120 caractères est refusé.
- **Retirer une vidéo** (`DELETE /videos/{id}`) : ses commentaires et leurs
  annotations sont effacés de la base, son bronze et son silver aussi, puis le gold
  du match est réécrit sans elle. Les fichiers sont d'abord mis de côté dans
  `data/retraits/` : si une étape échoue, la base et les fichiers reviennent à
  l'état d'avant. Le retrait est refusé pendant une analyse, et pour une vidéo déjà
  figée par la purge : ses termes et ses entités sont additionnés avec ceux des
  autres vidéos et ne peuvent plus en être séparés.
- **Supprimer le match** (`DELETE /events/{id}`) : un match vide part tout de suite.
  Un match qui a des données n'est supprimé qu'avec `?confirmer=<id>` ; l'interface
  l'envoie seulement après que l'utilisateur a tapé le nom du match. Tout est
  effacé : vidéos, commentaires, annotations, bronze, silver et gold, y compris les
  chiffres gardés après la purge. Les dossiers passent par `data/retraits/`, et la
  suppression est notée dans `data/gold/journal.jsonl`.

Une vidéo ne change jamais de match : l'ajouter à un second match est refusé, il faut
d'abord la retirer du premier.

La logique est dans `app/pipeline/gestion.py`. Le dossier `data/retraits/` se vide à
la main, une fois la suppression jugée définitive.

## Supprimer un match en ligne de commande

La même suppression est disponible sans l'interface :

    docker compose exec backend python -m app.pipeline.supprimer_evenement \
      --evenement <id> [--tout]

La commande affiche le nom de la base. Sans `--tout`, elle refuse un match qui a des
vidéos, des commentaires ou des résultats gold. Sur une base dont le nom ne contient
pas « test », il faut ajouter `--autoriser-base-reelle`, et seulement après une
sauvegarde.
