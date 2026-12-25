# Résultats d'évaluation, échantillon v1

Mesures du 16 décembre 2026 sur l'échantillon v1 : 180 commentaires
(60 français, 60 anglais, 60 arabes), tirés au hasard avec la graine 2026.
Aucun texte de commentaire n'est recopié dans ce document.

## Annotation

- L'échantillon a été annoté automatiquement par deux modèles de langue, à
  l'aveugle, sans prédiction du modèle évalué (`annotateur_1` et `annotateur_2`).
  Ce ne sont pas des annotations humaines.
- Les 25 lignes en désaccord ont été arbitrées par un troisième passage. Le ton de
  référence `ton_final` est le ton majoritaire des trois.
- `ironie` et `doute` valent `oui` si l'un des deux premiers annotateurs a mis `oui`.
- Contrôle humain prévu sur 20 lignes (11 %), voir `README.md`.

## Ton de référence (`ton_final`)

| Ton | Lignes |
| --- | --- |
| positif | 67 |
| neutre | 53 |
| negatif | 60 |

Drapeaux `oui` : ironie 23, doute 47.

## Accord entre les deux annotateurs

- Accord brut : 155 lignes sur 180 (86,1 %).
- Kappa de Cohen global : 0,792.
- Désaccords : 25 (français 13, anglais 4, arabe 8).
- Kappa par langue : français 0,673, anglais 0,892, arabe 0,786.

## Macro-F1 (référence = `ton_final`)

| Langue | Lignes | Macro-F1 modèle | Macro-F1 baseline |
| --- | --- | --- | --- |
| fr | 60 | 0,471 | 0,415 |
| en | 60 | 0,762 | 0,350 |
| ar | 60 | 0,508 | 0,279 |

Modèle : `cardiffnlp/twitter-xlm-roberta-base-sentiment`.
Baseline : lexique de mots et d'emojis (`evaluation/baseline.py`).

## Fautes graves

Une faute grave est un positif lu négatif, ou un négatif lu positif.

| Périmètre | Macro-F1 | Fautes graves |
| --- | --- | --- |
| ensemble (180) | 0,604 | 11,7 % |
| fr (60) | 0,471 | 20 % |
| en (60) | 0,762 | 5 % |
| ar (60) | 0,508 | 10 % |

C'est la référence que tout modèle entraîné doit battre (voir
`docs/methodologie.md`, section 4 bis).

## Courbe confiance / précision du modèle

| Seuil | Commentaires | Précision | Couverture |
| --- | --- | --- | --- |
| 0,50 | 152 | 0,651 | 84,4 % |
| 0,55 | 133 | 0,662 | 73,9 % |
| 0,60 | 121 | 0,694 | 67,2 % |
| 0,65 | 112 | 0,696 | 62,2 % |
| 0,70 | 100 | 0,700 | 55,6 % |
| 0,75 | 87 | 0,759 | 48,3 % |
| 0,80 | 73 | 0,808 | 40,6 % |
| 0,85 | 53 | 0,868 | 29,4 % |
| 0,90 | 24 | 0,833 | 13,3 % |

## Commande

À la racine, avec la pile Docker allumée :

    MSYS_NO_PATHCONV=1 docker compose run --rm -v "$(pwd -W)/evaluation:/app/evaluation:ro" backend python /app/evaluation/evaluer.py

Sous Linux ou macOS, remplacer `$(pwd -W)` par `$(pwd)`.

## Limites à ce stade

- Les annotateurs sont automatiques : l'accord de Cohen mesure l'accord entre
  deux annotateurs automatiques, pas entre deux personnes. Le contrôle humain de 20 lignes reste à faire.
- L'échantillon est petit : 60 lignes par langue.
- Le corpus public de robustesse n'est pas encore téléchargé.
- Ces résultats ne doivent pas être recopiés dans le rapport avant la fin du
  contrôle humain, ou en le signalant clairement.
