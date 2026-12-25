import { useCallback, useEffect, useState } from "react";

import { getJson, postJson } from "../api.js";
import { LANGUES, TONS } from "../libelles.js";

const TOUCHES = [
  ["positif", TONS.positif, "1"],
  ["neutre", TONS.neutre, "2"],
  ["negatif", TONS.negatif, "3"],
];

const CHOIX_LANGUE = [["", "Toutes, la moins annotée d'abord"], ...Object.entries(LANGUES)];

function Bilan({ bilan }) {
  if (!bilan) {
    return null;
  }
  const lignes = ["fr", "en", "ar"].map((langue) => {
    const tons = bilan.retenus[langue];
    return { langue, ...tons, total: tons.positif + tons.neutre + tons.negatif };
  });
  return (
    <section className="card" aria-labelledby="titre-bilan">
      <h2 id="titre-bilan">Où en est l'annotation</h2>
      <dl className="bilan">
        <div>
          <dt>Annotateur 1</dt>
          <dd>{bilan.annotateurs["1"]}</dd>
        </div>
        <div>
          <dt>Annotateur 2</dt>
          <dd>{bilan.annotateurs["2"]}</dd>
        </div>
        <div>
          <dt>Lus par les deux</dt>
          <dd>{bilan.doubles}</dd>
        </div>
        <div>
          <dt>Accord</dt>
          <dd>
            {bilan.doubles ? `${bilan.accord} %` : "—"}
            {bilan.kappa !== null ? <small> · kappa {bilan.kappa}</small> : null}
          </dd>
        </div>
      </dl>
      <table className="tableau">
        <caption>Jeu d'entraînement retenu : les deux annotateurs donnent le même ton</caption>
        <thead>
          <tr>
            <th scope="col">Langue</th>
            <th scope="col">Positif</th>
            <th scope="col">Neutre</th>
            <th scope="col">Négatif</th>
            <th scope="col">Total</th>
          </tr>
        </thead>
        <tbody>
          {lignes.map((ligne) => (
            <tr key={ligne.langue}>
              <td>{ligne.langue}</td>
              <td>{ligne.positif}</td>
              <td>{ligne.neutre}</td>
              <td>{ligne.negatif}</td>
              <td>
                <strong>{ligne.total}</strong>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="aide">
        Les {bilan.exclus_test} commentaires du jeu de test ne sont jamais proposés.
        Les annotations partent avec les textes au bout de 30 jours : l'entraînement
        doit se faire avant.
      </p>
    </section>
  );
}

function Modeles({ modeles }) {
  if (!modeles) {
    return null;
  }
  return (
    <section className="card" aria-labelledby="titre-modeles">
      <h2 id="titre-modeles">Modèle de ton</h2>
      <p>
        Modèle actif : <strong>{modeles.actif.split("/").pop()}</strong> · seuil de confiance{" "}
        {Math.round(modeles.seuil * 100)} %
      </p>
      {modeles.registre.length === 0 ? (
        <p className="vide">
          Aucun modèle entraîné pour l'instant. Il faut au moins 300 commentaires retenus,
          puis la commande python -m app.modele.entrainer --version mio-v1.
        </p>
      ) : (
        <table className="tableau">
          <caption>Modèles entraînés, comparés au modèle actif sur le jeu de test</caption>
          <thead>
            <tr>
              <th scope="col">Version</th>
              <th scope="col">Macro-F1</th>
              <th scope="col">Fautes graves</th>
              <th scope="col">Décision</th>
            </tr>
          </thead>
          <tbody>
            {modeles.registre.map((item) => (
              <tr key={item.version}>
                <td>{item.version}</td>
                <td>
                  {item.test_v1.candidat.macro_f1} (actif {item.test_v1.actuel.macro_f1})
                </td>
                <td>
                  {item.test_v1.candidat.fautes_graves} % (actif{" "}
                  {item.test_v1.actuel.fautes_graves} %)
                </td>
                <td>{item.decision.accepte ? "accepté" : item.decision.raisons.join(" ; ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

export default function AnnotationPage({ apiKey }) {
  const [annotateur, setAnnotateur] = useState("1");
  const [langue, setLangue] = useState("");
  const [commentaire, setCommentaire] = useState(null);
  const [bilan, setBilan] = useState(null);
  const [ironie, setIronie] = useState(false);
  const [doute, setDoute] = useState(false);
  const [passes, setPasses] = useState([]);
  const [precedent, setPrecedent] = useState(null);
  const [etat, setEtat] = useState("chargement");
  const [erreur, setErreur] = useState("");
  const [modeles, setModeles] = useState(null);

  useEffect(() => {
    getJson("/modeles", apiKey)
      .then(setModeles)
      .catch(() => setModeles(null));
  }, [apiKey]);

  const charger = useCallback(
    async (exclus) => {
      setEtat("chargement");
      setErreur("");
      try {
        const params = new URLSearchParams({ annotateur });
        if (langue) params.set("langue", langue);
        if (exclus.length) params.set("exclure", exclus.join(","));
        const reponse = await getJson(`/annotation/suivant?${params}`, apiKey);
        setCommentaire(reponse.commentaire);
        setBilan(reponse.bilan);
        setIronie(false);
        setDoute(false);
        setEtat("pret");
      } catch (failure) {
        setErreur(failure.message);
        setEtat("erreur");
      }
    },
    [annotateur, langue, apiKey]
  );

  useEffect(() => {
    setPasses([]);
    setPrecedent(null);
    charger([]);
  }, [charger]);

  const repondre = useCallback(
    async (ton) => {
      if (!commentaire || etat !== "pret") {
        return;
      }
      setEtat("envoi");
      try {
        setBilan(
          await postJson("/annotation", apiKey, {
            comment_id: commentaire.id,
            annotateur,
            ton,
            ironie,
            doute,
          })
        );
        setPrecedent({ ...commentaire, ton });
        await charger(passes);
      } catch (failure) {
        setErreur(failure.message);
        setEtat("pret");
      }
    },
    [commentaire, etat, apiKey, annotateur, ironie, doute, charger, passes]
  );

  function passer() {
    const exclus = [...passes, commentaire.id];
    setPasses(exclus);
    charger(exclus);
  }

  function corriger() {
    setCommentaire(precedent);
    setPrecedent(null);
    setIronie(false);
    setDoute(false);
  }

  useEffect(() => {
    function touche(event) {
      if (event.target.closest("input, select, textarea")) {
        return;
      }
      const ton = TOUCHES.find(([, , raccourci]) => raccourci === event.key);
      if (ton) {
        repondre(ton[0]);
      } else if (event.key === "i") {
        setIronie((valeur) => !valeur);
      } else if (event.key === "d") {
        setDoute((valeur) => !valeur);
      }
    }
    window.addEventListener("keydown", touche);
    return () => window.removeEventListener("keydown", touche);
  }, [repondre]);

  return (
    <main className="page">
      <h1>Annoter le ton</h1>
      <p className="lede">
        Lis chaque commentaire et donne le ton que tu y lis. Le ton du modèle n'est pas
        affiché, pour ne pas t'influencer. Raccourcis : 1, 2, 3 pour le ton, i pour
        l'ironie, d pour un doute.
      </p>

      <section className="card ligne" aria-label="Réglages">
        <label>
          Je suis
          <select value={annotateur} onChange={(event) => setAnnotateur(event.target.value)}>
            <option value="1">Annotateur 1</option>
            <option value="2">Annotateur 2</option>
          </select>
        </label>
        <label>
          Langue
          <select value={langue} onChange={(event) => setLangue(event.target.value)}>
            {CHOIX_LANGUE.map(([valeur, texte]) => (
              <option key={valeur} value={valeur}>
                {texte}
              </option>
            ))}
          </select>
        </label>
      </section>

      {erreur ? (
        <p className="erreur" role="alert">
          {erreur}
        </p>
      ) : null}

      <section className="card annotation" aria-live="polite">
        {etat === "chargement" ? <p className="etat">Chargement…</p> : null}
        {etat !== "chargement" && !commentaire ? (
          <p className="vide">Plus aucun commentaire à annoter avec ces réglages. Merci !</p>
        ) : null}
        {etat !== "chargement" && commentaire ? (
          <>
            <p className="meta">
              {commentaire.langue} · {commentaire.evenement}
              {commentaire.restants ? ` · encore ${commentaire.restants} dans cette langue` : ""}
              {commentaire.ton ? ` · ta réponse : ${commentaire.ton}` : ""}
            </p>
            <blockquote className="texte-annote" dir="auto" lang={commentaire.langue}>
              {commentaire.texte}
            </blockquote>
            <div className="tons">
              {TOUCHES.map(([valeur, texte, raccourci]) => (
                <button
                  key={valeur}
                  type="button"
                  className={`ton ton-${valeur}`}
                  onClick={() => repondre(valeur)}
                  disabled={etat !== "pret"}
                >
                  {texte} <kbd>{raccourci}</kbd>
                </button>
              ))}
            </div>
            <div className="actions">
              <label className="case">
                <input
                  type="checkbox"
                  checked={ironie}
                  onChange={(event) => setIronie(event.target.checked)}
                />
                Ironie <kbd>i</kbd>
              </label>
              <label className="case">
                <input
                  type="checkbox"
                  checked={doute}
                  onChange={(event) => setDoute(event.target.checked)}
                />
                Doute <kbd>d</kbd>
              </label>
              <button type="button" className="discret" onClick={passer} disabled={etat !== "pret"}>
                Passer
              </button>
              {precedent ? (
                <button type="button" className="discret" onClick={corriger}>
                  Corriger le précédent
                </button>
              ) : null}
            </div>
          </>
        ) : null}
      </section>

      <Bilan bilan={bilan} />
      <Modeles modeles={modeles} />
    </main>
  );
}
