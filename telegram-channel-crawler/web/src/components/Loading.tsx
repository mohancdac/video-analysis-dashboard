import { SpinnerIcon } from "./icons";

/** Waiting for the server. Never a skeleton that mimics content nobody has yet. */
export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2.5 px-1 py-8 text-base text-ink-faint">
      <SpinnerIcon size={16} />
      {label}
    </div>
  );
}
