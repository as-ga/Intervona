import { PrepSummary } from "@/components/session/prep-summary";

export const dynamic = "force-dynamic";

export default async function SessionPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ persona?: string }>;
}) {
  const { id } = await params;
  const { persona } = await searchParams;

  return <PrepSummary sessionId={id} persona={persona ?? null} />;
}
