import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import ReactECharts from "echarts-for-react";
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from "recharts";
import { Film, QrCode, Building, Bitcoin, Target, XOctagon, CheckCircle2, ShieldAlert, Timer, Activity, User } from "lucide-react";
import { formatDurationMinSec, formatTimeWindowMinSec } from "@/lib/utils";

export function OverviewTab({ metrics, summaryData }: { metrics: any, summaryData: any }) {
  if (!metrics) return null;

  const buildGanttData = () => {
    const lanes = [
      { name: "Crypto Context", data: metrics.cryptoSegs, color: "#7C3AED", laneIdx: 0 },
      { name: "Banking Context", data: metrics.bankingSegs, color: "#0891B2", laneIdx: 1 },
      { name: "Failed Transaction", data: metrics.failedTxRecords.map((t: any) => {
          const match = t.transaction_time.match(/([\d.]+)[–\-]([\d.]+)/);
          if (match) return { start_time: parseFloat(match[1]), end_time: parseFloat(match[2]) };
          return { start_time: 0, end_time: 0 };
      }), color: "#991B1B", laneIdx: 2 },
      { name: "High Tx Likelihood", data: metrics.txLikelySegs, color: "#DC2626", laneIdx: 3 },
      { name: "QR / Payment", data: metrics.qrSegments, color: "#F59E0B", laneIdx: 4 },
      { name: "Betting UI", data: metrics.bettingNonZero.map((s: any, i: number) => metrics.verdicts[i] || {start_time: 0, end_time: 0}), color: "#D97706", laneIdx: 5 },
    ];

    const allItems: any[] = [];
    lanes.forEach(lane => {
      lane.data.forEach((seg: any) => {
        if (!seg.end_time) return; // skip invalid
        allItems.push({
          name: lane.name,
          value: [
            lane.laneIdx, 
            seg.start_time, 
            seg.end_time, 
            `${lane.name}\n${formatTimeWindowMinSec(seg.start_time, seg.end_time)}`
          ],
          itemStyle: { color: lane.color }
        });
      });
    });

    return {
      tooltip: {
        formatter: (params: any) => params.value[3].replace(/\n/g, '<br/>')
      },
      grid: { left: 140, right: 20, top: 10, bottom: 30 },
      xAxis: { type: 'value', min: 0, max: metrics.totalDuration },
      yAxis: { 
        data: ["Crypto Context", "Banking Context", "Failed Transaction", "High Tx Likelihood", "QR / Payment", "Betting UI"],
        axisLine: { show: false }, axisTick: { show: false }
      },
      series: [{
        type: 'custom',
        renderItem: (params: any, api: any) => {
          const categoryIndex = api.value(0);
          const start = api.coord([api.value(1), categoryIndex]);
          const end = api.coord([api.value(2), categoryIndex]);
          const height = api.size([0, 1])[1] * 0.6;
          
          return {
            type: 'rect',
            shape: {
              x: start[0],
              y: start[1] - height / 2,
              width: Math.max(end[0] - start[0], 2),
              height: height
            },
            style: api.style()
          };
        },
        encode: { x: [1, 2], y: 0 },
        data: allItems
      }]
    };
  };

  return (
    <div className="space-y-8 font-['Inter']">
      <div className="grid grid-cols-2 md:grid-cols-6 gap-4">
        <MetricCard title="Segments" value={metrics.segmentCount} sub={`${formatDurationMinSec(metrics.totalDuration)} video`} Icon={Film} />
        <MetricCard title="QR Detected" value={metrics.totalQrCodes} sub={`${metrics.qrSegments.length} events`} Icon={QrCode} />
        <MetricCard title="Banking Segs" value={metrics.bankingSegs.length} sub={`${(metrics.bankingSegs.length/metrics.segmentCount*100).toFixed(0)}% coverage`} Icon={Building} />
        <MetricCard title="Crypto Segs" value={metrics.cryptoSegs.length} sub={`${(metrics.cryptoSegs.length/metrics.segmentCount*100).toFixed(0)}% coverage`} Icon={Bitcoin} />
        <MetricCard title="Betting Coverage" value={`${metrics.bettingPct}%`} sub={`${metrics.bettingNonZero.length} segments`} Icon={Target} />
        <MetricCard title="Failed Tx" value={metrics.failedTxTimes.length} sub="unconfirmed attempts" highlight={metrics.failedTxTimes.length > 0} Icon={XOctagon} />
      </div>

      <div className="grid grid-cols-1 md:grid-cols-12 gap-6">
        <div className="md:col-span-6">
          <div className="section-header flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Target className="w-4 h-4 text-slate-400" /> Executive Summary
            </div>
            <span className="text-xs font-semibold text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/60 border border-blue-200 dark:border-blue-800/80 px-2.5 py-0.5 rounded-md flex items-center gap-1.5 font-sans">
              <User className="w-3.5 h-3.5 text-blue-500" />
              <span>Investigator: <strong className="text-slate-900 dark:text-white">{summaryData?.investigator_name || "Satyam"}</strong></span>
            </span>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <ExecCard label="Betting Coverage" value={`${metrics.bettingPct}%`} />
            <ExecCard label="Max Betting Score" value={`${metrics.maxBetScore.toFixed(1)} / 100`} />
            <ExecCard label="Avg Betting Score" value={`${metrics.avgBetScore.toFixed(1)} / 100`} />
            <ExecCard label="Banking Segments" value={`${metrics.bankingSegs.length} / ${metrics.segmentCount}`} />
            <ExecCard label="Crypto Segments" value={`${metrics.cryptoSegs.length} / ${metrics.segmentCount}`} />
            <ExecCard label="QR / Payment Events" value={`${metrics.qrSegments.length} events`} />
            <ExecCard label="High Tx Likelihood" value={`${metrics.txLikelySegs.length} segments`} />
            <ExecCard label="Failed Transactions" value={`${metrics.failedTxTimes.length} attempts`} />
            <ExecCard label="Tx Executed" value={`${metrics.txExecSegs.length} confirmed`} />
            <ExecCard label="Video Duration" value={formatDurationMinSec(metrics.totalDuration)} />
          </div>
        </div>
        
        <div className="md:col-span-6">
          <div className="section-header flex items-center gap-2 font-mono"><ShieldAlert className="w-4 h-4 text-slate-400" /> Signal Coverage</div>
          <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-5">
            <SignalBar label="Banking Context" count={metrics.bankingSegs.length} total={metrics.segmentCount} colorHex="#0891B2" />
            <SignalBar label="Crypto Context" count={metrics.cryptoSegs.length} total={metrics.segmentCount} colorHex="#7C3AED" />
            <SignalBar label="Transaction Likely" count={metrics.txLikelySegs.length} total={metrics.segmentCount} colorHex="#DC2626" />
            <SignalBar label="QR Code Detected" count={metrics.qrSegments.length} total={metrics.segmentCount} colorHex="#F59E0B" />
            <SignalBar label="Betting Coverage" count={metrics.bettingNonZero.length} total={metrics.betScores.length || 1} colorHex="#D97706" />
            <SignalBar label="Failed Tx" count={metrics.failedTxTimes.length} total={Math.max(metrics.failedTxRecords?.length || 1, 1)} colorHex="#991B1B" />
          </div>
        </div>
      </div>

      <div>
        <div className="section-header flex items-center gap-2 font-mono"><Activity className="w-4 h-4 text-slate-400" /> Signal Strength Over Time</div>
        <div className="text-[0.79rem] text-slate-500 dark:text-slate-400 mb-3">
          Continuous tracking of banking, crypto, and transaction intent across the video duration.
        </div>
        <div className="border border-slate-200/90 dark:border-slate-800 rounded-2xl bg-white dark:bg-slate-900 p-4 h-[300px] shadow-xs">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={metrics.verdicts.map((v: any) => ({ time: parseFloat(v.start_time.toFixed(1)), banking: v.banking_context || 0, crypto: v.crypto_context || 0, transaction: v.transaction_likely || 0 }))} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
              <defs>
                <linearGradient id="colorBanking" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#0891B2" stopOpacity={0.3}/>
                  <stop offset="95%" stopColor="#0891B2" stopOpacity={0}/>
                </linearGradient>
                <linearGradient id="colorCrypto" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#7C3AED" stopOpacity={0.3}/>
                  <stop offset="95%" stopColor="#7C3AED" stopOpacity={0}/>
                </linearGradient>
                <linearGradient id="colorTx" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#DC2626" stopOpacity={0.3}/>
                  <stop offset="95%" stopColor="#DC2626" stopOpacity={0}/>
                </linearGradient>
              </defs>
              <XAxis dataKey="time" tick={{ fontSize: 11, fill: '#64748B' }} tickFormatter={(val) => `${val}s`} axisLine={false} tickLine={false} />
              <YAxis tick={{ fontSize: 11, fill: '#64748B' }} axisLine={false} tickLine={false} />
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E2E8F0" />
              <Tooltip 
                contentStyle={{ borderRadius: '12px', border: '1px solid #E2E8F0', boxShadow: '0 4px 6px -1px rgb(0 0 0 / 0.1)', fontSize: '12px' }}
                labelFormatter={(val) => `Time: ${val}s`}
              />
              <Area type="monotone" dataKey="banking" name="Banking" stroke="#0891B2" strokeWidth={2} fillOpacity={1} fill="url(#colorBanking)" />
              <Area type="monotone" dataKey="crypto" name="Crypto" stroke="#7C3AED" strokeWidth={2} fillOpacity={1} fill="url(#colorCrypto)" />
              <Area type="monotone" dataKey="transaction" name="Tx Likely" stroke="#DC2626" strokeWidth={2} fillOpacity={1} fill="url(#colorTx)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div>
        <div className="section-header font-mono">Video Event Timeline — Full Duration Overview</div>
        <div className="text-[0.79rem] text-slate-500 dark:text-slate-400 mb-3">
          Six signal lanes plotted across the full video. Hover each bar for exact timestamps and context scores.
        </div>
        <div className="border border-slate-200/90 dark:border-slate-800 rounded-2xl bg-white dark:bg-slate-900 p-3 shadow-xs">
           <ReactECharts option={buildGanttData()} style={{ height: '310px', width: '100%' }} />
        </div>
        <div className="flex gap-4 flex-wrap text-[0.71rem] text-[#64748B] mt-2">
          <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-[#D97706]"></span>Betting UI</span>
          <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-[#F59E0B]"></span>QR / Payment</span>
          <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-[#DC2626]"></span>High Tx Likelihood</span>
          <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-[#991B1B]"></span>Failed Transaction</span>
          <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-[#0891B2]"></span>Banking Context</span>
          <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-[#7C3AED]"></span>Crypto Context</span>
        </div>
      </div>

      <div>
        <div className="section-header">Key Event Alerts</div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <AlertBox 
            title="⬛ QR / Payment Codes Detected" 
            items={metrics.qrSegments.map((v:any) => formatTimeWindowMinSec(v.start_time, v.end_time))} 
            empty="No QR codes detected" 
            type="qr"
          />
          <AlertBox 
            title="⚡ High-Confidence Transaction Segments" 
            items={metrics.txLikelySegs.slice(0, 6).map((v:any) => formatTimeWindowMinSec(v.start_time, v.end_time))} 
            empty="No high-confidence transactions" 
            type="qr"
          />
          <AlertBox 
            title="✗ Failed / Unconfirmed Transaction Attempts" 
            items={metrics.failedTxTimes} 
            empty="No failed transactions detected" 
            type="tx"
          />
        </div>
      </div>
    </div>
  );
}

function AlertBox({ title, items, empty, type }: any) {
  if (items.length === 0) {
    return <div className="verdict-row text-slate-400">{empty}</div>;
  }
  
  const alertClass = type === 'tx' ? 'tx-alert' : 'qr-alert';
  const titleClass = type === 'tx' ? 'tx-alert-title' : 'qr-alert-title';
  
  return (
    <div className={alertClass}>
      <div className={titleClass}>{title}</div>
      <div className="space-y-1 mt-1">
        {items.map((item: string, i: number) => <div key={i}>• {item}</div>)}
      </div>
    </div>
  );
}

function MetricCard({ title, value, sub, highlight, Icon }: any) {
  return (
    <div className={`p-4 rounded-2xl border transition-all duration-200 hover:-translate-y-0.5 ${
      highlight 
        ? 'bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-900/60 shadow-xs' 
        : 'bg-white dark:bg-slate-900 border-slate-200/90 dark:border-slate-800 shadow-xs hover:shadow-md'
    }`}>
      <div className="flex items-center justify-between mb-2">
        <div className={`text-[10px] font-bold uppercase tracking-wider font-mono ${highlight ? 'text-rose-600 dark:text-rose-400' : 'text-slate-400 dark:text-slate-500'}`}>{title}</div>
        {Icon && <Icon className={`w-4 h-4 ${highlight ? 'text-rose-500' : 'text-slate-400 dark:text-slate-500'}`} />}
      </div>
      <div className={`text-2xl lg:text-3xl font-extrabold font-['JetBrains_Mono'] tracking-tight ${highlight ? 'text-rose-600 dark:text-rose-400' : 'text-slate-900 dark:text-white'}`}>{value}</div>
      <div className={`text-[11px] mt-1 font-medium font-mono ${highlight ? 'text-rose-500 dark:text-rose-400/80' : 'text-slate-500 dark:text-slate-400'}`}>{sub}</div>
    </div>
  );
}

function ExecCard({ label, value }: { label: string, value: string }) {
  return (
    <div className="flex flex-col p-3.5 bg-slate-50/90 dark:bg-slate-900/80 rounded-xl border border-slate-200/80 dark:border-slate-800 transition-all">
      <span className="text-[10px] font-bold text-slate-400 dark:text-slate-500 uppercase tracking-wider font-mono mb-1">{label}</span>
      <span className="font-['JetBrains_Mono'] text-sm font-bold text-slate-900 dark:text-slate-100">{value}</span>
    </div>
  );
}

function SignalBar({ label, count, total, colorHex }: { label: string; count: number; total: number; colorHex: string }) {
  const pct = total ? Math.min((count / total) * 100, 100) : 0;
  return (
    <div className="space-y-1.5">
      <div className="flex justify-between text-sm items-center">
        <span className="font-semibold text-slate-800 dark:text-slate-200">{label}</span>
        <div className="flex items-center gap-2">
          <span className="text-xs text-slate-400 dark:text-slate-500 font-mono">{count} / {total}</span>
          <span className="font-['JetBrains_Mono'] text-xs font-bold text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded-md border border-slate-200/60 dark:border-slate-700/60">
            {pct.toFixed(1)}%
          </span>
        </div>
      </div>
      <div className="w-full h-2.5 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden">
        <div
          className="h-full rounded-full transition-all duration-500 shadow-xs"
          style={{ width: `${pct}%`, backgroundColor: colorHex }}
        />
      </div>
    </div>
  );
}
