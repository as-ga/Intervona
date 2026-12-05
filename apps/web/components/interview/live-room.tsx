"use client";


import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  LiveKitRoom,
  RoomAudioRenderer,
  StartAudio,
  useConnectionState,
  useLocalParticipant,
  useTranscriptions,
  useVoiceAssistant,
} from "@livekit/components-react";
import {
  ConnectionState,
  DisconnectReason,
  MediaDeviceFailure,
} from "livekit-client";
import "@livekit/components-styles";

import type { Persona } from "@/lib/personas";
import { cn } from "@/lib/cn";
import { useMessages } from "@/lib/i18n/client";
import { t, type Dictionary } from "@/lib/i18n";
import { VoiceStage, StagePreview } from "@/components/interview/voice-stage";
import {
  TranscriptPanel,
  type Turn,
} from "@/components/interview/transcript-panel";
import { ControlBar } from "@/components/interview/control-bar";
import { SessionTimer } from "@/components/interview/session-timer";
import { TextFallback } from "@/components/interview/text-fallback";
import { BrandMark } from "@/components/ui/brand-mark";

// LiveKit’s agent consumes typed answers on this text-stream topic.
const AGENT_CHAT_TOPIC = "lk.chat";

const SAMPLE_TURNS: Turn[] = [
  {
    id: "s1",
    role: "interviewer",
    text: "Thanks for joining. To start, walk me through a project you're proud of and the part you personally owned.",
  },
  {
    id: "s2",
    role: "candidate",
    text: "Sure. I led the migration of our checkout service off a monolith — I owned the rollout plan and the fallback path.",
  },
  {
    id: "s3",
    role: "interviewer",
    text: "What was the riskiest part of that rollout, and how did you de-risk it?",
  },
];

export interface LiveRoomProps {
  sessionId: string;
  persona: Persona;
  token: string | null;
  url: string | null;
  previewReason?: "unconfigured" | "ended";
  isCoaching?: boolean;
}

function describeMicFailure(
  messages: Dictionary,
  failure?: MediaDeviceFailure
): string {
  switch (failure) {
    case MediaDeviceFailure.PermissionDenied:
      return t(messages, "interview.micBlocked");
    case MediaDeviceFailure.NotFound:
      return t(messages, "interview.micNotFound");
    case MediaDeviceFailure.DeviceInUse:
      return t(messages, "interview.micInUse");
    default:
      return t(messages, "interview.micUnknown");
  }
}

function ErrorNotice({
  title,
  message,
  action,
}: {
  title: string;
  message: string;
  action?: React.ReactNode;
}) {
  return (
    <div
      role="alert"
      aria-live="assertive"
      className={cn(
        "mx-auto mt-6 w-full max-w-xl rounded-card border border-accent/40",
        "bg-paper/80 px-4 py-3 text-center backdrop-blur-sm"
      )}
    >
      <p className="text-[13px] font-medium text-ink">{title}</p>
      <p className="mt-1 text-[13px] leading-relaxed text-ink-soft">
        {message}
      </p>
      {action ? <div className="mt-3 flex justify-center">{action}</div> : null}
    </div>
  );
}


