import React, { useState } from 'react';
import { BenchmarkResponse } from '../types';
import { BarChart3, Play, Zap, CheckCircle2, TrendingUp, RefreshCw } from 'lucide-react';

export const BenchmarkLabView: React.FC = () => {
  const [budgets, setBudgets] = useState<number[]>([500, 1000, 1500, 2000]);
  const [itemCount, setItemCount] = useState(100);
  const [loading, setLoading] = useState(false);
  const [benchmarkResult, setBenchmarkResult] = useState<BenchmarkResponse | null>(null);

  const handleRunBenchmark = async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/benchmarks/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ budgets, item_count: itemCount, benchmark_type: 'synthetic' }),
      });
      const data = await res.json();
      setBenchmarkResult(data);
    } catch (err: any) {
      alert(`Benchmark execution failed: ${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight">Benchmark Lab</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Compare Exact 0-1 Knapsack Dynamic Programming vs Greedy Value Density ($S_i / T_i$).
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={handleRunBenchmark}
            disabled={loading}
            className="flex items-center gap-2 px-4 py-2 bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-500 hover:to-indigo-500 disabled:opacity-50 text-white font-semibold text-xs rounded-lg transition shadow-md"
          >
            {loading ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
            {loading ? 'Running Benchmark...' : 'Run Benchmark'}
          </button>
        </div>
      </div>

      {/* Summary KPI Cards */}
      {benchmarkResult && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4">
            <span className="text-xs text-slate-500 font-medium block">AVERAGE OPTIMALITY</span>
            <span className="text-2xl font-bold text-emerald-400 mt-1 block">
              {(benchmarkResult.average_optimality_ratio * 100).toFixed(2)}%
            </span>
            <span className="text-xs text-slate-500">Greedy score relative to exact DP</span>
          </div>

          <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4">
            <span className="text-xs text-slate-500 font-medium block">GREEDY SPEEDUP</span>
            <span className="text-2xl font-bold text-cyan-400 mt-1 block">
              {benchmarkResult.average_speedup}x
            </span>
            <span className="text-xs text-slate-500">Faster execution throughput</span>
          </div>

          <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4">
            <span className="text-xs text-slate-500 font-medium block">TEST DATASET</span>
            <span className="text-sm font-bold text-white mt-1 block truncate">
              {benchmarkResult.dataset_name}
            </span>
            <span className="text-xs text-slate-500">{benchmarkResult.item_count} items evaluated</span>
          </div>
        </div>
      )}

      {/* Comparison Data Table */}
      {benchmarkResult && (
        <div className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden">
          <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Algorithmic Performance Comparison</h2>
            <span className="text-xs text-slate-400">Exact DP vs Greedy Density</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900 text-slate-400 border-b border-slate-800 font-medium">
                <tr>
                  <th className="px-5 py-3">Budget</th>
                  <th className="px-4 py-3">DP Items</th>
                  <th className="px-4 py-3">DP Score</th>
                  <th className="px-4 py-3">DP Runtime</th>
                  <th className="px-4 py-3">Greedy Items</th>
                  <th className="px-4 py-3">Greedy Score</th>
                  <th className="px-4 py-3">Greedy Runtime</th>
                  <th className="px-5 py-3">Optimality Ratio</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {benchmarkResult.comparisons.map((row, idx) => (
                  <tr key={idx} className="hover:bg-slate-800/20 transition">
                    <td className="px-5 py-3.5 font-bold text-white">{row.budget} tok</td>
                    <td className="px-4 py-3.5 text-slate-300">{row.dp_items}</td>
                    <td className="px-4 py-3.5 text-slate-200">{row.dp_score}</td>
                    <td className="px-4 py-3.5 text-purple-400">{row.dp_runtime_ms} ms</td>
                    <td className="px-4 py-3.5 text-slate-300">{row.greedy_items}</td>
                    <td className="px-4 py-3.5 text-slate-200">{row.greedy_score}</td>
                    <td className="px-4 py-3.5 text-cyan-400">{row.greedy_runtime_ms} ms</td>
                    <td className="px-5 py-3.5">
                      <span className="text-emerald-400 font-bold">{(row.optimality_ratio * 100).toFixed(2)}%</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
