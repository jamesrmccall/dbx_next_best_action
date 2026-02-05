export type Hcp = {
  hcp_id: string;
  name: string;
  specialty: string;
  institution: string;
  lastInteraction: string;
  segment: string;
  territory?: string;
  priority_score?: number;
  intent_score?: number;
  risk_score?: number;
  risk_band?: string;
  last_touch_date?: string;
  days_since_last_touch?: number;
  preferred_channel?: string;
  next_event_date?: string;
};

export type SalesRep = {
  rep_id: string;
  rep_name?: string;
};

export type NbaResponse = {
  action?: string;
  confidence?: number;
  rationale?: string;
  talking_points?: string[];
  raw?: string;
  parse_error?: string;
};

export type EmailResponse = {
  subject?: string;
  greeting?: string;
  body?: string;
  cta?: string;
  closing?: string;
  raw?: string;
  parse_error?: string;
};

export type SignalsResponse = {
  hcp_id?: string;
  segment?: string;
  trx_last_3m?: number;
  nrx_last_3m?: number;
  avg_share_last_3m?: number;
  trx_growth_pct?: number;
  emails_last_3m?: number;
  calls_last_3m?: number;
  visits_last_3m?: number;
  info_requests_last_3m?: number;
  last_sentiment?: string;
  site_visits_last_3m?: number;
  content_downloads_last_3m?: number;
  webinar_signups_last_3m?: number;
  form_fills_last_3m?: number;
  priority_score?: number;
  intent_score?: number;
  risk_score?: number;
  risk_band?: string;
  days_since_last_touch?: number;
  last_touch_date?: string;
  preferred_channel?: string;
  next_event_date?: string;
  trx_trend_6m?: number[];
  engagement_trend_6m?: number[];
};

export type HealthStatus = {
  warehouse_bound: boolean;
  serving_endpoint_bound: boolean;
  sql_ok: boolean;
  tables_ok: boolean;
  model_ok: boolean;
  missing_config: string[];
  details?: {
    missing_objects?: string[];
    sql_error?: string;
  };
};

export type ApiError = {
  error_code: string;
  message: string;
  details?: Record<string, unknown>;
};

export type GenerateRequest = {
  hcp_id: string;
  mode: GenerationMode;
  action_hint?: string;
};

export type GenerationMode = "nba" | "email";

export type RunEventType =
  | "run_started"
  | "tool_call_started"
  | "tool_call_output"
  | "tool_call_completed"
  | "assistant_delta"
  | "final_output"
  | "run_failed"
  | "run_completed";

export type FinalOutputEventData = {
  run_id?: string;
  mode: GenerationMode;
  output: Record<string, unknown>;
  raw?: string;
};

type RunEventDataMap = {
  run_started: {
    run_id?: string;
    hcp_id?: string;
    mode?: GenerationMode;
    started_at?: string;
  };
  tool_call_started: {
    tool_call_id?: string;
    tool_name?: string;
    args?: Record<string, unknown>;
    started_at?: string;
  };
  tool_call_output: {
    tool_call_id?: string;
    tool_name?: string;
    output?: unknown;
  };
  tool_call_completed: {
    tool_call_id?: string;
    tool_name?: string;
    status?: string;
    duration_ms?: number;
    completed_at?: string;
    error_message?: string;
  };
  assistant_delta: {
    run_id?: string;
    mode?: GenerationMode;
    index?: number;
    delta?: string;
  };
  final_output: FinalOutputEventData;
  run_failed: {
    run_id?: string;
    error_code?: string;
    message?: string;
  };
  run_completed: {
    run_id?: string;
    mode?: GenerationMode;
    completed_at?: string;
  };
};

export type RunEvent = {
  [K in RunEventType]: {
    event: K;
    data: RunEventDataMap[K];
  };
}[RunEventType];

type StreamHandlers = {
  onEvent: (event: RunEvent) => void;
};

export function isHealthy(health: HealthStatus | null): boolean {
  if (!health) return false;
  return (
    health.warehouse_bound &&
    health.serving_endpoint_bound &&
    health.sql_ok &&
    health.tables_ok &&
    health.model_ok
  );
}

export async function fetchHealth(): Promise<HealthStatus> {
  return requestJson<HealthStatus>("/api/health");
}

export async function fetchSalesReps(): Promise<SalesRep[]> {
  return requestJson<SalesRep[]>("/api/reps");
}

export async function fetchContacts(repId?: string): Promise<Hcp[]> {
  const url = new URL("/api/contacts", window.location.origin);
  if (repId) {
    url.searchParams.set("rep_id", repId);
  }
  return requestJson<Hcp[]>(url.toString());
}

export async function fetchNba(hcpId: string): Promise<NbaResponse> {
  return requestJson<NbaResponse>(`/api/nba?hcp_id=${encodeURIComponent(hcpId)}`);
}

export async function fetchEmail(hcpId: string, actionHint?: string): Promise<EmailResponse> {
  const url = new URL("/api/email", window.location.origin);
  url.searchParams.set("hcp_id", hcpId);
  if (actionHint) {
    url.searchParams.set("action_hint", actionHint);
  }
  return requestJson<EmailResponse>(url.toString());
}

export async function fetchSignals(hcpId: string): Promise<SignalsResponse> {
  return requestJson<SignalsResponse>(`/api/signals?hcp_id=${encodeURIComponent(hcpId)}`);
}

export async function streamGeneration(request: GenerateRequest, handlers: StreamHandlers): Promise<void> {
  const response = await fetch("/api/generate/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });

  if (!response.ok || !response.body) {
    throw await parseResponseError(response);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";
    for (const block of blocks) {
      const event = parseSseBlock(block);
      if (event) {
        handlers.onEvent(event);
      }
    }
  }

  if (buffer.trim()) {
    const event = parseSseBlock(buffer);
    if (event) {
      handlers.onEvent(event);
    }
  }
}

function parseSseBlock(block: string): RunEvent | null {
  let eventName: RunEventType | null = null;
  const dataLines: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) {
      const value = line.slice("event:".length).trim();
      if (isRunEventType(value)) {
        eventName = value;
      }
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice("data:".length).trim());
    }
  }

  if (!eventName) return null;
  const raw = dataLines.join("\n");
  try {
    const parsed = JSON.parse(raw);
    const data = parsed && typeof parsed === "object" ? parsed : { raw: String(parsed) };
    return { event: eventName, data: data as RunEventDataMap[typeof eventName] };
  } catch {
    return { event: eventName, data: { raw } as RunEventDataMap[typeof eventName] };
  }
}

function isRunEventType(value: string): value is RunEventType {
  return (
    value === "run_started" ||
    value === "tool_call_started" ||
    value === "tool_call_output" ||
    value === "tool_call_completed" ||
    value === "assistant_delta" ||
    value === "final_output" ||
    value === "run_failed" ||
    value === "run_completed"
  );
}

async function requestJson<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) {
    throw await parseResponseError(response);
  }
  return (await response.json()) as T;
}

async function parseResponseError(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as Partial<ApiError>;
    return {
      error_code: body.error_code || "request_failed",
      message: body.message || `Request failed (${response.status})`,
      details: body.details || {}
    };
  } catch {
    return {
      error_code: "request_failed",
      message: `Request failed (${response.status})`,
      details: {}
    };
  }
}