function Scaffold({
  persona,
  stage,
  transcript,
  timer,
  controls,
  textFallback,
  notice,
  title = "Live interview",
}: {
  persona: Persona;
  stage: React.ReactNode;
  transcript: React.ReactNode;
  timer: React.ReactNode;
  controls: React.ReactNode;
  textFallback: React.ReactNode;
  notice?: React.ReactNode;
  title?: string;
}) {
  return (
    <main className="relative min-h-screen overflow-x-hidden bg-ink lg:h-screen lg:overflow-hidden">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(circle at 18% 10%, rgba(109,74,255,0.35), transparent 34rem), radial-gradient(circle at 86% 92%, rgba(232,94,136,0.22), transparent 32rem)",
        }}
      />

      <div className="relative mx-auto flex min-h-screen w-full max-w-6xl flex-col px-5 py-4 sm:px-8 lg:h-screen lg:min-h-0">
        <div className="flex shrink-0 items-center justify-between border-b border-white/10 pb-4 text-white">
          <div className="flex items-center gap-3">
            <BrandMark size={36} />
            <div>
              <span className="block text-[11px] font-semibold uppercase tracking-[0.16em] text-white/45">
                {title}
              </span>
              <h1 className="text-[17px] font-semibold text-white">
                With {persona.name}
              </h1>
            </div>
          </div>
          <div className="rounded-full border border-white/10 bg-white/5 px-4 py-2 [&_*]:!text-white/80">
            {timer}
          </div>
        </div>

        <div className="mt-4 grid min-h-0 flex-1 items-stretch gap-4 lg:grid-cols-[minmax(0,1.1fr)_minmax(340px,0.9fr)]">
          <div className="flex items-center justify-center overflow-hidden rounded-[28px] border border-white/10 bg-white/[0.055] p-4 shadow-2xl backdrop-blur-xl">
            <div className="w-full max-w-md">{stage}</div>
          </div>
          <div className="flex min-h-[300px] flex-col overflow-hidden rounded-[28px] border border-white/10 bg-paper shadow-2xl lg:min-h-0">
            {transcript}
          </div>
        </div>

        {notice}

        <div className="mt-4 flex shrink-0 flex-col items-center gap-2 rounded-[22px] border border-white/10 bg-white/[0.055] p-3 backdrop-blur-xl">
          {controls}
          <div className="w-full max-w-2xl [&_input]:border-white/10 [&_input]:bg-white/10 [&_input]:text-white [&_input]:placeholder:text-white/35">{textFallback}</div>
        </div>
      </div>
    </main>
  );
}


function useAgentNeverJoined(
  connected: boolean,
  agentPresent: boolean,
  afterMs = 20_000
) {
  const everJoined = React.useRef(false);
  const [waitedTooLong, setWaitedTooLong] = React.useState(false);

  if (agentPresent) everJoined.current = true;

  React.useEffect(() => {
    if (!connected || everJoined.current) return;
    const t = setTimeout(() => setWaitedTooLong(true), afterMs);
    return () => clearTimeout(t);
  }, [connected, afterMs]);

  return waitedTooLong && !everJoined.current;
}

