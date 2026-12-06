import React from 'react';
import { OptimizeResponse } from '../types';
import { CheckCircle2, AlertTriangle, ArrowRight, ShieldCheck, Flame, Cpu, Database } from 'lucide-react';

interface Props {
  result: OptimizeResponse | null;
  onNavigate: (view: string) => void;
}

export const BudgetExperimentView: React.FC<Props> = ({ result, onNavigate }) => {
  if (!result) {
    return (
      <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-12 text-center space-y-3">
        <Database className="w-10 h-10 text-slate-500 mx-auto" />
        <h3 className="text-base font-semibold text-white">No Active Experiment Record</h3>
        <p className="text-xs text-slate-400 max-w-sm mx-auto">
          Run an optimization in the Playground to inspect live token budget packing metrics.
        </p>
        <button
          onClick={() => onNavigate('playground')}
          className="inline-flex items-center gap-2 px-4 py-2 bg-cyan-600 hover:bg-cyan-500 text-white font-semibold text-xs rounded-lg transition"
        >
          Go to Playground
        </button>
      </div>
    );
  }

  const isCompliant = result.is_compliant;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-slate-900/60 border border-slate-800 rounded-xl p-6">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-xl font-bold text-white tracking-tight">Token Budget Experiment</h1>
            <span
              className={`px-2.5 py-0.5 text-xs font-semibold rounded-full border ${
                isCompliant
                  ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                  : 'bg-rose-500/10 text-rose-400 border-rose-500/20'
              }`}
            >
              {result.status}
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-1">
            Experiment ID: <span className="font-mono text-slate-300">{result.experiment_id}</span> ({result.timestamp})
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => onNavigate('evidence-explorer')}
            className="px-3.5 py-2 text-xs font-semibold text-slate-200 bg-slate-800 hover:bg-slate-700 border border-slate-700 rounded-lg transition"
          >
            Explore Evidence
          </button>
          <button
            onClick={() => onNavigate('comparison')}
            className="px-3.5 py-2 text-xs font-semibold text-white bg-cyan-600 hover:bg-cyan-500 rounded-lg transition"
          >
            Before / After Diff
          </button>
        </div>
      </div>

      {/* Compliance Alert */}
      {!isCompliant && (
        <div className="p-4 bg-amber-500/10 border border-amber-500/20 text-amber-300 rounded-xl flex items-center gap-3 text-xs leading-relaxed">
          <AlertTriangle className="w-5 h-5 shrink-0 text-amber-400" />
          <div>
            <span className="font-bold">Protected Evidence Overflow Detected:</span> Retained tokens ({result.retained_tokens}) exceed requested budget ({result.requested_budget}) by +{result.overflow_tokens} tokens.
            All critical patch evidence was preserved without silent truncation.
          </div>
        </div>
      )}

      {/* Primary Metrics Grid */}
      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-4">
        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4">
          <span className="text-xs text-slate-500 font-medium block">REQUESTED BUDGET</span>
          <span className="text-xl font-bold text-white mt-1 block">{result.requested_budget}</span>
          <span className="text-xs text-slate-500">token ceiling</span>
        </div>

        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4">
          <span className="text-xs text-slate-500 font-medium block">EFFECTIVE BUDGET</span>
          <span className="text-xl font-bold text-cyan-400 mt-1 block">{result.effective_budget}</span>
          <span className="text-xs text-slate-500">after escalation</span>
        </div>

        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4">
          <span className="text-xs text-slate-500 font-medium block">RETAINED TOKENS</span>
          <span className={`text-xl font-bold mt-1 block ${isCompliant ? 'text-emerald-400' : 'text-rose-400'}`}>
            {result.retained_tokens}
          </span>
          <span className="text-xs text-slate-500">packed in context</span>
        </div>

        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4">
          <span className="text-xs text-slate-500 font-medium block">TOKEN SAVINGS</span>
          <span className="text-xl font-bold text-emerald-400 mt-1 block">
            {result.token_savings}
          </span>
          <span className="text-xs text-slate-500">saved ({result.compression_pct}%)</span>
        </div>

        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4">
          <span className="text-xs text-slate-500 font-medium block">OVERFLOW</span>
          <span className="text-xl font-bold text-white mt-1 block">
            {result.overflow_tokens > 0 ? `+${result.overflow_tokens}` : '0'}
          </span>
          <span className="text-xs text-slate-500">tokens over ceiling</span>
        </div>

        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4">
          <span className="text-xs text-slate-500 font-medium block">SOLVER RUNTIME</span>
          <span className="text-xl font-bold text-purple-400 mt-1 block">{result.runtime_ms} ms</span>
          <span className="text-xs text-slate-500">DP & scoring</span>
        </div>
      </div>

      {/* Chunks Breakdown */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-emerald-400" />
              Selected Evidence ({result.selected_chunks.length} chunks)
            </h3>
            <span className="text-xs text-slate-500">{result.retained_tokens} tokens</span>
          </div>
          <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
            {result.selected_chunks.map((c, i) => (
              <div key={i} className="p-3 bg-slate-950/70 border border-slate-800 rounded-lg flex items-center justify-between text-xs">
                <div>
                  <div className="font-semibold text-slate-200 flex items-center gap-2">
                    <span>{c.chunk_id}</span>
                    {c.is_protected && (
                      <span className="px-1.5 py-0.2 bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 rounded text-[10px]">
                        Protected
                      </span>
                    )}
                  </div>
                  <div className="text-slate-500 text-[11px] mt-0.5">{c.category} &bull; Score: {c.score}</div>
                </div>
                <span className="font-mono text-cyan-400 font-semibold">{c.tokens} tok</span>
              </div>
            ))}
          </div>
        </div>

        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <Flame className="w-4 h-4 text-rose-400" />
              Excluded Evidence ({result.excluded_chunks.length} chunks)
            </h3>
            <span className="text-xs text-slate-500">Pruned by knapsack ceiling</span>
          </div>
          <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
            {result.excluded_chunks.length === 0 ? (
              <div className="text-xs text-slate-500 py-8 text-center">Zero chunks excluded (all fit within budget).</div>
            ) : (
              result.excluded_chunks.map((c, i) => (
                <div key={i} className="p-3 bg-slate-950/70 border border-slate-800 rounded-lg flex items-center justify-between text-xs">
                  <div>
                    <div className="font-semibold text-slate-300">{c.chunk_id}</div>
                    <div className="text-slate-500 text-[11px] mt-0.5">{c.category} &bull; Excluded</div>
                  </div>
                  <span className="font-mono text-slate-500">{c.tokens} tok</span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
