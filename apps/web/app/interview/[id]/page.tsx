import { notFound } from "next/navigation";
import {
  isLiveKitConfigured,
  serverEnv,
} from "@/lib/env";
import { createInterviewToken } from "@/lib/livekit";
import { getPersona } from "@/lib/personas";
import { SessionViewSchema, type SessionView } from "@/lib/session";
import { LiveRoom } from "@/components/interview/live-room";

export const dynamic = "force-dynamic";


async function loadSession(id: string): Promise<SessionView | null> {
  try {
    const res = await fetch(
      `${serverEnv.agentApiUrl}/api/session/${encodeURIComponent(id)}`,
      { cache: "no-store", signal: AbortSignal.timeout(15_000) },
    );
    if (!res.ok) return null;
    const parsed = SessionViewSchema.safeParse(await res.json());
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}

export default async function InterviewPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ persona?: string; mode?: string }>;
}) {
  const { id } = await params;
  const { persona: personaId, mode } = await searchParams;
  const isCoaching = mode === "socratic";
  const identity = `dev-${id}`;

  const persona = getPersona(personaId);

  let token: string | null = null;
  let url: string | null = null;
  if (isLiveKitConfigured()) {
    const session = await loadSession(id);
    if (!session || session.session_id !== id) notFound();

    // Verify session state before granting room access.
    const JOINABLE = new Set(["prep", "ready"]);
    const canJoin = isCoaching
      ? session.status === "complete" && Boolean(session.scorecard)
      : JOINABLE.has(session.status);
    if (!canJoin) {
      return (
        <LiveRoom
          sessionId={id}
          persona={persona}
          token={null}
          url={null}
          previewReason="ended"
        />
      );
    }

    const room = isCoaching ? `coach-${id}` : id;
    const minted = await createInterviewToken({
      room,
      sessionId: id,
      identity,
      metadata: { session_id: id },
    });
    token = minted.token;
    url = minted.url;
  }

  return <LiveRoom sessionId={id} persona={persona} token={token} url={url} isCoaching={isCoaching} />;
}
