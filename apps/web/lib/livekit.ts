import "server-only";
import {
  AccessToken,
  RoomAgentDispatch,
  RoomConfiguration,
} from "livekit-server-sdk";
import { isLiveKitConfigured, serverEnv } from "@/lib/env";

export interface CreateInterviewTokenArgs {
  room: string;
  sessionId?: string;
  identity: string;
  name?: string;
  metadata?: Record<string, unknown>;
}

export interface InterviewToken {
  token: string;
  url: string;
}

export async function createInterviewToken({
  room,
  sessionId = room,
  identity,
  name,
  metadata,
}: CreateInterviewTokenArgs): Promise<InterviewToken> {
  if (!isLiveKitConfigured()) {
    throw new Error(
      "LiveKit is not configured. Set LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET.",
    );
  }

  const at = new AccessToken(
    serverEnv.livekitApiKey,
    serverEnv.livekitApiSecret,
    {
      identity,
      name,
      metadata: metadata ? JSON.stringify(metadata) : undefined,
    },
  );

  at.addGrant({
    room,
    roomJoin: true,
    canPublish: true,
    canSubscribe: true,
    canPublishData: true,
  });

  // Pass the interview ID explicitly because coach rooms have a different name.
  at.roomConfig = new RoomConfiguration({
    agents: [
      new RoomAgentDispatch({
        agentName: serverEnv.livekitAgentName,
        metadata: JSON.stringify({ session_id: sessionId }),
      }),
    ],
  });

  const token = await at.toJwt();
  return { token, url: serverEnv.livekitUrl as string };
}
