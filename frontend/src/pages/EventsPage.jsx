import { useCallback, useEffect, useState } from "react";

import { getJson, postJson } from "../api.js";

const TYPES = [
  ["resume", "Résumé"],
  ["reactions", "Réactions"],
  ["conference", "Conférence"],
  ["rediffusion", "Rediffusion"],
  ["autre", "Autre"],
];

const AUJOURDHUI = new Date().toISOString().slice(0, 10);

function messageImport(reponse) {
  const lignes = reponse.videos.map((video) => {
    if (video.statut === "importee") {
      return `${video.video_id} : ${video.commentaires} commentaires`;
    }
    return `${video.video_id} : ${video.statut}`;
  });
  return lignes.length ? lignes.join(" · ") : "Aucune vidéo à importer.";
}

export default function EventsPage({ apiKey, onOpen }) {
  const [evenements, setEvenements] = useState([]);
  const [etat, setEtat] = useState("chargement");
  const [erreur, setErreur] = useState("");
  const [choix, setChoix] = useState(null);
  const [retour, setRetour] = useState("");
  const [occupe, setOccupe] = useState(false);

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
    } catch (failure) {
      setErreur(failure.message);
    } finally {
      setOccupe(false);
    }
  }

  async function importer() {
    setOccupe(true);
    setRetour("");
    setErreur("");
    try {
      setRetour(messageImport(await postJson(`/events/${choix}/import`, apiKey)));
      await charger();
    } catch (failure) {
      setErreur(failure.message);
    } finally {
      setOccupe(false);
    }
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
              <th scope="col">Compétition</th>
              <th scope="col">Date</th>
              <th scope="col">Vidéos</th>
              <th scope="col">Action</th>
            </tr>
          </thead>
          <tbody>
            {evenements.map((item) => (
              <tr key={item.id} className={item.id === choix ? "actif" : ""}>
                <td>
                  <button type="button" className="lien" onClick={() => setChoix(item.id)}>
                    {item.nom}
                  </button>
                </td>
                <td>{item.competition}</td>
                <td>{item.date}</td>
                <td>{item.videos}</td>
                <td>
                  <button type="button" onClick={() => onOpen(item.id)}>
                    Tableau de bord
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}

      {courant ? (
        <section className="card" aria-labelledby="gestion">
          <h2 id="gestion">Vidéos de {courant.nom}</h2>
          <form onSubmit={ajouterVideo} className="ligne">
            <label>
              URL YouTube
              <input name="url" type="url" required placeholder="https://youtu.be/…" />
            </label>
            <label>
              Type de source
              <select name="source_type" defaultValue="resume">
                {TYPES.map(([valeur, texte]) => (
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
          <button type="button" onClick={importer} disabled={occupe}>
            {occupe ? "En cours…" : "Importer les commentaires"}
          </button>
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
