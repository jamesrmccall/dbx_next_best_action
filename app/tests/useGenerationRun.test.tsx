import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useGenerationRun } from "@/hooks/useGenerationRun";

const { streamGenerationMock } = vi.hoisted(() => ({
  streamGenerationMock: vi.fn()
}));

vi.mock("@/api", async () => {
  const actual = await vi.importActual<typeof import("@/api")>("@/api");
  return {
    ...actual,
    streamGeneration: streamGenerationMock
  };
});

describe("useGenerationRun", () => {
  it("tracks a successful NBA streaming lifecycle", async () => {
    streamGenerationMock.mockImplementation(async (_request, handlers) => {
      handlers.onEvent({ event: "assistant_delta", data: { delta: "Working..." } } as any);
      handlers.onEvent({
        event: "final_output",
        data: { mode: "nba", output: { action: "Call", rationale: "Strong intent" }, raw: "raw model text" }
      } as any);
      handlers.onEvent({ event: "run_completed", data: { mode: "nba" } } as any);
    });

    const { result } = renderHook(() => useGenerationRun());

    await act(async () => {
      await result.current.run({ hcpId: "HCP-00001", mode: "nba" });
    });

    expect(result.current.runStatus).toBe("completed");
    expect(result.current.assistantText).toContain("Working...");
    expect(result.current.nba?.action).toBe("Call");
    expect(result.current.finalOutputRaw).toBe("raw model text");
  });

  it("marks the run as failed when streaming throws", async () => {
    streamGenerationMock.mockRejectedValueOnce(new Error("network issue"));

    const { result } = renderHook(() => useGenerationRun());

    await act(async () => {
      await result.current.run({ hcpId: "HCP-00002", mode: "email" });
    });

    expect(result.current.runStatus).toBe("failed");
    expect(result.current.runError).toBe("network issue");
  });
});
