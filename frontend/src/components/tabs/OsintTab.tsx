import { useState, useEffect } from "react";
import axios from "axios";
import {
  Globe,
  Shield,
  Building2,
  FileText,
  Mail,
  Send,
  Phone,
  Video,
  Users,
  Camera,
  MessageSquare,
  ExternalLink,
  Copy,
  Check,
  Loader2,
  AlertCircle,
  FileCheck2,
  Scale
} from "lucide-react";

interface OsintData {
  status: string;
  task_id: number;
  url: string;
  domain: string;
  legal: {
    company_name: string | null;
    registration_number: string | null;
    registered_address: string | null;
    license_number: string | null;
    jurisdiction: string | null;
    disclaimer_text: string;
    footer_links_count: number;
    footer_links: Array<{ text: string; href: string }>;
  };
  social: {
    total_channels: number;
    emails: string[];
    telegrams: string[];
    whatsapps: string[];
    youtubes: string[];
    facebooks: string[];
    instagrams: string[];
    twitters: string[];
    live_chat_widgets: string[];
  };
}

export function OsintTab({ taskId }: { taskId: string | null }) {
  const [data, setData] = useState<OsintData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [footerSearch, setFooterSearch] = useState("");

  useEffect(() => {
    if (!taskId) return;
    let isMounted = true;

    const fetchOsint = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await axios.get<OsintData>(`/api/tasks/${taskId}/osint`);
        if (isMounted) {
          setData(res.data);
          setLoading(false);
        }
      } catch (err: any) {
        if (isMounted) {
          setError(err?.response?.data?.detail || err?.message || "Failed to load OSINT data");
          setLoading(false);
        }
      }
    };

    fetchOsint();
    return () => {
      isMounted = false;
    };
  }, [taskId]);

  const copyToClipboard = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(id);
    setTimeout(() => setCopiedKey(null), 2000);
  };

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center p-16 space-y-4">
        <Loader2 className="w-8 h-8 animate-spin text-blue-500" />
        <p className="text-sm font-medium text-slate-500 dark:text-slate-400">
          Harvesting corporate footprint & OSINT channels...
        </p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-2xl mx-auto my-8">
        <AlertCircle className="w-10 h-10 text-amber-500 mx-auto mb-3" />
        <h3 className="text-base font-semibold text-slate-900 dark:text-white">OSINT Intelligence Unavailable</h3>
        <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
          {error || "No legal or social intelligence records captured for this task."}
        </p>
      </div>
    );
  }

  const { legal, social } = data;
  const filteredFooter = legal.footer_links.filter(
    (l) =>
      l.text?.toLowerCase().includes(footerSearch.toLowerCase()) ||
      l.href?.toLowerCase().includes(footerSearch.toLowerCase())
  );

  return (
    <div className="space-y-6 font-['Inter']">
      {/* Top Level Metric Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Identified Entity */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Operating Entity
            </span>
            <Building2 className="w-4 h-4 text-blue-500" />
          </div>
          <div className="mt-3 truncate">
            <span className="text-lg font-bold text-slate-900 dark:text-white truncate block">
              {legal.company_name || data.domain || "Undisclosed Entity"}
            </span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 truncate">
            {legal.jurisdiction ? `Jurisdiction: ${legal.jurisdiction}` : "Offshore / Unregistered"}
          </p>
        </div>

        {/* Regulatory License */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Offshore License
            </span>
            <Scale className="w-4 h-4 text-amber-500" />
          </div>
          <div className="mt-3">
            {legal.license_number ? (
              <span className="text-base font-bold text-slate-900 dark:text-white font-mono">
                {legal.license_number}
              </span>
            ) : (
              <span className="text-base font-bold text-slate-500 dark:text-slate-400">
                None Disclosed
              </span>
            )}
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {legal.license_number ? "Self-asserted license" : "Operating without verified license"}
          </p>
        </div>

        {/* Social & Community Channels */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Community Channels
            </span>
            <Send className="w-4 h-4 text-indigo-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
              {social.total_channels}
            </span>
            <span className="text-xs text-slate-400 font-medium">endpoints</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {social.telegrams.length} Telegram · {social.whatsapps.length} WhatsApp · {social.youtubes.length} YouTube
          </p>
        </div>

        {/* Legal & Policy Links */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Harvested Policies
            </span>
            <FileText className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
              {legal.footer_links_count}
            </span>
            <span className="text-xs text-slate-400 font-medium">footer links</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {social.emails.length} contact emails discovered
          </p>
        </div>
      </div>

      {/* Main Grid: Legal Card & Social Channels */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left: Corporate & Legal Intelligence Dossier */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-5">
          <div className="flex items-center gap-2 border-b border-slate-100 dark:border-slate-800 pb-3">
            <Scale className="w-5 h-5 text-indigo-600 dark:text-indigo-400" />
            <h3 className="font-bold text-slate-900 dark:text-white text-sm">
              Corporate & Regulatory Footprint
            </h3>
          </div>

          <div className="space-y-3.5 text-xs">
            <div className="flex justify-between items-start py-1.5 border-b border-slate-100 dark:border-slate-800/60">
              <span className="text-slate-500 font-medium">Registered Entity</span>
              <span className="font-semibold text-slate-900 dark:text-white text-right">
                {legal.company_name || "Not publicly declared"}
              </span>
            </div>

            <div className="flex justify-between items-start py-1.5 border-b border-slate-100 dark:border-slate-800/60">
              <span className="text-slate-500 font-medium">Registration / Company No.</span>
              <span className="font-mono font-semibold text-slate-900 dark:text-white text-right">
                {legal.registration_number || "None"}
              </span>
            </div>

            <div className="flex justify-between items-start py-1.5 border-b border-slate-100 dark:border-slate-800/60">
              <span className="text-slate-500 font-medium">License Number</span>
              <span className="font-mono font-semibold text-slate-900 dark:text-white text-right">
                {legal.license_number || "Unlicensed / Unspecified"}
              </span>
            </div>

            <div className="flex justify-between items-start py-1.5 border-b border-slate-100 dark:border-slate-800/60">
              <span className="text-slate-500 font-medium">Operating Jurisdiction</span>
              <span className="font-semibold text-slate-900 dark:text-white text-right">
                {legal.jurisdiction || "Offshore Unregulated"}
              </span>
            </div>

            <div className="flex justify-between items-start py-1.5 border-b border-slate-100 dark:border-slate-800/60">
              <span className="text-slate-500 font-medium">Registered Address</span>
              <span className="font-semibold text-slate-900 dark:text-white text-right max-w-xs">
                {legal.registered_address || "None specified"}
              </span>
            </div>

            {legal.disclaimer_text && (
              <div className="pt-2">
                <span className="text-slate-500 font-medium block mb-1">Harvested Disclaimer / Responsible Gaming Notice:</span>
                <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl text-slate-700 dark:text-slate-300 text-[11px] leading-relaxed border border-slate-200/60 dark:border-slate-700/60 italic">
                  "{legal.disclaimer_text}"
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Right: Discovered Social & Customer Recruitment Channels */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-5">
          <div className="flex items-center gap-2 border-b border-slate-100 dark:border-slate-800 pb-3">
            <Send className="w-5 h-5 text-blue-500" />
            <h3 className="font-bold text-slate-900 dark:text-white text-sm">
              Social Recruitment & Support Channels
            </h3>
          </div>

          <div className="space-y-4">
            {/* Telegram */}
            {social.telegrams.length > 0 && (
              <div className="space-y-1.5">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-blue-600 dark:text-blue-400">
                  <Send className="w-3.5 h-3.5" /> Telegram Channels & Bots ({social.telegrams.length})
                </div>
                <div className="space-y-1">
                  {social.telegrams.map((t, idx) => (
                    <div key={idx} className="flex items-center justify-between bg-blue-50/60 dark:bg-blue-950/30 border border-blue-100 dark:border-blue-900/40 px-3 py-1.5 rounded-lg text-xs">
                      <a href={t} target="_blank" rel="noreferrer" className="text-blue-700 dark:text-blue-300 hover:underline truncate flex items-center gap-1">
                        {t} <ExternalLink className="w-3 h-3 inline-block shrink-0" />
                      </a>
                      <button onClick={() => copyToClipboard(t, `tg_${idx}`)} className="text-slate-400 hover:text-slate-600 ml-2">
                        {copiedKey === `tg_${idx}` ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* WhatsApp */}
            {social.whatsapps.length > 0 && (
              <div className="space-y-1.5">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-600 dark:text-emerald-400">
                  <Phone className="w-3.5 h-3.5" /> WhatsApp Numbers & Links ({social.whatsapps.length})
                </div>
                <div className="space-y-1">
                  {social.whatsapps.map((w, idx) => (
                    <div key={idx} className="flex items-center justify-between bg-emerald-50/60 dark:bg-emerald-950/30 border border-emerald-100 dark:border-emerald-900/40 px-3 py-1.5 rounded-lg text-xs">
                      <a href={w} target="_blank" rel="noreferrer" className="text-emerald-700 dark:text-emerald-300 hover:underline truncate flex items-center gap-1">
                        {w} <ExternalLink className="w-3 h-3 inline-block shrink-0" />
                      </a>
                      <button onClick={() => copyToClipboard(w, `wa_${idx}`)} className="text-slate-400 hover:text-slate-600 ml-2">
                        {copiedKey === `wa_${idx}` ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Official Support Emails */}
            {social.emails.length > 0 && (
              <div className="space-y-1.5">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-700 dark:text-slate-300">
                  <Mail className="w-3.5 h-3.5 text-amber-500" /> Official Support Emails ({social.emails.length})
                </div>
                <div className="space-y-1">
                  {social.emails.map((e, idx) => (
                    <div key={idx} className="flex items-center justify-between bg-slate-50 dark:bg-slate-800/60 border border-slate-200/60 dark:border-slate-700/60 px-3 py-1.5 rounded-lg text-xs font-mono">
                      <span className="text-slate-800 dark:text-slate-200">{e}</span>
                      <button onClick={() => copyToClipboard(e, `mail_${idx}`)} className="text-slate-400 hover:text-slate-600 ml-2">
                        {copiedKey === `mail_${idx}` ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* YouTube, Facebook, Instagram */}
            {(social.youtubes.length > 0 || social.facebooks.length > 0 || social.instagrams.length > 0) && (
              <div className="space-y-1.5 pt-1">
                <div className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                  Public Social Media Profiles
                </div>
                <div className="flex flex-wrap gap-2">
                  {social.youtubes.map((yt, i) => (
                    <a key={`yt_${i}`} href={yt} target="_blank" rel="noreferrer" className="flex items-center gap-1.5 px-3 py-1 rounded-lg bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:text-rose-300 border border-rose-200 text-xs font-medium hover:underline">
                      <Video className="w-3.5 h-3.5" /> YouTube Channel
                    </a>
                  ))}
                  {social.facebooks.map((fb, i) => (
                    <a key={`fb_${i}`} href={fb} target="_blank" rel="noreferrer" className="flex items-center gap-1.5 px-3 py-1 rounded-lg bg-blue-50 text-blue-700 dark:bg-blue-950/40 dark:text-blue-300 border border-blue-200 text-xs font-medium hover:underline">
                      <Users className="w-3.5 h-3.5" /> Facebook Group
                    </a>
                  ))}
                  {social.instagrams.map((insta, i) => (
                    <a key={`ig_${i}`} href={insta} target="_blank" rel="noreferrer" className="flex items-center gap-1.5 px-3 py-1 rounded-lg bg-pink-50 text-pink-700 dark:bg-pink-950/40 dark:text-pink-300 border border-pink-200 text-xs font-medium hover:underline">
                      <Camera className="w-3.5 h-3.5" /> Instagram
                    </a>
                  ))}
                </div>
              </div>
            )}

            {social.total_channels === 0 && (
              <div className="text-center p-6 text-slate-400 text-xs italic">
                No external social recruitment channels or support bots detected in this crawl session.
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Bottom Card: Harvested Footer Links Audit */}
      {legal.footer_links.length > 0 && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <FileCheck2 className="w-4 h-4 text-emerald-600" />
              <h3 className="font-bold text-slate-900 dark:text-white text-sm">
                Discovered Platform Links & Legal Pages ({legal.footer_links_count})
              </h3>
            </div>
            <input
              type="text"
              placeholder="Filter links..."
              value={footerSearch}
              onChange={(e) => setFooterSearch(e.target.value)}
              className="text-xs px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white w-64 focus:outline-hidden"
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5 max-h-72 overflow-y-auto">
            {filteredFooter.map((item, i) => (
              <div key={i} className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-800/50 border border-slate-200/60 dark:border-slate-700/60 text-xs flex flex-col justify-between">
                <span className="font-semibold text-slate-800 dark:text-slate-200 truncate">{item.text || "Unnamed Link"}</span>
                <span className="text-[11px] text-slate-400 font-mono truncate mt-1">{item.href}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
