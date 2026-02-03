import { useEffect, useMemo, useState } from "react";
import {
  EmailResponse,
  fetchContacts,
  fetchEmail,
  fetchNba,
  fetchSignals,
  Hcp,
  NbaResponse,
  SignalsResponse
} from "./api";

const actionLabels: Record<string, string> = {
  Email: "Send a tailored email",
  Call: "Place a consult call",
  Visit: "Schedule a field visit",
  Deprioritize: "Deprioritize this cycle"
};

const filters = ["All Signals", "In-Person Event", "Offsite Intent", "Webinar", "Competitor"];

function formatPct(value?: number) {
  if (value === undefined || value === null) return "-";
  return `${(value * 100).toFixed(1)}%`;
}

export default function App() {
  const [contacts, setContacts] = useState<Hcp[]>([]);
  const [selected, setSelected] = useState<Hcp | null>(null);
  const [nba, setNba] = useState<NbaResponse | null>(null);
  const [email, setEmail] = useState<EmailResponse | null>(null);
  const [signals, setSignals] = useState<SignalsResponse | null>(null);
  const [loadingNba, setLoadingNba] = useState(false);
  const [loadingEmail, setLoadingEmail] = useState(false);
  const [loadingSignals, setLoadingSignals] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  useEffect(() => {
    fetchContacts()
      .then((data) => {
        setContacts(data);
        setSelected(data[0] || null);
      })
      .catch(() => setError("Unable to load contacts"));
  }, []);

  useEffect(() => {
    if (!selected) return;
    setLoadingSignals(true);
    fetchSignals(selected.hcp_id)
      .then((data) => setSignals(data))
      .catch(() => setSignals(null))
      .finally(() => setLoadingSignals(false));
  }, [selected]);

  const filteredContacts = useMemo(() => {
    if (!query) return contacts;
    const q = query.toLowerCase();
    return contacts.filter((hcp) => hcp.name.toLowerCase().includes(q));
  }, [contacts, query]);

  const handleNba = async () => {
    if (!selected) return;
    setLoadingNba(true);
    setError(null);
    try {
      const response = await fetchNba(selected.hcp_id);
      setNba(response);
    } catch {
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
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">NBA</span>
          <span>Sales Cockpit</span>
        </div>
        <nav className="nav">
          <button className="nav-item active">Home</button>
          <button className="nav-item">My Contacts</button>
          <button className="nav-item">Signals</button>
          <button className="nav-item">Sequences</button>
          <button className="nav-item">Notes</button>
        </nav>
        <div className="sidebar-footer">
          <button className="nav-item">Settings</button>
          <button className="nav-item">Log out</button>
        </div>
      </aside>

      <div className="app">
        <header className="topbar">
          <div className="search">
            <span>⌘K</span>
            <input
              placeholder="Search or ask a question"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>
          <div className="top-actions">
            <button className="chip">Refresh in 4h</button>
            <div className="avatar">JR</div>
          </div>
        </header>

        <section className="hero">
          <div>
            <p className="eyebrow">Good morning</p>
            <h1>Here’s what to focus on</h1>
            <p className="subtitle">
              Prioritize high-intent HCPs, surface recent prescribing shifts, and draft outreach fast.
            </p>
          </div>
          <div className="hero-card">
            <p className="hero-label">Account Pulse</p>
            <div className="hero-metric">
              <span>{contacts.length}</span>
              <small>Recommended contacts</small>
            </div>
            <div className="hero-metric">
              <span>{contacts.filter((c) => c.segment === "Growth").length}</span>
              <small>Growth signals</small>
            </div>
          </div>
        </section>

        <section className="filters">
          {filters.map((filter) => (
            <span key={filter} className="pill">
              {filter}
            </span>
          ))}
        </section>

        <main className="grid">
          <section className="panel">
            <div className="panel-header">
              <h2>Recommended contacts</h2>
              <span className="muted">{filteredContacts.length} remaining</span>
            </div>
            <div className="table">
              {filteredContacts.map((hcp) => (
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
                  <div className="row-meta">
                    <span className="badge">{hcp.segment}</span>
                    <span className="muted">{hcp.lastInteraction}</span>
                  </div>
                </button>
              ))}
            </div>
          </section>

          <section className="panel detail">
            <div className="detail-header">
              <div>
                <h2>HCP detail</h2>
                <p className="muted">Live signals used by the agent</p>
              </div>
              <span className="status">Updated just now</span>
            </div>

            {selected ? (
              <div className="detail-grid">
                <div className="detail-card">
                  <h3>{selected.name}</h3>
                  <p>{selected.specialty}</p>
                  <p>{selected.institution}</p>
                  <p className="muted">{selected.hcp_id}</p>
                </div>

                <div className="detail-card signal">
                  <h3>Signals summary</h3>
                  {loadingSignals ? (
                    <p className="muted">Loading signals...</p>
                  ) : (
                    <ul className="signal-list">
                      <li>
                        <span>Segment</span>
                        <strong>{signals?.segment || selected.segment}</strong>
                      </li>
                      <li>
                        <span>Rx volume (3m)</span>
                        <strong>{signals?.trx_last_3m ?? "-"}</strong>
                      </li>
                      <li>
                        <span>Nrx volume (3m)</span>
                        <strong>{signals?.nrx_last_3m ?? "-"}</strong>
                      </li>
                      <li>
                        <span>Share (3m avg)</span>
                        <strong>{formatPct(signals?.avg_share_last_3m)}</strong>
                      </li>
                      <li>
                        <span>Growth (3m)</span>
                        <strong>{formatPct(signals?.trx_growth_pct)}</strong>
                      </li>
                    </ul>
                  )}
                </div>

                <div className="detail-card timeline">
                  <h3>Engagement + intent</h3>
                  {loadingSignals ? (
                    <p className="muted">Loading intent...</p>
                  ) : (
                    <div className="intent-grid">
                      <div>
                        <span>Emails sent</span>
                        <strong>{signals?.emails_last_3m ?? "-"}</strong>
                      </div>
                      <div>
                        <span>Calls made</span>
                        <strong>{signals?.calls_last_3m ?? "-"}</strong>
                      </div>
                      <div>
                        <span>Visits</span>
                        <strong>{signals?.visits_last_3m ?? "-"}</strong>
                      </div>
                      <div>
                        <span>Site visits</span>
                        <strong>{signals?.site_visits_last_3m ?? "-"}</strong>
                      </div>
                      <div>
                        <span>Content downloads</span>
                        <strong>{signals?.content_downloads_last_3m ?? "-"}</strong>
                      </div>
                      <div>
                        <span>Webinar signups</span>
                        <strong>{signals?.webinar_signups_last_3m ?? "-"}</strong>
                      </div>
                    </div>
                  )}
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
                  <div className="email-header">
                    <h3>Draft email</h3>
                    <span className="tag">1st draft</span>
                  </div>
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
    </div>
  );
}
