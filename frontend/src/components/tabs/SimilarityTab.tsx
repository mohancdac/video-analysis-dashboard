import { Fragment, useEffect, useState } from "react";
import axios from "axios";
import { Loader2, Network, Fingerprint, Layers, Globe, ChevronDown, ChevronRight, type LucideIcon } from "lucide-react";

// Backend: GET /tasks/{id}/similarity (similarity_check/pipeline.py task_report)
type Evidence = { kind: string; group: string; layer: string; p: number; detail: string | string[] };
type Similar = {
  domain: string; title: string | null; tier: string;
  operator_score: number; template_score: number; evidence: Evidence[];
};
type Parameter = {
  kind: string; group: string; layer: string; weight: number; count: number;
  values: { value: string; platform: boolean }[];
};
type Report = {
  status: string; detail?: string;
  site?: { domain: string; title: string | null; aliases: string[] };
  sites_in_db?: number; similar?: Similar[]; parameters?: Parameter[];
};

const TIERS: Record<string, { label: string; cls: string }> = {
  mirror: { label: "Mirror (same website?)", cls: "bg-violet-100 text-violet-800 border-violet-200" },
  likely_same_operator: { label: "Likely same owner", cls: "bg-red-100 text-red-800 border-red-200" },
  possible_link: { label: "Possible link", cls: "bg-amber-100 text-amber-800 border-amber-200" },
  same_template: { label: "Same software", cls: "bg-sky-100 text-sky-800 border-sky-200" },
  weak: { label: "Weak", cls: "bg-slate-100 text-slate-600 border-slate-200" },
  none: { label: "None", cls: "bg-slate-50 text-slate-400 border-slate-200" },
};

const WAITING: Record<string, string> = {
  crawling: "The crawl is still running. The similarity check starts as soon as it finishes.",
  pending: "Comparing this website with every website in the database...",
  no_capture: "No collector data for this task. The similarity check needs COLLECTOR_ENABLED=1 when the crawl runs.",
  empty: "The crawl never loaded a page, so there is nothing to compare.",
  unavailable: "The similarity database is not reachable.",
};

const pct = (x: number) => `${Math.round(x * 100)}%`;

