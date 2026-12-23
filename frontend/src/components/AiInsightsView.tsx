import React from 'react';
import { Database, RefreshCw, Sparkles, Info } from 'lucide-react';
import { useCurrency } from '../currency';
import { useData } from '../hooks';
import { AIInsightsResponse } from '../types';
import { ErrorMessage } from './ErrorMessage';

interface AiInsightsViewProps {
  refreshTrigger: number;
}

export const AiInsightsView: React.FC<AiInsightsViewProps> = ({ refreshTrigger }) => {
  const { convertAmountsIn } = useCurrency();
  const { data, error, loading, reload } = useData<AIInsightsResponse>('/api/ai/insights', refreshTrigger);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white flex items-center gap-2">
            <Sparkles className="h-5 w-5 text-cyan-400" /> AI-Powered Operational Intelligence
          </h2>
          <p className="text-xs text-slate-400">
            Grounded recommendations derived strictly from your live operational records.
          </p>
        </div>
        <button
          onClick={reload}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-[#101A38] px-3.5 py-2 text-xs font-medium text-slate-200 hover:border-cyan-400/50 cursor-pointer"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin text-cyan-400' : ''}`} />
          Re-analyze Live Data
        </button>
      </div>

      <ErrorMessage message={error} />

      {data && (
        <>
          <div className="rounded-2xl border border-cyan-500/30 bg-cyan-500/5 p-4 flex items-start gap-3 text-xs text-cyan-200">
            <Info className="h-4 w-4 text-cyan-400 mt-0.5 shrink-0" />
            <div>
              <div className="font-semibold">Transparency & Data Grounding Guarantee</div>
              <p className="text-slate-300 mt-0.5">{data.methodology_note}</p>
            </div>
          </div>

          <div className="grid gap-5 md:grid-cols-2">
            {data.insights.map((ins) => (
              <div key={ins.id} className="glass-card rounded-2xl p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="rounded-full bg-purple-500/15 border border-purple-500/30 px-2.5 py-0.5 text-[10px] font-semibold uppercase text-purple-300">
                    {ins.domain.replace('_', ' ')}
                  </span>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                      ins.priority === 'critical'
                        ? 'bg-rose-500/20 text-rose-300'
                        : ins.priority === 'high'
                        ? 'bg-amber-500/20 text-amber-300'
                        : 'bg-emerald-500/20 text-emerald-300'
                    }`}
                  >
                    {ins.priority}
                  </span>
                </div>

                <h3 className="text-base font-bold text-white">{ins.title}</h3>

                <div className="rounded-xl bg-[#070B1A]/90 border border-slate-800 p-3">
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold text-emerald-400 mb-1">
                    <Database className="h-3.5 w-3.5" /> Observed Database Facts
                  </div>
                  <p className="text-xs text-slate-300 leading-relaxed">{convertAmountsIn(ins.observed_data)}</p>
                </div>

                <div className="rounded-xl bg-blue-600/10 border border-blue-500/30 p-3">
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold text-cyan-300 mb-1">
                    <Sparkles className="h-3.5 w-3.5" /> AI-Generated Recommendation
                  </div>
                  <p className="text-xs text-slate-200 leading-relaxed">{ins.ai_recommendation}</p>
                </div>

                <p className="text-[11px] text-slate-500 italic">{ins.explanation}</p>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
};
