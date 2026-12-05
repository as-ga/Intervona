import { NextResponse } from "next/server";
import { randomUUID } from "node:crypto";
import { z } from "zod";
import { presignS3Upload } from "@/lib/s3";
import { isS3Configured } from "@/lib/env";

const ALLOWED_CONTENT_TYPES = new Set([
  "application/pdf",
  "application/x-pdf",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  "application/msword",
  "text/plain",
  "text/markdown",
]);

// Cap the upload size before signing.
const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

const BodySchema = z.object({
  filename: z.string().min(1),
  content_type: z.string().min(1),
  size: z.number().int().positive().max(MAX_UPLOAD_BYTES),
});

export async function POST(request: Request) {
  let body: z.infer<typeof BodySchema>;
  try {
    body = BodySchema.parse(await request.json());
  } catch {
    return NextResponse.json(
      { error: "Invalid request body" },
      { status: 400 },
    );
  }

  const normalizedType = (body.content_type.split(";", 1)[0] ?? "")
    .trim()
    .toLowerCase();
  if (!ALLOWED_CONTENT_TYPES.has(normalizedType)) {
    return NextResponse.json(
      { error: "Unsupported file type. Upload a PDF, DOCX, or text CV." },
      { status: 415 },
    );
  }

  // Use an unguessable key for uploaded CVs.
  const safeName = body.filename.replace(/[/\\]/g, "_").slice(0, 100);
  const key = `uploads/${randomUUID()}-${safeName}`;

  if (isS3Configured()) {
    const result = await presignS3Upload(key, body.content_type, body.size);
    return NextResponse.json(result);
  }

  return NextResponse.json({
    uploadUrl: `/api/upload/${encodeURIComponent(key)}`,
    publicUrl: `/api/files/${encodeURIComponent(key)}`,
  });
}
