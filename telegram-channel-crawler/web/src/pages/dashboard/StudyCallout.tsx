/**
 * The labelling study, surfaced where people already are.
 *
 * A screen behind a nav item everybody must remember to visit is a screen that collects one
 * person's labels. The study needs several people to judge the same 1,000 channels, so the
 * ask is put on the page they open anyway, and it states what is still outstanding for THEM
 * rather than a general invitation.
 *
 * Hidden once this analyst has judged the whole cohort — a permanent banner asking for work
 * already done is how a callout stops being read.
 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { labelling, type LabelProgress } from "@/lib/api";
import { Button, Card, ProgressBar } from "@/components";

export function StudyCallout() {
  const navigate = useNavigate();
  const [progress, setProgress] = useState<LabelProgress | null>(null);

  useEffect(() => {
    // Failure is silent on purpose: the Dashboard's own numbers are the reason this page was
    // opened, and a banner about an optional study must never be what breaks it.
    labelling.progress().then(setProgress).catch(() => setProgress(null));
  }, []);

  if (!progress || progress.cohort === 0) return null;
  const left = progress.cohort - progress.mine;
  if (left <= 0) return null;

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-[18rem] flex-1">
          <div className="mb-1 text-lg text-ink-head">Labelling study</div>
          <div className="mb-2 text-md text-ink-muted">
            {left.toLocaleString()} channels are still waiting on your judgement. Everyone
            judges the same set independently, which is what lets the study say how often two
            trained readers disagree.
          </div>
          <ProgressBar
            fraction={progress.mine / progress.cohort}
            label={`You have judged ${progress.mine.toLocaleString()} of ${progress.cohort.toLocaleString()}`}
          />
        </div>
        <Button variant="primary" onClick={() => navigate("/labelling")}>
          {progress.mine === 0 ? "Start labelling" : "Carry on labelling"}
        </Button>
      </div>
    </Card>
  );
}