function LiveSession({
  persona,
  exitHref,
  isCoaching,
  micError,
  onMicError,
}: {
  persona: Persona;
  exitHref: string;
  isCoaching: boolean;
  micError: string | null;
  onMicError: (message: string | null) => void;
}) {
  const router = useRouter();
  const messages = useMessages();
  const connectionState = useConnectionState();
  const connected = connectionState === ConnectionState.Connected;
  const reconnecting =
    connectionState === ConnectionState.Reconnecting ||
    connectionState === ConnectionState.SignalReconnecting;

  const { localParticipant, isMicrophoneEnabled } = useLocalParticipant();
  const transcriptions = useTranscriptions();
  const { state: agentState } = useVoiceAssistant();
  const agentNeverJoined = useAgentNeverJoined(
    connected,
    agentState !== "disconnected"
  );

  const [ending, setEnding] = React.useState(false);

  // Focus the transcript once on connect without interrupting active input.
  const transcriptRef = React.useRef<HTMLDivElement>(null);
  const focusedOnConnect = React.useRef(false);
  React.useEffect(() => {
    if (!connected || focusedOnConnect.current) return;
    focusedOnConnect.current = true;
    const el = transcriptRef.current;
    const active =
      typeof document === "undefined" ? null : document.activeElement;
    if (el && (active === null || active === document.body)) {
      el.focus({ preventScroll: true });
    }
  }, [connected]);

  React.useEffect(() => {
    if (isMicrophoneEnabled) onMicError(null);
  }, [isMicrophoneEnabled, onMicError]);

  // Echo typed answers locally because STT never emits them.
  const [typedTurns, setTypedTurns] = React.useState<
    { id: string; text: string; at: number }[]
  >([]);

  const turns: Turn[] = React.useMemo(() => {
    const localIdentity = localParticipant.identity;
    const entries: (Turn & { at: number })[] = [];
    for (const t of transcriptions) {
      const text = t.text.trim();
      if (!text) continue;
      entries.push({
        at: t.streamInfo.timestamp ?? 0,
        id: t.streamInfo.id,
        role:
          t.participantInfo.identity === localIdentity
            ? ("candidate" as const)
            : ("interviewer" as const),
        text,
      });
    }
    for (const t of typedTurns) {
      entries.push({ at: t.at, id: t.id, role: "candidate", text: t.text });
    }
    entries.sort((a, b) => a.at - b.at);
    const merged: Turn[] = [];
    for (const entry of entries) {
      const last = merged[merged.length - 1];
      if (last?.role === entry.role) {
        last.text = `${last.text} ${entry.text}`;
      } else {
        merged.push({ id: entry.id, role: entry.role, text: entry.text });
      }
    }
    return merged;
  }, [transcriptions, typedTurns, localParticipant.identity]);

  async function toggleMute() {
    try {
      await localParticipant.setMicrophoneEnabled(!isMicrophoneEnabled);
      onMicError(null);
    } catch (error) {
      onMicError(
        describeMicFailure(messages, MediaDeviceFailure.getFailure(error))
      );
    }
  }

  async function endInterview() {
    setEnding(true);
    try {
      await localParticipant.setMicrophoneEnabled(false);
    } catch {
    }
    router.push(exitHref);
  }

  function sendText(text: string) {
    setTypedTurns((prev) => [
      ...prev,
      { id: `typed-${Date.now()}-${prev.length}`, text, at: Date.now() },
    ]);
    void localParticipant
      .sendText(text, { topic: AGENT_CHAT_TOPIC })
      .catch(() => {
      });
  }

  return (
    <Scaffold
      persona={persona}
      title={isCoaching ? "Voice coach" : "Live interview"}
      stage={<VoiceStage persona={persona} />}
      transcript={
        <TranscriptPanel
          turns={turns}
          live
          className="h-full"
          scrollRegionRef={transcriptRef}
        />
      }
      timer={<SessionTimer running={connected} />}
      controls={
        <div className="flex flex-col items-center gap-3">
          <StartAudio
            label={t(messages, "interview.enableAudio")}
            className="rounded-full border border-accent bg-accent-soft px-4 py-2 text-[13px] font-medium text-accent transition-colors hover:bg-accent hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-paper"
          />
          <ControlBar
            micEnabled={isMicrophoneEnabled}
            onToggleMute={() => void toggleMute()}
            onEnd={() => void endInterview()}
            ending={ending}
          />
        </div>
      }
      textFallback={<TextFallback onSend={sendText} />}
      notice={
        micError ? (
          <ErrorNotice
            title={t(messages, "interview.micUnavailable")}
            message={`${micError} ${t(messages, "interview.micTypeFallback")}`}
          />
        ) : agentNeverJoined ? (
          <ErrorNotice
            title={t(messages, "interview.agentMissing")}
            message={t(messages, "interview.agentMissingBody")}
          />
        ) : reconnecting ? (
          <div
            role="status"
            aria-live="polite"
            className="mx-auto mt-6 max-w-xl rounded-card border border-line bg-paper/70 px-4 py-3 text-center text-[13px] text-muted backdrop-blur-sm"
          >
            {t(messages, "interview.reconnecting")}
          </div>
        ) : null
      }
    />
  );
}


function PreviewSession({
  persona,
  sessionId,
  reason,
}: {
  persona: Persona;
  sessionId: string;
  reason: "unconfigured" | "ended";
}) {
  const messages = useMessages();
  return (
    <Scaffold
      persona={persona}
      stage={<StagePreview persona={persona} />}
      transcript={<TranscriptPanel turns={SAMPLE_TURNS} className="h-full" />}
      timer={<SessionTimer running={false} />}
      controls={
        <ControlBar
          micEnabled
          onToggleMute={() => {}}
          onEnd={() => {}}
          disabled
        />
      }
      textFallback={<TextFallback onSend={() => {}} disabled />}
      notice={
        reason === "ended" ? (
          <ErrorNotice
            title={t(messages, "interview.endedTitle")}
            message={t(messages, "interview.endedBody")}
            action={
              <Link
                href={`/report/${encodeURIComponent(sessionId)}`}
                className="rounded-full border border-accent bg-accent-soft px-4 py-2 text-[13px] font-medium text-accent no-underline transition-colors hover:bg-accent hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-paper"
              >
                {t(messages, "interview.viewReport")}
              </Link>
            }
          />
        ) : (
          <div
            className={cn(
              "mx-auto mt-6 max-w-xl rounded-card border border-line",
              "bg-paper/70 px-4 py-3 text-center text-[13px] text-muted backdrop-blur-sm"
            )}
            role="status"
          >
            {t(messages, "interview.previewBody")}
          </div>
        )
      }
    />
  );
}


