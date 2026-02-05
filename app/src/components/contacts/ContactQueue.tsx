import { AlertTriangle, ArrowUpRight, Flame, Handshake, ShieldAlert } from "lucide-react";
import { ReactNode } from "react";

import { Hcp } from "@/api";
import { QueueFilter } from "@/hooks/useCockpitData";
import { Badge, BadgeVariant } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

type ContactQueueProps = {
  contacts: Hcp[];
  selected: Hcp | null;
  activeFilter: QueueFilter;
  onFilterChange: (filter: QueueFilter) => void;
  onSelect: (hcp: Hcp) => void;
};

const filterOptions: Array<{ key: QueueFilter; label: string; icon: ReactNode }> = [
  { key: "all", label: "All", icon: <Handshake className="h-3.5 w-3.5" /> },
  { key: "priority", label: "High Priority", icon: <Flame className="h-3.5 w-3.5" /> },
  { key: "risk", label: "At-Risk", icon: <ShieldAlert className="h-3.5 w-3.5" /> },
  { key: "intent", label: "Intent Spike", icon: <ArrowUpRight className="h-3.5 w-3.5" /> },
  { key: "outreach", label: "Needs Outreach", icon: <AlertTriangle className="h-3.5 w-3.5" /> }
];

function riskVariant(hcp: Hcp): BadgeVariant {
  if (hcp.segment === "At-Risk" || (hcp.risk_band || "").toLowerCase() === "high") return "danger";
  if ((hcp.risk_band || "").toLowerCase() === "medium") return "warning";
  return "positive";
}

export default function ContactQueue({
  contacts,
  selected,
  activeFilter,
  onFilterChange,
  onSelect
}: ContactQueueProps) {
  return (
    <Card className="h-full">
      <CardHeader>
        <CardTitle>Prioritized Contact Queue</CardTitle>
        <CardDescription>Ranked by modeled priority, intent, and recency risk.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap gap-2">
          {filterOptions.map((filter) => (
            <Button
              key={filter.key}
              variant={activeFilter === filter.key ? "default" : "outline"}
              size="sm"
              onClick={() => onFilterChange(filter.key)}
              className="gap-1.5"
            >
              {filter.icon}
              {filter.label}
            </Button>
          ))}
        </div>

        <div className="max-h-[62vh] space-y-2 overflow-auto pr-1">
          {contacts.length === 0 ? (
            <p className="rounded-xl border border-dashed border-input bg-muted/35 px-4 py-6 text-center text-sm text-muted-foreground">
              No contacts matched the current search/filter criteria.
            </p>
          ) : (
            contacts.map((hcp, index) => (
              <button
                key={hcp.hcp_id}
                onClick={() => onSelect(hcp)}
                className={cn(
                  "w-full rounded-2xl border p-3 text-left transition-all",
                  selected?.hcp_id === hcp.hcp_id
                    ? "border-primary/60 bg-primary/10 shadow-sm"
                    : "border-input bg-white/75 hover:-translate-y-0.5 hover:border-primary/35 hover:shadow-sm"
                )}
              >
                <div className="mb-2 flex items-start justify-between gap-3">
                  <div>
                    <p className="text-sm font-semibold">{hcp.name}</p>
                    <p className="text-xs text-muted-foreground">{hcp.specialty}</p>
                  </div>
                  <Badge variant="muted">#{index + 1}</Badge>
                </div>
                <p className="truncate text-xs text-muted-foreground">{hcp.institution}</p>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <Badge variant="default">Priority {Math.round(hcp.priority_score ?? 0)}</Badge>
                  <Badge variant="warning">Intent {Math.round(hcp.intent_score ?? 0)}</Badge>
                  <Badge variant={riskVariant(hcp)}>{hcp.risk_band || hcp.segment || "Stable"}</Badge>
                  {hcp.preferred_channel ? <Badge variant="muted">{hcp.preferred_channel}</Badge> : null}
                </div>
                <p className="mt-2 text-xs text-muted-foreground">
                  {hcp.lastInteraction || "No recent touchpoint"}
                </p>
              </button>
            ))
          )}
        </div>
      </CardContent>
    </Card>
  );
}
