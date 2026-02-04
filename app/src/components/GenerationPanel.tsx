import { Fragment, ReactNode, useMemo } from "react";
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
  finalOutputPayload: Record<string, unknown> | null;
  finalOutputRaw: string | null;
  onClose: () => void;
};

type ToolCallGroup = {
  toolCallId?: string;
  toolName: string;
  status: string;
  args?: unknown;
  output?: unknown;
  startedAt?: string;
  completedAt?: string;
  durationMs?: number;
  errorMessage?: string;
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
  finalOutputPayload,
  finalOutputRaw,
  onClose
}: GenerationPanelProps) {
  const toolCalls = useMemo(() => groupToolEvents(events), [events]);
  const latestToolCall = toolCalls[toolCalls.length - 1];
  const toolSummary =
    toolCalls.length === 0
      ? "No tool activity yet."
      : `${toolCalls.length} tool call${toolCalls.length > 1 ? "s" : ""} · Latest: ${latestToolCall?.toolName || "unknown_tool"} (${latestToolCall?.status || "unknown"})`;

  if (!open) return null;

  const hasPayload = Boolean(finalOutputPayload && Object.keys(finalOutputPayload).length > 0);
  const nbaOutput = (hasPayload ? (finalOutputPayload as NbaResponse) : nba) || null;
  const emailOutput = (hasPayload ? (finalOutputPayload as EmailResponse) : email) || null;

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

      {error ? <p className="error generation-error">{error}</p> : null}

      <div className="final-output">
        <h4>Final output</h4>
        {mode === "nba" ? (
          nbaOutput ? (
            <div className="output-card">
              <p>
                <strong>Action:</strong> {nbaOutput.action || "-"}
              </p>
              <p>
                <strong>Confidence:</strong> {nbaOutput.confidence ?? "-"}
              </p>
              <p>
                <strong>Rationale:</strong> {nbaOutput.rationale || nbaOutput.raw || "-"}
              </p>
              {nbaOutput.talking_points && nbaOutput.talking_points.length > 0 ? (
                <div className="talking-points">
                  <strong>Talking points:</strong>
                  <ul>
                    {nbaOutput.talking_points.map((point, index) => (
                      <li key={`${point}-${index}`}>{point}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {nbaOutput.parse_error ? (
                <p className="error">
                  <strong>Parse error:</strong> {nbaOutput.parse_error}
                </p>
              ) : null}
            </div>
          ) : (
            <p className="muted">No NBA output yet.</p>
          )
        ) : emailOutput ? (
          <div className="output-card">
            <p>
              <strong>Subject:</strong> {emailOutput.subject || "-"}
            </p>
            <p>{emailOutput.greeting}</p>
            <p>{emailOutput.body || emailOutput.raw || "-"}</p>
            <p>{emailOutput.cta}</p>
            <p>{emailOutput.closing}</p>
            {emailOutput.parse_error ? (
              <p className="error">
                <strong>Parse error:</strong> {emailOutput.parse_error}
              </p>
            ) : null}
          </div>
        ) : (
          <p className="muted">No email output yet.</p>
        )}

        <details className="raw-output">
          <summary>Raw JSON output</summary>
          {hasPayload ? (
            <pre>{JSON.stringify(finalOutputPayload, null, 2)}</pre>
          ) : (
            <p className="muted">No raw JSON output yet.</p>
          )}
          {finalOutputRaw ? (
            <>
              <h5>Raw model text</h5>
              <pre>{finalOutputRaw}</pre>
            </>
          ) : null}
        </details>
      </div>

      <div className="assistant-stream">
        <h4>Assistant stream</h4>
        <div className="markdown-stream">
          {assistantText ? (
            <SimpleMarkdown text={assistantText} />
          ) : (
            <p className="muted">Waiting for model output...</p>
          )}
        </div>
      </div>

      <div className="tool-activity">
        <h4>Tool activity</h4>
        <details className="tool-details">
          <summary>{toolSummary}</summary>
          {toolCalls.length === 0 ? (
            <p className="muted">No tool activity yet.</p>
          ) : (
            <div className="tool-list">
              {toolCalls.map((toolCall, index) => (
                <div key={`${toolCall.toolName}-${index}`} className="tool-row">
                  <div className="tool-row-header">
                    <span className="event-name">{toolCall.toolName}</span>
                    <span className="status">{toolCall.status}</span>
                  </div>
                  {toolCall.durationMs !== undefined ? (
                    <p className="muted">Duration: {toolCall.durationMs} ms</p>
                  ) : null}
                  {toolCall.errorMessage ? (
                    <p className="error">
                      <strong>Error:</strong> {toolCall.errorMessage}
                    </p>
                  ) : null}
                  <div className="tool-section">
                    <strong>Args</strong>
                    <pre className="event-data">{formatData(toolCall.args)}</pre>
                  </div>
                  <div className="tool-section">
                    <strong>Output</strong>
                    <pre className="event-data">{formatData(toolCall.output)}</pre>
                  </div>
                </div>
              ))}
            </div>
          )}
        </details>
      </div>
    </aside>
  );
}

function formatData(value: unknown): string {
  if (value === undefined || value === null) {
    return "-";
  }
  if (typeof value === "string") {
    return value;
  }
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function groupToolEvents(events: RunEvent[]): ToolCallGroup[] {
  const toolCalls: ToolCallGroup[] = [];

  for (const event of events) {
    if (
      event.event !== "tool_call_started" &&
      event.event !== "tool_call_output" &&
      event.event !== "tool_call_completed"
    ) {
      continue;
    }

    const toolName = typeof event.data.tool_name === "string" ? event.data.tool_name : "unknown_tool";
    const toolCallId =
      typeof event.data.tool_call_id === "string" ? event.data.tool_call_id : undefined;
    const activeCall = findLatestOpenToolCall(toolCalls, toolCallId, toolName);

    if (event.event === "tool_call_started") {
      toolCalls.push({
        toolCallId,
        toolName,
        status: "running",
        args: coerceStructuredValue(event.data.args),
        startedAt:
          typeof event.data.started_at === "string" ? event.data.started_at : undefined
      });
      continue;
    }

    if (event.event === "tool_call_output") {
      if (activeCall) {
        activeCall.output = coerceStructuredValue(event.data.output);
      } else {
        toolCalls.push({
          toolCallId,
          toolName,
          status: "running",
          output: coerceStructuredValue(event.data.output)
        });
      }
      continue;
    }

    const status = typeof event.data.status === "string" ? event.data.status : "completed";
    const durationMs =
      typeof event.data.duration_ms === "number" ? event.data.duration_ms : undefined;
    const completedAt =
      typeof event.data.completed_at === "string" ? event.data.completed_at : undefined;
    const errorMessage =
      typeof event.data.error_message === "string" ? event.data.error_message : undefined;
    if (activeCall) {
      activeCall.status = status;
      activeCall.durationMs = durationMs;
      activeCall.completedAt = completedAt;
      activeCall.errorMessage = errorMessage;
    } else {
      toolCalls.push({
        toolCallId,
        toolName,
        status,
        durationMs,
        completedAt,
        errorMessage
      });
    }
  }

  return toolCalls;
}

function findLatestOpenToolCall(
  toolCalls: ToolCallGroup[],
  toolCallId: string | undefined,
  toolName: string
): ToolCallGroup | undefined {
  for (let index = toolCalls.length - 1; index >= 0; index -= 1) {
    const toolCall = toolCalls[index];
    if (toolCall.status !== "running") {
      continue;
    }
    if (toolCallId && toolCall.toolCallId === toolCallId) {
      return toolCall;
    }
    if (!toolCallId && toolCall.toolName === toolName) {
      return toolCall;
    }
  }
  return undefined;
}

function coerceStructuredValue(value: unknown): unknown {
  if (typeof value !== "string") {
    return value;
  }
  const trimmed = value.trim();
  if (!trimmed) {
    return value;
  }
  const looksLikeJson =
    (trimmed.startsWith("{") && trimmed.endsWith("}")) ||
    (trimmed.startsWith("[") && trimmed.endsWith("]"));
  if (!looksLikeJson) {
    return value;
  }
  try {
    return JSON.parse(trimmed);
  } catch {
    return value;
  }
}

type MarkdownBlock =
  | { type: "heading"; level: 1 | 2 | 3 | 4; text: string }
  | { type: "paragraph"; text: string }
  | { type: "list"; items: string[] }
  | { type: "code"; language: string; text: string };

function SimpleMarkdown({ text }: { text: string }) {
  const blocks = useMemo(() => parseSimpleMarkdown(text), [text]);
  return (
    <>
      {blocks.map((block, index) => {
        if (block.type === "heading") {
          if (block.level === 1) return <h1 key={index}>{renderInlineCode(block.text)}</h1>;
          if (block.level === 2) return <h2 key={index}>{renderInlineCode(block.text)}</h2>;
          if (block.level === 3) return <h3 key={index}>{renderInlineCode(block.text)}</h3>;
          return <h4 key={index}>{renderInlineCode(block.text)}</h4>;
        }
        if (block.type === "list") {
          return (
            <ul key={index}>
              {block.items.map((item, itemIndex) => (
                <li key={`${index}-${itemIndex}`}>{renderInlineCode(item)}</li>
              ))}
            </ul>
          );
        }
        if (block.type === "code") {
          return (
            <pre key={index}>
              <code>{block.text}</code>
            </pre>
          );
        }
        return <p key={index}>{renderInlineCode(block.text)}</p>;
      })}
    </>
  );
}

function parseSimpleMarkdown(text: string): MarkdownBlock[] {
  const blocks: MarkdownBlock[] = [];
  const lines = text.split(/\r?\n/);
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    const headingMatch = line.match(/^(#{1,4})\s+(.*)$/);

    if (line.trim() === "") {
      index += 1;
      continue;
    }

    if (line.startsWith("```")) {
      const language = line.slice(3).trim();
      const codeLines: string[] = [];
      index += 1;
      while (index < lines.length && !lines[index].startsWith("```")) {
        codeLines.push(lines[index]);
        index += 1;
      }
      if (index < lines.length && lines[index].startsWith("```")) {
        index += 1;
      }
      blocks.push({
        type: "code",
        language,
        text: codeLines.join("\n")
      });
      continue;
    }

    if (headingMatch) {
      blocks.push({
        type: "heading",
        level: headingMatch[1].length as 1 | 2 | 3 | 4,
        text: headingMatch[2].trim()
      });
      index += 1;
      continue;
    }

    if (/^[-*]\s+/.test(line)) {
      const listItems: string[] = [];
      while (index < lines.length && /^[-*]\s+/.test(lines[index])) {
        listItems.push(lines[index].replace(/^[-*]\s+/, "").trim());
        index += 1;
      }
      blocks.push({ type: "list", items: listItems });
      continue;
    }

    const paragraphLines: string[] = [line.trim()];
    index += 1;
    while (
      index < lines.length &&
      lines[index].trim() !== "" &&
      !lines[index].startsWith("```") &&
      !/^(#{1,4})\s+/.test(lines[index]) &&
      !/^[-*]\s+/.test(lines[index])
    ) {
      paragraphLines.push(lines[index].trim());
      index += 1;
    }
    blocks.push({
      type: "paragraph",
      text: paragraphLines.join(" ")
    });
  }

  return blocks;
}

function renderInlineCode(text: string): ReactNode[] {
  const parts = text.split(/(`[^`]+`)/g);
  return parts.map((part, index) => {
    if (part.startsWith("`") && part.endsWith("`")) {
      return <code key={index}>{part.slice(1, -1)}</code>;
    }
    return <Fragment key={index}>{part}</Fragment>;
  });
}
