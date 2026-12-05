"use client";


import * as React from "react";
import { cn } from "@/lib/cn";
import { useMessages } from "@/lib/i18n/client";
import { t } from "@/lib/i18n";

export type TurnRole = "interviewer" | "candidate";

export interface Turn {
  id: string;
  role: TurnRole;
  text: string;
}

export interface TranscriptPanelProps {
  turns: Turn[];
  live?: boolean;
  className?: string;
  scrollRegionRef?: React.Ref<HTMLDivElement>;
}

export function TranscriptPanel({
  turns,
  live = false,
  className,
  scrollRegionRef,
}: TranscriptPanelProps) {
  const messages = useMessages();
  const scrollRef = React.useRef<HTMLDivElement>(null);

  const setRefs = React.useCallback(
    (el: HTMLDivElement | null) => {
      scrollRef.current = el;
      if (typeof scrollRegionRef === "function") {
        scrollRegionRef(el);
      } else if (scrollRegionRef) {
        scrollRegionRef.current = el;
      }
    },
    [scrollRegionRef],
  );

  const prefersReducedMotion =
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  React.useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTo({
      top: el.scrollHeight,
      behavior: prefersReducedMotion ? "auto" : "smooth",
    });
    // Pin the transcript only when turns change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [turns]);

  return (
    <div
      className={cn(
        "flex h-full min-h-0 flex-col overflow-hidden rounded-card border border-line",
        "bg-paper/70 backdrop-blur-md",
        className,
      )}
    >
      <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
        <span className="font-mono text-[10px] tracking-[0.14em] text-faint">
          {t(messages, "interview.transcript").toUpperCase()}
        </span>
        {live && (
          <span className="flex items-center gap-1.5 font-mono text-[10px] tracking-[0.12em] text-muted">
            <span
              className="h-1.5 w-1.5 rounded-full bg-accent motion-safe:animate-pulse"
              aria-hidden
            />
            {t(messages, "interview.live").toUpperCase()}
          </span>
        )}
      </div>

      <div
        ref={setRefs}
        className={cn(
          "flex-1 space-y-3.5 overflow-y-auto px-4 py-4",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-inset",
        )}
        aria-label={t(messages, "interview.transcript")}
        role="log"
        aria-live="polite"
        tabIndex={0}
      >
        {turns.length === 0 ? (
          <p className="text-[13px] leading-relaxed text-faint">
            {t(messages, "interview.transcriptEmpty")}
          </p>
        ) : (
          turns.map((turn) => (
            <div key={turn.id} className="flex flex-col gap-1">
              <span
                className={cn(
                  "font-mono text-[10px] tracking-[0.1em]",
                  turn.role === "candidate" ? "text-accent" : "text-faint",
                )}
              >
                {(turn.role === "candidate"
                  ? t(messages, "interview.roleYou")
                  : t(messages, "interview.roleInterviewer")
                ).toUpperCase()}
              </span>
              <p
                className={cn(
                  "text-[14px] leading-relaxed",
                  turn.role === "candidate" ? "text-ink" : "text-ink-soft",
                )}
              >
                {turn.text}
              </p>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
