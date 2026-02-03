export type Hcp = {
  hcp_id: string;
  name: string;
  specialty: string;
  institution: string;
  lastInteraction: string;
  segment: string;
};

export type NbaResponse = {
  action?: string;
  confidence?: number;
  rationale?: string;
  talking_points?: string[];
  raw?: string;
};

export type EmailResponse = {
  subject?: string;
  greeting?: string;
  body?: string;
  cta?: string;
  closing?: string;
  raw?: string;
};

const mockContacts: Hcp[] = Array.from({ length: 12 }).map((_, i) => ({
  hcp_id: `HCP-${String(i + 1).padStart(5, "0")}`,
  name: `Dr. Demo ${i + 1}`,
  specialty: ["Cardiology", "Endocrinology", "Primary Care"][i % 3],
  institution: "City Medical Center",
  lastInteraction: ["Positive", "Neutral", "Negative"][i % 3],
  segment: ["Growth", "Stable", "At-Risk"][i % 3]
}));

export async function fetchContacts(): Promise<Hcp[]> {
  try {
    const res = await fetch("/api/contacts");
    if (!res.ok) {
      throw new Error("Contacts API not available");
    }
    return await res.json();
  } catch {
    return mockContacts;
  }
}

export async function fetchNba(hcpId: string): Promise<NbaResponse> {
  const res = await fetch(`/api/nba?hcp_id=${encodeURIComponent(hcpId)}`);
  if (!res.ok) {
    throw new Error("NBA API failed");
  }
  return await res.json();
}

export async function fetchEmail(hcpId: string, actionHint?: string): Promise<EmailResponse> {
  const url = new URL("/api/email", window.location.origin);
  url.searchParams.set("hcp_id", hcpId);
  if (actionHint) {
    url.searchParams.set("action_hint", actionHint);
  }
  const res = await fetch(url.toString());
  if (!res.ok) {
    throw new Error("Email API failed");
  }
  return await res.json();
}
