"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

export function ScoringPoll({
  intervalMs = 2500,
  stopAfterMs = 120_000,
  stalledMessage,
}: {
  intervalMs?: number;
  stopAfterMs?: number;
  stalledMessage?: string;
}) {
  const router = useRouter();
  const [stalled, setStalled] = useState(false);

  useEffect(() => {
    if (stalled) return;
    const poll = setInterval(() => router.refresh(), intervalMs);
    const deadline = setTimeout(() => setStalled(true), stopAfterMs);
    return () => {
      clearInterval(poll);
      clearTimeout(deadline);
    };
  }, [router, intervalMs, stopAfterMs, stalled]);

  if (!stalled || !stalledMessage) return null;
  return (
    <p
      role="status"
      className="mt-2 max-w-sm text-sm leading-relaxed text-muted"
    >
      {stalledMessage}
    </p>
  );
}
