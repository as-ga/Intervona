import { z } from "zod";
import { InterviewContextSchema, ScoreCardSchema } from "@intervona/shared";

export const SessionViewSchema = z.object({
  session_id: z.string(),
  status: z.enum([
    "prep",
    "ready",
    "rejected",
    "error",
    "complete",
    "no_answers",
  ]),
  progress: z.array(z.string()),
  prep_warnings: z.array(z.string()),
  context: InterviewContextSchema.nullable(),
  scorecard: ScoreCardSchema.nullish(),
});
export type SessionView = z.infer<typeof SessionViewSchema>;

export type ClientSessionStatus =
  SessionView["status"] | "not_found" | "stalled";
export type ClientSessionView = Omit<SessionView, "status"> & {
  status: ClientSessionStatus;
};

export interface PrepStep {
  key: string;
  label: string;
}

export const PREP_STEPS: readonly PrepStep[] = [
  { key: "cv_analysis", label: "Reading your CV" },
  { key: "jd_analysis", label: "Analyzing the job description" },
  { key: "company_research", label: "Researching {company}" },
  { key: "gap_matching", label: "Matching your fit" },
  { key: "question_planner", label: "Planning your interview" },
] as const;

const NOT_FOUND_AFTER = 3;

const POLL_DEADLINE_MS = 15 * 60 * 1000;

const pollStates = new Map<
  string,
  { startedAt: number; consecutive404: number }
>();

export function resetSessionPolling(id: string): void {
  pollStates.delete(id);
}

function fallbackView(
  id: string,
  status: ClientSessionStatus = "prep"
): ClientSessionView {
  return {
    session_id: id,
    status,
    progress: [],
    prep_warnings: [],
    context: null,
    scorecard: null,
  };
}

export async function fetchSessionView(id: string): Promise<ClientSessionView> {
  let state = pollStates.get(id);
  if (!state) {
    state = { startedAt: Date.now(), consecutive404: 0 };
    pollStates.set(id, state);
  }
  const pastDeadline = Date.now() - state.startedAt > POLL_DEADLINE_MS;

  try {
    const res = await fetch(`/api/session/${encodeURIComponent(id)}`, {
      cache: "no-store",
    });

    if (res.status === 404) {
      state.consecutive404 += 1;
      if (state.consecutive404 >= NOT_FOUND_AFTER) {
        return fallbackView(id, "not_found");
      }
      return fallbackView(id, pastDeadline ? "stalled" : "prep");
    }
    state.consecutive404 = 0;

    const json: unknown = await res.json();
    const parsed = SessionViewSchema.safeParse(json);
    if (parsed.success) {
      if (parsed.data.status === "prep" && pastDeadline) {
        return { ...parsed.data, status: "stalled" };
      }
      return parsed.data;
    }
    return fallbackView(id, pastDeadline ? "stalled" : "prep");
  } catch {
    return fallbackView(id, pastDeadline ? "stalled" : "prep");
  }
}