export function SimilarityTab({ taskId }: { taskId: string | null }) {
  const [report, setReport] = useState<Report | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    if (!taskId) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const res = await axios.get(`/api/tasks/${taskId}/similarity`);
        if (!stop) setReport(res.data);
        if (["ready", "empty", "no_capture"].includes(res.data.status)) return;
      } catch (err) {
        const data = axios.isAxiosError(err) ? err.response?.data : null;
        if (!stop) setReport(data?.status ? data : { status: "unavailable" });
      }
      if (!stop) timer = setTimeout(load, 5000);
    };
    load();
    return () => { stop = true; clearTimeout(timer); };
  }, [taskId]);

  if (!report) {
    return <div className="flex items-center gap-2 text-sm text-slate-500 py-10 justify-center"><Loader2 className="w-4 h-4 animate-spin" /> Loading similarity...</div>;
  }
  if (report.status !== "ready" || !report.site) {
    const busy = report.status === "crawling" || report.status === "pending";
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500 py-10 justify-center">
        {busy && <Loader2 className="w-4 h-4 animate-spin" />}
        {WAITING[report.status] || report.detail || report.status}
      </div>
    );
  }

  const similar = report.similar || [];
  const shown = similar.filter((s) => s.tier !== "weak");
  const weakCount = similar.length - shown.length;
  const bestOwner = similar.reduce<Similar | null>((b, s) => (!b || s.operator_score > b.operator_score ? s : b), null);
  const bestSoftware = similar.reduce<Similar | null>((b, s) => (!b || s.template_score > b.template_score ? s : b), null);
  const params = report.parameters || [];

  return (
    <div className="space-y-8 font-['Inter']">
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <StatCard Icon={Globe} title="Website" value={report.site.domain}
          sub={report.site.aliases.length ? `also: ${report.site.aliases.join(", ")}` : report.site.title || ""} />
        <StatCard Icon={Fingerprint} title="Best owner match" value={bestOwner ? pct(bestOwner.operator_score) : "0%"}
          sub={bestOwner && bestOwner.operator_score > 0 ? bestOwner.domain : "no shared owner clues"} />
        <StatCard Icon={Layers} title="Best software match" value={bestSoftware ? pct(bestSoftware.template_score) : "0%"}
          sub={bestSoftware && bestSoftware.template_score > 0 ? bestSoftware.domain : "no shared software clues"} />
        <StatCard Icon={Network} title="Compared against" value={`${Math.max((report.sites_in_db || 1) - 1, 0)}`}
          sub="other websites in the database" />
      </div>

      <div>
        <div className="section-header flex items-center gap-2"><Network className="w-4 h-4 text-slate-400" /> Similar websites</div>
        {shown.length === 0 ? (
          <div className="bg-white border border-slate-200 rounded-xl p-5 text-sm text-slate-500">
            No related website found{weakCount ? ` (${weakCount} weak match${weakCount > 1 ? "es" : ""} hidden)` : ""}.
          </div>
        ) : (
          <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-[11px] uppercase tracking-wider text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="text-left p-3 w-6"></th>
                  <th className="text-left p-3">Website</th>
                  <th className="text-left p-3">Verdict</th>
                  <th className="text-right p-3">Same owner</th>
                  <th className="text-right p-3">Same software</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((s) => (
                  <Fragment key={s.domain}>
                    <tr className="border-b border-slate-100 hover:bg-slate-50 cursor-pointer" onClick={() => setOpen(open === s.domain ? null : s.domain)}>
                      <td className="p-3 text-slate-400">{open === s.domain ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}</td>
                      <td className="p-3"><div className="font-semibold text-slate-900">{s.domain}</div><div className="text-[11px] text-slate-500">{s.title}</div></td>
                      <td className="p-3"><TierBadge tier={s.tier} /></td>
                      <td className="p-3 text-right"><Score value={s.operator_score} color="bg-red-500" /></td>
                      <td className="p-3 text-right"><Score value={s.template_score} color="bg-sky-500" /></td>
                    </tr>
                    {open === s.domain && (
                      <tr className="bg-slate-50 border-b border-slate-100">
                        <td></td>
                        <td colSpan={4} className="p-3">
                          <div className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider mb-2">Evidence (strongest first)</div>
                          <div className="space-y-1">
                            {s.evidence.map((e, i) => (
                              <div key={i} className="flex items-start gap-3 text-xs">
                                <span className={`shrink-0 w-16 font-semibold ${e.group === "operator" ? "text-red-700" : "text-sky-700"}`}>{e.group === "operator" ? "owner" : "software"}</span>
                                <span className="shrink-0 w-24 font-mono text-slate-700">{e.kind}</span>
                                <span className="shrink-0 w-10 text-right text-slate-500">{pct(e.p)}</span>
                                <span className="text-slate-600 break-all">{Array.isArray(e.detail) ? e.detail.join(", ") : e.detail}</span>
                              </div>
                            ))}
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
            {weakCount > 0 && <div className="text-[11px] text-slate-400 p-3">{weakCount} weak match{weakCount > 1 ? "es" : ""} hidden.</div>}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <ParamList title="Owner clues" Icon={Fingerprint} params={params.filter((p) => p.group === "operator")} />
        <ParamList title="Software clues" Icon={Layers} params={params.filter((p) => p.group !== "operator")} />
      </div>
    </div>
  );
}

function StatCard({ Icon, title, value, sub }: { Icon: LucideIcon; title: string; value: string; sub: string }) {
  return (
    <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm min-w-0">
      <div className="flex items-center gap-2 text-[11px] font-semibold text-slate-500 uppercase tracking-wider"><Icon className="w-4 h-4 text-slate-400" /> {title}</div>
      <div className="text-xl font-bold text-slate-900 mt-1 truncate">{value}</div>
      <div className="text-[11px] text-slate-500 mt-1 truncate">{sub}</div>
    </div>
  );
}

function TierBadge({ tier }: { tier: string }) {
  const t = TIERS[tier] || TIERS.none;
  return <span className={`inline-block text-[11px] font-semibold px-2 py-0.5 rounded-full border ${t.cls}`}>{t.label}</span>;
}

function Score({ value, color }: { value: number; color: string }) {
  return (
    <div className="flex items-center justify-end gap-2">
      <div className="w-20 h-1.5 bg-slate-100 rounded-full overflow-hidden"><div className={`h-full ${color}`} style={{ width: pct(value) }} /></div>
      <span className="w-10 font-semibold text-slate-800 tabular-nums">{pct(value)}</span>
    </div>
  );
}

function ParamList({ title, Icon, params }: { title: string; Icon: LucideIcon; params: Parameter[] }) {
  return (
    <div>
      <div className="section-header flex items-center gap-2"><Icon className="w-4 h-4 text-slate-400" /> {title}</div>
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm space-y-3">
        {params.length === 0 && <div className="text-sm text-slate-500">None found.</div>}
        {params.map((p) => (
          <div key={p.kind}>
            <div className="flex items-center gap-2 text-xs">
              <span className="font-mono font-semibold text-slate-800">{p.kind}</span>
              <span className="text-slate-400">{p.count} · weight {p.weight}</span>
            </div>
            <div className="flex flex-wrap gap-1 mt-1">
              {p.values.slice(0, 12).map((v) => (
                <span key={v.value} title={v.platform ? "from a multi-brand platform file" : v.value}
                  className={`text-[11px] font-mono px-1.5 py-0.5 rounded border max-w-[260px] truncate ${v.platform ? "bg-slate-50 text-slate-400 border-dashed border-slate-300" : "bg-slate-50 text-slate-700 border-slate-200"}`}>
                  {v.value}
                </span>
              ))}
              {p.count > 12 && <span className="text-[11px] text-slate-400 px-1">+{p.count - 12} more</span>}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
