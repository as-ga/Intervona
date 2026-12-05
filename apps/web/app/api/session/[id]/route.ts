import { NextResponse } from "next/server";
import { serverEnv } from "@/lib/env";

export const dynamic = "force-dynamic";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;

  const preparing = {
    session_id: id,
    status: "prep" as const,
    progress: [] as string[],
    prep_warnings: [] as string[],
    context: null,
  };

  try {
    const upstream = await fetch(
      `${serverEnv.agentApiUrl}/api/session/${encodeURIComponent(id)}`,
      {
        method: "GET",
        headers: { accept: "application/json" },
        cache: "no-store",
        signal: AbortSignal.timeout(15_000),
      },
    );

    const json = await upstream.json().catch(() => null);
    if (json === null) {
      return NextResponse.json(preparing, { status: 503 });
    }
    return NextResponse.json(json, { status: upstream.status });
  } catch {
    return NextResponse.json(preparing, { status: 503 });
  }
}
