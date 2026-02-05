import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useMemo } from "react";
import ReactMarkdown from "react-markdown";

import { EmailResponse, NbaResponse, RunEvent } from "@/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

type GenerationDrawerProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  mode: "nba" | "email";
  status: "idle" | "running" | "failed" | "completed";
  error: string | null;
  events: RunEvent[];
  assistantText: string;
  nba: NbaResponse | null;
  email: EmailResponse | null;
  finalOutputPayload: Record<string, unknown> | null;
  finalOutputRaw: string | null;
};

type ToolCallGroup = {
  toolCallId?: string;
  toolName: string;
  status: string;
  args?: unknown;
  output?: unknown;
  durationMs?: number;
  errorMessage?: string;
};

export default function GenerationDrawer({
  open,
  onOpenChange,
  mode,
  status,
  error,
  events,
  assistantText,
  nba,
  email,
  finalOutputPayload,
  finalOutputRaw
}: GenerationDrawerProps) {
  const toolCalls = useMemo(() => groupToolEvents(events), [events]);
  const hasPayload = Boolean(finalOutputPayload && Object.keys(finalOutputPayload).length > 0);
  const nbaOutput = (hasPayload ? (finalOutputPayload as NbaResponse) : nba) || null;
  const emailOutput = (hasPayload ? (finalOutputPayload as EmailResponse) : email) || null;

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-slate-950/40 backdrop-blur-[1px] animate-fade-in" />
        <Dialog.Content className="fixed right-0 top-0 z-50 h-full w-full max-w-[520px] animate-slide-up border-l border-white/40 bg-white/95 shadow-2xl backdrop-blur-md focus:outline-none">
          <div className="flex h-full flex-col">
            <div className="border-b border-input px-5 py-4">
              <div className="mb-1 flex items-center justify-between gap-3">
                <Dialog.Title className="font-serif text-xl text-foreground">
                  {mode === "nba" ? "NBA Run Summary" : "Email Draft Run"}
                </Dialog.Title>
                <Dialog.Close asChild>
                  <Button variant="ghost" size="icon" aria-label="Close panel">
                    <X className="h-4 w-4" />
                  </Button>
                </Dialog.Close>
              </div>
              <Dialog.Description className="sr-only">
                Streaming run details, final recommendations, and diagnostic traces for the current generation.
              </Dialog.Description>
              <div className="flex items-center gap-2">
                <Badge variant={status === "failed" ? "danger" : status === "completed" ? "positive" : "muted"}>
                  {status}
                </Badge>
                <span className="text-xs text-muted-foreground">Live tool + model diagnostics</span>
              </div>
              {error ? <p className="mt-3 rounded-lg bg-danger/8 px-3 py-2 text-sm text-danger">{error}</p> : null}
            </div>

            <div className="space-y-4 overflow-y-auto px-5 py-4">
              <section className="space-y-2">
                <h4 className="text-xs font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                  Final recommendation
                </h4>
                <div className="rounded-2xl border border-input bg-muted/30 p-4">
                  {mode === "nba" ? (
                    nbaOutput ? (
                      <div className="space-y-2">
                        <p className="text-sm font-semibold text-foreground">{nbaOutput.action || "No action generated"}</p>
                        <p className="text-sm text-muted-foreground">{nbaOutput.rationale || nbaOutput.raw || "-"}</p>
                        {nbaOutput.talking_points && nbaOutput.talking_points.length > 0 ? (
                          <ul className="list-disc space-y-1 pl-5 text-sm text-foreground">
                            {nbaOutput.talking_points.map((point, index) => (
                              <li key={`${point}-${index}`}>{point}</li>
                            ))}
                          </ul>
                        ) : null}
                      </div>
                    ) : (
                      <p className="text-sm text-muted-foreground">No NBA output yet.</p>
                    )
                  ) : emailOutput ? (
                    <div className="space-y-2 text-sm">
                      <p className="font-semibold text-foreground">{emailOutput.subject || "Draft subject"}</p>
                      <p className="text-muted-foreground">{emailOutput.body || emailOutput.raw || "-"}</p>
                    </div>
                  ) : (
                    <p className="text-sm text-muted-foreground">No email output yet.</p>
                  )}
                </div>
              </section>

              <section className="space-y-2">
                <h4 className="text-xs font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                  Assistant reasoning stream
                </h4>
                <div className="prose prose-sm max-w-none rounded-2xl border border-input bg-white p-4 prose-headings:font-serif prose-p:text-slate-700 prose-strong:text-slate-900">
                  {assistantText ? (
                    <ReactMarkdown>{assistantText}</ReactMarkdown>
                  ) : (
                    <p className="text-sm text-muted-foreground">Waiting for assistant deltas...</p>
                  )}
                </div>
              </section>

              <section className="space-y-2">
                <h4 className="text-xs font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                  Diagnostics
                </h4>
                <details className="rounded-xl border border-input bg-white px-3 py-2">
                  <summary className="cursor-pointer text-sm font-semibold text-foreground">
                    Tool activity ({toolCalls.length})
                  </summary>
                  <div className="mt-2 space-y-2">
                    {toolCalls.length === 0 ? (
                      <p className="text-sm text-muted-foreground">No tool activity yet.</p>
                    ) : (
                      toolCalls.map((tool, index) => (
                        <div key={`${tool.toolName}-${index}`} className="rounded-lg border border-input bg-muted/25 p-3">
                          <div className="mb-2 flex items-center justify-between">
                            <p className="text-sm font-semibold text-foreground">{tool.toolName}</p>
                            <Badge variant={tool.status === "error" ? "danger" : "muted"}>{tool.status}</Badge>
                          </div>
                          {tool.durationMs !== undefined ? (
                            <p className="mb-2 text-xs text-muted-foreground">Duration: {tool.durationMs} ms</p>
                          ) : null}
                          {tool.errorMessage ? (
                            <p className="mb-2 text-xs text-danger">{tool.errorMessage}</p>
                          ) : null}
                          <pre className="overflow-x-auto rounded-md bg-slate-950/95 p-2 text-xs text-slate-100">
                            {formatData(tool.output || tool.args)}
                          </pre>
                        </div>
                      ))
                    )}
                  </div>
                </details>

                <details className="rounded-xl border border-input bg-white px-3 py-2">
                  <summary className="cursor-pointer text-sm font-semibold text-foreground">Raw output payload</summary>
                  <div className="mt-2 space-y-2">
                    {hasPayload ? (
                      <pre className="overflow-x-auto rounded-md bg-slate-950/95 p-2 text-xs text-slate-100">
                        {JSON.stringify(finalOutputPayload, null, 2)}
                      </pre>
                    ) : (
                      <p className="text-sm text-muted-foreground">No JSON payload yet.</p>
                    )}
                    {finalOutputRaw ? (
                      <pre className="overflow-x-auto rounded-md bg-slate-950/95 p-2 text-xs text-slate-100">
                        {finalOutputRaw}
                      </pre>
                    ) : null}
                  </div>
                </details>
              </section>
            </div>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function formatData(value: unknown): string {
  if (value === undefined || value === null) return "-";
  if (typeof value === "string") return value;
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
        args: event.data.args
      });
      continue;
    }

    if (event.event === "tool_call_output") {
      if (activeCall) {
        activeCall.output = event.data.output;
      } else {
        toolCalls.push({
          toolCallId,
          toolName,
          status: "running",
          output: event.data.output
        });
      }
      continue;
    }

    const status = typeof event.data.status === "string" ? event.data.status : "completed";
    const durationMs =
      typeof event.data.duration_ms === "number" ? event.data.duration_ms : undefined;
    const errorMessage =
      typeof event.data.error_message === "string" ? event.data.error_message : undefined;
    if (activeCall) {
      activeCall.status = status;
      activeCall.durationMs = durationMs;
      activeCall.errorMessage = errorMessage;
    } else {
      toolCalls.push({
        toolCallId,
        toolName,
        status,
        durationMs,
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
