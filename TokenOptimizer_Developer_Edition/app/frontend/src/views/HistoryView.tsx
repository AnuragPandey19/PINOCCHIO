import React, { useEffect, useState } from 'react';
import { History, Trash2, ArrowRight, ExternalLink } from 'lucide-react';

interface Props {
  onSelectExperiment: (exp: any) => void;
  onNavigate: (view: string) => void;
}

export const HistoryView: React.FC<Props> = ({ onSelectExperiment, onNavigate }) => {
  const [history, setHistory] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);

  const loadHistory = async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/history');
      const data = await res.json();
      setHistory(data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadHistory();
  }, []);

  const handleClearHistory = async () => {
    if (!confirm('Clear all local experiment history?')) return;
    try {
      await fetch('/api/history/clear', { method: 'POST' });
      loadHistory();
    } catch (err) {
      console.error(err);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight">Experiment History</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Audit trail of recent token optimization runs recorded in local JSON storage.
          </p>
        </div>
        {history.length > 0 && (
          <button
            onClick={handleClearHistory}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-rose-400 border border-slate-700 text-xs font-medium rounded-lg transition"
          >
            <Trash2 className="w-3.5 h-3.5" />
            Clear History
          </button>
        )}
      </div>

      <div className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900 text-slate-400 border-b border-slate-800 font-medium">
              <tr>
                <th className="px-5 py-3">Experiment ID</th>
                <th className="px-4 py-3">Timestamp</th>
                <th className="px-4 py-3">Budget</th>
                <th className="px-4 py-3">Retained Tokens</th>
                <th className="px-4 py-3">Savings</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Runtime</th>
                <th className="px-5 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 font-mono">
              {history.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-5 py-8 text-center text-slate-500 font-sans">
                    No optimization runs recorded yet.
                  </td>
                </tr>
              ) : (
                history.map((row, idx) => (
                  <tr key={idx} className="hover:bg-slate-800/20 transition">
                    <td className="px-5 py-3.5 font-bold text-cyan-400">{row.experiment_id}</td>
                    <td className="px-4 py-3.5 text-slate-400">{row.timestamp}</td>
                    <td className="px-4 py-3.5 text-white">{row.requested_budget} tok</td>
                    <td className="px-4 py-3.5 text-slate-200">{row.retained_tokens} tok</td>
                    <td className="px-4 py-3.5 text-emerald-400">{row.token_savings} ({row.compression_pct}%)</td>
                    <td className="px-4 py-3.5">
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-semibold border ${
                          row.is_compliant
                            ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                            : 'bg-rose-500/10 text-rose-400 border-rose-500/20'
                        }`}
                      >
                        {row.status}
                      </span>
                    </td>
                    <td className="px-4 py-3.5 text-slate-400">{row.runtime_ms} ms</td>
                    <td className="px-5 py-3.5 text-right font-sans">
                      <button
                        onClick={() => {
                          onSelectExperiment(row);
                          onNavigate('budget-experiment');
                        }}
                        className="text-cyan-400 hover:text-cyan-300 font-medium inline-flex items-center gap-1"
                      >
                        Inspect <ArrowRight className="w-3 h-3" />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
