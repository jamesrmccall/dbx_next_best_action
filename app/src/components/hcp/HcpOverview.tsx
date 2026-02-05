import { Building2, CalendarClock, Gauge, HeartPulse, Target } from "lucide-react";
import { ReactNode } from "react";

import { Hcp, SignalsResponse } from "@/api";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";

type HcpOverviewProps = {
  selected: Hcp | null;
  signals: SignalsResponse | null;
  loading: boolean;
};

function formatPct(value?: number) {
  if (value === undefined || value === null) return "-";
  return `${(value * 100).toFixed(1)}%`;
}

function trendValues(signals: SignalsResponse | null) {
  if (signals?.trx_trend_6m && signals.trx_trend_6m.length > 0) return signals.trx_trend_6m;
  const current = signals?.trx_last_3m ?? 0;
  return [current * 0.65, current * 0.72, current * 0.78, current * 0.81, current * 0.91, current];
}

export default function HcpOverview({ selected, signals, loading }: HcpOverviewProps) {
  if (!selected) {
    return (
      <Card>
        <CardContent className="p-6">
          <p className="text-sm text-muted-foreground">Select a contact to view account context and recommendations.</p>
        </CardContent>
      </Card>
    );
  }

  const trend = trendValues(signals);
  const trendMax = Math.max(...trend, 1);
  const trendMin = Math.min(...trend, trendMax);
  const trendDelta = trend[trend.length - 1] - trend[0];

  return (
    <Card className="overflow-hidden">
      <CardContent className="space-y-5 p-6">
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
          <div>
            <h2 className="font-serif text-2xl text-balance">{selected.name}</h2>
            <p className="mt-1 text-sm text-muted-foreground">{selected.specialty}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Badge variant="default">{selected.segment}</Badge>
              {selected.risk_band ? <Badge variant="warning">{selected.risk_band} risk</Badge> : null}
              {selected.preferred_channel ? <Badge variant="muted">{selected.preferred_channel}</Badge> : null}
            </div>
          </div>
          <div className="rounded-xl border border-input bg-white/75 px-4 py-3 text-right">
            <p className="text-xs uppercase tracking-[0.12em] text-muted-foreground">Priority Score</p>
            <p className="text-2xl font-extrabold text-primary">{Math.round(selected.priority_score ?? 0)}</p>
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Metric icon={<Building2 className="h-4 w-4" />} label="Institution" value={selected.institution} />
          <Metric
            icon={<CalendarClock className="h-4 w-4" />}
            label="Last touch"
            value={selected.lastInteraction || "No recent touchpoint"}
          />
          <Metric
            icon={<Target className="h-4 w-4" />}
            label="Intent score"
            value={loading ? "Loading..." : String(Math.round(signals?.intent_score ?? selected.intent_score ?? 0))}
          />
          <Metric
            icon={<HeartPulse className="h-4 w-4" />}
            label="3m Rx growth"
            value={loading ? "Loading..." : formatPct(signals?.trx_growth_pct)}
          />
        </div>

        <div className="rounded-2xl border border-input bg-muted/20 p-4">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <Gauge className="h-4 w-4 text-primary" />
              Rx Momentum (6M Trend)
            </div>
            <span className={`text-xs font-semibold ${trendDelta < 0 ? "text-danger" : "text-emerald-600"}`}>
              {trendDelta < 0 ? "Declining" : "Improving"}
            </span>
          </div>
          <div className="flex h-16 items-end gap-1">
            {trend.map((value, index) => {
              const normalized = trendMax === trendMin ? 0.8 : (value - trendMin) / (trendMax - trendMin);
              const height = 18 + normalized * 42;
              return (
                <span
                  key={`${value}-${index}`}
                  className="w-full rounded-md bg-gradient-to-t from-primary/80 to-primary/35"
                  style={{ height }}
                />
              );
            })}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function Metric({ icon, label, value }: { icon: ReactNode; label: string; value: string }) {
  return (
    <div className="rounded-xl border border-input bg-white/75 p-3">
      <div className="mb-2 flex items-center gap-1.5 text-xs uppercase tracking-[0.1em] text-muted-foreground">
        {icon}
        {label}
      </div>
      <p className="text-sm font-semibold text-foreground">{value}</p>
    </div>
  );
}
