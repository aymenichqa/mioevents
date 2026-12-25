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

const COULEURS = {
  positif: "#4f8a6b",
  neutre: "#a99f96",
  negatif: "#c0553f",
  incertain: "#dcd3c8",
};
const STYLE_BULLE = {
  background: "#fffdf9",
  border: "1px solid #e7ded2",
  borderRadius: 10,
  fontSize: 13,
  color: "#2b2335",
};
const TYPES = {
  resume: "Résumé",
  reactions: "Réactions",
  conference: "Conférence",
  rediffusion: "Rediffusion",
  autre: "Autre",
};
const FUSEAU_DEFAUT = "Europe/Paris";

function depuis(iso) {
  if (!iso) return "date inconnue";
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (minutes < 1) return "à l'instant";
  if (minutes < 60) return `il y a ${minutes} min`;
  const heures = Math.round(minutes / 60);
  if (heures < 48) return `il y a ${heures} h`;
  return `il y a ${Math.round(heures / 24)} jours`;
}

function heureCourte(iso, fuseau) {
  return new Date(iso).toLocaleTimeString("fr-FR", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: fuseau,
  });
}

function heureLongue(iso, fuseau) {
  const date = new Date(iso);
  const jour = date.toLocaleDateString("fr-FR", {
    day: "2-digit",
    month: "2-digit",
    timeZone: fuseau,
  });
  return `${jour} ${heureCourte(iso, fuseau)}`;
}

function nomFuseau(fuseau) {
  return fuseau === "Europe/Paris" ? "heure de Paris" : `fuseau ${fuseau}`;
}

const NOMS_THEMES = {
  arbitrage: "l'arbitrage",
  entraineur: "l'entraîneur",
  joueurs: "les joueurs",
  tactique: "la tactique",
  diffusion: "la diffusion",
};

