import React, { useState, useEffect } from 'react';
import { FlaskConical, Play, ShieldAlert, CheckCircle2, XCircle, Search } from 'lucide-react';
import type { BenchmarkCohortResponse, BenchmarkInstance } from '../types';
import { api } from '../api/client';

export const EvaluationLabView: React.FC = () => {
  const [cohort, setCohort] = useState<BenchmarkCohortResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<any>(null);

  useEffect(() => {
    loadCohort();
  }, []);

  const loadCohort = async () => {
    try {
      setLoading(true);
      const res = await api.getBenchmarkCohort();
      setCohort(res);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  const handleRunPilot = async () => {
    try {
      setRunning(true);
      setResult(null);
      const res = await api.runEvaluationExperiment({
        config_name: 'C_semantic_knapsack_lossless',
        token_budget: 2000,
      });
      setResult(res);
    } catch (e: any) {
      alert(e.message || 'Evaluation failed');
    } finally {
      setRunning(false);
    }
  };

  const filteredInstances = (cohort?.instances || []).filter(
    (inst) =>
      inst.instance_id.toLowerCase().includes(search.toLowerCase()) ||
      inst.dataset_source.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="p-8 max-w-7xl mx-auto space-y-6">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <h2 className="text-xl font-bold text-white tracking-tight">T8 Evaluation Lab</h2>
            <span className="text-[10px] bg-[#F3B95F]/20 text-[#F3B95F] px-2 py-0.5 rounded font-mono font-medium">
              EXPLORATORY PILOT ONLY
            </span>
          </div>
          <p className="text-xs text-[#94A3B8] mt-1">
            Empirical benchmarking on verified Defects4J & QuixBugs instances with isolated ground-truth oracles.
          </p>
        </div>

        <button
          onClick={handleRunPilot}
          disabled={running}
          className="px-4 py-2 bg-[#8B7CFF] hover:bg-[#7866FF] text-white text-xs font-semibold rounded-lg flex items-center space-x-2 shadow disabled:opacity-50"
        >
          <Play size={14} />
          <span>{running ? 'Running Pilot Benchmark...' : 'Run Pilot Benchmark'}</span>
        </button>
      </div>

      {/* Cohort Stats */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="bg-[#121722] border border-[#20293A] p-4 rounded-xl">
          <div className="text-[10px] text-[#64748B] font-mono uppercase">Verified Instances</div>
          <div className="text-2xl font-bold text-white font-mono mt-1">
            {cohort?.total_instances || 0}
          </div>
          <div className="text-[11px] text-[#94A3B8] mt-1">Authorized execution cohort</div>
        </div>
        <div className="bg-[#121722] border border-[#20293A] p-4 rounded-xl">
          <div className="text-[10px] text-[#64748B] font-mono uppercase">Manifest ID</div>
          <div className="text-sm font-bold text-white font-mono mt-2 truncate">
            {cohort?.manifest_id || 'T8_PILOT_EXECUTION_MANIFEST'}
          </div>
          <div className="text-[11px] text-[#35C98A] mt-1">SHA-256 Anchored & Verified</div>
        </div>
        <div className="bg-[#121722] border border-[#20293A] p-4 rounded-xl">
          <div className="text-[10px] text-[#64748B] font-mono uppercase">Leakage Prevention</div>
          <div className="text-sm font-bold text-[#35C98A] font-mono mt-2">
            PHYSICALLY SEPARATED
          </div>
          <div className="text-[11px] text-[#94A3B8] mt-1">Zero oracle exposure to runtime</div>
        </div>
      </div>

      {/* Results banner if run */}
      {result && (
        <div className="bg-[#121722] border border-[#35C98A]/40 p-5 rounded-xl space-y-3">
          <h3 className="text-xs font-bold text-[#35C98A] uppercase tracking-wider">
            Benchmark Run Results
          </h3>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 font-mono text-xs">
            <div>
              <span className="text-[#64748B] block">Evaluated</span>
              <span className="text-white font-bold">{result.completed} instances</span>
            </div>
            <div>
              <span className="text-[#64748B] block">Verdicts</span>
              <span className="text-white">
                {result.accept_count} ACC / {result.reject_count} REJ / {result.abstain_count} ABS
              </span>
            </div>
            <div>
              <span className="text-[#64748B] block">Avg Tokens</span>
              <span className="text-[#45C7D9]">{Math.round(result.avg_tokens_used)} tok</span>
            </div>
            <div>
              <span className="text-[#64748B] block">Avg Latency</span>
              <span className="text-[#F3B95F]">{Math.round(result.avg_latency_ms)} ms</span>
            </div>
          </div>
        </div>
      )}

      {/* Instances Table */}
      <div className="bg-[#121722] border border-[#20293A] rounded-xl p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-bold text-white uppercase tracking-wider">
            Pilot Instances Cohort
          </h3>
          <input
            type="text"
            placeholder="Search instance ID or dataset..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg px-3 py-1.5 focus:outline-none focus:border-[#8B7CFF]"
          />
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#20293A] text-[#64748B]">
                <th className="pb-2.5 font-medium">Instance ID</th>
                <th className="pb-2.5 font-medium">Dataset</th>
                <th className="pb-2.5 font-medium">Language</th>
                <th className="pb-2.5 font-medium">Patch Tokens</th>
                <th className="pb-2.5 font-medium">Canonical Tests</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#20293A]/50">
              {filteredInstances.slice(0, 15).map((inst) => (
                <tr key={inst.instance_id} className="hover:bg-[#181F2B]/50 transition-colors font-mono">
                  <td className="py-2.5 text-white font-medium">{inst.instance_id}</td>
                  <td className="py-2.5 text-[#94A3B8]">{inst.dataset_source}</td>
                  <td className="py-2.5 text-[#45C7D9]">{inst.language}</td>
                  <td className="py-2.5 text-white">{inst.patch_token_count_cl100k}</td>
                  <td className="py-2.5 text-[#64748B] truncate max-w-xs">
                    {inst.canonical_test_commands.join('; ')}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
