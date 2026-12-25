"""Mesures d'évaluation : Macro-F1, accord de Cohen et courbe de confiance.

Tout est calculé à la main, avec la bibliothèque standard. Une paire est un couple
(vérité, prédiction) ; un triplet ajoute le score de confiance de la prédiction.
"""

LABELS = ("positif", "neutre", "negatif")
SEUILS = [0.50 + 0.05 * pas for pas in range(9)]


def macro_f1(paires: list[tuple[str, str]]) -> float:
    """Moyenne non pondérée des F1 par ton, sur les tons présents dans la vérité."""
    if not paires:
        return 0.0
    scores = []
    for label in LABELS:
        vrais = sum(1 for verite, _ in paires if verite == label)
        predits = sum(1 for _, prediction in paires if prediction == label)
        if not vrais and not predits:
            continue
        bien = sum(1 for verite, prediction in paires if verite == label == prediction)
        precision = bien / predits if predits else 0.0
        rappel = bien / vrais if vrais else 0.0
        f1 = 2 * precision * rappel / (precision + rappel) if precision + rappel else 0.0
        scores.append(f1)
    return round(sum(scores) / len(scores), 3) if scores else 0.0


def cohen_kappa(paires: list[tuple[str, str]]) -> float:
    """Accord entre deux annotateurs, corrigé du hasard."""
    if not paires:
        return 0.0
    total = len(paires)
    accord = sum(1 for gauche, droite in paires if gauche == droite) / total
    hasard = 0.0
    for label in LABELS:
        gauche = sum(1 for premier, _ in paires if premier == label) / total
        droite = sum(1 for _, second in paires if second == label) / total
        hasard += gauche * droite
    if hasard >= 1:
        return 1.0
    return round((accord - hasard) / (1 - hasard), 3)


def courbe_confiance(
    triplets: list[tuple[str, str, float]], seuils: list[float] | None = None
) -> list[dict]:
    """Précision et couverture pour chaque seuil de confiance, de 0,50 à 0,90.

    La précision est l'accord avec la vérité parmi les commentaires gardés ; la
    couverture est leur part dans l'échantillon. Un seuil n'est utile que s'il
    garde assez de commentaires pour rester lisible.
    """
    seuils = seuils or SEUILS
    total = len(triplets)
    lignes = []
    for seuil in seuils:
        gardes = [paire for paire in triplets if paire[2] is not None and paire[2] >= seuil]
        precision = (
            sum(1 for verite, prediction, _ in gardes if verite == prediction) / len(gardes)
            if gardes
            else 0.0
        )
        lignes.append(
            {
                "seuil": round(seuil, 2),
                "commentaires": len(gardes),
                "precision": round(precision, 3),
                "couverture": round(100 * len(gardes) / total, 1) if total else 0.0,
            }
        )
    return lignes


def fautes_graves(paires: list[tuple[str, str]]) -> float:
    """Part des inversions positif et négatif, la faute la plus grave pour un club.

    Un commentaire positif lu comme négatif, ou l'inverse, renverse le message ;
    un neutre mal lu ne fait que l'atténuer.
    """
    if not paires:
        return 0.0
    graves = sum(
        1
        for verite, prediction in paires
        if {verite, prediction} == {"positif", "negatif"}
    )
    return round(100 * graves / len(paires), 1)
