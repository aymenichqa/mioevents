# Exploration des sujets

Groupes de commentaires voisins par le sens, calculés sur les commentaires analysés et non répétitifs d'un événement. Aucun nom d'auteur n'est utilisé.

Ce document garde les chiffres d'une exploration lancée sur le premier match (318 commentaires analysés à ce moment-là). Le corpus a grandi depuis : 1 703 commentaires analysés sur quatre matchs, voir `docs/methodologie.md`. Seule la lecture des groupes reste valable.

- Événement : `champions-league-2026-12-08-barcelone-manchester-city`
- Commentaires encodés : 318
- Modèle d'encodage : `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (licence Apache-2.0)
- Regroupement : KMeans, graine 2026, k choisi par la silhouette
- k retenu : 8

Le détail par groupe, avec les termes caractéristiques et cinq commentaires représentatifs, est dans `data/exploration_sujets.md`, hors Git. Ce document ne contient aucun texte de commentaire.

## Choix de k

| k | Silhouette |
| --- | --- |
| 6 | 0.044 |
| 7 | 0.046 |
| 8 | 0.054 **(retenu)** |
| 9 | 0.052 |
| 10 | 0.048 |

La silhouette mesure la cohésion d'un groupe et sa séparation avec le groupe voisin le plus proche. On garde le k le plus haut ; à égalité, le plus petit k, plus lisible.

## Groupes

### Groupe 1

- Taille : 31 commentaires (9.7 % du corpus)
- Ton moyen : -0.23 (positif 8, neutre 8, négatif 15)
- Thème dominant du tableau de bord : « joueurs » (58.1 % du groupe)

### Groupe 2

- Taille : 58 commentaires (18.2 % du corpus)
- Ton moyen : +0.41 (positif 34, neutre 14, négatif 10)
- Thème dominant du tableau de bord : « joueurs » (46.6 % du groupe)

### Groupe 3

- Taille : 54 commentaires (17.0 % du corpus)
- Ton moyen : +0.09 (positif 28, neutre 3, négatif 23)
- Thème dominant du tableau de bord : « joueurs » (68.5 % du groupe)

### Groupe 4

- Taille : 61 commentaires (19.2 % du corpus)
- Ton moyen : +0.15 (positif 30, neutre 10, négatif 21)
- Thème dominant du tableau de bord : « autre » (60.7 % du groupe)

### Groupe 5

- Taille : 40 commentaires (12.6 % du corpus)
- Ton moyen : +0.03 (positif 18, neutre 5, négatif 17)
- Thème dominant du tableau de bord : « joueurs » (45.0 % du groupe)

### Groupe 6

- Taille : 20 commentaires (6.3 % du corpus)
- Ton moyen : -0.75 (positif 2, neutre 1, négatif 17)
- Thème dominant du tableau de bord : « joueurs » (55.0 % du groupe)

### Groupe 7

- Taille : 29 commentaires (9.1 % du corpus)
- Ton moyen : +0.62 (positif 22, neutre 3, négatif 4)
- Thème dominant du tableau de bord : « autre » (51.7 % du groupe)

### Groupe 8

- Taille : 25 commentaires (7.9 % du corpus)
- Ton moyen : +0.52 (positif 18, neutre 2, négatif 5)
- Thème dominant du tableau de bord : « joueurs » (68.0 % du groupe)

## Différence avec les cinq thèmes

Les cinq thèmes (arbitrage, entraîneur, joueurs, tactique, diffusion) sont une liste fermée, écrite à la main. Chaque commentaire reçoit le thème dont la description est la plus proche, ou « autre » sous le seuil.

Les groupes ci-dessus viennent du texte seul, sans liste de sujets. Ils peuvent donc couper un thème en plusieurs sujets, ou rassembler des commentaires que la liste fermée envoie dans « autre ». La colonne « thème dominant » mesure ce recoupement, groupe par groupe.

Sur les 318 commentaires analysés, 116 sont classés « autre » (36.5 %). Le tableau de bord calcule la part d'« autre » sur les commentaires sûrs seulement : 84 sur 239 (35.1 %). Les groupes montrent ce que la liste fermée laisse de côté : un sujet présent dans le corpus sans description dédiée.

## Lecture des groupes

Le score de silhouette reste bas (0,054 au mieux). Les groupes se touchent
donc : ils indiquent des conversations, pas des catégories nettes. Trois
observations sortent des chiffres.

- Six groupes sur huit ont « joueurs » comme thème dominant (45 % à 68 %). Un
  nom de joueur suffit à envoyer un commentaire dans ce thème. Les groupes 1 et
  8 suivent chacun une conversation distincte autour d'un joueur, réunis par la
  même étiquette.
- Deux groupes sont majoritairement « autre » : le groupe 4 (60,7 %), qui
  réagit à l'intro et aux blagues du débrief, et le groupe 7 (51,7 %), qui
  répète le slogan des supporters. La liste fermée n'a pas de sujet pour ces
  messages.
- Le groupe 6 rassemble 20 variantes d'une même blague, avec un ton moyen de
  −0,75. Ce n'est pas un avis sur un joueur, même si le thème dominant affiché
  est « joueurs ». Elle n'est pas marquée répétitive : les textes varient et se
  répartissent sur plusieurs vidéos.

En résumé, les cinq thèmes répondent à « quel sujet éditorial ? ». Les groupes
répondent à « quelle conversation ? » : un duel de joueurs, un débrief, un
slogan de supporters, une blague. Les deux vues se complètent ; aucune ne
remplace l'autre.

Cette lecture est écrite après examen des groupes. Relancer le script
régénère les données des sections précédentes, pas cette lecture.
