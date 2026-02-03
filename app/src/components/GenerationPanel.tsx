import { EmailResponse, NbaResponse, RunEvent } from "../api";

type GenerationPanelProps = {
  open: boolean;
  mode: "nba" | "email";
  status: "idle" | "running" | "failed" | "completed";
  error: string | null;
  events: RunEvent[];
  assistantText: string;
  nba: NbaResponse | null;
  email: EmailResponse | null;
  onClose: () => void;
};

export default function GenerationPanel({
  open,
  mode,
  status,
  error,
  events,
  assistantText,
  nba,
  email,
  onClose
}: GenerationPanelProps) {
  if (!open) return null;

  return (
    <aside className={`generation-panel ${open ? "open" : ""}`}>
      <div className="generation-header">
        <div>
          <h3>{mode === "nba" ? "NBA Generation" : "Email Generation"}</h3>
          <p className="muted">{status === "running" ? "Streaming..." : "Run details"}</p>
        </div>
        <button className="chip" onClick={onClose}>
          Close
        </button>
      </div>

      {error ? <p className="error">{error}</p> : null}

      <div className="generation-timeline">
        {events.map((event, index) => (
          <div key={`${event.event}-${index}`} className="event-row">
            <span className="event-name">{event.event}</span>
            <code className="event-data">{formatEventData(event)}</code>
          </div>
        ))}
      </div>

      <div className="assistant-stream">
        <h4>Assistant stream</h4>
        <p>{assistantText || "Waiting for model output..."}</p>
      </div>

      <div className="final-output">
        <h4>Final output</h4>
        {mode === "nba" ? (
          nba ? (
            <div className="output-card">
              <p>
                <strong>Action:</strong> {nba.action || "-"}
              </p>
              <p>
                <strong>Confidence:</strong> {nba.confidence ?? "-"}
              </p>
              <p>
                <strong>Rationale:</strong> {nba.rationale || nba.raw || "-"}
              </p>
            </div>
          ) : (
            <p className="muted">No NBA output yet.</p>
          )
        ) : email ? (
          <div className="output-card">
            <p>
              <strong>Subject:</strong> {email.subject || "-"}
            </p>
            <p>{email.greeting}</p>
            <p>{email.body || email.raw || "-"}</p>
            <p>{email.cta}</p>
            <p>{email.closing}</p>
          </div>
        ) : (
          <p className="muted">No email output yet.</p>
        )}
      </div>
    </aside>
  );
}

function formatEventData(event: RunEvent): string {
  const data = event.data || {};
  if ("tool_name" in data) {
    return String(data.tool_name);
  }
  if ("message" in data) {
    return String(data.message);
  }
  if ("delta" in data) {
    return String(data.delta).slice(0, 80);
  }
  if ("mode" in data) {
    return String(data.mode);
  }
  try {
    return JSON.stringify(data).slice(0, 120);
  } catch {
    return "-";
  }
}
