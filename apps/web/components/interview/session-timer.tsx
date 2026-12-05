"use client";


import * as React from "react";
import { cn } from "@/lib/cn";
import { useMessages } from "@/lib/i18n/client";
import { t } from "@/lib/i18n";

export interface SessionTimerProps {
  running: boolean;
  className?: string;
}

function format(totalSeconds: number): string {
  const m = Math.floor(totalSeconds / 60);
  const s = totalSeconds % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function SessionTimer({ running, className }: SessionTimerProps) {
  const messages = useMessages();
  const [seconds, setSeconds] = React.useState(0);
  const startedAtRef = React.useRef<number | null>(null);
  const baseRef = React.useRef(0);

  React.useEffect(() => {
    if (!running) {
      baseRef.current = seconds;
      startedAtRef.current = null;
      return;
    }
    startedAtRef.current = Date.now();
    const id = window.setInterval(() => {
      const started = startedAtRef.current;
      if (started == null) return;
      const elapsed = Math.floor((Date.now() - started) / 1000);
      setSeconds(baseRef.current + elapsed);
    }, 500);
    return () => window.clearInterval(id);
    // `seconds` is intentionally omitted: we snapshot it into baseRef on stop.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);

  return (
    <div
      className={cn(
        "inline-flex items-center gap-2 rounded-full border border-line",
        "bg-paper/70 px-3 py-1 backdrop-blur-sm",
        className,
      )}
      role="timer"
      aria-label={t(messages, "interview.elapsed")}
    >
      <span
        className={cn(
          "h-1.5 w-1.5 rounded-full",
          running ? "bg-accent" : "bg-faint",
        )}
        aria-hidden
      />
      <span className="font-mono text-[12px] tabular-nums tracking-[0.08em] text-muted">
        {format(seconds)}
      </span>
    </div>
  );
}
