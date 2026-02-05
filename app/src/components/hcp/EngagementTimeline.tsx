import { CalendarClock, Mail, PhoneCall, Presentation, Tv } from "lucide-react";

import { Hcp, SignalsResponse } from "@/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

type EngagementTimelineProps = {
  selected: Hcp | null;
  signals: SignalsResponse | null;
  loading: boolean;
};

export default function EngagementTimeline({
  selected,
  signals,
  loading
}: EngagementTimelineProps) {
  if (!selected) {
    return null;
  }

  const rows = [
    {
      icon: <Mail className="h-4 w-4 text-primary" />,
      label: "Email touches (3M)",
      value: loading ? "Loading..." : String(signals?.emails_last_3m ?? "-")
    },
    {
      icon: <PhoneCall className="h-4 w-4 text-primary" />,
      label: "Calls completed (3M)",
      value: loading ? "Loading..." : String(signals?.calls_last_3m ?? "-")
    },
    {
      icon: <Presentation className="h-4 w-4 text-primary" />,
      label: "Field visits (3M)",
      value: loading ? "Loading..." : String(signals?.visits_last_3m ?? "-")
    },
    {
      icon: <Tv className="h-4 w-4 text-primary" />,
      label: "Content downloads (3M)",
      value: loading ? "Loading..." : String(signals?.content_downloads_last_3m ?? "-")
    },
    {
      icon: <CalendarClock className="h-4 w-4 text-primary" />,
      label: "Next suggested touch",
      value: loading ? "Loading..." : signals?.next_event_date || selected.next_event_date || "-"
    }
  ];

  return (
    <Card>
      <CardHeader>
        <CardTitle>Engagement Timeline</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2.5">
        {rows.map((row) => (
          <div
            key={row.label}
            className="flex items-center justify-between rounded-lg border border-input bg-white/80 px-3 py-2"
          >
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              {row.icon}
              {row.label}
            </div>
            <span className="text-sm font-semibold text-foreground">{row.value}</span>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}
