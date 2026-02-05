import { ReactNode, useEffect } from "react";
import { ArrowUpRight, TrendingDown, Users } from "lucide-react";

import ContactQueue from "@/components/contacts/ContactQueue";
import GenerationDrawer from "@/components/generation/GenerationDrawer";
import EngagementTimeline from "@/components/hcp/EngagementTimeline";
import HcpOverview from "@/components/hcp/HcpOverview";
import SignalsCards from "@/components/hcp/SignalsCards";
import AppShell from "@/components/layout/AppShell";
import { Card, CardContent } from "@/components/ui/card";
import { useCockpitData } from "@/hooks/useCockpitData";
import { useGenerationRun } from "@/hooks/useGenerationRun";

export default function App() {
  const {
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
    selectContact,
    signals,
    loadingSignals,
    query,
    setQuery,
    activeFilter,
    setActiveFilter
  } = useCockpitData();

  const generation = useGenerationRun();

  useEffect(() => {
    generation.resetResults();
  }, [selected?.hcp_id, selectedRepId, generation.resetResults]);

  const growthContacts = contacts.filter((contact) => contact.segment === "Growth").length;
  const atRiskContacts = contacts.filter(
    (contact) => contact.segment === "At-Risk" || (contact.risk_band || "").toLowerCase() === "high"
  ).length;
  const avgPriority =
    contacts.length === 0
      ? 0
      : contacts.reduce((total, contact) => total + (contact.priority_score ?? 0), 0) / contacts.length;

  return (
    <>
      <AppShell
        query={query}
        onQueryChange={setQuery}
        salesReps={salesReps}
        selectedRepId={selectedRepId}
        onRepChange={(repId) => {
          setSelectedRepId(repId);
          setError(null);
        }}
        onRefresh={() => window.location.reload()}
        healthLoading={healthLoading}
        blockingMessage={blockingMessage}
        error={error}
      >
        <section className="mb-5 grid gap-3 md:grid-cols-3">
          <MetricCard
            icon={<Users className="h-4 w-4" />}
            label="Assigned contacts"
            value={String(contacts.length)}
            helper="Active in this territory"
          />
          <MetricCard
            icon={<ArrowUpRight className="h-4 w-4" />}
            label="Growth opportunities"
            value={String(growthContacts)}
            helper="Momentum clusters"
          />
          <MetricCard
            icon={<TrendingDown className="h-4 w-4" />}
            label="At-risk accounts"
            value={String(atRiskContacts)}
            helper={`Avg priority ${Math.round(avgPriority)}`}
          />
        </section>

        <section className="grid gap-4 xl:grid-cols-[360px_minmax(0,1fr)]">
          <ContactQueue
            contacts={filteredContacts}
            selected={selected}
            activeFilter={activeFilter}
            onFilterChange={setActiveFilter}
            onSelect={(hcp) => {
              selectContact(hcp);
              generation.resetResults();
            }}
          />
          <div className="space-y-4">
            <HcpOverview selected={selected} signals={signals} loading={loadingSignals} />
            <SignalsCards
              signals={signals}
              loading={loadingSignals}
              ready={ready}
              nba={generation.nba}
              email={generation.email}
              runStatus={generation.runStatus}
              panelMode={generation.panelMode}
              onGenerateNba={() => {
                if (!selected) return;
                setError(null);
                void generation.run({
                  hcpId: selected.hcp_id,
                  mode: "nba"
                });
              }}
              onGenerateEmail={() => {
                if (!selected) return;
                setError(null);
                void generation.run({
                  hcpId: selected.hcp_id,
                  mode: "email",
                  actionHint: generation.nba?.action
                });
              }}
            />
            <EngagementTimeline selected={selected} signals={signals} loading={loadingSignals} />
          </div>
        </section>
      </AppShell>

      <GenerationDrawer
        open={generation.panelOpen}
        onOpenChange={generation.setPanelOpen}
        mode={generation.panelMode}
        status={generation.runStatus}
        error={generation.runError}
        events={generation.runEvents}
        assistantText={generation.assistantText}
        nba={generation.nba}
        email={generation.email}
        finalOutputPayload={generation.finalOutputPayload}
        finalOutputRaw={generation.finalOutputRaw}
      />
    </>
  );
}

function MetricCard({
  icon,
  label,
  value,
  helper
}: {
  icon: ReactNode;
  label: string;
  value: string;
  helper: string;
}) {
  return (
    <Card>
      <CardContent className="p-5">
        <div className="mb-2 inline-flex rounded-full bg-primary/10 p-2 text-primary">{icon}</div>
        <p className="text-xs uppercase tracking-[0.1em] text-muted-foreground">{label}</p>
        <p className="mt-1 text-2xl font-extrabold text-foreground">{value}</p>
        <p className="mt-1 text-sm text-muted-foreground">{helper}</p>
      </CardContent>
    </Card>
  );
}
