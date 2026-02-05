import { Sparkles, Wand2 } from "lucide-react";

import { EmailResponse, NbaResponse, SignalsResponse } from "@/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

type SignalsCardsProps = {
  signals: SignalsResponse | null;
  loading: boolean;
  ready: boolean;
  nba: NbaResponse | null;
  email: EmailResponse | null;
  runStatus: "idle" | "running" | "failed" | "completed";
  panelMode: "nba" | "email";
  onGenerateNba: () => void;
  onGenerateEmail: () => void;
};

const actionLabels: Record<string, string> = {
  Email: "Send a tailored email",
  Call: "Place a consult call",
  Visit: "Schedule a field visit",
  Deprioritize: "Deprioritize this cycle"
};

export default function SignalsCards({
  signals,
  loading,
  ready,
  nba,
  email,
  runStatus,
  panelMode,
  onGenerateNba,
  onGenerateEmail
}: SignalsCardsProps) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle>Signals Snapshot</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <SignalRow label="3M TRx Volume" value={loading ? "Loading..." : String(signals?.trx_last_3m ?? "-")} />
          <SignalRow label="3M NRx Volume" value={loading ? "Loading..." : String(signals?.nrx_last_3m ?? "-")} />
          <SignalRow label="Site Visits" value={loading ? "Loading..." : String(signals?.site_visits_last_3m ?? "-")} />
          <SignalRow
            label="Webinar Signups"
            value={loading ? "Loading..." : String(signals?.webinar_signups_last_3m ?? "-")}
          />
          <SignalRow label="Preferred Channel" value={loading ? "Loading..." : signals?.preferred_channel || "-"} />
          <SignalRow
            label="Days Since Last Touch"
            value={loading ? "Loading..." : String(signals?.days_since_last_touch ?? "-")}
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center justify-between">
            Next Best Action
            <Badge variant="muted">AI-assisted</Badge>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="rounded-xl border border-input bg-muted/30 p-3">
            <p className="text-sm font-semibold text-foreground">
              {nba?.action ? actionLabels[nba.action] || nba.action : "Generate recommendation"}
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              {nba?.rationale || "We will summarize engagement context and suggest a best next move."}
            </p>
          </div>

          <Button
            className="w-full gap-2"
            onClick={onGenerateNba}
            disabled={!ready || runStatus === "running"}
          >
            <Sparkles className="h-4 w-4" />
            {runStatus === "running" && panelMode === "nba" ? "Generating NBA..." : "Generate NBA"}
          </Button>

          <div className="rounded-xl border border-input bg-white/70 p-3">
            <p className="text-sm font-semibold text-foreground">{email?.subject || "Draft email preview"}</p>
            <p className="mt-1 line-clamp-4 text-sm text-muted-foreground">
              {email?.body || "Generate a personalization-aware email once your NBA is ready."}
            </p>
          </div>
          <Button
            variant="secondary"
            className="w-full gap-2"
            onClick={onGenerateEmail}
            disabled={!ready || runStatus === "running"}
          >
            <Wand2 className="h-4 w-4" />
            {runStatus === "running" && panelMode === "email" ? "Generating email..." : "Generate Email Draft"}
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}

function SignalRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between rounded-lg border border-input bg-white/80 px-3 py-2">
      <span className="text-xs uppercase tracking-[0.08em] text-muted-foreground">{label}</span>
      <span className="text-sm font-semibold text-foreground">{value}</span>
    </div>
  );
}
