export const serverEnv = {
  get awsRegion(): string | undefined {
    return process.env.AWS_REGION || undefined;
  },
  get awsS3Bucket(): string | undefined {
    return process.env.AWS_S3_BUCKET || undefined;
  },
  get awsAccessKeyId(): string | undefined {
    return process.env.AWS_ACCESS_KEY_ID || undefined;
  },
  get awsSecretAccessKey(): string | undefined {
    return process.env.AWS_SECRET_ACCESS_KEY || undefined;
  },
  get awsS3PublicUrl(): string | undefined {
    return process.env.AWS_S3_PUBLIC_URL || undefined;
  },
  get livekitUrl(): string | undefined {
    return process.env.LIVEKIT_URL || undefined;
  },
  get livekitApiKey(): string | undefined {
    return process.env.LIVEKIT_API_KEY || undefined;
  },
  get livekitApiSecret(): string | undefined {
    return process.env.LIVEKIT_API_SECRET || undefined;
  },
  get livekitAgentName(): string {
    return process.env.LIVEKIT_AGENT_NAME || "intervona-interviewer";
  },
  get agentApiUrl(): string {
    return process.env.AGENT_API_URL || "http://localhost:8000";
  },
  get internalApiSecret(): string | undefined {
    return process.env.INTERNAL_API_SECRET || undefined;
  },
};

export function isLiveKitConfigured(): boolean {
  return Boolean(
    serverEnv.livekitUrl &&
    serverEnv.livekitApiKey &&
    serverEnv.livekitApiSecret,
  );
}

export function isS3Configured(): boolean {
  return Boolean(
    serverEnv.awsRegion &&
    serverEnv.awsS3Bucket &&
    serverEnv.awsAccessKeyId &&
    serverEnv.awsSecretAccessKey,
  );
}
