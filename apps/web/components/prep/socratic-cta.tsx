import Link from "next/link";
import { Mic, ArrowRight } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { buttonClasses } from "@/components/ui/button";
import { Eyebrow } from "@/components/ui/eyebrow";

export function SocraticCta({ sessionId }: { sessionId: string | null }) {
  return (
    <Card className="bg-ink text-white">
      <CardContent className="flex flex-col gap-5 py-6 md:flex-row md:items-center md:justify-between">
        <div className="flex items-start gap-4">
          <span
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-white/10"
            aria-hidden
          >
            <Mic className="h-5 w-5 text-white" />
          </span>
          <div>
            <Eyebrow className="text-white/60">Voice · Socratic mode</Eyebrow>
            <h3 className="mt-1.5 font-serif text-xl text-white">
              Talk it through, out loud
            </h3>
            <p className="mt-1 max-w-xl text-[14px] leading-relaxed text-white/70">
              {sessionId
                ? "Work through a topic from your report with short questions and spoken hints."
                : "Finish an interview to practice topics from your report with the voice coach."}
            </p>
          </div>
        </div>

        {sessionId && (
          <Link
            href={`/interview/${encodeURIComponent(sessionId)}?mode=socratic`}
            className={buttonClasses({
              variant: "out",
              className: "shrink-0 border-white/30 text-white hover:bg-white/10",
            })}
          >
            Start Socratic session
            <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
        )}
      </CardContent>
    </Card>
  );
}
