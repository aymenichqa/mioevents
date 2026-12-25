"""Mesures d'évaluation : reprises du backend, pour un seul calcul partout.

Le code des mesures est dans ``backend/app/modele/mesures.py`` : l'API, l'outil
d'entraînement et ce dossier d'évaluation utilisent les mêmes fonctions.
"""

import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
for BASE in (RACINE / "backend", Path("/app")):
    if BASE.exists() and str(BASE) not in sys.path:
        sys.path.insert(0, str(BASE))

from app.modele.mesures import (  # noqa: E402,F401
    LABELS,
    SEUILS,
    cohen_kappa,
    courbe_confiance,
    fautes_graves,
    macro_f1,
)