function PicNegatif({ pic, fuseau }) {
  if (!pic) return null;
  const { regle, tranche } = pic;
  if (!tranche) {
    return (
      <section className="card pic" aria-labelledby="titre-pic">
        <h2 id="titre-pic">Moment le plus négatif</h2>
        <p className="vide">
          Aucune tranche n'a {regle.minimum} commentaires sûrs : le volume est trop faible
          pour juger un pic.
        </p>
      </section>
    );
  }
  const fin = new Date(new Date(tranche.debut).getTime() + tranche.minutes * 60000);
  const mots = tranche.termes.map((terme) => terme.nom);
  return (
    <section
      className={`card pic${tranche.alerte ? " alerte" : ""}`}
      aria-labelledby="titre-pic"
    >
      <h2 id="titre-pic">
        {tranche.alerte ? "Alerte : le négatif monte" : "Moment le plus négatif"}
      </h2>
      <p className="phrase">
        Le {heureLongue(tranche.debut, fuseau).split(" ")[0]}, de{" "}
        {heureCourte(tranche.debut, fuseau)} à {heureCourte(fin.toISOString(), fuseau)} (
        {nomFuseau(fuseau)}), <strong>{nombre(tranche.part_negatif)} %</strong> des{" "}
        {tranche.surs} commentaires sûrs sont négatifs
        {tranche.theme
          ? `. Sujet principal : ${NOMS_THEMES[tranche.theme.nom] || tranche.theme.nom} (${
              tranche.theme.negatifs
            } négatifs sur ${tranche.theme.sur})`
          : ""}
        .
      </p>
      <dl className="pic-details">
        {mots.length ? (
          <div>
            <dt>Mots du négatif</dt>
            <dd>
              {tranche.termes.map((terme) => (
                <span key={terme.nom} className="pastille">
                  {terme.nom} <small>{terme.negatifs}</small>
                </span>
              ))}
            </dd>
          </div>
        ) : null}
        {tranche.noms.length ? (
          <div>
            <dt>Noms visés</dt>
            <dd>
              {tranche.noms.map((nom) => (
                <span key={nom.nom} className="pastille">
                  {nom.nom} <small>{nom.negatifs} sur {nom.commentaires}</small>
                </span>
              ))}
            </dd>
          </div>
        ) : null}
        {tranche.video ? (
          <div>
            <dt>Vidéo la plus touchée</dt>
            <dd>
              {tranche.video.titre} ({tranche.video.negatifs} négatifs)
            </dd>
          </div>
        ) : null}
      </dl>
      <p className="aide">
        Règle : alerte au-delà de {nombre(regle.part)} % de négatif sur au moins{" "}
        {regle.minimum} commentaires sûrs dans la tranche. Calculé depuis le gold : reste
        disponible après la purge des textes.
      </p>
    </section>
  );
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

const ENTONNOIR = [
  ["collectes", "Collectés", "Tous les commentaires importés de l'événement, avant tout filtre."],
  ["hors_langue", "Hors langue", "Commentaires ni français, ni anglais, ni arabes. Ils sont comptés ici, puis écartés de l'analyse."],
  ["repetitifs", "Répétitifs", "Texte normalisé présent au moins 5 fois dans une même vidéo. Ils ne reçoivent pas de ton."],
  ["analyses", "Analysés", "Commentaires français, anglais ou arabes, non répétitifs, qui ont reçu un ton. Ce nombre comprend les incertains."],
  ["surs", "Sûrs", "Analysés dont le score atteint le seuil de confiance. C'est la base du baromètre et des pourcentages."],
  ["incertains", "Incertains", "Analysés dont le score reste sous le seuil de confiance. Ils sont comptés à part."],
];

function Entonnoir({ perimetre }) {
  const total = perimetre.total;
  const valeurs = {
    collectes: perimetre.total,
    hors_langue: perimetre.hors_perimetre,
    repetitifs: perimetre.repetitifs,
    analyses: perimetre.analyses,
    surs: perimetre.surs,
    incertains: perimetre.incertains,
  };
  const sansTon = perimetre.sentiment.non_analyse ?? 0;
  return (
    <section className="card" aria-labelledby="titre-entonnoir">
      <h2 id="titre-entonnoir">Du brut à l'analysé</h2>
      <p className="aide">
        Chaque barre se lit par rapport aux commentaires collectés. Les deux
        premiers filtres écartent des commentaires ; les suivants disent ce qui
        reste et ce que le modèle sait traiter.
      </p>
      <div className="entonnoir">
        {ENTONNOIR.map(([cle, titre, aide]) => {
          const valeur = valeurs[cle];
          const largeur = total ? Math.round((100 * valeur) / total) : 0;
          const ecarte = cle === "hors_langue" || cle === "repetitifs";
          const id = `entonnoir-${cle}`;
          return (
            <div className="entonnoir-ligne" key={cle}>
              <div className="entonnoir-tete">
                <span className="entonnoir-nom">{titre}</span>
                <button
                  type="button"
                  className="info"
                  aria-label={`Calcul de ${titre}`}
                  aria-describedby={id}
                >
                  ?
                </button>
              </div>
              <div className="entonnoir-barre" aria-hidden="true">
                <span
                  className={ecarte ? "entonnoir-part ecartee" : "entonnoir-part"}
                  style={{ width: `${largeur}%` }}
                />
              </div>
              <p className="entonnoir-valeur">
                {nombre(valeur)} <span className="unite">{total ? part(valeur, total) : "0 %"}</span>
              </p>
              <p className="bulle" id={id} role="tooltip">
                {aide}
              </p>
            </div>
          );
        })}
      </div>
      {sansTon > 0 ? (
        <p className="aide">
          {sansTon} commentaire(s) français, anglais ou arabe(s) n'ont pas encore de ton :
          analysés = sûrs + incertains + ces commentaires sans ton.
        </p>
      ) : null}
    </section>
  );
}

function Etat({ texte }) {
  return (
    <p className="etat" role="status">
      {texte}
    </p>
  );
}

function TableauTermes({ titre, termes }) {
  if (termes.length === 0) {
    return (
      <div>
        <h3>{titre}</h3>
        <p className="vide">Pas assez de commentaires pour dégager des termes.</p>
      </div>
    );
  }
  return (
    <div>
      <h3>{titre}</h3>
      <table className="tableau">
        <thead>
          <tr>
            <th scope="col">Terme</th>
            <th scope="col">Commentaires</th>
            <th scope="col">dont négatifs</th>
          </tr>
        </thead>
        <tbody>
          {termes.map((item) => (
            <tr key={item.terme}>
              <td>{item.terme}</td>
              <td>{item.commentaires}</td>
              <td>
                {item.negatifs} sur {item.commentaires}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TableauEntites({ entites }) {
  if (entites.liste.length === 0) {
    return (
      <p className="vide">
        {entites.renseigne
          ? `Aucun nom du dictionnaire n'est cité dans ${entites.minimum} commentaires.`
          : "Aucun dictionnaire d'entités pour cet événement."}
      </p>
    );
  }
  return (
    <table className="tableau">
      <thead>
        <tr>
          <th scope="col">Nom</th>
          <th scope="col">Type</th>
          <th scope="col">Commentaires</th>
          <th scope="col">dont négatifs</th>
        </tr>
      </thead>
      <tbody>
        {entites.liste.map((item) => (
          <tr key={item.nom}>
            <td>{item.nom}</td>
            <td>{item.type}</td>
            <td>{item.commentaires}</td>
            <td>
              {item.negatifs} sur {item.commentaires}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const CLES_THEMES = {
  arbitrage: "Arbitrage",
  entraineur: "Entraîneur",
  joueurs: "Joueurs",
  tactique: "Tactique",
  diffusion: "Diffusion",
  autre: "Autre",
};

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

  const {
    evenement,
    indicateurs,
    perimetre,
    evolution,
    videos,
    priorite,
    termes,
    entites,
    themes,
    tranche_minutes,
  } = donnees;
  const fuseau = donnees.fuseau || FUSEAU_DEFAUT;
  const seuil = Math.round((donnees.seuil_confiance ?? 0.55) * 100);
  const vide = perimetre.total === 0;
  const conservation = donnees.conservation;
  const textesPurges = !vide && conservation && conservation.textes_en_base === 0;
  const modele = donnees.calcul ? donnees.calcul.modele_ton.split("/").pop() : null;
  const tranches = evolution.map((item) => ({
    etiquette: heureLongue(item.debut, fuseau),
    positif: item.sentiment.positif,
    neutre: item.sentiment.neutre,
    negatif: item.sentiment.negatif,
    incertain: item.incertains,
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
          {modele && (
            <p className="actualise">
              Modèle {modele} · seuil {seuil} %
              {conservation.figees > 0 &&
                ` · ${conservation.figees} jour(s) de collecte conservés en chiffres seuls`}
            </p>
          )}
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
          aide="Commentaires français, anglais ou arabes, non répétitifs, qui ont reçu un ton. Ce nombre comprend les commentaires incertains. Le total de l'événement est plus grand."
        />
        <Indicateur
          titre="Incertains"
          valeur={indicateurs.incertains}
          aide={`Commentaires dont le modèle n'est pas sûr : score de confiance sous ${seuil} %. Ils sont comptés à part et ne donnent aucun point au baromètre ni à la part de négatif.`}
        />
        <Indicateur
          titre="Baromètre"
          valeur={
            indicateurs.barometre > 0
              ? `+${nombre(indicateurs.barometre)}`
              : nombre(indicateurs.barometre)
          }
          unite="pts"
          aide={`Part de positif moins part de négatif, sur les ${indicateurs.surs} commentaires sûrs. Les incertains sont exclus. 100 points veut dire tout positif, -100 tout négatif.`}
        />
        <Indicateur
          titre="Part de négatif"
          valeur={nombre(indicateurs.part_negatif)}
          unite="%"
          aide={`Commentaires négatifs divisés par les commentaires sûrs (${indicateurs.surs}). Les incertains, les répétitifs et les autres langues sont exclus.`}
        />
        <Indicateur
          titre="Bruit écarté"
          valeur={indicateurs.bruit}
          aide="Commentaires répétitifs, plus commentaires hors périmètre (autre langue que français, anglais ou arabe). Ils ne comptent pas dans les pourcentages."
        />
      </section>

      <Entonnoir perimetre={perimetre} />

      <section className="card" aria-labelledby="titre-evolution">
        <h2 id="titre-evolution">
          Évolution du ton des commentaires par tranche de {tranche_minutes} minutes
        </h2>
        <p className="aide">
          Une tranche d'une heure : les commentaires du match s'étalent sur une journée,
          et chaque tranche garde au moins quelques commentaires. Heures affichées en{" "}
          {nomFuseau(fuseau)}.
        </p>
        {tranches.length === 0 ? (
          <p className="vide">Pas encore de tranche à afficher.</p>
        ) : (
          <figure>
            <ResponsiveContainer width="100%" height={280}>
              <BarChart data={tranches} margin={{ top: 8, right: 8, bottom: 8, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#ece4d9" vertical={false} />
                <XAxis dataKey="etiquette" fontSize={12} interval="preserveStartEnd" />
                <YAxis fontSize={12} allowDecimals={false} />
                <Tooltip
                  contentStyle={STYLE_BULLE}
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
                <Bar
                  dataKey="incertain"
                  name="Incertain"
                  stackId="s"
                  fill={COULEURS.incertain}
                  isAnimationActive={false}
                />
              </BarChart>
            </ResponsiveContainer>
            <figcaption className="aide">
              {tranches.length} tranches, de {tranches[0].etiquette} à{" "}
              {tranches[tranches.length - 1].etiquette} ({nomFuseau(fuseau)}). Le premier
              commentaire arrive le{" "}
              {donnees.premier_commentaire
                ? heureLongue(donnees.premier_commentaire, fuseau)
                : "date inconnue"}
              . La tranche qui compte le plus de négatifs est{" "}
              {tranches.reduce((a, b) => (b.negatif > a.negatif ? b : a)).etiquette} ; celle où
              leur part est la plus forte est expliquée plus bas.
            </figcaption>
          </figure>
        )}
      </section>

      <PicNegatif pic={donnees.pic} fuseau={fuseau} />

      <section className="card" aria-labelledby="titre-termes">
        <div className="titre-aide">
          <h2 id="titre-termes">Ce dont parlent les supporters</h2>
          <button
            type="button"
            className="info"
            aria-label="Calcul des termes"
            aria-describedby="aide-termes"
          >
            ?
          </button>
          <p className="bulle" id="aide-termes" role="tooltip">
            Mots et expressions de deux mots voisins, sur les commentaires analysés,
            sûrs et non répétitifs. Les mots vides français, anglais et arabes sont retirés ; les
            accents et les noms propres sont gardés. Un terme n'apparaît qu'à partir de{" "}
            {termes.minimum} commentaires. « 4 sur 5 » veut dire : 4 des 5 commentaires
            qui contiennent le terme sont négatifs.
          </p>
        </div>
        <p className="aide">
          Un commentaire compte une fois pour un terme, même s'il le répète.
        </p>
        <div className="deux-colonnes">
          <TableauTermes titre="Les 15 termes les plus fréquents" termes={termes.frequents} />
          <TableauTermes
            titre="Termes les plus associés au négatif"
            termes={termes.negatifs}
          />
        </div>
      </section>

      <section className="card" aria-labelledby="titre-entites">
        <div className="titre-aide">
          <h2 id="titre-entites">Joueurs et équipes cités</h2>
          <button
            type="button"
            className="info"
            aria-label="Calcul des entités citées"
            aria-describedby="aide-entites"
          >
            ?
          </button>
          <p className="bulle" id="aide-entites" role="tooltip">
            Indicatif, un seul match : la liste vient d'un dictionnaire écrit à la main,
            fichier {entites.fichier}. Un nom n'apparaît qu'à partir de{" "}
            {entites.minimum} commentaires sûrs. « 4 sur 5 » veut dire : 4 des 5
            commentaires qui citent ce nom sont négatifs.
          </p>
        </div>
        <TableauEntites entites={entites} />
      </section>

      <section className="card" aria-labelledby="titre-themes">
        <div className="titre-aide">
          <h2 id="titre-themes">De quoi parle-t-on</h2>
          <button
            type="button"
            className="info"
            aria-label="Calcul des thèmes"
            aria-describedby="aide-themes"
          >
            ?
          </button>
          <p className="bulle" id="aide-themes" role="tooltip">
            Chaque commentaire est comparé à cinq descriptions écrites en français, en
            anglais et en arabe, avec le modèle {themes.modele} (licence {themes.licence}). Il prend
            le thème le plus proche, ou « autre » si la similarité reste sous{" "}
            {nombre(themes.seuil)}. Le ton par thème porte sur les commentaires sûrs.
          </p>
        </div>
        {!themes.calcule ? (
          <p className="vide">
            Thèmes non calculés pour cet événement. Lancer la commande{" "}
            <code>python -m app.services.themes --evenement {eventId}</code>.
          </p>
        ) : (
          <>
            <table className="tableau">
              <caption>
                Ton des commentaires sûrs par thème. La dernière ligne compte ce qui
                n'entre dans aucun thème.
              </caption>
              <thead>
                <tr>
                  <th scope="col">Thème</th>
                  <th scope="col">Commentaires</th>
                  <th scope="col">Positif</th>
                  <th scope="col">Neutre</th>
                  <th scope="col">Négatif</th>
                </tr>
              </thead>
              <tbody>
                {themes.themes.map((item) => (
                  <tr key={item.cle}>
                    <td>{CLES_THEMES[item.cle] || item.cle}</td>
                    <td>{item.commentaires}</td>
                    <td>{item.positif}</td>
                    <td>{item.neutre}</td>
                    <td>{item.negatif}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="aide">
              Part d'« autre » : {nombre(themes.part_autre)} % des commentaires sûrs.
              {themes.sans_theme > 0
                ? ` ${themes.sans_theme} commentaires sûrs n'ont pas encore de thème.`
                : ""}
            </p>
            <h3>Dix commentaires classés « autre », au hasard</h3>
            {themes.exemples_autre.length === 0 ? (
              <p className="vide">Aucun commentaire classé « autre ».</p>
            ) : (
              <ul className="exemples">
                {themes.exemples_autre.map((item) => (
                  <li key={item.id}>{item.texte}</li>
                ))}
              </ul>
            )}
          </>
        )}
      </section>

      <section className="card" aria-labelledby="titre-videos">
        <h2 id="titre-videos">Comparaison des vidéos</h2>
        {videos.length === 0 ? (
          <p className="vide">Aucune vidéo sur cet événement.</p>
        ) : (
          <>
            <table className="tableau">
              <caption>
                Ton des commentaires par vidéo. Les pourcentages portent sur les
                commentaires sûrs.
              </caption>
              <thead>
                <tr>
                  <th scope="col">Vidéo</th>
                  <th scope="col" className="large">
                    Type
                  </th>
                  <th scope="col" className="large">
                    Chaîne
                  </th>
                  <th scope="col" className="large">
                    Analysés
                  </th>
                  <th scope="col">Sûrs</th>
                  <th scope="col" className="large">
                    Incertains
                  </th>
                  <th scope="col">Positif</th>
                  <th scope="col">Neutre</th>
                  <th scope="col">Négatif</th>
                </tr>
              </thead>
              <tbody>
                {videos.map((video) => (
                  <tr key={video.video_id}>
                    <td>
                      {video.titre || video.video_id}
                      <span className="sous etroit">
                        {TYPES[video.source_type] || video.source_type} ·{" "}
                        {video.chaine || "chaîne non renseignée"} · {video.analyses} analysés,{" "}
                        {video.incertains} incertains
                      </span>
                    </td>
                    <td className="large">{TYPES[video.source_type] || video.source_type}</td>
                    <td className="large">{video.chaine || "non renseignée"}</td>
                    <td className="large">{video.analyses}</td>
                    <td>{video.surs}</td>
                    <td className="large">{video.incertains}</td>
                    <td>{part(video.sentiment.positif, video.surs)}</td>
                    <td>{part(video.sentiment.neutre, video.surs)}</td>
                    <td>{part(video.sentiment.negatif, video.surs)}</td>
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
                <CartesianGrid strokeDasharray="3 3" stroke="#ece4d9" horizontal={false} />
                <XAxis type="number" fontSize={12} allowDecimals={false} />
                <YAxis type="category" dataKey="nom" width={190} fontSize={11} />
                <Tooltip contentStyle={STYLE_BULLE} />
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
        <h2 id="titre-priorite">Commentaires négatifs les plus sûrs</h2>
        <p className="aide">
          Triés par confiance du modèle dans le négatif, de 0 à 100 : le plus sûr
          d'abord. Seuls les commentaires au-dessus du seuil de {seuil} % sont
          proposés. Ce n'est pas un ordre d'urgence. Aucun nom d'auteur n'est affiché.
        </p>
        {priorite.length === 0 ? (
          <p className="vide">
            {textesPurges
              ? `Les textes ont été supprimés après ${conservation.jours} jours. Les chiffres restent.`
              : "Aucun commentaire négatif sûr pour cet événement."}
          </p>
        ) : (
          <ol className="priorite">
            {priorite.map((commentaire) => (
              <li key={commentaire.id}>
                <p className="score">Confiance {commentaire.score} sur 100</p>
                <p className="texte">{commentaire.texte}</p>
                <p className="meta">
                  {heureLongue(commentaire.published_at, fuseau)} · {commentaire.langue} · vidéo{" "}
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
