import { useState } from "react";

import { postJson } from "../api.js";

const LANGUES = { fr: "Français", en: "Anglais", ar: "Arabe", autre: "Autre langue" };
const TONS = { positif: "Positif", neutre: "Neutre", negatif: "Négatif" };
const CLASSES = {
  positif: "Positif, sûr",
  neutre: "Neutre, sûr",
  negatif: "Négatif, sûr",
  incertain: "Incertain : sous le seuil de confiance, hors baromètre",
  hors_perimetre: "Hors périmètre : la langue n'est pas analysée",
};
const NOMS_THEMES = {
  arbitrage: "Arbitrage",
  entraineur: "Entraîneur",
  joueurs: "Joueurs",
  tactique: "Tactique",
  diffusion: "Diffusion",
  autre: "Autre",
};
const EXEMPLES = [
  "Quelle perf de malade, il a tout cassé",
  "This guy is sick, he destroyed them tonight",
  "The referee killed the game, that penalty was a joke",
  "أداء رائع من فينيسيوس الليلة",
];

function decimal(valeur) {
  return Number(valeur).toLocaleString("fr-FR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function pourcent(valeur) {
  return `${Math.round(valeur * 100)} %`;
}

function Barre({ libelle, valeur, choisie, classe }) {
  return (
    <div className={`barre${choisie ? " choisie" : ""}`}>
      <span className="barre-libelle">{libelle}</span>
      <span className="barre-piste" aria-hidden="true">
        <span className={`barre-remplie ${classe || ""}`} style={{ width: `${Math.min(1, Math.max(0, valeur)) * 100}%` }} />
      </span>
      <span className="barre-valeur">{decimal(valeur)}</span>
    </div>
  );
}

export default function LaboratoirePage({ apiKey }) {
  const [texte, setTexte] = useState("");
  const [resultat, setResultat] = useState(null);
  const [erreur, setErreur] = useState("");
  const [occupe, setOccupe] = useState(false);

  async function analyser(event) {
    event.preventDefault();
    setErreur("");
    setOccupe(true);
    try {
      setResultat(await postJson("/lab", apiKey, { texte }));
    } catch (failure) {
      setErreur(failure.message);
    } finally {
      setOccupe(false);
    }
  }

  return (
    <main className="page">
      <h1>Laboratoire</h1>
      <p className="lede">
        Tape un commentaire et regarde ce que fait le pipeline, étape par étape. Rien n'est
        enregistré : le texte est oublié après la réponse.
      </p>

      <form className="card laboratoire" onSubmit={analyser}>
        <label htmlFor="texte-lab">Commentaire</label>
        <textarea
          id="texte-lab"
          dir="auto"
          rows={3}
          maxLength={1000}
          value={texte}
          onChange={(event) => setTexte(event.target.value)}
          placeholder="Ex. : l'arbitre nous a volé le match"
        />
        <div className="actions">
          <button type="submit" disabled={occupe || !texte.trim()}>
            {occupe ? "Analyse…" : "Analyser"}
          </button>
          <span className="aide">Essayer :</span>
          {EXEMPLES.map((exemple) => (
            <button
              key={exemple}
              type="button"
              className="discret petit"
              dir="auto"
              onClick={() => setTexte(exemple)}
            >
              {exemple.length > 28 ? `${exemple.slice(0, 28)}…` : exemple}
            </button>
          ))}
        </div>
        {occupe ? (
          <p className="aide">Le premier appel charge les modèles : il peut prendre une minute.</p>
        ) : null}
        {erreur ? (
          <p className="erreur" role="alert">
            {erreur}
          </p>
        ) : null}
      </form>

      {resultat ? (
        <ol className="etapes">
          <li className="card">
            <h2>1. Nettoyage</h2>
            <blockquote className="texte-annote" dir="auto">
              {resultat.texte}
            </blockquote>
            <p className="aide">Liens et espaces en trop retirés, emojis gardés.</p>
          </li>
          <li className="card">
            <h2>2. Langue</h2>
            <p className="phrase">{LANGUES[resultat.langue] || resultat.langue}</p>
            <p className="aide">
              Détection par règles (mots courants, alphabet arabe, arabizi). Seuls le
              français, l'anglais et l'arabe sont analysés.
            </p>
          </li>
          {resultat.ton ? (
            <li className="card">
              <h2>3. Ton</h2>
              {Object.entries(resultat.ton.scores).map(([ton, score]) => (
                <Barre
                  key={ton}
                  libelle={TONS[ton]}
                  valeur={score}
                  choisie={ton === resultat.ton.choisi}
                  classe={ton}
                />
              ))}
              <p className="phrase">
                Résultat : <strong>{CLASSES[resultat.classe]}</strong>
              </p>
              <p className="aide">
                Modèle {resultat.modele_ton.split("/").pop()}. Seuil de confiance{" "}
                {pourcent(resultat.seuil_confiance)} : en dessous, le commentaire compte dans
                les analysés mais pas dans le baromètre.
              </p>
            </li>
          ) : (
            <li className="card">
              <h2>3. Ton</h2>
              <p className="phrase">{CLASSES[resultat.classe]}</p>
            </li>
          )}
          {resultat.themes ? (
            <li className="card">
              <h2>4. Thème</h2>
              {Object.entries(resultat.themes.similarites)
                .sort((a, b) => b[1] - a[1])
                .map(([theme, score]) => (
                  <Barre
                    key={theme}
                    libelle={NOMS_THEMES[theme] || theme}
                    valeur={score}
                    choisie={theme === resultat.themes.choisi}
                  />
                ))}
              <p className="phrase">
                Thème retenu : <strong>{NOMS_THEMES[resultat.themes.choisi]}</strong>
              </p>
              <p className="aide">
                Similarité avec la description de chaque thème (modèle{" "}
                {resultat.themes.modele.split("/").pop()}). Sous {decimal(resultat.themes.seuil)}, le
                commentaire reste dans « Autre ».
              </p>
            </li>
          ) : null}
          <li className="card">
            <h2>{resultat.themes ? "5" : "4"}. Termes comptés</h2>
            {resultat.termes.length ? (
              <p className="pastilles">
                {resultat.termes.map((terme) => (
                  <span key={terme} className="pastille" dir="auto">
                    {terme}
                  </span>
                ))}
              </p>
            ) : (
              <p className="vide">Aucun terme utile : que des mots vides.</p>
            )}
            <p className="aide">
              Mots utiles et couples de mots voisins, mots vides retirés : ce que compterait
              le panneau « Ce dont parlent les supporters ».
            </p>
          </li>
        </ol>
      ) : null}
    </main>
  );
}
