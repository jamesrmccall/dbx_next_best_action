import { Activity, Bell, Command, RefreshCw } from "lucide-react";
import { ReactNode } from "react";

import { SalesRep } from "@/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";

type AppShellProps = {
  query: string;
  onQueryChange: (value: string) => void;
  salesReps: SalesRep[];
  selectedRepId: string;
  onRepChange: (repId: string) => void;
  onRefresh: () => void;
  healthLoading: boolean;
  blockingMessage: string | null;
  error: string | null;
  children: ReactNode;
};

export default function AppShell({
  query,
  onQueryChange,
  salesReps,
  selectedRepId,
  onRepChange,
  onRefresh,
  healthLoading,
  blockingMessage,
  error,
  children
}: AppShellProps) {
  return (
    <div className="premium-shell animate-fade-in">
      <header className="mb-5">
        <div className="glass-card relative overflow-hidden rounded-3xl border-white/60 p-4 sm:p-5">
          <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-primary/[0.10] via-transparent to-secondary/25" />
          <div className="relative flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-3">
              <span className="inline-flex items-center gap-2 rounded-full bg-primary/10 px-3 py-1 text-xs font-semibold uppercase tracking-[0.14em] text-primary">
                <Activity className="h-3.5 w-3.5" />
                NBA Command Center
              </span>
              <span className="rounded-full bg-muted/80 px-3 py-1 text-xs text-muted-foreground">
                Updated every 4 hours
              </span>
            </div>
            <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_220px_auto]">
              <div className="relative">
                <Command className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  value={query}
                  onChange={(event) => onQueryChange(event.target.value)}
                  placeholder="Search HCPs, institutions, or specialties"
                  className="pl-9"
                />
              </div>
              <Select
                value={selectedRepId}
                onChange={(event) => onRepChange(event.target.value)}
                disabled={salesReps.length === 0}
              >
                {salesReps.map((rep) => (
                  <option key={rep.rep_id} value={rep.rep_id}>
                    {rep.rep_name ? `${rep.rep_name} (${rep.rep_id})` : rep.rep_id}
                  </option>
                ))}
                {salesReps.length === 0 ? <option value={selectedRepId}>{selectedRepId}</option> : null}
              </Select>
              <div className="flex items-center justify-end gap-2">
                <Button
                  variant="outline"
                  size="icon"
                  aria-label="Refresh dashboard"
                  onClick={onRefresh}
                >
                  <RefreshCw className="h-4 w-4" />
                </Button>
                <Button variant="outline" size="icon" aria-label="Notifications">
                  <Bell className="h-4 w-4" />
                </Button>
                <div className="grid h-10 w-10 place-items-center rounded-full bg-slate-900 text-sm font-semibold text-slate-100">
                  JR
                </div>
              </div>
            </div>
          </div>
        </div>
      </header>

      {healthLoading ? (
        <p className="mb-3 text-sm text-muted-foreground">Checking command center readiness...</p>
      ) : null}
      {blockingMessage ? (
        <div className="mb-3 rounded-xl border border-danger/35 bg-danger/5 px-4 py-3 text-sm text-danger">
          {blockingMessage}
        </div>
      ) : null}
      {error ? <div className="mb-3 rounded-xl border border-danger/35 bg-danger/5 px-4 py-3 text-sm text-danger">{error}</div> : null}

      {children}
    </div>
  );
}
