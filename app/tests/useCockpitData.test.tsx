import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useCockpitData } from "@/hooks/useCockpitData";

const { fetchHealthMock, fetchSalesRepsMock, fetchContactsMock, fetchSignalsMock } = vi.hoisted(() => ({
  fetchHealthMock: vi.fn(),
  fetchSalesRepsMock: vi.fn(),
  fetchContactsMock: vi.fn(),
  fetchSignalsMock: vi.fn()
}));

vi.mock("@/api", async () => {
  const actual = await vi.importActual<typeof import("@/api")>("@/api");
  return {
    ...actual,
    fetchHealth: fetchHealthMock,
    fetchSalesReps: fetchSalesRepsMock,
    fetchContacts: fetchContactsMock,
    fetchSignals: fetchSignalsMock
  };
});

describe("useCockpitData", () => {
  it("filters contacts and reloads queue on rep switch", async () => {
    fetchHealthMock.mockResolvedValue({
      warehouse_bound: true,
      serving_endpoint_bound: true,
      sql_ok: true,
      tables_ok: true,
      model_ok: true,
      missing_config: []
    });
    fetchSalesRepsMock.mockResolvedValue([
      { rep_id: "REP-001", rep_name: "Jordan Reid" },
      { rep_id: "REP-002", rep_name: "Sloane Patel" }
    ]);
    fetchContactsMock.mockImplementation(async (repId?: string) => {
      if (repId === "REP-002") {
        return [
          {
            hcp_id: "HCP-02000",
            name: "Avery Chen",
            specialty: "Cardiology",
            institution: "Bayview Cardiac",
            lastInteraction: "8 days ago",
            segment: "Growth",
            priority_score: 88,
            intent_score: 81,
            risk_band: "Medium",
            days_since_last_touch: 8
          }
        ];
      }
      return [
        {
          hcp_id: "HCP-00001",
          name: "Casey Morgan",
          specialty: "Cardiology",
          institution: "Summit Heart Group",
          lastInteraction: "41 days ago",
          segment: "At-Risk",
          priority_score: 82,
          intent_score: 67,
          risk_band: "High",
          days_since_last_touch: 41
        },
        {
          hcp_id: "HCP-00002",
          name: "Jordan Vega",
          specialty: "Endocrinology",
          institution: "Lakeside Clinic",
          lastInteraction: "5 days ago",
          segment: "Stable",
          priority_score: 58,
          intent_score: 35,
          risk_band: "Low",
          days_since_last_touch: 5
        }
      ];
    });
    fetchSignalsMock.mockResolvedValue({ trx_last_3m: 21 });

    const { result } = renderHook(() => useCockpitData());

    await waitFor(() => expect(result.current.contacts.length).toBe(2));
    expect(result.current.filteredContacts[0].hcp_id).toBe("HCP-00001");

    act(() => result.current.setActiveFilter("priority"));
    expect(result.current.filteredContacts).toHaveLength(1);
    expect(result.current.filteredContacts[0].hcp_id).toBe("HCP-00001");

    act(() => result.current.setQuery("Jordan"));
    expect(result.current.filteredContacts).toHaveLength(0);

    act(() => result.current.setQuery(""));
    act(() => result.current.setSelectedRepId("REP-002"));

    await waitFor(() => expect(result.current.contacts.length).toBe(1));
    expect(result.current.contacts[0].hcp_id).toBe("HCP-02000");
  });
});
