import { z } from "zod";
import { LanguageSchema } from "./primitives";
import { CitationSchema } from "./company";

export const MasteryStateSchema = z.enum([
  "unseen",
  "learning",
  "shaky",
  "mastered",
]);
export type MasteryState = z.infer<typeof MasteryStateSchema>;

export const StudyModuleSchema = z.object({
  id: z.string(),
  title: z.string(),
  competency: z.string(),
  status: MasteryStateSchema,
  est_min: z.number().int(),
  rationale: z.string(),
});
export type StudyModule = z.infer<typeof StudyModuleSchema>;

export const StudyPlanSchema = z.object({
  modules: z.array(StudyModuleSchema),
  summary: z.string(),
  total_min: z.number().int(),
});
export type StudyPlan = z.infer<typeof StudyPlanSchema>;

export const CoachChatRequestSchema = z.object({
  session_id: z.string(),
  query: z.string(),
  lang: LanguageSchema,
});
export type CoachChatRequest = z.infer<typeof CoachChatRequestSchema>;

export const CoachReplySchema = z.object({
  answer: z.string(),
  citations: z.array(CitationSchema),
  follow_ups: z.array(z.string()),
});
export type CoachReply = z.infer<typeof CoachReplySchema>;
