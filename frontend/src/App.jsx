import { useState } from "react";

import { getJson } from "./api.js";
import embleme from "./assets/embleme-mioevents-96.webp";
import emblemeDouble from "./assets/embleme-mioevents-192.webp";
import logoPetit from "./assets/logo-mioevents-420.webp";
import logoGrand from "./assets/logo-mioevents-843.webp";
import AnnotationPage from "./pages/AnnotationPage.jsx";
import DashboardPage from "./pages/DashboardPage.jsx";
import EventsPage from "./pages/EventsPage.jsx";
import LaboratoirePage from "./pages/LaboratoirePage.jsx";
import SaisonPage from "./pages/SaisonPage.jsx";

function KeyScreen({ onEnter }) {
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await getJson("/events", value.trim());
      onEnter(value.trim());
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="key-screen">
      <h1 className="logo-accueil">
        <img
          src={logoGrand}
          srcSet={`${logoPetit} 420w, ${logoGrand} 843w`}
          sizes="(max-width: 40rem) 16rem, 21rem"
          width="843"
          height="643"
          alt="Mioevents"
        />
      </h1>
      <p className="lede">
        Le pouls des supporters, commentaire par commentaire. Saisis la clé d'accès
        pour ouvrir l'interface.
      </p>
      <form onSubmit={submit} className="card key-form">
        <label htmlFor="cle">Clé d'accès</label>
        <input
          id="cle"
          type="password"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          autoComplete="off"
          required
        />
        <p className="aide">La clé reste en mémoire de l'onglet. Elle n'est écrite nulle part.</p>
        <button type="submit" disabled={busy || !value.trim()}>
          {busy ? "Vérification…" : "Ouvrir"}
        </button>
        {error ? (
          <p className="erreur" role="alert">
            {error}
          </p>
        ) : null}
      </form>
    </main>
  );
}

export default function App() {
  const [apiKey, setApiKey] = useState("");
  const [view, setView] = useState({ name: "events" });

  if (!apiKey) {
    return <KeyScreen onEnter={setApiKey} />;
  }

  return (
    <div className="app">
      <header className="entete">
        <button
          type="button"
          className="lien-titre"
          onClick={() => setView({ name: "events" })}
        >
          <img
            src={embleme}
            srcSet={`${embleme} 1x, ${emblemeDouble} 2x`}
            alt=""
            width="96"
            height="96"
          />
          <span>Mioevents</span>
        </button>
        <div className="entete-actions">
          <nav className="navigation" aria-label="Pages">
            <button
              type="button"
              className="discret"
              aria-current={["events", "dashboard"].includes(view.name) ? "page" : undefined}
              onClick={() => setView({ name: "events" })}
            >
              Événements
            </button>
            <button
              type="button"
              className="discret"
              aria-current={view.name === "saison" ? "page" : undefined}
              onClick={() => setView({ name: "saison" })}
            >
              Saison
            </button>
            <button
              type="button"
              className="discret"
              aria-current={view.name === "laboratoire" ? "page" : undefined}
              onClick={() => setView({ name: "laboratoire" })}
            >
              Laboratoire
            </button>
            <button
              type="button"
              className="discret"
              aria-current={view.name === "annotation" ? "page" : undefined}
              onClick={() => setView({ name: "annotation" })}
            >
              Annoter
            </button>
          </nav>
          <button type="button" className="discret" onClick={() => setApiKey("")}>
            Changer de clé
          </button>
        </div>
      </header>
      {view.name === "events" ? (
        <EventsPage apiKey={apiKey} onOpen={(id) => setView({ name: "dashboard", id })} />
      ) : null}
      {view.name === "dashboard" ? <DashboardPage apiKey={apiKey} eventId={view.id} /> : null}
      {view.name === "saison" ? (
        <SaisonPage apiKey={apiKey} onOpen={(id) => setView({ name: "dashboard", id })} />
      ) : null}
      {view.name === "laboratoire" ? <LaboratoirePage apiKey={apiKey} /> : null}
      {view.name === "annotation" ? <AnnotationPage apiKey={apiKey} /> : null}
    </div>
  );
}
