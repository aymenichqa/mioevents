import { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { getJson } from "../api.js";

const COULEURS = { positif: "#1b7f4b", neutre: "#8a8a8a", negatif: "#b42318" };
const TYPES = {
  resume: "Résumé",
  reactions: "Réactions",
  conference: "Conférence",
  rediffusion: "Rediffusion",
  autre: "Autre",
};

function depuis(iso) {
  if (!iso) return "date inconnue";
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (minutes < 1) return "à l'instant";
  if (minutes < 60) return `il y a ${minutes} min`;
  const heures = Math.round(minutes / 60);
  if (heures < 48) return `il y a ${heures} h`;
  return `il y a ${Math.round(heures / 24)} jours`;
}

function heureCourte(iso) {
  return new Date(iso).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
}

function heureLongue(iso) {
  const date = new Date(iso);
  const jour = date.toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit" });
  return `${jour} ${heureCourte(iso)}`;
}

function part(compte, total) {
  if (!total) return "0 %";
  return `${Math.round((100 * compte) / total)} %`;
}

function nombre(valeur) {
  return Number(valeur).toLocaleString("fr-FR", { maximumFractionDigits: 1 });
}

function Indicateur({ titre, valeur, unite, aide }) {
  const id = `aide-${titre.replace(/\s/g, "-")}`;
  return (
    <div className="indicateur">
      <div className="indicateur-tete">
        <h3>{titre}</h3>
        <button type="button" className="info" aria-label={`Calcul de ${titre}`} aria-describedby={id}>
          ?
        </button>
      </div>
      <p className="indicateur-valeur">
        {valeur}
        {unite ? <span className="unite"> {unite}</span> : null}
      </p>
      <p className="bulle" id={id} role="tooltip">
        {aide}
      </p>
    </div>
  );
}

function Etat({ texte }) {
  return (
    <p className="etat" role="status">
      {texte}
    </p>
  );
}

export default function DashboardPage({ apiKey, eventId }) {
  const [donnees, setDonnees] = useState(null);
  const [etat, setEtat] = useState("chargement");
  const [erreur, setErreur] = useState("");

  const charger = useCallback(async () => {
    setEtat("chargement");
    setErreur("");
    try {
      setDonnees(await getJson(`/events/${eventId}/dashboard`, apiKey));
      setEtat("pret");
    } catch (failure) {
      setErreur(failure.message);
      setEtat("erreur");
    }
  }, [apiKey, eventId]);

  useEffect(() => {
    charger();
  }, [charger]);

  if (etat === "chargement") {
    return (
      <main className="page">
        <Etat texte="Chargement du tableau de bord…" />
      </main>
    );
  }

  if (etat === "erreur") {
    return (
      <main className="page">
        <h1>Tableau de bord</h1>
        <p className="erreur" role="alert">
          {erreur}
        </p>
        <button type="button" onClick={charger}>
          Réessayer
        </button>
      </main>
    );
  }

  const { evenement, indicateurs, perimetre, evolution, videos, priorite, tranche_minutes } =
    donnees;
  const vide = perimetre.total === 0;
  const tranches = evolution.map((item) => ({
    etiquette: heureLongue(item.debut),
    positif: item.sentiment.positif,
    neutre: item.sentiment.neutre,
    negatif: item.sentiment.negatif,
  }));
  const comparaison = videos.map((video) => ({
    nom: video.titre ? video.titre.slice(0, 26) : video.video_id,
    positif: video.sentiment.positif,
    neutre: video.sentiment.neutre,
    negatif: video.sentiment.negatif,
  }));

  return (
    <main className="page">
      <section className="bandeau" aria-labelledby="titre-evenement">
        <div>
          <h1 id="titre-evenement">{evenement.nom}</h1>
          <p className="lede">
            {evenement.competition} · {evenement.date} · {evenement.videos} vidéo(s)
          </p>
        </div>
        <div className="bandeau-droite">
          <p className="actualise">Dernière actualisation : {depuis(donnees.actualise_le)}</p>
          <button type="button" onClick={charger}>
            Actualiser
          </button>
        </div>
      </section>

      {vide ? (
        <p className="vide">
          Aucun commentaire pour cet événement. Ajoute une vidéo puis lance l'import.
        </p>
      ) : null}

      <section className="indicateurs" aria-label="Indicateurs de l'événement">
        <Indicateur
          titre="Commentaires analysés"
          valeur={indicateurs.analyses}
          aide="Nombre de commentaires français ou anglais, non répétitifs, qui ont reçu un sentiment. Le total de l'événement est plus grand."
        />
        <Indicateur
          titre="Baromètre"
          valeur={
            indicateurs.barometre > 0
              ? `+${nombre(indicateurs.barometre)}`
              : nombre(indicateurs.barometre)
          }
          unite="pts"
          aide="Part de positif moins part de négatif, sur les commentaires analysés. 100 points veut dire tout positif, -100 tout négatif."
        />
        <Indicateur
          titre="Part de négatif"
          valeur={nombre(indicateurs.part_negatif)}
          unite="%"
          aide="Commentaires négatifs divisés par les commentaires analysés. Les répétitifs et les autres langues sont exclus."
        />
        <Indicateur
          titre="Bruit écarté"
          valeur={indicateurs.bruit}
          aide="Commentaires répétitifs, plus commentaires hors périmètre (autre langue que français ou anglais). Ils ne comptent pas dans les pourcentages."
        />
      </section>

      <section className="card" aria-labelledby="titre-evolution">
        <h2 id="titre-evolution">
          Évolution du sentiment par tranche de {tranche_minutes} minutes
        </h2>
        <p className="aide">
          Une tranche d'une heure : les commentaires du match s'étalent sur une journée,
          et chaque tranche garde au moins quelques commentaires.
        </p>
        {tranches.length === 0 ? (
          <p className="vide">Pas encore de tranche à afficher.</p>
        ) : (
          <figure>
            <ResponsiveContainer width="100%" height={280}>
              <BarChart data={tranches} margin={{ top: 8, right: 8, bottom: 8, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e5e5e5" />
                <XAxis dataKey="etiquette" fontSize={12} interval="preserveStartEnd" />
                <YAxis fontSize={12} allowDecimals={false} />
                <Tooltip
                  formatter={(valeur, nom) => [valeur, nom]}
                  labelFormatter={(etiquette) => `Tranche ${etiquette}`}
                />
                <Legend />
                <Bar
                  dataKey="negatif"
                  name="Négatif"
                  stackId="s"
                  fill={COULEURS.negatif}
                  isAnimationActive={false}
                />
                <Bar
                  dataKey="neutre"
                  name="Neutre"
                  stackId="s"
                  fill={COULEURS.neutre}
                  isAnimationActive={false}
                />
                <Bar
                  dataKey="positif"
                  name="Positif"
                  stackId="s"
                  fill={COULEURS.positif}
                  isAnimationActive={false}
                />
              </BarChart>
            </ResponsiveContainer>
            <figcaption className="aide">
              {tranches.length} tranches. Le point le plus haut pour le négatif est{" "}
              {tranches.reduce((a, b) => (b.negatif > a.negatif ? b : a)).etiquette}.
            </figcaption>
          </figure>
        )}
      </section>

      <section className="card" aria-labelledby="titre-videos">
        <h2 id="titre-videos">Comparaison des vidéos</h2>
        {videos.length === 0 ? (
          <p className="vide">Aucune vidéo sur cet événement.</p>
        ) : (
          <>
            <table className="tableau">
              <caption>Sentiment par vidéo, sur les commentaires analysés</caption>
              <thead>
                <tr>
                  <th scope="col">Vidéo</th>
                  <th scope="col">Type</th>
                  <th scope="col">Chaîne</th>
                  <th scope="col">Analysés</th>
                  <th scope="col">Positif</th>
                  <th scope="col">Neutre</th>
                  <th scope="col">Négatif</th>
                </tr>
              </thead>
              <tbody>
                {videos.map((video) => (
                  <tr key={video.video_id}>
                    <td>{video.titre || video.video_id}</td>
                    <td>{TYPES[video.source_type] || video.source_type}</td>
                    <td>{video.chaine || "non renseignée"}</td>
                    <td>{video.analyses}</td>
                    <td>{part(video.sentiment.positif, video.analyses)}</td>
                    <td>{part(video.sentiment.neutre, video.analyses)}</td>
                    <td>{part(video.sentiment.negatif, video.analyses)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <ResponsiveContainer width="100%" height={Math.max(160, 70 * videos.length)}>
              <BarChart
                data={comparaison}
                layout="vertical"
                margin={{ top: 8, right: 16, bottom: 8, left: 8 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#e5e5e5" />
                <XAxis type="number" fontSize={12} allowDecimals={false} />
                <YAxis type="category" dataKey="nom" width={190} fontSize={11} />
                <Tooltip />
                <Legend />
                <Bar
                  dataKey="negatif"
                  name="Négatif"
                  stackId="v"
                  fill={COULEURS.negatif}
                  isAnimationActive={false}
                />
                <Bar
                  dataKey="neutre"
                  name="Neutre"
                  stackId="v"
                  fill={COULEURS.neutre}
                  isAnimationActive={false}
                />
                <Bar
                  dataKey="positif"
                  name="Positif"
                  stackId="v"
                  fill={COULEURS.positif}
                  isAnimationActive={false}
                />
              </BarChart>
            </ResponsiveContainer>
          </>
        )}
      </section>

      <section className="card" aria-labelledby="titre-priorite">
        <h2 id="titre-priorite">5 commentaires négatifs à traiter en priorité</h2>
        <p className="aide">
          Triés par score : la confiance du modèle dans le négatif, de 0 à 100. À score
          égal, le plus récent passe devant. Aucun nom d'auteur n'est affiché.
        </p>
        {priorite.length === 0 ? (
          <p className="vide">Aucun commentaire négatif analysé pour cet événement.</p>
        ) : (
          <ol className="priorite">
            {priorite.map((commentaire) => (
              <li key={commentaire.id}>
                <p className="score">Score {commentaire.score}</p>
                <p className="texte">{commentaire.texte}</p>
                <p className="meta">
                  {heureLongue(commentaire.published_at)} · {commentaire.langue} · vidéo{" "}
                  {commentaire.video_id} ·{" "}
                  <a href={commentaire.lien} target="_blank" rel="noreferrer noopener">
                    Ouvrir sur YouTube
                  </a>
                </p>
              </li>
            ))}
          </ol>
        )}
      </section>
    </main>
  );
}
