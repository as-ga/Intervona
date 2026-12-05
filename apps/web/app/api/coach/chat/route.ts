import { NextResponse } from "next/server";
import { z } from "zod";
import {
  CoachReplySchema,
  LanguageSchema,
} from "@intervona/shared";
import { serverEnv } from "@/lib/env";

// Reads server-only config (AGENT_API_URL) and proxies a live agent call.
export const dynamic = "force-dynamic";

/**
 * Client body. session_id is optional (the /prep surface may have no live
 * session); it only scopes knowledge retrieval. lang falls back to "en".
 */
const BodySchema = z.object({
  session_id: z.string().default("anonymous"),
  query: z.string().min(1),
  lang: LanguageSchema.catch("en").default("en"),
});

export async function POST(request: Request) {
  let body: z.infer<typeof BodySchema>;
  try {
    body = BodySchema.parse(await request.json());
  } catch {
    return NextResponse.json(
      { error: "Invalid request body" },
      { status: 400 }
    );
  }

  try {
    const secret = serverEnv.internalApiSecret;
    const upstream = await fetch(`${serverEnv.agentApiUrl}/api/coach/chat`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(secret ? { "x-internal-secret": secret } : {}),
      },
      body: JSON.stringify({
        session_id: body.session_id,
        query: body.query,
        lang: body.lang,
      }),
      // Don't let a slow agent hang the request forever.
      signal: AbortSignal.timeout(30_000),
    });

    if (!upstream.ok) throw new Error("Coach API request failed");
    return NextResponse.json(CoachReplySchema.parse(await upstream.json()));
  } catch {
    return NextResponse.json(
      { error: "The study coach is temporarily unavailable. Try again." },
      { status: 503 }
    );
  }
}
