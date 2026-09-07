import { useRef, useState } from "react";
import { Button } from "./Button";
import { Mono } from "./Mono";

/**
 * Upload a file so its hash can be looked up.
 *
 * **The file is hashed and discarded.** Nothing is stored, unpacked or executed — an APK in
 * particular is never opened, only measured. Said on the control, because an analyst about to
 * hand a suspected-malicious app to a server is entitled to know what happens to it.
 */
export function FileDrop({ label, accept, note, busy, onFile }: {
  label: string;
  accept: string;
  note: string;
  busy?: boolean;
  onFile: (file: File) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [chosen, setChosen] = useState<File | null>(null);

  return (
    <div className="flex flex-col gap-2.5">
      <div>
        <div className="text-md font-semibold text-ink-body">{label}</div>
        <p className="mt-1 text-sm text-ink-faint">{note}</p>
      </div>
      <input
        ref={input}
        type="file"
        accept={accept}
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0] ?? null;
          setChosen(file);
          if (file) onFile(file);
        }}
      />
      <div className="flex items-center gap-2.5">
        <Button onClick={() => input.current?.click()} disabled={busy}>
          Choose a file
        </Button>
        {chosen && (
          <Mono className="text-ink-muted">
            {chosen.name} · {chosen.size.toLocaleString()} bytes
          </Mono>
        )}
      </div>
    </div>
  );
}
