import { NextResponse } from "next/server";
import { POST as coachChat } from "../../coach/chat/route";

export const dynamic = "force-dynamic";

export async function POST(request: Request) {
  const response = await coachChat(request);
  if (!response.ok) return response;

  const { answer, citations } = await response.json();
  return NextResponse.json({ answer, citations });
}
