# Mioevents : le pouls des supporters

Aymen Ichqarrane et Ihssane Moutchou · proposition à valider avec l’encadrant · décembre 2026

## L’idée

Mioevents est un **radar de conversations** : pour un match, il montre de quoi parlent les supporters, avec quel ressenti, et quel sujet est en train de monter.

Exemple d’affichage (chiffres inventés) : « Alerte : le négatif monte. Sujet principal : l’arbitrage (38 % du négatif). Voici 3 commentaires représentatifs. »

## Pourquoi YouTube est réalisable

Les commentaires d’une vidéo publique se lisent par l’API officielle, dans un quota largement suffisant pour trois jours de démo.

| Point | Constat | Parade |
| --- | --- | --- |
| Accès | La méthode commentThreads.list coûte 1 unité par page de 100 commentaires ; le quota par défaut est de 10 000 unités par jour | Un import de 3 pages coûte 3 unités |
| Recherche | search.list est limitée à 100 appels par jour | Pas de recherche automatique : les vidéos sont choisies à la main |
| Commentaires désactivés | Certaines vidéos n’acceptent pas de commentaires | L’import marque la vidéo « indisponible » et continue avec les autres |
| Conservation | Le texte des commentaires doit être rafraîchi ou supprimé sous 30 jours | Purge automatique des fichiers et de la base ; seuls les agrégats restent |
| Direct | Les commentaires arrivent après coup | Un bouton « Actualiser » relit les vidéos ; l'interface affiche l'âge de la dernière actualisation, jamais « temps réel » |
| Règles | L’analyse de sentiment relève d’un amendement aux règles développeur de YouTube | À lire et à accepter avant la démo |

