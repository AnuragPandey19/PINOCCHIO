import React, { useState, useEffect } from 'react';
import {
  Activity,
  CheckCircle2,
  XCircle,
  Clock,
  Terminal,
  Layers,
  Coins,
  ArrowRight,
  ShieldAlert,
  ChevronDown,
} from 'lucide-react';
import type { AssessmentSummary, ExecutionTrace, TokenMetrics } from '../types';
import { api } from '../api/client';

interface PipelineMonitorViewProps {
  assessmentId: string | null;
  onNavigateToVerdict: (id: string) => void;
  onNavigateToEvidence: (id: string) => void;
  onSelectAssessment?: (id: string) => void;
}

export const PipelineMonitorView: React.FC<PipelineMonitorViewProps> = ({
  assessmentId: initialAssessmentId,
  onNavigateToVerdict,
  onNavigateToEvidence,
  onSelectAssessment,
}) => {
  const [availableAssessments, setAvailableAssessments] = useState<AssessmentSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(initialAssessmentId);
  const [assessment, setAssessment] = useState<AssessmentSummary | null>(null);
  const [trace, setTrace] = useState<ExecutionTrace | null>(null);
  const [metrics, setMetrics] = useState<TokenMetrics | null>(null);
  const [logs, setLogs] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    loadAssessmentsList();
  }, []);

  useEffect(() => {
    if (initialAssessmentId) {
      setSelectedId(initialAssessmentId);
    }
  }, [initialAssessmentId]);

  useEffect(() => {
    if (!selectedId) return;
    loadAssessmentData(selectedId);

    // Subscribe to SSE real-time stream
    const eventSource = api.connectToEventStream(
      selectedId,
      (event) => {
        if (event.type === 'log') {
          setLogs((prev) => [...prev, `[${event.source || 'Engine'}] ${event.message}`]);
        } else if (event.type === 'stage_completed') {
          loadAssessmentData(selectedId);
        } else if (event.type === 'completed' || event.type === 'failed') {
          loadAssessmentData(selectedId);
        }
      },
      () => {
        // SSE closed
      }
    );

    return () => {
      eventSource.close();
    };
  }, [selectedId]);

  const loadAssessmentsList = async () => {
    try {
      const data = await api.getAssessments(50, 0);
      setAvailableAssessments(data);
      if (!selectedId && data.length > 0) {
        setSelectedId(data[0].id);
        if (onSelectAssessment) onSelectAssessment(data[0].id);
      }
    } catch (e) {
      console.error('Failed to load assessments list', e);
    }
  };

  const loadAssessmentData = async (id: string) => {
    try {
      setLoading(true);
      const [asm, tr, met] = await Promise.all([
        api.getAssessment(id),
        api.getExecutionTrace(id).catch(() => null),
        api.getTokenMetrics(id).catch(() => null),
      ]);
      setAssessment(asm);
      setTrace(tr);
      setMetrics(met);
      if (tr?.logs && tr.logs.length > 0) {
        setLogs(tr.logs);
      }
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  const handleSelectChange = (id: string) => {
    setSelectedId(id);
    if (onSelectAssessment) {
      onSelectAssessment(id);
    }
  };

  if (!selectedId) {
    return (
      <div className="p-12 text-center text-xs text-[#64748B]">
        No assessments found. Create a new assessment to monitor its pipeline execution.
      </div>
    );
  }

  const stagesList = trace?.stages || [];

  return (
    <div className="p-8 max-w-7xl mx-auto space-y-6">
      {/* Top Header & Selector */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 bg-[#121722] border border-[#20293A] p-5 rounded-xl">
        <div className="space-y-1">
          <div className="flex items-center space-x-3">
            <h2 className="text-base font-bold text-white tracking-tight">{assessment?.title || 'Pipeline Monitor'}</h2>
            <div className="relative inline-block">
              <select
                value={selectedId || ''}
                onChange={(e) => handleSelectChange(e.target.value)}
                className="bg-[#181F2B] border border-[#2A364C] text-[#E2E8F0] text-xs font-mono rounded px-2.5 py-1 pr-7 appearance-none cursor-pointer hover:border-[#8B7CFF]/50 transition-colors focus:outline-none"
              >
                {availableAssessments.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.title} ({a.id.slice(0, 8)}... - {a.status})
                  </option>
                ))}
              </select>
              <ChevronDown
                size={12}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-[#94A3B8] pointer-events-none"
              />
            </div>
          </div>
          <p className="text-xs text-[#94A3B8]">
            Status:{' '}
            <span
              className={`font-semibold font-mono ${
                assessment?.status === 'COMPLETED'
                  ? 'text-[#35C98A]'
                  : assessment?.status === 'FAILED'
                  ? 'text-[#F16C78]'
                  : 'text-[#F3B95F]'
              }`}
            >
              {assessment?.status || 'UNKNOWN'}
            </span>{' '}
            • Duration: {assessment?.duration_ms ? `${Math.round(assessment.duration_ms)}ms` : 'In progress'}
          </p>
        </div>

        <div className="flex items-center space-x-3">
          <button
            onClick={() => onNavigateToEvidence(selectedId)}
            className="px-3.5 py-2 bg-[#181F2B] hover:bg-[#20293A] border border-[#20293A] text-white text-xs font-semibold rounded-lg"
          >
            Evidence Explorer
          </button>
          <button
            onClick={() => onNavigateToVerdict(selectedId)}
            className="px-4 py-2 bg-[#8B7CFF] hover:bg-[#7866FF] text-white text-xs font-semibold rounded-lg flex items-center space-x-1.5 shadow"
          >
            <span>View Verdict</span>
            <ArrowRight size={14} />
          </button>
        </div>
      </div>

      {/* Main Grid: Stages Timeline & Live Terminal */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left: 8 Stages Vertical Progress */}
        <div className="bg-[#121722] border border-[#20293A] rounded-xl p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-[#20293A] pb-3">
            <h3 className="text-xs font-bold text-white uppercase tracking-wider">
              Pipeline Execution Stages
            </h3>
            <span className="text-[11px] font-mono text-[#8B7CFF]">
              {stagesList.filter((s) => s.status === 'COMPLETED').length} / {stagesList.length || 8}
            </span>
          </div>

          <div className="space-y-3">
            {stagesList.map((stage, idx) => (
              <div
                key={idx}
                className="flex items-start space-x-3 p-2.5 rounded-lg bg-[#181F2B]/60 border border-[#20293A]"
              >
                <div className="mt-0.5">
                  {stage.status === 'COMPLETED' ? (
                    <CheckCircle2 size={16} className="text-[#35C98A]" />
                  ) : stage.status === 'RUNNING' ? (
                    <div className="w-4 h-4 rounded-full border-2 border-[#8B7CFF] border-t-transparent animate-spin" />
                  ) : stage.status === 'FAILED' ? (
                    <XCircle size={16} className="text-[#F16C78]" />
                  ) : (
                    <div className="w-4 h-4 rounded-full border border-[#64748B]" />
                  )}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium text-white truncate">{stage.name}</span>
                    <span className="text-[10px] font-mono text-[#94A3B8]">
                      {stage.duration_ms ? `${stage.duration_ms}ms` : ''}
                    </span>
                  </div>
                  {stage.outputs && Object.keys(stage.outputs).length > 0 && (
                    <div className="text-[10px] text-[#64748B] font-mono truncate mt-0.5">
                      {JSON.stringify(stage.outputs).slice(0, 50)}...
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>

          {/* Token Metrics summary */}
          {metrics && (
            <div className="mt-4 pt-4 border-t border-[#20293A] space-y-2 text-xs">
              <div className="text-[11px] font-semibold text-[#64748B] uppercase tracking-wider">
                Token Budget Consumption
              </div>
              <div className="flex justify-between text-[#94A3B8]">
                <span>Retained / Budget:</span>
                <span className="font-mono text-white font-semibold">
                  {metrics.retained_tokens} / {metrics.budget} tok
                </span>
              </div>
              <div className="w-full bg-[#181F2B] h-2 rounded-full overflow-hidden">
                <div
                  className="bg-[#8B7CFF] h-full"
                  style={{
                    width: `${Math.min(100, (metrics.retained_tokens / (metrics.budget || 1)) * 100)}%`,
                  }}
                />
              </div>
              <div className="flex justify-between text-[11px] text-[#64748B]">
                <span>Reduction:</span>
                <span className="font-mono text-[#35C98A]">{(metrics.reduction_pct ?? 0).toFixed(1)}%</span>
              </div>
            </div>
          )}
        </div>

        {/* Right: Live Execution Logs Terminal */}
        <div className="lg:col-span-2 bg-[#090B10] border border-[#20293A] rounded-xl flex flex-col h-[580px] overflow-hidden">
          <div className="h-10 px-4 bg-[#121722] border-b border-[#20293A] flex items-center justify-between">
            <div className="flex items-center space-x-2 text-xs text-[#94A3B8]">
              <Terminal size={14} className="text-[#8B7CFF]" />
              <span className="font-mono font-medium text-white">Live Execution Event Stream</span>
            </div>
            <div className="flex items-center space-x-2 text-[10px] font-mono text-[#64748B]">
              <span className="w-2 h-2 rounded-full bg-[#35C98A] animate-pulse" />
              <span>SSE STREAM CONNECTED</span>
            </div>
          </div>

          <div className="flex-1 p-4 font-mono text-xs overflow-y-auto space-y-1.5 text-[#94A3B8]">
            {logs.length === 0 ? (
              <div className="text-[#64748B] italic">Waiting for pipeline events...</div>
            ) : (
              logs.map((log, i) => (
                <div key={i} className="leading-relaxed hover:text-white transition-colors">
                  <span className="text-[#64748B] mr-2">[{i + 1}]</span>
                  <span>{log}</span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
