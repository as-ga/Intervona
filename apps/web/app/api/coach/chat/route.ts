import { NextResponse } from "next/server";
import { z } from "zod";
import {
  CoachReplySchema,
  LanguageSchema,
} from "@intervona/shared";
import { serverEnv } from "@/lib/env";

export const dynamic = "force-dynamic";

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
      // Bound the wait on the upstream coach.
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