function ConnectingShell({ persona }: { persona: Persona }) {
  const messages = useMessages();
  return (
    <Scaffold
      persona={persona}
      stage={<StagePreview persona={persona} />}
      transcript={<TranscriptPanel turns={[]} className="h-full" />}
      timer={<SessionTimer running={false} />}
      controls={
        <ControlBar
          micEnabled
          onToggleMute={() => {}}
          onEnd={() => {}}
          disabled
        />
      }
      textFallback={<TextFallback onSend={() => {}} disabled />}
      notice={
        <div
          className="mx-auto mt-6 max-w-xl rounded-card border border-line bg-paper/70 px-4 py-3 text-center text-[13px] text-muted backdrop-blur-sm"
          role="status"
        >
          {t(messages, "interview.connectingShort")}
        </div>
      }
    />
  );
}


function ConnectionLostShell({
  persona,
  message,
  onRejoin,
}: {
  persona: Persona;
  message: string;
  onRejoin: () => void;
}) {
  const messages = useMessages();
  return (
    <Scaffold
      persona={persona}
      stage={<StagePreview persona={persona} />}
      transcript={<TranscriptPanel turns={[]} className="h-full" />}
      timer={<SessionTimer running={false} />}
      controls={
        <ControlBar
          micEnabled
          onToggleMute={() => {}}
          onEnd={() => {}}
          disabled
        />
      }
      textFallback={<TextFallback onSend={() => {}} disabled />}
      notice={
        <ErrorNotice
          title={t(messages, "interview.connLost")}
          message={message}
          action={
            <button
              type="button"
              onClick={onRejoin}
              className="rounded-full border border-accent bg-accent-soft px-4 py-2 text-[13px] font-medium text-accent transition-colors hover:bg-accent hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-paper"
            >
              {t(messages, "interview.rejoin")}
            </button>
          }
        />
      }
    />
  );
}


export function LiveRoom({
  sessionId,
  persona,
  token,
  url,
  previewReason = "unconfigured",
  isCoaching = false,
}: LiveRoomProps) {
  const router = useRouter();
  const messages = useMessages();

  const exitHref = isCoaching
    ? `/prep?session=${encodeURIComponent(sessionId)}`
    : `/report/${encodeURIComponent(sessionId)}`;

  // Wait for hydration before mounting the LiveKit client.
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);

  const [micError, setMicError] = React.useState<string | null>(null);
  const [connectionLost, setConnectionLost] = React.useState<string | null>(
    null
  );
  const [joinAttempt, setJoinAttempt] = React.useState(0);

  const handleError = React.useCallback(
    (error: Error) => {
      // Keep the room open after a mic failure so typed answers still work.
      const failure = MediaDeviceFailure.getFailure(error);
      if (failure) {
        setMicError(describeMicFailure(messages, failure));
        return;
      }
      setConnectionLost(t(messages, "interview.couldntReach"));
    },
    [messages]
  );

  const handleMediaDeviceFailure = React.useCallback(
    (failure?: MediaDeviceFailure) => {
      setMicError(describeMicFailure(messages, failure));
    },
    [messages]
  );

  const handleDisconnected = React.useCallback(
    (reason?: DisconnectReason) => {
      if (reason === DisconnectReason.CLIENT_INITIATED) return;
      if (reason === DisconnectReason.ROOM_DELETED) {
        router.push(exitHref);
        return;
      }
      setConnectionLost(t(messages, "interview.connDropped"));
    },
    [router, exitHref, messages]
  );

  function rejoin() {
    setMicError(null);
    setConnectionLost(null);
    setJoinAttempt((n) => n + 1);
  }

  const canConnect = Boolean(token && url);

  if (!canConnect) {
    return (
      <PreviewSession
        persona={persona}
        sessionId={sessionId}
        reason={previewReason}
      />
    );
  }

  if (!mounted) {
    return <ConnectingShell persona={persona} />;
  }

  if (connectionLost) {
    return (
      <ConnectionLostShell
        persona={persona}
        message={connectionLost}
        onRejoin={rejoin}
      />
    );
  }

  return (
    <LiveKitRoom
      key={joinAttempt}
      serverUrl={url ?? undefined}
      token={token ?? undefined}
      connect
      audio
      video={false}
      data-session={sessionId}
      onError={handleError}
      onMediaDeviceFailure={handleMediaDeviceFailure}
      onDisconnected={handleDisconnected}
    >
      <RoomAudioRenderer />
      <LiveSession
        persona={persona}
        exitHref={exitHref}
        isCoaching={isCoaching}
        micError={micError}
        onMicError={setMicError}
      />
    </LiveKitRoom>
  );
}
