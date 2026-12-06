import React, { useState, useEffect } from 'react';
import {
  Scale,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  ShieldCheck,
  Coins,
  Brain,
  Layers,
  ArrowRight,
  Info,
} from 'lucide-react';
import type { VerdictDetail, AssessmentSummary } from '../types';
import { api } from '../api/client';

interface VerdictViewProps {
  assessmentId: string | null;
  onNavigateToEvidence?: (id: string) => void;
  onSelectAssessmentId?: (id: string) => void;
}

export const VerdictView: React.FC<VerdictViewProps> = ({
  assessmentId,
  onNavigateToEvidence,
  onSelectAssessmentId,
}) => {
  const [assessments, setAssessments] = useState<AssessmentSummary[]>([]);
  const [selectedAsmId, setSelectedAsmId] = useState<string>(assessmentId || '');
  const [verdict, setVerdict] = useState<VerdictDetail | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.getAssessments(50, 0).then((data) => {
      setAssessments(data);
      if (!selectedAsmId && data.length > 0) {
        setSelectedAsmId(data[0].id);
        if (onSelectAssessmentId) onSelectAssessmentId(data[0].id);
      }
    });
  }, []);

  useEffect(() => {
    if (assessmentId) {
      setSelectedAsmId(assessmentId);
    }
  }, [assessmentId]);

  useEffect(() => {
    if (selectedAsmId) {
      loadVerdict(selectedAsmId);
    }
  }, [selectedAsmId]);

  const loadVerdict = async (id: string) => {
    try {
      setLoading(true);
      const res = await api.getVerdict(id);
      setVerdict(res);
    } catch (e) {
      console.error(e);
      setVerdict(null);
    } finally {
      setLoading(false);
    }
  };

  const isAccept = verdict?.verdict === 'ACCEPT';
  const isReject = verdict?.verdict === 'REJECT';
  const isAbstain = verdict?.verdict === 'ABSTAIN';

  return (
    <div className="p-8 max-w-5xl mx-auto space-y-8">
      {/* Assessment Selector Bar */}
      <div className="flex items-center justify-between bg-[#121722] border border-[#20293A] p-4 rounded-xl text-xs">
        <div className="flex items-center space-x-2">
          <Scale size={16} className="text-[#8B7CFF]" />
          <span className="font-semibold text-white">Inspecting Assessment:</span>
        </div>
        <select
          value={selectedAsmId}
          onChange={(e) => {
            setSelectedAsmId(e.target.value);
            if (onSelectAssessmentId) onSelectAssessmentId(e.target.value);
          }}
          className="bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg px-3 py-1.5 focus:outline-none focus:border-[#8B7CFF] max-w-xs truncate"
        >
          {assessments.map((a) => (
            <option key={a.id} value={a.id}>
              {a.title} ({a.id})
            </option>
          ))}
        </select>
      </div>

      {loading ? (
        <div className="p-16 text-center text-xs text-[#94A3B8]">
          <div className="animate-spin w-6 h-6 border-2 border-[#8B7CFF] border-t-transparent rounded-full mx-auto mb-2" />
          Synthesizing jury consensus and selective decision...
        </div>
      ) : !verdict ? (
        <div className="bg-[#121722] border border-[#20293A] rounded-xl p-12 text-center text-xs text-[#64748B]">
          No completed verdict found for this assessment. Ensure pipeline execution completed.
        </div>
      ) : (
        <>
          {/* Verdict Hero Card */}
          <div
            className={`p-8 rounded-2xl border transition-all ${
              isAccept
                ? 'bg-gradient-to-br from-[#35C98A]/10 via-[#121722] to-[#121722] border-[#35C98A]/40'
                : isReject
                ? 'bg-gradient-to-br from-[#F16C78]/10 via-[#121722] to-[#121722] border-[#F16C78]/40'
                : 'bg-gradient-to-br from-[#F3B95F]/10 via-[#121722] to-[#121722] border-[#F3B95F]/40'
            }`}
          >
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-6">
              <div className="space-y-2">
                <div className="flex items-center space-x-2">
                  <span className="text-[10px] font-mono tracking-widest text-[#94A3B8] uppercase">
                    Final Selective Policy Decision
                  </span>
                </div>
                <div className="flex items-center space-x-4">
                  <div
                    className={`text-4xl font-extrabold font-mono tracking-tight ${
                      isAccept
                        ? 'text-[#35C98A]'
                        : isReject
                        ? 'text-[#F16C78]'
                        : 'text-[#F3B95F]'
                    }`}
                  >
                    {verdict.verdict}
                  </div>
                  <div className="h-8 w-[1px] bg-[#20293A]" />
                  <div className="text-xs text-[#94A3B8] max-w-sm">
                    {isAccept && 'Patch verified correct. Fully consistent with specifications and repository evidence.'}
                    {isReject && 'Fatal semantic regression, contract violation, or broken invariants detected.'}
                    {isAbstain && 'Overfitting risk detected or calibrated confidence falls in abstention band.'}
                  </div>
                </div>
                <p className="text-xs text-[#E2E8F0] mt-3 leading-relaxed max-w-2xl">
                  {verdict.explanation}
                </p>
              </div>

              <div className="bg-[#181F2B] p-5 rounded-xl border border-[#20293A] text-center min-w-[170px] shrink-0">
                <div className="text-[10px] text-[#64748B] font-mono uppercase tracking-wider mb-1">
                  Calibrated Confidence
                </div>
                <div className="text-3xl font-extrabold text-white font-mono">
                  {verdict.confidence !== undefined ? `${(verdict.confidence * 100).toFixed(1)}%` : '—'}
                </div>
                <div className="text-[10px] text-[#94A3B8] font-mono mt-1">
                  P(correct) = {verdict.p_correct !== undefined ? verdict.p_correct.toFixed(3) : '0.000'}
                </div>
              </div>
            </div>
          </div>

          {/* 5 Jury Perspectives Grid */}
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-white uppercase tracking-wider">
                Multi-View Evidence Jury Deliberation
              </h3>
              <span className="text-xs text-[#64748B]">5 Specialized Roles</span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {(verdict.opinions || []).map((op, idx) => (
                <div
                  key={idx}
                  className="bg-[#121722] border border-[#20293A] p-5 rounded-xl flex flex-col justify-between space-y-4"
                >
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <span className="font-semibold text-xs text-white">{op.role}</span>
                      <span
                        className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded ${
                          op.verdict_signal === 'SUPPORT'
                            ? 'bg-[#35C98A]/20 text-[#35C98A]'
                            : op.verdict_signal === 'OPPOSE'
                            ? 'bg-[#F16C78]/20 text-[#F16C78]'
                            : 'bg-[#F3B95F]/20 text-[#F3B95F]'
                        }`}
                      >
                        {op.verdict_signal}
                      </span>
                    </div>
                    <p className="text-xs text-[#94A3B8] leading-relaxed">
                      {op.reasoning_summary || 'Analysis complete.'}
                    </p>
                  </div>

                  <div className="pt-3 border-t border-[#20293A] flex items-center justify-between text-[11px] font-mono text-[#64748B]">
                    <span>Role Confidence:</span>
                    <span className="text-white font-medium">{(op.confidence * 100).toFixed(0)}%</span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Token Optimization Comparison */}
          {verdict.token_metrics && (
            <div className="bg-[#121722] border border-[#20293A] p-6 rounded-xl space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold text-white uppercase tracking-wider">
                  Token Budget Optimization Breakdown
                </h3>
                {onNavigateToEvidence && (
                  <button
                    onClick={() => onNavigateToEvidence(selectedAsmId)}
                    className="text-xs text-[#8B7CFF] hover:underline flex items-center space-x-1"
                  >
                    <span>Inspect Chunks in Evidence Explorer</span>
                    <ArrowRight size={13} />
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 font-mono text-xs">
                <div className="bg-[#181F2B] p-4 rounded-lg border border-[#20293A]">
                  <span className="text-[#64748B] block mb-1">Raw Evidence Tokens</span>
                  <span className="text-xl font-bold text-white">{verdict.token_metrics.raw_tokens}</span>
                </div>
                <div className="bg-[#181F2B] p-4 rounded-lg border border-[#20293A]">
                  <span className="text-[#64748B] block mb-1">Retained Packed Tokens</span>
                  <span className="text-xl font-bold text-[#8B7CFF]">{verdict.token_metrics.retained_tokens}</span>
                </div>
                <div className="bg-[#181F2B] p-4 rounded-lg border border-[#20293A]">
                  <span className="text-[#64748B] block mb-1">Reduction & Savings</span>
                  <span className="text-xl font-bold text-[#35C98A]">
                    {(verdict.token_metrics.reduction_pct || 0).toFixed(1)}%
                  </span>
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};
