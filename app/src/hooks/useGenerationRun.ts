import { useCallback, useState } from "react";

import {
  EmailResponse,
  NbaResponse,
  RunEvent,
  streamGeneration
} from "@/api";

type RunStatus = "idle" | "running" | "failed" | "completed";
type GenerationMode = "nba" | "email";

function errorMessage(error: unknown, fallback: string): string {
  if (!error || typeof error !== "object") return fallback;
  if ("message" in error && typeof error.message === "string") return error.message;
  return fallback;
}

export function useGenerationRun() {
  const [panelOpen, setPanelOpen] = useState(false);
  const [panelMode, setPanelMode] = useState<GenerationMode>("nba");
  const [runStatus, setRunStatus] = useState<RunStatus>("idle");
  const [runEvents, setRunEvents] = useState<RunEvent[]>([]);
  const [assistantText, setAssistantText] = useState("");
  const [runError, setRunError] = useState<string | null>(null);
  const [finalOutputPayload, setFinalOutputPayload] = useState<Record<string, unknown> | null>(null);
  const [finalOutputRaw, setFinalOutputRaw] = useState<string | null>(null);
  const [nba, setNba] = useState<NbaResponse | null>(null);
  const [email, setEmail] = useState<EmailResponse | null>(null);

  const resetResults = useCallback(() => {
    setRunStatus("idle");
    setRunEvents([]);
    setAssistantText("");
    setRunError(null);
    setFinalOutputPayload(null);
    setFinalOutputRaw(null);
    setNba(null);
    setEmail(null);
  }, []);

  const run = useCallback(
    async ({
      hcpId,
      mode,
      actionHint
    }: {
      hcpId: string;
      mode: GenerationMode;
      actionHint?: string;
    }) => {
      setPanelMode(mode);
      setPanelOpen(true);
      setRunStatus("running");
      setRunEvents([]);
      setAssistantText("");
      setRunError(null);
      setFinalOutputPayload(null);
      setFinalOutputRaw(null);

      try {
        await streamGeneration(
          {
            hcp_id: hcpId,
            mode,
            action_hint: actionHint
          },
          {
            onEvent: (event) => {
              if (event.event !== "assistant_delta") {
                setRunEvents((prev) => [...prev, event]);
              }

              if (event.event === "assistant_delta") {
                const delta = String(event.data.delta || "");
                setAssistantText((prev) => prev + delta);
                return;
              }

              if (event.event === "final_output") {
                const output = event.data.output || {};
                setFinalOutputPayload(output);
                setFinalOutputRaw(event.data.raw || null);
                if (event.data.mode === "email") {
                  setEmail(output as EmailResponse);
                } else {
                  setNba(output as NbaResponse);
                }
                return;
              }

              if (event.event === "run_failed") {
                setRunStatus("failed");
                setRunError(String(event.data.message || "Generation failed"));
                return;
              }

              if (event.event === "run_completed") {
                setRunStatus("completed");
              }
            }
          }
        );
      } catch (error) {
        setRunStatus("failed");
        setRunError(errorMessage(error, "Generation request failed"));
      }
    },
    []
  );

  return {
    panelOpen,
    setPanelOpen,
    panelMode,
    runStatus,
    runEvents,
    assistantText,
    runError,
    finalOutputPayload,
    finalOutputRaw,
    nba,
    email,
    run,
    resetResults
  };
}
