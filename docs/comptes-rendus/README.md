# Comptes rendus d'avancement

Un compte rendu par semaine, au format LaTeX demandé par le module. Le projet
commence le 16/11/2026 : les semaines 1 à 3 sont la conception, sans code ; le
dépôt est créé le 08/12/2026.

| Fichier | Période | Contenu | Version de référence |
| --- | --- | --- | --- |
| `semaine1.tex` | 16/11 au 22/11/2026 | choix du sujet et faisabilité | aucun commit |
| `semaine2.tex` | 23/11 au 29/11/2026 | état de l'art et choix techniques | aucun commit |
| `semaine3.tex` | 30/11 au 06/12/2026 | fiche de cadrage | aucun commit |
| `semaine4.tex` | 07/12 au 13/12/2026 | premier prototype de bout en bout | commit `9f3b627` |
| `semaine5.tex` | 14/12 au 20/12/2026 | évaluation, arabe, gold | commit `09c88d9`, puis travail versionné le 25/12 |
| `semaine6.tex` | 21/12 au 25/12/2026 | Laboratoire, Saison, gestion des matchs, audit | commits du 25/12/2026 |

Les comptes rendus des semaines 1 à 3 sont rédigés après coup, uniquement à partir
des documents de conception (`docs/cadrage.md` et l'état de l'art du rapport).

Le binôme travaille sur une machine commune : tous les commits sont sur le compte
`aymenichqa`, et la section « Contribution de chaque membre » donne la répartition
réelle du travail. La commande `\zone{...}` reste disponible pour marquer en orange
un champ à compléter.

## Lire les PDF

Les PDF sont dans [`docs/pdf/`](../pdf/) : [semaine 1](../pdf/semaine1.pdf),
[semaine 2](../pdf/semaine2.pdf), [semaine 3](../pdf/semaine3.pdf),
[semaine 4](../pdf/semaine4.pdf), [semaine 5](../pdf/semaine5.pdf),
[semaine 6](../pdf/semaine6.pdf) et le [rapport](../pdf/rapport.pdf). GitHub les affiche directement.

Ils sont recompilés automatiquement (workflow `Documents`) à chaque push sur
`main` qui modifie un fichier `.tex`, puis versionnés par GitHub dans un commit
« docs: recompiler les PDF ». Il faut donc faire `git pull --rebase` avant le
push suivant.

Pour compiler sur sa machine (TeX Live ou MiKTeX), deux passes pour les renvois :

    cd docs/comptes-rendus
    pdflatex semaine1.tex && pdflatex semaine1.tex

Aucun texte de commentaire YouTube n'est recopié dans ces documents : les
exemples sont des phrases écrites par le binôme.
