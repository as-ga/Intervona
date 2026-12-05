export type PersonaId = "arjun" | "ananya";

export interface Persona {
  id: PersonaId;
  name: string;
  style: string;
  poster_url: string;
  idle_url: string;
  speaking_url: string;
  credit?: string;
}

export const PERSONAS: Persona[] = [
  {
    id: "arjun",
    name: "Arjun",
    style: "Male interviewer — calm, structured, and technically precise.",
    poster_url: "/avatars/arjun.png",
    idle_url: "/avatars/arjun-idle.mp4",
    speaking_url: "/avatars/arjun-speaking.mp4",
  },
  {
    id: "ananya",
    name: "Ananya",
    style: "Female interviewer — warm, focused, and naturally conversational.",
    poster_url: "/avatars/ananya.png",
    idle_url: "/avatars/ananya-idle.mp4",
    speaking_url: "/avatars/ananya-speaking.mp4",
  },
];

export const DEFAULT_PERSONA_ID = "arjun";

export function getPersona(id: string | undefined): Persona {
  const fallback =
    PERSONAS.find((p) => p.id === DEFAULT_PERSONA_ID) ?? PERSONAS[0];
  return PERSONAS.find((p) => p.id === id) ?? (fallback as Persona);
}
