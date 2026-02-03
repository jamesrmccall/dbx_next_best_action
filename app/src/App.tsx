import { useEffect, useState } from "react";
import { EmailResponse, fetchContacts, fetchEmail, fetchNba, Hcp, NbaResponse } from "./api";

const actionLabels: Record<string, string> = {
  Email: "Send an email",
  Call: "Place a call",
  Visit: "Schedule a visit",
  Deprioritize: "Deprioritize for now"
};

export default function App() {
  const [contacts, setContacts] = useState<Hcp[]>([]);
  const [selected, setSelected] = useState<Hcp | null>(null);
  const [nba, setNba] = useState<NbaResponse | null>(null);
  const [email, setEmail] = useState<EmailResponse | null>(null);
  const [loadingNba, setLoadingNba] = useState(false);
  const [loadingEmail, setLoadingEmail] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchContacts()
      .then((data) => {
        setContacts(data);
        setSelected(data[0] || null);
      })
      .catch(() => setError("Unable to load contacts"));
  }, []);

  const handleNba = async () => {
    if (!selected) return;
    setLoadingNba(true);
    setError(null);
    try {
      const response = await fetchNba(selected.hcp_id);
      setNba(response);
    } catch (err) {
      setError("NBA generation failed");
    } finally {
      setLoadingNba(false);
    }
  };

  const handleEmail = async () => {
    if (!selected) return;
    setLoadingEmail(true);
    setError(null);
    try {
      const response = await fetchEmail(selected.hcp_id, nba?.action);
      setEmail(response);
    } catch {
      setError("Email draft failed");
    } finally {
      setLoadingEmail(false);
    }
  };

  return (
    <div className="app">
      <header className="hero">
        <div>
          <p className="eyebrow">NBA Cockpit</p>
          <h1>Next Best Action for HCP Engagement</h1>
          <p className="subtitle">
            A Databricks-powered cockpit for Pharma reps. Use intent signals, prescribing trends, and
            interaction history to decide what to do next.
          </p>
        </div>
        <div className="hero-card">
          <p className="hero-label">Territory Snapshot</p>
          <div className="hero-metric">
            <span>{contacts.length}</span>
            <small>Active HCPs</small>
          </div>
          <div className="hero-metric">
            <span>{contacts.filter((c) => c.segment === "Growth").length}</span>
            <small>Growth Segment</small>
          </div>
        </div>
      </header>

      <main className="grid">
        <section className="panel">
          <h2>My Contacts</h2>
          <div className="table">
            {contacts.map((hcp) => (
              <button
                key={hcp.hcp_id}
                className={`row ${selected?.hcp_id === hcp.hcp_id ? "active" : ""}`}
                onClick={() => {
                  setSelected(hcp);
                  setNba(null);
                  setEmail(null);
                }}
              >
                <div>
                  <strong>{hcp.name}</strong>
                  <span>{hcp.specialty}</span>
                </div>
                <div>
                  <span className="badge">{hcp.segment}</span>
                  <span className="muted">{hcp.lastInteraction}</span>
                </div>
              </button>
            ))}
          </div>
        </section>

        <section className="panel detail">
          <h2>HCP Detail</h2>
          {selected ? (
            <div className="detail-grid">
              <div className="detail-card">
                <h3>{selected.name}</h3>
                <p>{selected.specialty}</p>
                <p>{selected.institution}</p>
                <p className="muted">{selected.hcp_id}</p>
              </div>
              <div className="detail-card">
                <h3>Signals</h3>
                <p className="muted">Segment: {selected.segment}</p>
                <p className="muted">Last interaction: {selected.lastInteraction}</p>
                <p className="muted">Intent score: {Math.floor(Math.random() * 30) + 60}</p>
              </div>
              <div className="detail-card actions">
                <h3>Next Best Action</h3>
                <p className="action-label">
                  {nba?.action ? actionLabels[nba.action] || nba.action : "Generate recommendation"}
                </p>
                <p className="muted">{nba?.rationale || ""}</p>
                <button className="primary" onClick={handleNba} disabled={loadingNba}>
                  {loadingNba ? "Generating..." : "Generate NBA"}
                </button>
              </div>
              <div className="detail-card email">
                <h3>Draft Email</h3>
                <div className="email-body">
                  {email ? (
                    <>
                      <p className="subject">{email.subject || "Draft"}</p>
                      <p>{email.greeting}</p>
                      <p>{email.body}</p>
                      <p>{email.cta}</p>
                      <p>{email.closing}</p>
                    </>
                  ) : (
                    <p className="muted">Generate a personalized email draft.</p>
                  )}
                </div>
                <button className="secondary" onClick={handleEmail} disabled={loadingEmail}>
                  {loadingEmail ? "Drafting..." : "Draft Email"}
                </button>
              </div>
            </div>
          ) : (
            <p className="muted">Select a contact to see details.</p>
          )}
          {error ? <p className="error">{error}</p> : null}
        </section>
      </main>
    </div>
  );
}