Sources à vérifier au lancement : [coûts de quota](https://developers.google.com/youtube/v3/determine_quota_cost) et [métriques dérivées](https://developers.google.com/youtube/terms/derived-metrics-policy).

## Événements et sources

Un **événement** est un match ; il a plusieurs **sources**, c’est-à-dire plusieurs vidéos YouTube (résumé, réactions, conférence de presse, rediffusion). Les statistiques d’un événement regroupent toutes ses vidéos, et l’on peut comparer les sources entre elles.

```
event    id, nom, compétition, date
video    id, event_id, titre, type de source, statut
comment  id, video_id, texte, date, langue, sentiment, thème
```

- Un commentaire appartient à une seule vidéo, une vidéo à un seul événement.
- L’identifiant d’un événement suit le modèle `competition-date-equipeA-equipeB`.
- Pour la démo : 1 événement et 2 ou 3 vidéos.
- Import : 3 pages de 100 commentaires au maximum, soit 300 commentaires par vidéo.
- Seuls les commentaires de premier niveau sont importés ; les réponses ne le sont pas.

## Valeur ajoutée

| Couche | Question | Technique |
| --- | --- | --- |
| Quoi | De quoi parle-t-on ? | Thèmes connus (arbitrage, entraîneur, joueurs, tactique, diffusion, autre) par similarité avec sentence-transformers multilingue |
| Comment | Avec quel ressenti ? | Sentiment par un modèle XLM-R multilingue |
| Quand | Qu’est-ce qui s’aggrave ? | Alerte quand un thème négatif dépasse son niveau habituel |

- **Laboratoire** : on tape un commentaire et on voit chaque étape (langue, sentiment, similarité avec chaque thème). C’est la partie la plus pédagogique de la démo.
- **Phrase de synthèse** : « L’arbitrage concentre 38 % du négatif, en hausse depuis 20 minutes », construite par des règles à partir des chiffres.
- **Comparaison des sources** : la même rencontre vue par un résumé et par des réactions de supporters.

## Périmètre

| Socle (obligatoire) | Bonus (si le socle fonctionne) | Hors projet |
| --- | --- | --- |
| Événements et vidéos, import, datalake, sentiment, thèmes, tableau de bord, Laboratoire, alerte mesurée sur un vrai pic de l'événement | Sujets émergents (KMeans), vue multilingue, bouton « mauvais classement », comparaison CamemBERT sur le français | Darija, arabizi, autres réseaux, chat en direct, temps réel strict, découverte automatique de vidéos |

La démonstration ne montre que les commentaires réels importés.
Le générateur de commentaires synthétiques sert uniquement aux tests automatiques.

Français et anglais seulement : les autres langues sont comptées à part, sans être analysées.

**Règle de langue.** Le texte est mis en minuscules, puis découpé sur les apostrophes et les tirets.
Chaque mot présent dans une liste de mots fréquents donne un point à sa langue.
Un mot accentué donne deux points de plus au français, dans la limite de trois mots.
L’écriture arabe et l’arabizi donnent toujours « autre ».
Une égalité, ou un texte sans mot connu, donne aussi « autre ».

**Périmètre analysé.** Seuls les commentaires français et anglais, non répétitifs, reçoivent un sentiment.
Les autres langues et les commentaires répétitifs restent non analysés.
Un commentaire est **répétitif** quand son texte normalisé (minuscules, sans ponctuation) apparaît au moins 5 fois dans une même vidéo.
Les statistiques donnent le total, les analysés, le hors périmètre et les répétitifs ; les deux derniers sont comptés à part et exclus des pourcentages.

## Pipeline et datalake

Un processus relit les vidéos suivies à intervalle régulier et ne traite que les nouveaux commentaires. C’est un petit datalake local : ni Kafka ni Spark.

| Étape | Contenu | Stockage |
| --- | --- | --- |
| Bronze | Réponses de l’API, sans identité des auteurs | Fichiers JSONL dans data/bronze/événement/vidéo/date |
| Silver | Textes nettoyés, dédoublonnés par identifiant, langue détectée | Fichiers Parquet dans data/silver |
| Gold | Sentiment, thème, agrégats par période et par source, alertes | PostgreSQL et export JSON dans data/gold |

## Stack

| Besoin | Outil |
| --- | --- |
| Interface | React, construite par Vite |
| Graphiques | Recharts, seule bibliothèque de graphiques |
| API | FastAPI |
| Sentiment | Hugging Face Transformers : cardiffnlp/twitter-xlm-roberta-base-sentiment |
| Thèmes | sentence-transformers multilingue |
| Comparaison en français | Un CamemBERT affiné pour le sentiment (choix et licence à vérifier) |
| Base | PostgreSQL |
| Déploiement et tests | Docker, pytest |

## Structure du dépôt

```
mioevents/
  backend/
    app/
      api/        routes (événements, vidéos, statistiques, laboratoire)
      core/       configuration
      db/         tables PostgreSQL
      services/   youtube, langue, sentiment, thèmes, alertes
      pipeline/   bronze, silver, gold, planificateur
    tests/
  frontend/       React
  data/           bronze et silver, jamais dans Git
  evaluation/     baseline, Macro-F1, erreurs
  docs/           cadrage, schémas C4, rapport LaTeX
  docker-compose.yml
  .env.example
  README.md
```

## Plan sur 3 jours

| Jour | Objectif | Terminé quand |
| --- | --- | --- |
| 1 | Dépôt, événements et vidéos, import YouTube, bronze, silver | Deux vidéos d’un même match sont importées et leurs fichiers apparaissent sans doublons |
| 2 | Sentiment, thèmes, gold, API, Laboratoire | L’API renvoie les statistiques d’un événement et de chacune de ses vidéos |
| 3 | Tableau de bord, alerte, planificateur, répétition | La démo tourne du début à la fin sur une machine propre |

Si le temps manque, on retire dans cet ordre : les bonus, puis le planificateur (remplacé par un bouton « actualiser »). Une fonction absente est annoncée comme « à venir ».

Répartition proposée : l’un sur la pipeline et le NLP, l’autre sur l’API, React et la documentation. Les rôles restent à choisir.

## Écrans

Deux pages seulement, chacune répond à une question.

| Page | Question | Contenu |
| --- | --- | --- |
| Événements | Sur quoi travaille-t-on ? | Liste des matchs, création d’un événement, ajout de vidéos, import |
| Tableau de bord | Est-ce que ça va mal, pourquoi, que traiter en premier ? | Bandeau d’actualisation, quatre indicateurs, évolution, comparaison des vidéos, cinq commentaires à traiter |

Indicateurs, tous calculés sur les commentaires analysés :

| Indicateur | Calcul |
| --- | --- |
| Commentaires analysés | Commentaires français ou anglais, non répétitifs, avec sentiment |
| Baromètre | Part de positif moins part de négatif, en points de −100 à +100 |
| Part de négatif | Négatifs divisés par les analysés |
| Bruit écarté | Répétitifs plus hors périmètre |

L’évolution découpe la journée en tranches d’une heure : les commentaires d’un match s’étalent sur seize heures dans les données réelles, donc une tranche d’une heure garde chaque tranche remplie, alors qu’une tranche de dix minutes en laisserait les deux tiers vides.

L’interface affiche « dernière actualisation : il y a X min », jamais « temps réel ».
Les cinq commentaires à traiter sont les négatifs au score le plus haut, le score étant la confiance du modèle ; aucun nom d’auteur n’est affiché, et un lien ouvre le commentaire sur YouTube.

## Scénario de démonstration

1. Ouvrir la liste des événements et le match déjà importé.
2. Lancer l’import d’une vidéo et montrer les fichiers bronze et silver.
3. Ouvrir le tableau de bord : indicateurs, évolution, comparaison des vidéos.
4. Ouvrir les cinq commentaires négatifs à traiter sur YouTube.
5. Taper un commentaire dans le Laboratoire.
6. Montrer une erreur du modèle et l’expliquer.

## Évaluation

- Comparer une baseline (lexique et emojis) au modèle avec le Macro-F1, séparément en français et en anglais.
- Comparer une baseline à mots-clés aux embeddings pour les thèmes, sur 100 commentaires annotés à deux.
- Évaluer aussi sur un corpus public dont la licence est vérifiée, car le texte YouTube ne se conserve pas au-delà de 30 jours.
- Documenter le protocole, les séparations des données et l’analyse des erreurs (ironie, argot du football).

## Risques et parades

| Risque | Parade |
| --- | --- |
| Vidéo sans commentaires ou commentaires désactivés | Statut « indisponible » et choix d’une autre vidéo |
| Quota ou clé API en échec pendant la démo | Les fichiers bronze et silver déjà importés permettent de recharger la démo hors ligne |
| Modèles longs à télécharger | Les télécharger la veille, dans un volume Docker |
| Réseau absent en salle | Données déjà importées, interface et API locales |
| Fuite de la clé | `.env` ignoré par Git, vérification avant chaque commit |
| Données personnelles | Aucun nom d’auteur stocké, purge à 30 jours, API protégée par une clé |
| Retard | Ordre de retrait des fonctions défini dans le plan |
| Documents contradictoires | Un seul document de cadrage ; l’installation est décrite dans le README seulement |

## Consignes de travail

- Une petite tâche à la fois, testée avant le commit.
- Une information à un seul endroit : périmètre dans ce document, installation dans le README.
- Rien n’est déclaré « fait » sans code qui tourne.
- Le binôme relit et sait expliquer chaque fichier avant la démo.

## Livrables du projet complet

Cahier des charges, diagrammes C4, code Git, README, tests, résultats reproductibles, rapport LaTeX et démonstration. Les trois jours ne couvrent que le MVP.
