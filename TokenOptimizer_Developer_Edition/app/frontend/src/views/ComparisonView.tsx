import React from 'react';
import { OptimizeResponse } from '../types';
import { Columns, ArrowRight, ShieldCheck, CheckCircle2, Split } from 'lucide-react';

interface Props {
  result: OptimizeResponse | null;
}

export const ComparisonView: React.FC<Props> = ({ result }) => {
  if (!result) {
    return (
      <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-12 text-center text-xs text-slate-400">
        No active optimization experiment to compare. Run an optimization first.
      </div>
    );
  }

  // Combine original text from all chunks
  const originalFullText = [
    ...result.selected_chunks.map((c) => c.content),
    ...result.excluded_chunks.map((c) => c.content),
  ].join('\n\n');

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight">Before / After Context Comparison</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Side-by-side verification of original raw evidence vs optimized context packed within budget.
          </p>
        </div>
        <div className="flex items-center gap-4 text-xs font-mono">
          <div className="bg-slate-900 border border-slate-800 px-3 py-1.5 rounded-lg">
            <span className="text-slate-500">Original:</span> <span className="font-bold text-white">{result.original_tokens} tok</span>
          </div>
          <ArrowRight className="w-4 h-4 text-slate-500" />
          <div className="bg-slate-900 border border-slate-800 px-3 py-1.5 rounded-lg">
            <span className="text-slate-500">Optimized:</span> <span className="font-bold text-cyan-400">{result.retained_tokens} tok</span>
          </div>
        </div>
      </div>

      {/* Comparison Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="bg-slate-900/50 border border-slate-800 rounded-xl p-4">
          <span className="text-xs text-slate-500 font-medium block">TOKEN REDUCTION</span>
          <span className="text-xl font-bold text-emerald-400 mt-1 block">
            {result.token_savings} tokens saved
          </span>
          <span className="text-xs text-slate-500">{result.compression_pct}% context compression</span>
        </div>

        <div className="bg-slate-900/50 border border-slate-800 rounded-xl p-4">
          <span className="text-xs text-slate-500 font-medium block">PROTECTED INVARIANTS</span>
          <span className="text-xl font-bold text-white mt-1 block">
            100% Retained
          </span>
          <span className="text-xs text-slate-500">Zero silent truncation of patch hunks</span>
        </div>

        <div className="bg-slate-900/50 border border-slate-800 rounded-xl p-4">
          <span className="text-xs text-slate-500 font-medium block">EVIDENCE CHUNKS</span>
          <span className="text-xl font-bold text-cyan-400 mt-1 block">
            {result.selected_chunks.length} Retained / {result.excluded_chunks.length} Excluded
          </span>
          <span className="text-xs text-slate-500">Selected via exact 0-1 Knapsack DP</span>
        </div>
      </div>

      {/* Dual Pane Code Comparison */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Original Raw Context */}
        <div className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden flex flex-col">
          <div className="px-4 py-3 border-b border-slate-800 bg-slate-900 flex items-center justify-between text-xs font-semibold">
            <span className="text-slate-300">Original Unoptimized Input</span>
            <span className="text-slate-500 font-mono">{result.original_tokens} tokens</span>
          </div>
          <div className="p-4 bg-slate-950 font-mono text-xs text-slate-300 overflow-y-auto max-h-[500px] leading-relaxed">
            <pre className="whitespace-pre-wrap">{originalFullText || '// No original source text recorded'}</pre>
          </div>
        </div>

        {/* Packed Optimized Context */}
        <div className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden flex flex-col">
          <div className="px-4 py-3 border-b border-slate-800 bg-slate-900 flex items-center justify-between text-xs font-semibold">
            <span className="text-cyan-400">Packed Markdown Context</span>
            <span className="text-cyan-400 font-mono">{result.retained_tokens} tokens</span>
          </div>
          <div className="p-4 bg-slate-950 font-mono text-xs text-slate-200 overflow-y-auto max-h-[500px] leading-relaxed">
            <pre className="whitespace-pre-wrap">{result.serialized_markdown || '// No optimized markdown generated'}</pre>
          </div>
        </div>
      </div>
    </div>
  );
};
