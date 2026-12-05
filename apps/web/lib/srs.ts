export type Rating = "again" | "hard" | "good" | "easy";

export interface SrsState {
  ease: number;
  interval: number;
  due: number;
  reps: number;
}

const MS_PER_DAY = 24 * 60 * 60 * 1000;
const MIN_EASE = 1.3;
const DEFAULT_EASE = 2.5;

export function newCard(now: number): SrsState {
  return { ease: DEFAULT_EASE, interval: 0, due: now, reps: 0 };
}

function clampEase(ease: number): number {
  return Math.max(MIN_EASE, Math.round(ease * 100) / 100);
}

export function schedule(
  state: SrsState,
  rating: Rating,
  now: number,
): SrsState {
  let { ease, interval } = state;
  const base = interval > 0 ? interval : 1;

  switch (rating) {
    case "again":
      ease = clampEase(ease - 0.2);
      interval = 1;
      break;
    case "hard":
      ease = clampEase(ease - 0.15);
      interval = Math.max(1, Math.round(base * 1.2));
      break;
    case "good":
      interval = Math.max(1, Math.round(base * ease));
      break;
    case "easy":
      ease = clampEase(ease + 0.15);
      interval = Math.max(1, Math.round(base * ease * 1.3));
      break;
  }

  return {
    ease,
    interval,
    due: now + interval * MS_PER_DAY,
    reps: state.reps + 1,
  };
}

export function isDue(state: SrsState, now: number): boolean {
  return state.due <= now;
}

export function previewInterval(
  state: SrsState,
  rating: Rating,
  now: number,
): string {
  const next = schedule(state, rating, now);
  if (next.interval <= 0) return "now";
  if (next.interval === 1) return "1d";
  return `${next.interval}d`;
}
