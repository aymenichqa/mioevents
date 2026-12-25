# Comptes rendus d'avancement

Un compte rendu par semaine, au format LaTeX demandé par le module :

| Fichier | Période | Version de référence |
| --- | --- | --- |
| `semaine1.tex` | 07/12 au 13/12/2026 | commit `9f3b627` |
| `semaine2.tex` | 14/12 au 20/12/2026 | commit `09c88d9`, puis travail versionné le 25/12 |
| `semaine3.tex` | 21/12 au 24/12/2026 | commit `38195c4` du 25/12/2026 |

Le binôme travaille sur une machine commune : tous les commits sont sur le compte
`aymenichqa`, et la section « Contribution de chaque membre » donne la répartition
réelle du travail. La commande `\zone{...}` reste disponible pour marquer en orange
un champ à compléter.

## Lire les PDF

Les PDF sont dans [`docs/pdf/`](../pdf/) : [semaine 1](../pdf/semaine1.pdf),
[semaine 2](../pdf/semaine2.pdf), [semaine 3](../pdf/semaine3.pdf) et le
[rapport](../pdf/rapport.pdf). GitHub les affiche directement.

Ils sont recompilés automatiquement (workflow `Documents`) à chaque push sur
`main` qui modifie un fichier `.tex`, puis versionnés par GitHub dans un commit
« docs: recompiler les PDF ». Il faut donc faire `git pull --rebase` avant le
push suivant.

Pour compiler sur sa machine (TeX Live ou MiKTeX), deux passes pour les renvois :

    cd docs/comptes-rendus
    pdflatex semaine1.tex && pdflatex semaine1.tex

Aucun texte de commentaire YouTube n'est recopié dans ces documents : les
exemples sont des phrases écrites par le binôme.
