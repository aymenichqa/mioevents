import { useCallback, useEffect, useRef, useState } from "react";

import { deleteJson, getJson, patchJson, postJson } from "../api.js";
import { TYPES_SOURCE, libelleType } from "../libelles.js";

const AUJOURDHUI = new Date().toISOString().slice(0, 10);

const STATUTS = {
  indisponible: "commentaires désactivés",
  erreur: "erreur de lecture",
  quota: "non lue, quota YouTube épuisé pour aujourd'hui",
};

const ETAPES = {
  repetition: "Repérage des répétitions",
  ton: "Analyse du ton",
  themes: "Classement par thème",
  gold: "Écriture des résultats",
};

function messageAnalyse(etat) {
  if (etat.etat === "en_cours") {
    const nom = ETAPES[etat.etape] ?? "Préparation";
    return etat.total ? `${nom} : ${etat.faits} sur ${etat.total} commentaires…` : `${nom}…`;
  }
  if (etat.etat === "termine") {
    const r = etat.resultats || {};
    return `Analyse terminée : ${r.ton ?? 0} commentaires analysés, ${r.themes ?? 0} classés par thème.`;
  }
  return "";
}

function messageImport(reponse) {
  const lignes = reponse.videos.map((video) => {
    if (video.statut === "importee") {
      return `${video.video_id} : ${video.commentaires} commentaires`;
    }
    return `${video.video_id} : ${STATUTS[video.statut] ?? video.statut}`;
  });
  if (!lignes.length) {
    return "Aucune vidéo à importer.";
  }
  return lignes.join(" · ");
}

