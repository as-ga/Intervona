import Link from "next/link";
import { RefreshCw, ArrowRight } from "lucide-react";
import { AppHeader } from "@/components/ui/app-header";
import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { LanguageToggle } from "@/components/language-toggle";
import type { StudyModule } from "@intervona/shared";
import { serverEnv } from "@/lib/env";
import { SessionViewSchema, type SessionView } from "@/lib/session";
import { SAMPLE_SCORECARD } from "@/lib/sample-scorecard";
import { SAMPLE_STUDY_PLAN, type Flashcard, type MasteryGraph } from "@/lib/sample-mastery";
import { requestCoachPlan } from "@/lib/api";
import { StudyPlan } from "@/components/prep/study-plan";
import { GroundedChat } from "@/components/prep/grounded-chat";
import { Flashcards } from "@/components/prep/flashcards";
import { MasteryGraphView } from "@/components/prep/mastery-graph";
import { SocraticCta } from "@/components/prep/socratic-cta";

// must not be statically prerendered.
export const dynamic = "force-dynamic";

/** Load a completed interview when the prep workspace is opened from its report. */
async function loadSession(id: string): Promise<SessionView | null> {
  try {
    const res = await fetch(
      `${serverEnv.agentApiUrl}/api/session/${encodeURIComponent(id)}`,
      { cache: "no-store", signal: AbortSignal.timeout(15_000) }
    );
    if (!res.ok) return null;
    const parsed = SessionViewSchema.safeParse(await res.json());
    if (!parsed.success) return null;
    return parsed.data;
  } catch {
    return null;
  }
}

/**
 * Prep Coach (WP-4). The closed-loop study surface: it turns the last
 * interview's `weak_competencies` into an ordered study plan, a grounded RAG
 * chat, a spaced-repetition deck, a mastery graph, and a voice Socratic mode —
 * then loops the learner back into a new mock.
 *
 * Server shell: auth-gates only when Supabase is configured (offline it
 * proceeds), then composes the client islands. The report's "Coach me" CTA
 * links here with `?session=`, so the plan is built from THAT interview's real
 * scorecard; the sample card is ONLY the no-session (or lookup-miss) fallback,
 * and is labeled as a preview.
 */
export default async function PrepPage({
  searchParams,
}: {
  searchParams: Promise<{ session?: string | string[]; module?: string | string[] }>;
}) {
  // No auth gate — OSS runs without sign-in.
  const params = await searchParams;
  const sessionId =
    typeof params.session === "string" && params.session
      ? params.session
      : null;

  // Weak areas come from the linked interview's real scorecard when present;
  // otherwise fall back to the clearly-labeled sample.
  const session = sessionId ? await loadSession(sessionId) : null;
  const real = session?.scorecard ?? null;
  const scorecard = real ?? SAMPLE_SCORECARD;
  const isSample = real === null;
  const weakAreas = scorecard.weak_competencies;

  // Build the real study plan from the scorecard via the coach agent. Falls back
  // to the StudyPlan component's sample modules if the agent is unreachable.
  let studyModules: StudyModule[] | undefined = real ? [] : undefined;
  try {
    const plan = await requestCoachPlan(scorecard);
    studyModules = plan.modules;
  } catch {
    // Agent down / offline dev — StudyPlan renders its default sample modules.
  }

  const selectedModule = (studyModules ?? SAMPLE_STUDY_PLAN).find(
    (module) => module.id === params.module
  );

  let cards: Flashcard[] | undefined;
  let graph: MasteryGraph | undefined;
  if (real) {
    const questions = new Map(session?.context?.plan.questions.map((q) => [q.id, q]));
    cards = real.model_answers.flatMap((modelAnswer) => {
      const question = questions.get(modelAnswer.question_id);
      const front = question?.text.en;
      return question && front ? [{
        id: question.id,
        competency: question.target_competency,
        front,
        back: modelAnswer.answer,
      }] : [];
    });
    if (cards.length === 0) {
      cards = real.competency_scores.filter((score) => score.evidence.trim()).map((score) => ({
        id: `feedback-${score.competency}`,
        competency: score.competency,
        front: `What feedback did you receive on ${score.competency}?`,
        back: score.evidence,
      }));
    }
    const mastery = { weak: "learning", developing: "shaky", solid: "shaky", strong: "mastered" } as const;
    graph = {
      nodes: real.competency_scores.map((score, index) => ({
        id: score.competency,
        label: score.competency,
        state: mastery[score.level],
        x: (index % 2) * 260,
        y: Math.floor(index / 2) * 120,
      })),
      edges: [],
    };
  }

  return (
    <main className="mx-auto max-w-[1100px] px-6 py-12">
      {/* Header */}
      <AppHeader
        label="Prep coach"
        action={<div className="flex items-center gap-3">
          {isSample && <Badge variant="outline">Preview (sample data)</Badge>}
          <LanguageToggle />
        </div>}
      />

      <div className="mt-10">
        <h1 className="serif text-4xl text-ink sm:text-5xl">Your practice workspace</h1>
        <p className="mt-2 max-w-2xl text-[15px] leading-relaxed text-muted">
          {isSample ? (
            <>
              Here&apos;s how the coach works, shown with sample weak areas —
              finish an interview and open the coach from your report to get
              your real plan.
            </>
          ) : (
            <>
              Your interview surfaced a few weak areas. Here&apos;s the plan to
              close them — study, drill, talk it through, then run it back.
            </>
          )}
        </p>
      </div>

      {/* Loop-back banner */}
      <section className="mt-6">
        <div className="flex flex-col items-start gap-4 rounded-card border border-line bg-accent-soft px-6 py-5 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <RefreshCw
              className="mt-0.5 h-5 w-5 shrink-0 text-accent"
              aria-hidden
            />
            <div>
              <h2 className="font-serif text-lg text-ink">
                Turn weak areas into your next mock
              </h2>
              <p className="mt-0.5 text-[13.5px] text-muted">
                The fastest way to improve is to study, then test under
                pressure. Loop straight back into a tailored interview.
              </p>
            </div>
          </div>
          <Link
            href="/setup"
            className={buttonClasses({ className: "sm:shrink-0" })}
          >
            Start a new mock
            <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
        </div>
      </section>

      {/* Study plan + grounded chat side by side on wide screens */}
      <section className="mt-10 grid gap-8 lg:grid-cols-[1.15fr_1fr]">
        <StudyPlan modules={studyModules} weakAreas={weakAreas} sessionId={sessionId} />
        <div id="study-chat">
          <GroundedChat
            key={selectedModule?.id}
            sessionId={sessionId}
            initialQuestion={selectedModule ? `Help me practice ${selectedModule.competency}.` : ""}
          />
        </div>
      </section>

      {/* Flashcards + mastery graph */}
      <section className="mt-12 grid gap-10 lg:grid-cols-2">
        <Flashcards key={sessionId ?? "preview"} cards={cards} />
        <MasteryGraphView graph={graph} />
      </section>

      {/* Voice Socratic mode */}
      <section className="mt-12">
        <SocraticCta sessionId={real ? sessionId : null} />
      </section>
    </main>
  );
}
