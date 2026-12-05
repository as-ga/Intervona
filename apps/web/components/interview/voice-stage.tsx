"use client";


import * as React from "react";
import { useVoiceAssistant, BarVisualizer } from "@livekit/components-react";
import type { AgentState } from "@livekit/components-react";
import { AvatarStage } from "@/components/avatar/avatar-stage";
import type { AvatarState } from "@/components/avatar/avatar-stage";
import type { Persona } from "@/lib/personas";
import { cn } from "@/lib/cn";

export function agentStateToAvatarState(state: AgentState): AvatarState {
  switch (state) {
    case "listening":
    case "thinking":
    case "speaking":
      return state;
    default:
      return "idle";
  }
}

function AccentVisualizer({
  state,
  track,
}: {
  state: AgentState;
  track: React.ComponentProps<typeof BarVisualizer>["track"];
}) {
  return (
    <div
      className="pointer-events-none absolute inset-x-0 bottom-0 z-10 flex h-20 items-end justify-center gap-1 px-6 pb-5"
      aria-hidden
    >
      <BarVisualizer
        state={state}
        track={track}
        barCount={7}
        options={{ minHeight: 8, maxHeight: 80 }}
        className="flex h-full w-32 items-end justify-center gap-[3px] [&>span]:w-1.5 [&>span]:rounded-full [&>span]:bg-faint [&>span[data-lk-highlighted=true]]:bg-accent"
      />
    </div>
  );
}

export function waitingStatusFor(state: AgentState, name: string): string {
  switch (state) {
    case "thinking":
      return "Preparing your first question…";
    case "listening":
    case "initializing":
      return `${name} is getting ready…`;
    default:
      return "Connecting your interviewer…";
  }
}

function WaitingOverlay({ label }: { label: string }) {
  return (
    <div className="pointer-events-none absolute inset-x-0 bottom-20 z-20 flex justify-center px-6">
      <div
        role="status"
        aria-live="polite"
        className={cn(
          "inline-flex items-center gap-2.5 rounded-full border border-line",
          "bg-paper/90 px-4 py-2 backdrop-blur-sm",
        )}
      >
        <span className="relative flex h-2 w-2" aria-hidden>
          <span className="absolute inline-flex h-full w-full rounded-full bg-accent opacity-60 motion-safe:animate-ping" />
          <span className="relative inline-flex h-2 w-2 rounded-full bg-accent" />
        </span>
        <span className="text-[13px] text-ink-soft">{label}</span>
      </div>
    </div>
  );
}

export interface VoiceStageProps {
  persona: Persona;
  className?: string;
}

export function VoiceStage({ persona, className }: VoiceStageProps) {
  const { state, audioTrack } = useVoiceAssistant();
  const avatarState = agentStateToAvatarState(state);

  const [hasSpoken, setHasSpoken] = React.useState(false);
  React.useEffect(() => {
    if (state === "speaking") setHasSpoken(true);
  }, [state]);

  return (
    <div className={cn("relative", className)}>
      <AvatarStage persona={persona} state={avatarState} className="aspect-[16/10] max-h-[52vh]" />
      {audioTrack && <AccentVisualizer state={state} track={audioTrack} />}
      {!hasSpoken && (
        <WaitingOverlay label={waitingStatusFor(state, persona.name)} />
      )}
    </div>
  );
}

export function StagePreview({ persona, className }: VoiceStageProps) {
  return (
    <div className={cn("relative", className)}>
      <AvatarStage persona={persona} state="idle" className="aspect-[16/10] max-h-[52vh]" />
    </div>
  );
}
