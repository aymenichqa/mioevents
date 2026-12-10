import { useState } from "react";

import { getJson } from "./api.js";
import DashboardPage from "./pages/DashboardPage.jsx";
import EventsPage from "./pages/EventsPage.jsx";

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
      <h1>Mioevents</h1>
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
          Mioevents
        </button>
        <div className="entete-actions">
          {view.name === "dashboard" ? (
            <button type="button" className="discret" onClick={() => setView({ name: "events" })}>
              ← Événements
            </button>
          ) : null}
          <button type="button" className="discret" onClick={() => setApiKey("")}>
            Changer de clé
          </button>
        </div>
      </header>
      {view.name === "events" ? (
        <EventsPage apiKey={apiKey} onOpen={(id) => setView({ name: "dashboard", id })} />
      ) : (
        <DashboardPage apiKey={apiKey} eventId={view.id} />
      )}
    </div>
  );
}
