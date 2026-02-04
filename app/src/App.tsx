import { useEffect, useMemo, useState } from "react";
import GenerationPanel from "./components/GenerationPanel";
import {
  EmailResponse,
  fetchContacts,
  fetchHealth,
  fetchSalesReps,
  fetchSignals,
  Hcp,
  HealthStatus,
  isHealthy,
  NbaResponse,
  RunEvent,
  SalesRep,
  SignalsResponse,
  streamGeneration
} from "./api";

const actionLabels: Record<string, string> = {
  Email: "Send a tailored email",
  Call: "Place a consult call",
  Visit: "Schedule a field visit",
  Deprioritize: "Deprioritize this cycle"
};

const filters = ["All Signals", "In-Person Event", "Offsite Intent", "Webinar", "Competitor"];
const DEFAULT_REP_ID = "REP-001";

function formatPct(value?: number) {
  if (value === undefined || value === null) return "-";
  return `${(value * 100).toFixed(1)}%`;
}

export default function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [contacts, setContacts] = useState<Hcp[]>([]);
  const [salesReps, setSalesReps] = useState<SalesRep[]>([]);
  const [selectedRepId, setSelectedRepId] = useState<string>(DEFAULT_REP_ID);
  const [selected, setSelected] = useState<Hcp | null>(null);
  const [nba, setNba] = useState<NbaResponse | null>(null);
  const [email, setEmail] = useState<EmailResponse | null>(null);
  const [signals, setSignals] = useState<SignalsResponse | null>(null);
  const [loadingSignals, setLoadingSignals] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  const [panelOpen, setPanelOpen] = useState(false);
  const [panelMode, setPanelMode] = useState<"nba" | "email">("nba");
  const [runStatus, setRunStatus] = useState<"idle" | "running" | "failed" | "completed">("idle");
  const [runEvents, setRunEvents] = useState<RunEvent[]>([]);
  const [assistantText, setAssistantText] = useState("");
  const [runError, setRunError] = useState<string | null>(null);
  const [finalOutputPayload, setFinalOutputPayload] = useState<Record<string, unknown> | null>(null);
  const [finalOutputRaw, setFinalOutputRaw] = useState<string | null>(null);

  const ready = isHealthy(health);

  useEffect(() => {
    const init = async () => {
      setHealthLoading(true);
      setError(null);
      try {
        const healthStatus = await fetchHealth();
        setHealth(healthStatus);
        if (!isHealthy(healthStatus)) {
          return;
        }
        const reps = await fetchSalesReps();
        setSalesReps(reps);
        const preferredRep = reps.find((rep) => rep.rep_id === DEFAULT_REP_ID)?.rep_id;
        setSelectedRepId(preferredRep || reps[0]?.rep_id || DEFAULT_REP_ID);
      } catch (err) {
        setError(errorMessage(err, "Unable to initialize cockpit"));
      } finally {
        setHealthLoading(false);
      }
    };
    void init();
  }, []);

  useEffect(() => {
    if (!ready || !selectedRepId) return;
    setError(null);
    fetchContacts(selectedRepId)
      .then((data) => {
        setContacts(data);
        setSelected((prev) => {
          if (!prev) return data[0] || null;
          return data.find((hcp) => hcp.hcp_id === prev.hcp_id) || data[0] || null;
        });
        setNba(null);
        setEmail(null);
        setFinalOutputPayload(null);
        setFinalOutputRaw(null);
      })
      .catch((err) => {
        setContacts([]);
        setSelected(null);
        setError(errorMessage(err, "Unable to load contacts for the selected sales rep"));
      });
  }, [ready, selectedRepId]);

  useEffect(() => {
    if (!selected || !selected.hcp_id || !ready) return;
    setLoadingSignals(true);
    fetchSignals(selected.hcp_id)
      .then((data) => setSignals(data))
      .catch((err) => {
        setSignals(null);
        setError(errorMessage(err, "Unable to load live signals"));
      })
      .finally(() => setLoadingSignals(false));
  }, [selected, ready]);

  const filteredContacts = useMemo(() => {
    if (!query) return contacts;
    const q = query.toLowerCase();
    return contacts.filter((hcp) => hcp.name.toLowerCase().includes(q));
  }, [contacts, query]);

  const handleGenerate = async (mode: "nba" | "email") => {
    if (!selected || !ready) return;

    setPanelMode(mode);
    setPanelOpen(true);
    setRunStatus("running");
    setRunEvents([]);
    setAssistantText("");
    setRunError(null);
    setFinalOutputPayload(null);
    setFinalOutputRaw(null);
    setError(null);

    try {
      await streamGeneration(
        {
          hcp_id: selected.hcp_id,
          mode,
          action_hint: mode === "email" ? nba?.action : undefined
        },
        {
          onEvent: (event) => {
            if (event.event !== "assistant_delta") {
              setRunEvents((prev) => [...prev, event]);
            }

            if (event.event === "assistant_delta") {
              const delta = String(event.data.delta || "");
              setAssistantText((prev) => prev + delta);
            }

            if (event.event === "final_output") {
              const finalData = event.data;
              const output = finalData.output || {};
              setFinalOutputPayload(output);
              setFinalOutputRaw(finalData.raw || null);
              if (finalData.mode === "email") {
                setEmail(output as EmailResponse);
              } else {
                setNba(output as NbaResponse);
              }
            }

            if (event.event === "run_failed") {
              setRunStatus("failed");
              setRunError(String(event.data.message || "Generation failed"));
            }

            if (event.event === "run_completed") {
              setRunStatus("completed");
            }
          }
        }
      );
    } catch (err) {
      setRunStatus("failed");
      setRunError(errorMessage(err, "Generation request failed"));
    }
  };

  const blockingMessage = !ready && health ? formatHealthMessage(health) : null;

  return (
    <div className="shell">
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
            <div className="rep-picker">
              <label htmlFor="rep-select">Rep</label>
              <select
                id="rep-select"
                value={selectedRepId}
                onChange={(event) => {
                  setSelectedRepId(event.target.value);
                  setSignals(null);
                }}
                disabled={!ready || salesReps.length === 0}
              >
                {salesReps.map((rep) => (
                  <option key={rep.rep_id} value={rep.rep_id}>
                    {rep.rep_name ? `${rep.rep_id} - ${rep.rep_name}` : rep.rep_id}
                  </option>
                ))}
                {salesReps.length === 0 ? <option value={selectedRepId}>{selectedRepId}</option> : null}
              </select>
            </div>
            <button className="chip">Refresh in 4h</button>
            <div className="avatar">JR</div>
          </div>
        </header>

        {healthLoading ? <p className="muted">Checking app health...</p> : null}
        {blockingMessage ? <div className="blocking-banner">{blockingMessage}</div> : null}
        {error ? <p className="error">{error}</p> : null}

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

        <section className={`workspace ${panelOpen ? "with-panel" : ""}`}>
          <main className="grid">
            <section className="panel">
              <div className="panel-header">
                <h2>Recommended contacts</h2>
                <span className="muted">{filteredContacts.length} remaining</span>
              </div>
              <div className="table">
                {filteredContacts.length === 0 ? (
                  <p className="muted">No contacts found for {selectedRepId}.</p>
                ) : (
                  filteredContacts.map((hcp) => (
                    <button
                      key={hcp.hcp_id}
                      className={`row ${selected?.hcp_id === hcp.hcp_id ? "active" : ""}`}
                      onClick={() => {
                        setSelected(hcp);
                        setSignals(null);
                        setNba(null);
                        setEmail(null);
                        setFinalOutputPayload(null);
                        setFinalOutputRaw(null);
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
                  ))
                )}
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
                    <p className="muted">{nba?.rationale || nba?.raw || ""}</p>
                    <button
                      className="primary"
                      onClick={() => void handleGenerate("nba")}
                      disabled={!ready || runStatus === "running"}
                    >
                      {runStatus === "running" && panelMode === "nba" ? "Streaming..." : "Generate NBA"}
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
                          <p>{email.body || email.raw}</p>
                          <p>{email.cta}</p>
                          <p>{email.closing}</p>
                        </>
                      ) : (
                        <p className="muted">Generate a personalized email draft.</p>
                      )}
                    </div>
                    <button
                      className="secondary"
                      onClick={() => void handleGenerate("email")}
                      disabled={!ready || runStatus === "running"}
                    >
                      {runStatus === "running" && panelMode === "email" ? "Streaming..." : "Generate Email"}
                    </button>
                  </div>
                </div>
              ) : (
                <p className="muted">Select a contact to see details.</p>
              )}
            </section>
          </main>

          <GenerationPanel
            open={panelOpen}
            mode={panelMode}
            status={runStatus}
            error={runError}
            events={runEvents}
            assistantText={assistantText}
            nba={nba}
            email={email}
            finalOutputPayload={finalOutputPayload}
            finalOutputRaw={finalOutputRaw}
            onClose={() => setPanelOpen(false)}
          />
        </section>
      </div>
    </div>
  );
}

function errorMessage(error: unknown, fallback: string): string {
  if (!error || typeof error !== "object") return fallback;
  if ("message" in error && typeof error.message === "string") return error.message;
  return fallback;
}

function formatHealthMessage(health: HealthStatus): string {
  const missing = health.missing_config || [];
  const missingObjects = health.details?.missing_objects || [];
  const sqlError = health.details?.sql_error;
  const parts = [];
  if (missing.length > 0) parts.push(`Missing config: ${missing.join(", ")}`);
  if (missingObjects.length > 0) parts.push(`Missing objects: ${missingObjects.join(", ")}`);
  if (sqlError) parts.push(`SQL error: ${sqlError}`);
  return parts.join(" | ") || "Runtime is not ready.";
}
