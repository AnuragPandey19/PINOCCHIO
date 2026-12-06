import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Coins,
  Clock,
  ArrowRight,
  TrendingUp,
  FolderGit2,
  FileCode2,
} from 'lucide-react';
import {
  PieChart,
  Pie,
  Cell,
  ResponsiveContainer,
  Tooltip,
  BarChart,
  Bar,
  XAxis,
  YAxis,
} from 'recharts';
import type { DashboardSummary, AssessmentSummary } from '../types';
import { api } from '../api/client';

interface DashboardViewProps {
  onNavigateToAssessment: (id: string) => void;
  onNewAssessment: () => void;
}

export const DashboardView: React.FC<DashboardViewProps> = ({
  onNavigateToAssessment,
  onNewAssessment,
}) => {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadDashboard();
  }, []);

  const loadDashboard = async () => {
    try {
      setLoading(true);
      const summary = await api.getDashboardSummary();
      setData(summary);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="p-8 flex items-center justify-center text-sm text-[#94A3B8]">
        <div className="animate-spin w-5 h-5 border-2 border-[#8B7CFF] border-t-transparent rounded-full mr-3" />
        Loading real assessment metrics...
      </div>
    );
  }

  const verdictData = [
    { name: 'ACCEPT (Correct)', value: data?.accept_count || 0, color: '#35C98A' },
    { name: 'REJECT (Incorrect)', value: data?.reject_count || 0, color: '#F16C78' },
    { name: 'ABSTAIN (Overfitting/Uncertain)', value: data?.abstain_count || 0, color: '#F3B95F' },
  ];

  return (
    <div className="p-8 space-y-8 max-w-7xl mx-auto">
      {/* Top Banner / Hero */}
      <div className="flex items-center justify-between bg-gradient-to-r from-[#121722] via-[#181F2B] to-[#121722] p-6 rounded-xl border border-[#20293A]">
        <div>
          <h2 className="text-xl font-bold text-white tracking-tight">
            Automated Patch Correctness & Evidence Verification
          </h2>
          <p className="text-xs text-[#94A3B8] mt-1 max-w-2xl leading-relaxed">
            PINOCCHIO evaluates candidate patches against reported bugs and repository context under token budgets.
            Decisions are mapped strictly: <strong className="text-[#35C98A]">CORRECT → ACCEPT</strong>,{' '}
            <strong className="text-[#F16C78]">INCORRECT → REJECT</strong>, and{' '}
            <strong className="text-[#F3B95F]">OVERFITTING → ABSTAIN</strong>.
          </p>
        </div>
        <button
          onClick={onNewAssessment}
          className="px-4 py-2.5 bg-[#8B7CFF] hover:bg-[#7866FF] text-white text-xs font-semibold rounded-lg shadow-lg hover:shadow-[#8B7CFF]/20 transition-all flex items-center space-x-2 shrink-0"
        >
          <span>Assess New Patch</span>
          <ArrowRight size={14} />
        </button>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="bg-[#121722] border border-[#20293A] p-5 rounded-xl">
          <div className="flex items-center justify-between text-[#94A3B8] text-xs">
            <span>Total Evaluated</span>
            <FileCode2 size={16} className="text-[#8B7CFF]" />
          </div>
          <div className="text-2xl font-bold text-white font-mono mt-2">
            {data?.total_assessments || 0}
          </div>
          <div className="text-[11px] text-[#64748B] mt-1">Patches across projects</div>
        </div>

        <div className="bg-[#121722] border border-[#20293A] p-5 rounded-xl">
          <div className="flex items-center justify-between text-[#94A3B8] text-xs">
            <span>Accept / Reject / Abstain</span>
            <CheckCircle2 size={16} className="text-[#35C98A]" />
          </div>
          <div className="text-2xl font-bold text-white font-mono mt-2 flex items-baseline space-x-1.5">
            <span className="text-[#35C98A]">{data?.accept_count || 0}</span>
            <span className="text-[#64748B] text-base">/</span>
            <span className="text-[#F16C78]">{data?.reject_count || 0}</span>
            <span className="text-[#64748B] text-base">/</span>
            <span className="text-[#F3B95F]">{data?.abstain_count || 0}</span>
          </div>
          <div className="text-[11px] text-[#64748B] mt-1">Selective verification policy</div>
        </div>

        <div className="bg-[#121722] border border-[#20293A] p-5 rounded-xl">
          <div className="flex items-center justify-between text-[#94A3B8] text-xs">
            <span>Avg Evidence Tokens</span>
            <Coins size={16} className="text-[#45C7D9]" />
          </div>
          <div className="text-2xl font-bold text-white font-mono mt-2">
            {Math.round(data?.avg_tokens || 0)} <span className="text-xs text-[#94A3B8]">tok</span>
          </div>
          <div className="text-[11px] text-[#64748B] mt-1">Budget knapsack optimization</div>
        </div>

        <div className="bg-[#121722] border border-[#20293A] p-5 rounded-xl">
          <div className="flex items-center justify-between text-[#94A3B8] text-xs">
            <span>Avg Pipeline Latency</span>
            <Clock size={16} className="text-[#F3B95F]" />
          </div>
          <div className="text-2xl font-bold text-white font-mono mt-2">
            {Math.round(data?.avg_duration_ms || 0)} <span className="text-xs text-[#94A3B8]">ms</span>
          </div>
          <div className="text-[11px] text-[#64748B] mt-1">8-stage deterministic execution</div>
        </div>
      </div>

      {/* Charts Section */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Verdict Distribution Donut */}
        <div className="bg-[#121722] border border-[#20293A] p-6 rounded-xl">
          <h3 className="text-xs font-semibold text-white tracking-wide uppercase mb-4">
            Verdict Distribution
          </h3>
          <div className="h-48">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={verdictData}
                  cx="50%"
                  cy="50%"
                  innerRadius={45}
                  outerRadius={70}
                  paddingAngle={4}
                  dataKey="value"
                >
                  {verdictData.map((entry, index) => (
                    <Cell key={`cell-${index}`} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{ backgroundColor: '#181F2B', borderColor: '#20293A', borderRadius: 8, fontSize: 12 }}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="space-y-1.5 mt-2">
            {verdictData.map((v) => (
              <div key={v.name} className="flex items-center justify-between text-xs">
                <div className="flex items-center space-x-2">
                  <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: v.color }} />
                  <span className="text-[#94A3B8]">{v.name}</span>
                </div>
                <span className="font-mono text-white font-semibold">{v.value}</span>
              </div>
            ))}
          </div>
        </div>

        {/* Recent Evaluations Table */}
        <div className="lg:col-span-2 bg-[#121722] border border-[#20293A] p-6 rounded-xl flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-xs font-semibold text-white tracking-wide uppercase">
                Recent Patch Assessments
              </h3>
              <span className="text-xs text-[#64748B]">Real Audit Ledger</span>
            </div>

            {(!data?.recent_assessments || data.recent_assessments.length === 0) ? (
              <div className="py-12 text-center text-xs text-[#64748B]">
                No assessments recorded yet. Submit a repository and patch to begin.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[#20293A] text-[#64748B]">
                      <th className="pb-2.5 font-medium">Title</th>
                      <th className="pb-2.5 font-medium">Status</th>
                      <th className="pb-2.5 font-medium">Verdict</th>
                      <th className="pb-2.5 font-medium">Confidence</th>
                      <th className="pb-2.5 font-medium">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#20293A]/50">
                    {data.recent_assessments.map((item) => (
                      <tr key={item.id} className="hover:bg-[#181F2B]/50 transition-colors">
                        <td className="py-3 font-medium text-white max-w-xs truncate">{item.title}</td>
                        <td className="py-3 font-mono text-[11px] text-[#94A3B8]">
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] ${
                              item.status === 'COMPLETED'
                                ? 'bg-[#35C98A]/10 text-[#35C98A]'
                                : item.status === 'FAILED'
                                ? 'bg-[#F16C78]/10 text-[#F16C78]'
                                : 'bg-[#F3B95F]/10 text-[#F3B95F]'
                            }`}
                          >
                            {item.status}
                          </span>
                        </td>
                        <td className="py-3 font-mono font-semibold">
                          {item.verdict === 'ACCEPT' && <span className="text-[#35C98A]">ACCEPT</span>}
                          {item.verdict === 'REJECT' && <span className="text-[#F16C78]">REJECT</span>}
                          {item.verdict === 'ABSTAIN' && <span className="text-[#F3B95F]">ABSTAIN</span>}
                          {!item.verdict && <span className="text-[#64748B]">—</span>}
                        </td>
                        <td className="py-3 font-mono text-white">
                          {item.confidence ? `${(item.confidence * 100).toFixed(1)}%` : '—'}
                        </td>
                        <td className="py-3">
                          <button
                            onClick={() => onNavigateToAssessment(item.id)}
                            className="text-[#8B7CFF] hover:underline font-medium text-[11px]"
                          >
                            Inspect →
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
