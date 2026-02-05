import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import GenerationDrawer from "@/components/generation/GenerationDrawer";

describe("GenerationDrawer", () => {
  it("renders run summary and diagnostics when open", () => {
    render(
      <GenerationDrawer
        open
        onOpenChange={() => {}}
        mode="nba"
        status="completed"
        error={null}
        events={[
          {
            event: "tool_call_started",
            data: { tool_call_id: "1", tool_name: "get_hcp_signals", args: { hcp_id: "HCP-00001" } }
          },
          {
            event: "tool_call_output",
            data: { tool_call_id: "1", tool_name: "get_hcp_signals", output: { trx_last_3m: 32 } }
          },
          {
            event: "tool_call_completed",
            data: { tool_call_id: "1", tool_name: "get_hcp_signals", status: "ok", duration_ms: 188 }
          }
        ] as any}
        assistantText="## Summary\n- Great momentum"
        nba={{ action: "Call", rationale: "Intent spike" }}
        email={null}
        finalOutputPayload={{ action: "Call", rationale: "Intent spike" }}
        finalOutputRaw='{"action":"Call"}'
      />
    );

    expect(screen.getByText("NBA Run Summary")).toBeInTheDocument();
    expect(screen.getByText("Final recommendation")).toBeInTheDocument();
    expect(screen.getByText("Call")).toBeInTheDocument();
    expect(screen.getByText("Tool activity (1)")).toBeInTheDocument();
  });
});
