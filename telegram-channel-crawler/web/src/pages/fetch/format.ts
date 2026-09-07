/** Durations and labels this screen shares. Kept out of the components so they read once. */

/** "12 min" / "3.4 h" for an age in seconds, or "" when there is none. */
export function age(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "";
  if (seconds < 90) return `${Math.round(seconds)} s`;
  if (seconds < 5400) return `${Math.floor(seconds / 60)} min`;
  return `${(seconds / 3600).toFixed(1)} h`;
}

/** What each task type is FOR, in the analyst's words rather than the queue's. */
export const KIND: Record<string, { title: string; help: string }> = {
  RESOLVE_ENTITY: { title: "Identify", help: "work out which channel this is" },
  JOIN_CHANNEL: { title: "Join", help: "join it so it can be read" },
  FETCH_HISTORY: { title: "Read messages", help: "pull the messages in" },
  RECHECK_STATUS: { title: "Check it is up", help: "ask Telegram whether it is still live" },
};

export function kindOf(taskType: string) {
  return KIND[taskType] ?? { title: taskType, help: "" };
}
