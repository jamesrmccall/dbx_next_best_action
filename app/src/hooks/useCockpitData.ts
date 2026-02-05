import { useEffect, useMemo, useState } from "react";

import {
  Hcp,
  HealthStatus,
  SalesRep,
  SignalsResponse,
  fetchContacts,
  fetchHealth,
  fetchSalesReps,
  fetchSignals,
  isHealthy
} from "@/api";

const DEFAULT_REP_ID = "REP-001";

export type QueueFilter = "all" | "priority" | "risk" | "intent" | "outreach";

function errorMessage(error: unknown, fallback: string): string {
  if (!error || typeof error !== "object") return fallback;
  if ("message" in error && typeof error.message === "string") return error.message;
  return fallback;
}

function sortContactsByPriority(data: Hcp[]) {
  return [...data].sort((a, b) => {
    const left = a.priority_score ?? 0;
    const right = b.priority_score ?? 0;
    if (right !== left) return right - left;
    return a.name.localeCompare(b.name);
  });
}

export function useCockpitData() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [contacts, setContacts] = useState<Hcp[]>([]);
  const [salesReps, setSalesReps] = useState<SalesRep[]>([]);
  const [selectedRepId, setSelectedRepId] = useState<string>(DEFAULT_REP_ID);
  const [selected, setSelected] = useState<Hcp | null>(null);
  const [signals, setSignals] = useState<SignalsResponse | null>(null);
  const [loadingSignals, setLoadingSignals] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [activeFilter, setActiveFilter] = useState<QueueFilter>("all");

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
        setError(errorMessage(err, "Unable to initialize command center"));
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
      .then((rows) => {
        const ordered = sortContactsByPriority(rows);
        setContacts(ordered);
        setSelected((prev) => {
          if (!prev) return ordered[0] || null;
          return ordered.find((hcp) => hcp.hcp_id === prev.hcp_id) || ordered[0] || null;
        });
        setSignals(null);
      })
      .catch((err) => {
        setContacts([]);
        setSelected(null);
        setSignals(null);
        setError(errorMessage(err, "Unable to load contacts for the selected sales rep"));
      });
  }, [ready, selectedRepId]);

  useEffect(() => {
    if (!ready || !selected?.hcp_id) return;

    setLoadingSignals(true);
    fetchSignals(selected.hcp_id)
      .then((payload) => {
        setSignals(payload);
      })
      .catch((err) => {
        setSignals(null);
        setError(errorMessage(err, "Unable to load live signals"));
      })
      .finally(() => {
        setLoadingSignals(false);
      });
  }, [ready, selected]);

  const filteredContacts = useMemo(() => {
    const q = query.trim().toLowerCase();
    return contacts.filter((hcp) => {
      if (activeFilter === "priority" && (hcp.priority_score ?? 0) < 70) return false;
      if (
        activeFilter === "risk" &&
        hcp.segment !== "At-Risk" &&
        (hcp.risk_band || "").toLowerCase() !== "high"
      ) {
        return false;
      }
      if (activeFilter === "intent" && (hcp.intent_score ?? 0) < 65) return false;
      if (activeFilter === "outreach" && (hcp.days_since_last_touch ?? 0) < 35) return false;
      if (!q) return true;
      return (
        hcp.name.toLowerCase().includes(q) ||
        hcp.specialty.toLowerCase().includes(q) ||
        hcp.institution.toLowerCase().includes(q)
      );
    });
  }, [activeFilter, contacts, query]);

  const selectContact = (hcp: Hcp) => {
    setSelected(hcp);
    setSignals(null);
  };

  const blockingMessage = useMemo(() => {
    if (ready || !health) return null;
    const missing = health.missing_config || [];
    const missingObjects = health.details?.missing_objects || [];
    const sqlError = health.details?.sql_error;
    const parts = [];
    if (missing.length > 0) parts.push(`Missing config: ${missing.join(", ")}`);
    if (missingObjects.length > 0) parts.push(`Missing objects: ${missingObjects.join(", ")}`);
    if (sqlError) parts.push(`SQL error: ${sqlError}`);
    return parts.join(" | ") || "Runtime is not ready.";
  }, [health, ready]);

  return {
    healthLoading,
    ready,
    blockingMessage,
    error,
    setError,
    contacts,
    filteredContacts,
    salesReps,
    selectedRepId,
    setSelectedRepId,
    selected,
    setSelected,
    selectContact,
    signals,
    loadingSignals,
    query,
    setQuery,
    activeFilter,
    setActiveFilter
  };
}
