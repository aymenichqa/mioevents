import { useCallback, useEffect, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { getJson } from "../api.js";

const STYLE_BULLE = {
  background: "#fffdf9",
  border: "1px solid #e7ded2",
  borderRadius: 10,
  fontSize: 13,
  color: "#2b2335",
};
const NOMS_THEMES = {
  arbitrage: "Arbitrage",
  entraineur: "Entraîneur",
  joueurs: "Joueurs",
  tactique: "Tactique",
  diffusion: "Diffusion",
};

function nombre(valeur) {
  return Number(valeur).toLocaleString("fr-FR", { maximumFractionDigits: 1 });
}

function jourCourt(iso) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("fr-FR", {
    day: "2-digit",
    month: "2-digit",
  });
}

function signe(valeur) {
  return `${valeur > 0 ? "+" : ""}${nombre(valeur)}`;
}

function Evolution({ matchs }) {
  if (matchs.length < 2) {
    return (
      <p className="vide">
        Il faut au moins deux matchs analysés pour tracer une tendance.
      </p>
    );
  }
  const points = matchs.map((match) => ({
    etiquette: `${jourCourt(match.date)} ${match.nom}`,
    barometre: match.barometre,
    negatif: match.part_negatif,
  }));
  return (
    <figure>
      <ResponsiveContainer width="100%" height={280}>
        <LineChart data={points} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#ece4d9" vertical={false} />
          <XAxis dataKey="etiquette" fontSize={11} interval={0} tickFormatter={(e) => e.slice(0, 5)} />
          <YAxis fontSize={12} domain={[-100, 100]} />
          <ReferenceLine y={0} stroke="#cfc4b6" />
          <Tooltip
            contentStyle={STYLE_BULLE}
            formatter={(valeur, nom) => [nombre(valeur), nom]}
          />
          <Legend />
          <Line
            type="monotone"
            dataKey="barometre"
            name="Baromètre (positif − négatif)"
            stroke="#7b5ea7"
            strokeWidth={2.5}
            isAnimationActive={false}
          />
          <Line
            type="monotone"
            dataKey="negatif"
            name="Part de négatif (%)"
            stroke="#c0553f"
            strokeWidth={2}
            strokeDasharray="5 4"
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
      <figcaption className="aide">
        Un point par match, dans l'ordre des dates. Le baromètre va de −100 (tout négatif) à
        +100 (tout positif), sur les commentaires sûrs.
      </figcaption>
    </figure>
  );
}

function TableauNoms({ noms, matchs, minimum }) {
  if (noms.length === 0) {
    return (
      <p className="vide">
        Aucun nom n'atteint {minimum} commentaires sûrs dans un match.
      </p>
    );
  }
  return (
    <div className="defilement">
      <table className="tableau">
        <caption>
          Pour chaque match : commentaires négatifs sur commentaires sûrs qui citent le nom.
          « — » : le nom n'est pas cité.
        </caption>
        <thead>
          <tr>
            <th scope="col">Nom</th>
            {matchs.map((match) => (
              <th scope="col" key={match.id} title={match.nom}>
                {jourCourt(match.date)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {noms.map((nom) => (
            <tr key={nom.nom}>
              <th scope="row">
                {nom.nom} <span className="sous">{nom.type}</span>
              </th>
              {matchs.map((match) => {
                const cellule = nom.matchs[match.id];
                if (!cellule) return <td key={match.id}>—</td>;
                const part = cellule.commentaires
                  ? cellule.negatifs / cellule.commentaires
                  : 0;
                return (
                  <td key={match.id} className={part >= 0.5 ? "fort-negatif" : undefined}>
                    {cellule.negatifs} sur {cellule.commentaires}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function SaisonPage({ apiKey, onOpen }) {
  const [donnees, setDonnees] = useState(null);
  const [erreur, setErreur] = useState("");

  const charger = useCallback(async () => {
    setErreur("");
    try {
      setDonnees(await getJson("/saison", apiKey));
    } catch (failure) {
      setErreur(failure.message);
    }
  }, [apiKey]);

  useEffect(() => {
    charger();
  }, [charger]);

  if (erreur) {
    return (
      <main className="page">
        <h1>Saison</h1>
        <p className="erreur" role="alert">
          {erreur}
        </p>
        <button type="button" onClick={charger}>
          Réessayer
        </button>
      </main>
    );
  }
  if (!donnees) {
    return (
      <main className="page">
        <p className="etat">Chargement de la saison…</p>
      </main>
    );
  }

  const { matchs, noms, minimum } = donnees;
  return (
    <main className="page">
      <h1>Saison</h1>
      <p className="lede">
        Les matchs comparés entre eux : le ton général, le sujet qui fâche, et la réputation
        de chaque joueur d'un match à l'autre. Tout vient du gold : rien ne disparaît avec la
        purge des textes.
      </p>

      <section className="card" aria-labelledby="titre-tendance">
        <h2 id="titre-tendance">Tendance d'un match à l'autre</h2>
        <Evolution matchs={matchs} />
      </section>

      <section className="card" aria-labelledby="titre-matchs">
        <h2 id="titre-matchs">Les matchs</h2>
        {matchs.length === 0 ? (
          <p className="vide">Aucun match n'a encore de gold.</p>
        ) : (
          <div className="defilement">
            <table className="tableau">
              <thead>
                <tr>
                  <th scope="col">Match</th>
                  <th scope="col">Sûrs</th>
                  <th scope="col">Baromètre</th>
                  <th scope="col">Négatif</th>
                  <th scope="col" className="large">
                    Sujet qui fâche
                  </th>
                  <th scope="col">
                    <span className="visuellement-cache">Action</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {matchs.map((match) => (
                  <tr key={match.id}>
                    <td>
                      {match.nom}
                      <span className="sous">
                        {match.competition} · {jourCourt(match.date)}
                      </span>
                    </td>
                    <td>{match.surs}</td>
                    <td>{signe(match.barometre)}</td>
                    <td>{nombre(match.part_negatif)} %</td>
                    <td className="large">
                      {match.theme_negatif
                        ? `${NOMS_THEMES[match.theme_negatif.nom] || match.theme_negatif.nom} (${
                            match.theme_negatif.negatifs
                          } sur ${match.theme_negatif.sur})`
                        : "—"}
                    </td>
                    <td>
                      <button type="button" className="discret" onClick={() => onOpen(match.id)}>
                        Ouvrir
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card" aria-labelledby="titre-noms">
        <h2 id="titre-noms">Réputation des joueurs et des équipes</h2>
        <p className="aide">
          Un nom apparaît dès qu'il est cité dans {minimum} commentaires sûrs d'un match. Les
          noms suivis sur plusieurs matchs viennent en premier. En rouge : la moitié ou plus
          des citations sont négatives.
        </p>
        <TableauNoms noms={noms} matchs={matchs} minimum={minimum} />
      </section>
    </main>
  );
}
