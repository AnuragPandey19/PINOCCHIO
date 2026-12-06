import React, { useState, useEffect } from 'react';
import {
  History,
  Search,
  Filter,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  ArrowRight,
  RefreshCw,
  ExternalLink,
  Scale,
  Binary,
  Activity,
} from 'lucide-react';
import type { AssessmentSummary } from '../types';
import { api } from '../api/client';

interface AnalysisHistoryViewProps {
  onSelectAssessment: (id: string, view: 'pipeline' | 'evidence' | 'verdict') => void;
  onNewAssessment: () => void;
}

export const AnalysisHistoryView: React.FC<AnalysisHistoryViewProps> = ({
  onSelectAssessment,
  onNewAssessment,
}) => {
  const [assessments, setAssessments] = useState<AssessmentSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [verdictFilter, setVerdictFilter] = useState<string>('ALL');

  useEffect(() => {
    loadAssessments();
  }, []);

  const loadAssessments = async () => {
    try {
      setLoading(true);
      const data = await api.getAssessments(100, 0);
      setAssessments(data);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  const filtered = assessments.filter((a) => {
    const matchesSearch =
      (a.title || '').toLowerCase().includes(search.toLowerCase()) ||
      (a.id || '').toLowerCase().includes(search.toLowerCase());
    const matchesStatus = statusFilter === 'ALL' || a.status === statusFilter;
    const matchesVerdict = verdictFilter === 'ALL' || a.verdict === verdictFilter;
    return matchesSearch && matchesStatus && matchesVerdict;
  });

  return (
    <div className="p-8 max-w-7xl mx-auto space-y-6">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white tracking-tight">Analysis History</h2>
          <p className="text-xs text-[#94A3B8] mt-1">
            Complete audit ledger of candidate patch assessments, jury opinions, and selective verdicts.
          </p>
        </div>

        <div className="flex items-center space-x-3">
          <button
            onClick={loadAssessments}
            className="px-3 py-2 bg-[#181F2B] hover:bg-[#20293A] border border-[#20293A] text-white text-xs font-semibold rounded-lg flex items-center space-x-1.5"
          >
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
            <span>Refresh</span>
          </button>
          <button
            onClick={onNewAssessment}
            className="px-3.5 py-2 bg-[#8B7CFF] hover:bg-[#7866FF] text-white text-xs font-semibold rounded-lg shadow"
          >
            + New Assessment
          </button>
        </div>
      </div>

      {/* Filter and Search Bar */}
      <div className="bg-[#121722] border border-[#20293A] p-4 rounded-xl flex flex-wrap items-center justify-between gap-3">
        <div className="relative flex-1 min-w-[240px]">
          <Search size={14} className="absolute left-3 top-2.5 text-[#64748B]" />
          <input
            type="text"
            placeholder="Search by assessment title or ID..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg pl-8 pr-3 py-2 focus:outline-none focus:border-[#8B7CFF]"
          />
        </div>

        <div className="flex items-center space-x-3 text-xs">
          <div className="flex items-center space-x-1.5">
            <span className="text-[#64748B]">Status:</span>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-md px-2.5 py-1.5 focus:outline-none focus:border-[#8B7CFF]"
            >
              <option value="ALL">All Statuses</option>
              <option value="COMPLETED">Completed</option>
              <option value="RUNNING">Running</option>
              <option value="PENDING">Pending</option>
              <option value="FAILED">Failed</option>
              <option value="CANCELLED">Cancelled</option>
            </select>
          </div>

          <div className="flex items-center space-x-1.5">
            <span className="text-[#64748B]">Verdict:</span>
            <select
              value={verdictFilter}
              onChange={(e) => setVerdictFilter(e.target.value)}
              className="bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-md px-2.5 py-1.5 focus:outline-none focus:border-[#8B7CFF]"
            >
              <option value="ALL">All Verdicts</option>
              <option value="ACCEPT">ACCEPT (Correct)</option>
              <option value="REJECT">REJECT (Incorrect)</option>
              <option value="ABSTAIN">ABSTAIN (Overfitting)</option>
            </select>
          </div>
        </div>
      </div>

      {/* Table of Assessments */}
      <div className="bg-[#121722] border border-[#20293A] rounded-xl overflow-hidden">
        {loading ? (
          <div className="p-12 text-center text-xs text-[#94A3B8]">
            <div className="animate-spin w-5 h-5 border-2 border-[#8B7CFF] border-t-transparent rounded-full mx-auto mb-2" />
            Loading audit ledger...
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-12 text-center text-xs text-[#64748B]">
            No assessments found matching the selected filters.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#20293A] bg-[#181F2B]/40 text-[#64748B]">
                  <th className="py-3 px-4 font-medium">Assessment Title</th>
                  <th className="py-3 px-4 font-medium">Status</th>
                  <th className="py-3 px-4 font-medium">Verdict</th>
                  <th className="py-3 px-4 font-medium">Confidence</th>
                  <th className="py-3 px-4 font-medium">Duration</th>
                  <th className="py-3 px-4 font-medium">Created</th>
                  <th className="py-3 px-4 font-medium text-right">Inspect Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#20293A]/40 font-mono">
                {filtered.map((item) => (
                  <tr key={item.id} className="hover:bg-[#181F2B]/50 transition-colors">
                    <td className="py-3.5 px-4 font-sans font-medium text-white max-w-sm truncate">
                      <div>{item.title}</div>
                      <div className="text-[10px] text-[#64748B] font-mono">{item.id}</div>
                    </td>
                    <td className="py-3.5 px-4">
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-semibold ${
                          item.status === 'COMPLETED'
                            ? 'bg-[#35C98A]/15 text-[#35C98A]'
                            : item.status === 'FAILED'
                            ? 'bg-[#F16C78]/15 text-[#F16C78]'
                            : item.status === 'CANCELLED'
                            ? 'bg-[#64748B]/20 text-[#94A3B8]'
                            : 'bg-[#F3B95F]/15 text-[#F3B95F]'
                        }`}
                      >
                        {item.status}
                      </span>
                    </td>
                    <td className="py-3.5 px-4 font-bold text-xs">
                      {item.verdict === 'ACCEPT' && <span className="text-[#35C98A]">ACCEPT</span>}
                      {item.verdict === 'REJECT' && <span className="text-[#F16C78]">REJECT</span>}
                      {item.verdict === 'ABSTAIN' && <span className="text-[#F3B95F]">ABSTAIN</span>}
                      {!item.verdict && <span className="text-[#64748B] font-normal">—</span>}
                    </td>
                    <td className="py-3.5 px-4 text-white">
                      {item.confidence ? `${(item.confidence * 100).toFixed(1)}%` : '—'}
                    </td>
                    <td className="py-3.5 px-4 text-[#94A3B8]">
                      {item.duration_ms ? `${Math.round(item.duration_ms)}ms` : '—'}
                    </td>
                    <td className="py-3.5 px-4 text-[#64748B] font-sans text-[11px]">
                      {new Date(item.created_at).toLocaleDateString()}
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <div className="flex items-center justify-end space-x-2 font-sans">
                        <button
                          onClick={() => onSelectAssessment(item.id, 'pipeline')}
                          title="View Execution Pipeline"
                          className="p-1.5 bg-[#181F2B] hover:bg-[#20293A] text-[#94A3B8] hover:text-white rounded-md transition-colors"
                        >
                          <Activity size={13} />
                        </button>
                        <button
                          onClick={() => onSelectAssessment(item.id, 'evidence')}
                          title="Explore Packed Evidence"
                          className="p-1.5 bg-[#181F2B] hover:bg-[#20293A] text-[#45C7D9] rounded-md transition-colors"
                        >
                          <Binary size={13} />
                        </button>
                        <button
                          onClick={() => onSelectAssessment(item.id, 'verdict')}
                          title="Inspect Jury Deliberation & Verdict"
                          className="px-2.5 py-1.5 bg-[#8B7CFF]/15 hover:bg-[#8B7CFF]/25 text-[#8B7CFF] rounded-md font-medium text-[11px] flex items-center space-x-1"
                        >
                          <Scale size={12} />
                          <span>Verdict</span>
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
