import type { CoachReply, Citation, Language } from "@intervona/shared";

export type { CoachReply, Citation };

export async function askCoach(
  query: string,
  lang: Language = "en",
  sessionId = "anonymous"
): Promise<CoachReply> {
  const res = await fetch("/api/coach/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, query, lang }),
  });

  if (!res.ok) {
    throw new Error(`Coach chat failed (${res.status})`);
  }

  return (await res.json()) as CoachReply;
}
