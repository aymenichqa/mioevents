"""Analyse d'un événement en tâche de fond, lancée depuis l'interface.

L'analyse enchaîne les étapes du pipeline après la collecte : répétitions, ton,
thèmes, puis gold. Une seule analyse tourne à la fois : les modèles occupent la
mémoire, et deux analyses en parallèle n'iraient pas plus vite. L'état de la
dernière analyse de chaque événement reste lisible jusqu'au redémarrage de l'API.
"""

import threading
from datetime import datetime, timezone

from app.db.database import Session
from app.pipeline import gold
from app.services import sentiment, spam, themes

ETAPES = ("repetition", "ton", "themes", "gold")

_verrou = threading.Lock()
_etats: dict[str, dict] = {}


def maintenant() -> str:
    """Heure UTC au format ISO, à la seconde."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def etat(event_id: str) -> dict:
    """État de la dernière analyse d'un événement, ou « aucune »."""
    with _verrou:
        courant = _etats.get(event_id)
        return dict(courant) if courant else {"evenement": event_id, "etat": "aucune"}


def mettre_a_jour(event_id: str, **valeurs) -> None:
    """Modifie l'état d'une analyse."""
    with _verrou:
        _etats[event_id].update(valeurs)


def executer(event_id: str) -> None:
    """Enchaîne les étapes ; chacune est validée en base avant la suivante."""
    resultats = {}
    try:
        for etape in ETAPES:
            mettre_a_jour(event_id, etape=etape, faits=0, total=0)

            def suivi(faits: int, total: int) -> None:
                mettre_a_jour(event_id, faits=faits, total=total)

            with Session.begin() as session:
                if etape == "repetition":
                    resultats["repetitifs"] = spam.mark_repetitive(
                        session, event_id=event_id
                    )["repetitifs"]
                elif etape == "ton":
                    resultats["ton"] = sentiment.label_comments(
                        session, event_id=event_id, suivi=suivi
                    )["commentaires_etiquetes"]
                elif etape == "themes":
                    resultats["themes"] = themes.assign(
                        session, event_id=event_id, suivi=suivi
                    )["commentaires_themes"]
                else:
                    gold.write_gold(session, event_id)
        mettre_a_jour(event_id, etat="termine", etape=None, fin=maintenant(), resultats=resultats)
    except Exception as erreur:  # l'interface doit voir l'échec, quel qu'il soit
        mettre_a_jour(
            event_id,
            etat="erreur",
            fin=maintenant(),
            message=f"{type(erreur).__name__} : {erreur}",
            resultats=resultats,
        )


def lancer(event_id: str, attendre: bool = False) -> dict:
    """Lance l'analyse d'un événement ; refuse si une analyse tourne déjà.

    ``attendre`` exécute l'analyse sans fil séparé, pour les tests et les commandes.
    """
    with _verrou:
        for autre, courant in _etats.items():
            if courant["etat"] == "en_cours":
                raise RuntimeError(f"analyse déjà en cours : {autre}")
        _etats[event_id] = {
            "evenement": event_id,
            "etat": "en_cours",
            "etape": None,
            "faits": 0,
            "total": 0,
            "debut": maintenant(),
            "fin": None,
            "message": None,
            "resultats": {},
        }
    if attendre:
        executer(event_id)
    else:
        threading.Thread(target=executer, args=(event_id,), daemon=True).start()
    return etat(event_id)