export default function EventsPage({ apiKey, onOpen }) {
  const [evenements, setEvenements] = useState([]);
  const [etat, setEtat] = useState("chargement");
  const [erreur, setErreur] = useState("");
  const [choix, setChoix] = useState(null);
  const [retour, setRetour] = useState("");
  const [occupe, setOccupe] = useState(false);
  const [analyse, setAnalyse] = useState(null);
  const [videos, setVideos] = useState([]);
  const minuterie = useRef(null);
  const titreGestion = useRef(null);

  function ouvrirGestion(eventId) {
    setChoix(eventId);
    // Après le rendu, amène la carte de gestion à l'écran et y place le focus.
    requestAnimationFrame(() => {
      titreGestion.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      titreGestion.current?.focus({ preventScroll: true });
    });
  }

  useEffect(() => () => clearTimeout(minuterie.current), []);

  const charger = useCallback(async () => {
    setEtat("chargement");
    setErreur("");
    try {
      setEvenements(await getJson("/events", apiKey));
      setEtat("pret");
    } catch (failure) {
      setErreur(failure.message);
      setEtat("erreur");
    }
  }, [apiKey]);

  useEffect(() => {
    charger();
  }, [charger]);

  const chargerVideos = useCallback(
    async (eventId) => {
      if (!eventId) {
        setVideos([]);
        return;
      }
      try {
        setVideos(await getJson(`/events/${eventId}/videos`, apiKey));
      } catch (failure) {
        setErreur(failure.message);
      }
    },
    [apiKey]
  );

  useEffect(() => {
    chargerVideos(choix);
  }, [choix, chargerVideos]);

  async function modifier(event) {
    event.preventDefault();
    const donnees = Object.fromEntries(new FormData(event.currentTarget).entries());
    setOccupe(true);
    setRetour("");
    setErreur("");
    try {
      const reponse = await patchJson(`/events/${choix}`, apiKey, donnees);
      setRetour(`Match modifié : ${reponse.nom}, ${reponse.competition}, ${reponse.date}.`);
      await charger();
    } catch (failure) {
      setErreur(failure.message);
    } finally {
      setOccupe(false);
    }
  }

  async function supprimerMatch(item) {
    const vide = item.videos === 0 && !item.commentaires;
    if (vide) {
      if (!window.confirm(`Supprimer le match vide « ${item.nom} » ?`)) return;
    } else {
      const saisie = window.prompt(
        `Supprimer « ${item.nom} » efface ses ${item.videos} vidéos, ses ` +
          `${item.commentaires ?? 0} commentaires et tous ses résultats, y compris ceux ` +
          "gardés après la purge. Cette action ne peut pas être annulée.\n\n" +
          "Pour confirmer, écris le nom du match :"
      );
      if (saisie === null) return;
      if (saisie.trim() !== item.nom) {
        setErreur("Suppression annulée : le nom saisi ne correspond pas.");
        return;
      }
    }
    setOccupe(true);
    setRetour("");
    setErreur("");
    try {
      const confirmation = vide ? "" : `?confirmer=${encodeURIComponent(item.id)}`;
      await deleteJson(`/events/${item.id}${confirmation}`, apiKey);
      setRetour(`Match supprimé : ${item.nom}.`);
      setChoix(null);
      await charger();
    } catch (failure) {
      setErreur(failure.message);
    } finally {
      setOccupe(false);
    }
  }

  async function retirerVideo(video) {
    const titre = video.titre || video.id;
    const question = video.commentaires
      ? `Retirer « ${titre} » et ses ${video.commentaires} commentaires ? Les chiffres du match seront recalculés sans elle. Cette action ne peut pas être annulée.`
      : `Retirer « ${titre} » ?`;
    if (!window.confirm(question)) {
      return;
    }
    setOccupe(true);
    setRetour("");
    setErreur("");
    try {
      const reponse = await deleteJson(`/videos/${video.id}`, apiKey);
      setRetour(
        `Vidéo retirée : ${titre}, avec ${reponse.commentaires} commentaires` +
          (reponse.gold_reecrit ? ". Les chiffres du match sont recalculés." : ".")
      );
      await charger();
      await chargerVideos(choix);
    } catch (failure) {
      setErreur(failure.message);
    } finally {
      setOccupe(false);
    }
  }

  async function creer(event) {
    event.preventDefault();
    const formulaire = event.currentTarget;
    const donnees = new FormData(formulaire);
    setOccupe(true);
    setRetour("");
    setErreur("");
    try {
      const cree = await postJson(
        "/events",
        apiKey,
        Object.fromEntries(donnees.entries())
      );
      setRetour(`Événement créé : ${cree.nom} (${cree.id}).`);
      formulaire.reset();
      await charger();
      setChoix(cree.id);
    } catch (failure) {
      setErreur(failure.message);
    } finally {
      setOccupe(false);
    }
  }

  async function ajouterVideo(event) {
    event.preventDefault();
    const formulaire = event.currentTarget;
    const donnees = new FormData(formulaire);
    setOccupe(true);
    setRetour("");
    setErreur("");
    try {
      const video = await postJson(
        `/events/${choix}/videos`,
        apiKey,
        Object.fromEntries(donnees.entries())
      );
      setRetour(`Vidéo ajoutée : ${video.id}.`);
      formulaire.reset();
      await charger();
      await chargerVideos(choix);
    } catch (failure) {
      setErreur(failure.message);
    } finally {
      setOccupe(false);
    }
  }

  const suivre = useCallback(
    async (eventId) => {
      try {
        const etat = await getJson(`/events/${eventId}/analyse`, apiKey);
        setAnalyse(etat);
        if (etat.etat === "en_cours") {
          minuterie.current = setTimeout(() => suivre(eventId), 1500);
          return;
        }
        if (etat.etat === "erreur") {
          setErreur(`L'analyse a échoué : ${etat.message}`);
        }
        setOccupe(false);
        await charger();
      } catch (failure) {
        setErreur(failure.message);
        setOccupe(false);
      }
    },
    [apiKey, charger]
  );

  async function analyser(eventId) {
    setOccupe(true);
    setErreur("");
    try {
      setAnalyse(await postJson(`/events/${eventId}/analyse`, apiKey));
      suivre(eventId);
    } catch (failure) {
      setErreur(failure.message);
      setOccupe(false);
    }
  }

  async function importer() {
    setOccupe(true);
    setRetour("");
    setErreur("");
    setAnalyse(null);
    try {
      const reponse = await postJson(`/events/${choix}/import`, apiKey);
      setRetour(messageImport(reponse));
      await charger();
      await chargerVideos(choix);
      if (reponse.a_analyser > 0) {
        await analyser(choix);
        return;
      }
    } catch (failure) {
      setErreur(failure.message);
    }
    setOccupe(false);
  }

  const courant = evenements.find((item) => item.id === choix) || null;

  return (
    <main className="page">
      <h1>Événements</h1>
      <p className="lede">
        Un événement est un match. Il regroupe les vidéos YouTube suivies et leurs
        commentaires.
      </p>

      {erreur ? (
        <p className="erreur" role="alert">
          {erreur}
        </p>
      ) : null}
      {retour ? (
        <p className="succes" role="status">
          {retour}
        </p>
      ) : null}

      {etat === "chargement" ? (
        <p role="status">Chargement des événements…</p>
      ) : null}

      {etat === "erreur" ? (
        <button type="button" onClick={charger}>
          Réessayer
        </button>
      ) : null}

      {etat === "pret" && evenements.length === 0 ? (
        <p className="vide">Aucun événement. Crée le premier avec le formulaire ci-dessous.</p>
      ) : null}

      {etat === "pret" && evenements.length > 0 ? (
        <table className="tableau">
          <caption>Matchs suivis</caption>
          <thead>
            <tr>
              <th scope="col">Match</th>
              <th scope="col" className="large">
                Compétition
              </th>
              <th scope="col" className="large">
                Date
              </th>
              <th scope="col" className="large">
                Vidéos
              </th>
              <th scope="col">Commentaires</th>
              <th scope="col">À analyser</th>
              <th scope="col">Actions</th>
            </tr>
          </thead>
          <tbody>
            {evenements.map((item) => (
              <tr key={item.id} className={item.id === choix ? "actif" : ""}>
                <td>
                  <button type="button" className="lien" onClick={() => ouvrirGestion(item.id)}>
                    {item.nom}
                  </button>
                  <span className="sous etroit">
                    {item.competition} · {item.date} · {item.videos} vidéo
                    {item.videos > 1 ? "s" : ""}
                  </span>
                </td>
                <td className="large">{item.competition}</td>
                <td className="large">{item.date}</td>
                <td className="large">{item.videos}</td>
                <td>{item.commentaires ?? 0}</td>
                <td>{item.a_analyser ? <strong>{item.a_analyser}</strong> : "—"}</td>
                <td>
                  <div className="actions-ligne">
                    <button type="button" onClick={() => onOpen(item.id)}>
                      Tableau de bord
                    </button>
                    <button
                      type="button"
                      className="discret"
                      onClick={() => ouvrirGestion(item.id)}
                      aria-pressed={item.id === choix}
                    >
                      Gérer
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}

      {courant ? (
        <section className="card" aria-labelledby="gestion">
          <h2 id="gestion" ref={titreGestion} tabIndex={-1}>
            Gérer : {courant.nom}
          </h2>

          <h3>Informations du match</h3>
          <form onSubmit={modifier} className="ligne" key={courant.id}>
            <label>
              Nom affiché
              <input name="nom" type="text" required maxLength={120} defaultValue={courant.nom} />
            </label>
            <label>
              Compétition
              <input
                name="competition"
                type="text"
                required
                maxLength={120}
                defaultValue={courant.competition}
              />
            </label>
            <label>
              Date
              <input name="date" type="date" required defaultValue={courant.date} />
            </label>
            <button type="submit" className="discret" disabled={occupe}>
              Enregistrer
            </button>
          </form>
          <p className="aide">
            L'identifiant ({courant.id}) ne change pas : il relie le match à ses résultats
            et à son dictionnaire de joueurs.
          </p>

          <h3>Vidéos</h3>

          {videos.length ? (
            <table className="tableau">
              <caption>Vidéos suivies</caption>
              <thead>
                <tr>
                  <th scope="col">Vidéo</th>
                  <th scope="col" className="large">
                    Type
                  </th>
                  <th scope="col">Commentaires</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {videos.map((video) => (
                  <tr key={video.id}>
                    <td>
                      {video.titre || video.id}
                      <span className="sous">
                        {video.chaine ? `${video.chaine} · ` : ""}
                        {video.id}
                      </span>
                    </td>
                    <td className="large">
                      {libelleType(video.source_type)}
                    </td>
                    <td>{video.commentaires}</td>
                    <td>
                      {video.retirable ? (
                        <button
                          type="button"
                          className="discret"
                          onClick={() => retirerVideo(video)}
                          disabled={occupe}
                        >
                          Retirer
                        </button>
                      ) : (
                        <span className="sous">figée par la purge</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="vide">Aucune vidéo pour ce match. Ajoute la première ci-dessous.</p>
          )}

          <form onSubmit={ajouterVideo} className="ligne">
            <label>
              URL YouTube
              <input name="url" type="url" required placeholder="https://youtu.be/…" />
            </label>
            <label>
              Type de source
              <select name="source_type" defaultValue="resume">
                {TYPES_SOURCE.map(([valeur, texte]) => (
                  <option key={valeur} value={valeur}>
                    {texte}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Chaîne (facultatif)
              <input name="chaine" type="text" placeholder="Nom de la chaîne" />
            </label>
            <button type="submit" disabled={occupe}>
              Ajouter la vidéo
            </button>
          </form>
          <p className="aide">
            L'import lit les 3 premières pages de 100 commentaires, soit 300 au plus par
            vidéo. Les réponses ne sont pas importées.
          </p>
          <p className="aide">
            Après l'import, l'analyse du ton et des thèmes démarre seule. Elle peut
            prendre quelques minutes au premier lancement, le temps de charger les modèles.
          </p>
          <div className="actions">
            <button type="button" onClick={importer} disabled={occupe}>
              {occupe ? "En cours…" : "Importer et analyser"}
            </button>
            {courant.a_analyser > 0 ? (
              <button
                type="button"
                className="discret"
                onClick={() => analyser(courant.id)}
                disabled={occupe}
              >
                Analyser les {courant.a_analyser} commentaires en attente
              </button>
            ) : null}
          </div>
          {analyse && analyse.evenement === courant.id && analyse.etat !== "aucune" ? (
            <div className="progression" role="status" aria-live="polite">
              <p>{messageAnalyse(analyse)}</p>
              {analyse.etat === "en_cours" && analyse.total ? (
                <progress value={analyse.faits} max={analyse.total} />
              ) : null}
              {analyse.etat === "termine" ? (
                <button type="button" onClick={() => onOpen(courant.id)}>
                  Ouvrir le tableau de bord
                </button>
              ) : null}
            </div>
          ) : null}
          <h3>Supprimer le match</h3>
          <p className="aide">
            {courant.videos === 0 && !courant.commentaires
              ? "Le match est vide : il part tout de suite."
              : "Tout est effacé : vidéos, commentaires, annotations et résultats gardés après la purge. Pour retirer une seule vidéo, utilise plutôt le bouton Retirer."}
          </p>
          <div className="actions">
            <button
              type="button"
              className="discret danger"
              onClick={() => supprimerMatch(courant)}
              disabled={occupe}
            >
              Supprimer ce match
            </button>
          </div>
        </section>
      ) : null}

      <section className="card" aria-labelledby="creation">
        <h2 id="creation">Créer un événement</h2>
        <form onSubmit={creer} className="ligne">
          <label>
            Nom du match
            <input name="nom" type="text" required placeholder="Barcelone - Manchester City" />
          </label>
          <label>
            Compétition
            <input name="competition" type="text" required placeholder="Champions League" />
          </label>
          <label>
            Date
            <input name="date" type="date" required defaultValue={AUJOURDHUI} />
          </label>
          <label>
            Équipe A
            <input name="equipe_a" type="text" required placeholder="Barcelone" />
          </label>
          <label>
            Équipe B
            <input name="equipe_b" type="text" required placeholder="Manchester City" />
          </label>
          <button type="submit" disabled={occupe}>
            Créer
          </button>
        </form>
        <p className="aide">
          L'identifiant est construit automatiquement : compétition, date, équipe A,
          équipe B.
        </p>
      </section>
    </main>
  );
}
