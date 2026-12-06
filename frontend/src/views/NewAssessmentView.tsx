import React, { useState } from 'react';
import {
  FilePlus2,
  ArrowRight,
  ArrowLeft,
  Check,
  ShieldCheck,
  Coins,
  Cpu,
  Layers,
  Sparkles,
  AlertCircle,
} from 'lucide-react';
import Editor from '@monaco-editor/react';
import type { Project, Repository } from '../types';
import { api } from '../api/client';

interface NewAssessmentViewProps {
  projects: Project[];
  repositories: Repository[];
  selectedProject: Project | null;
  onAssessmentCreated: (id: string) => void;
}

export const NewAssessmentView: React.FC<NewAssessmentViewProps> = ({
  projects,
  repositories,
  selectedProject,
  onAssessmentCreated,
}) => {
  const [step, setStep] = useState(1);
  const [submitting, setSubmitting] = useState(false);

  // Form State
  const [projectId, setProjectId] = useState(selectedProject?.id || (projects[0]?.id || ''));
  const [repoId, setRepoId] = useState(repositories[0]?.id || '');
  const [title, setTitle] = useState('');
  const [issueText, setIssueText] = useState('');
  const [patchDiff, setPatchDiff] = useState(`--- a/src/Calculator.java
+++ b/src/Calculator.java
@@ -3,3 +3,6 @@
+        if (b == 0) {
+            throw new IllegalArgumentException("Division by zero");
+        }
         return a / b;
`);
  const [tokenBudget, setTokenBudget] = useState(2000);
  const [configName, setConfigName] = useState('C_semantic_knapsack_lossless');

  const handleSubmit = async () => {
    if (!title.trim() || !patchDiff.trim()) {
      alert('Please provide a title and candidate patch diff.');
      return;
    }

    try {
      setSubmitting(true);
      const res = await api.createAssessment({
        project_id: projectId || undefined,
        repository_id: repoId || undefined,
        title,
        patch_diff: patchDiff,
        issue_text: issueText,
        token_budget: tokenBudget,
        config_name: configName,
      });

      // Automatically trigger execution
      await api.executeAssessment(res.id);
      onAssessmentCreated(res.id);
    } catch (err: any) {
      alert(err.message || 'Failed to submit assessment');
    } finally {
      setSubmitting(false);
    }
  };

  const steps = [
    { num: 1, label: 'Scope' },
    { num: 2, label: 'Issue Details' },
    { num: 3, label: 'Candidate Patch' },
    { num: 4, label: 'Token Knapsack' },
    { num: 5, label: 'Review & Launch' },
  ];

  return (
    <div className="p-8 max-w-4xl mx-auto space-y-8">
      {/* Wizard Header */}
      <div>
        <h2 className="text-xl font-bold text-white tracking-tight">New Patch Assessment</h2>
        <p className="text-xs text-[#94A3B8] mt-1">
          Configure a candidate patch assessment under strict token budgets and multi-view jury consensus.
        </p>
      </div>

      {/* Progress Bar */}
      <div className="flex items-center justify-between border-b border-[#20293A] pb-4">
        {steps.map((s) => (
          <div key={s.num} className="flex items-center space-x-2">
            <div
              className={`w-7 h-7 rounded-full flex items-center justify-center text-xs font-semibold ${
                step === s.num
                  ? 'bg-[#8B7CFF] text-white shadow-lg'
                  : step > s.num
                  ? 'bg-[#35C98A] text-black font-bold'
                  : 'bg-[#181F2B] text-[#64748B] border border-[#20293A]'
              }`}
            >
              {step > s.num ? <Check size={14} /> : s.num}
            </div>
            <span
              className={`text-xs font-medium hidden sm:inline ${
                step === s.num ? 'text-white' : 'text-[#64748B]'
              }`}
            >
              {s.label}
            </span>
          </div>
        ))}
      </div>

      {/* Step Content */}
      <div className="bg-[#121722] border border-[#20293A] rounded-xl p-6 shadow-xl">
        {step === 1 && (
          <div className="space-y-5">
            <h3 className="text-sm font-semibold text-white">Step 1: Select Project & Target Repository</h3>
            <div>
              <label className="block text-xs font-medium text-[#94A3B8] mb-1">Project Workspace</label>
              <select
                value={projectId}
                onChange={(e) => setProjectId(e.target.value)}
                className="w-full bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg px-3 py-2.5 focus:outline-none focus:border-[#8B7CFF]"
              >
                <option value="">No Project (Uncategorized)</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-[#94A3B8] mb-1">Repository Codebase</label>
              <select
                value={repoId}
                onChange={(e) => setRepoId(e.target.value)}
                className="w-full bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg px-3 py-2.5 focus:outline-none focus:border-[#8B7CFF]"
              >
                <option value="">None (Standalone Patch Assessment)</option>
                {repositories.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name} ({r.file_count} files)
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-5">
            <h3 className="text-sm font-semibold text-white">Step 2: Assessment Title & Bug Report</h3>
            <div>
              <label className="block text-xs font-medium text-[#94A3B8] mb-1">Assessment Title *</label>
              <input
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Prevent ArithmeticException on zero denominator"
                className="w-full bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg px-3 py-2.5 focus:outline-none focus:border-[#8B7CFF]"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-[#94A3B8] mb-1">
                Bug Description / Issue Report Specification
              </label>
              <textarea
                rows={5}
                value={issueText}
                onChange={(e) => setIssueText(e.target.value)}
                placeholder="Paste original bug report, stack trace, or expected behavior requirements..."
                className="w-full bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg px-3 py-2.5 focus:outline-none focus:border-[#8B7CFF]"
              />
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-white">Step 3: Candidate Patch (Unified Diff)</h3>
              <span className="text-[11px] text-[#45C7D9] font-mono">Unified Diff Format</span>
            </div>
            <div className="h-64 border border-[#20293A] rounded-lg overflow-hidden">
              <Editor
                height="100%"
                language="diff"
                theme="vs-dark"
                value={patchDiff}
                onChange={(val) => setPatchDiff(val || '')}
                options={{
                  fontSize: 12,
                  minimap: { enabled: false },
                  scrollBeyondLastLine: false,
                  lineNumbers: 'on',
                }}
              />
            </div>
          </div>
        )}

        {step === 4 && (
          <div className="space-y-5">
            <h3 className="text-sm font-semibold text-white">Step 4: Token Budget & Knapsack Optimizer</h3>

            <div>
              <div className="flex justify-between text-xs text-[#94A3B8] mb-1">
                <span>Evidence Token Budget:</span>
                <span className="font-mono text-white font-bold">{tokenBudget} tokens</span>
              </div>
              <input
                type="range"
                min={500}
                max={8000}
                step={250}
                value={tokenBudget}
                onChange={(e) => setTokenBudget(Number(e.target.value))}
                className="w-full accent-[#8B7CFF]"
              />
              <div className="flex justify-between text-[10px] text-[#64748B] font-mono mt-1">
                <span>500 (Strict)</span>
                <span>2,000 (Baseline C)</span>
                <span>8,000 (Expanded)</span>
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-[#94A3B8] mb-2">
                Optimizer Configuration
              </label>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div
                  onClick={() => setConfigName('C_semantic_knapsack_lossless')}
                  className={`p-3.5 rounded-lg border cursor-pointer transition-all ${
                    configName === 'C_semantic_knapsack_lossless'
                      ? 'bg-[#8B7CFF]/15 border-[#8B7CFF] text-white'
                      : 'bg-[#181F2B] border-[#20293A] text-[#94A3B8] hover:border-[#2A364C]'
                  }`}
                >
                  <div className="font-semibold text-xs flex items-center justify-between">
                    <span>Config C: Lossless Knapsack</span>
                    <span className="text-[10px] bg-[#35C98A]/20 text-[#35C98A] px-1.5 py-0.5 rounded font-mono">
                      Baseline
                    </span>
                  </div>
                  <p className="text-[11px] text-[#64748B] mt-1">
                    Exact 0-1 Knapsack with protected tests & semantic dependency scoring.
                  </p>
                </div>

                <div
                  onClick={() => setConfigName('D_syntax_aware_knapsack')}
                  className={`p-3.5 rounded-lg border cursor-pointer transition-all ${
                    configName === 'D_syntax_aware_knapsack'
                      ? 'bg-[#8B7CFF]/15 border-[#8B7CFF] text-white'
                      : 'bg-[#181F2B] border-[#20293A] text-[#94A3B8] hover:border-[#2A364C]'
                  }`}
                >
                  <div className="font-semibold text-xs flex items-center justify-between">
                    <span>Config D: Syntax-Aware</span>
                    <span className="text-[10px] bg-[#F3B95F]/20 text-[#F3B95F] px-1.5 py-0.5 rounded font-mono">
                      Experimental
                    </span>
                  </div>
                  <p className="text-[11px] text-[#64748B] mt-1">
                    AST body skeletonization, comment stripping, and token reduction.
                  </p>
                </div>
              </div>
            </div>
          </div>
        )}

        {step === 5 && (
          <div className="space-y-4">
            <h3 className="text-sm font-semibold text-white">Step 5: Review & Launch Assessment</h3>
            <div className="bg-[#181F2B] p-4 rounded-lg border border-[#20293A] space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-[#94A3B8]">Title:</span>
                <span className="text-white font-medium">{title || 'Untitled Assessment'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#94A3B8]">Token Budget:</span>
                <span className="text-[#45C7D9] font-mono">{tokenBudget} tokens</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#94A3B8]">Optimizer:</span>
                <span className="text-white font-mono">{configName}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#94A3B8]">Jury Engine:</span>
                <span className="text-[#35C98A] font-mono">5 Perspectives (Intent, Correctness, Overfitting, Edge, Grounding)</span>
              </div>
            </div>
          </div>
        )}

        {/* Wizard Navigation */}
        <div className="flex items-center justify-between pt-6 border-t border-[#20293A] mt-6">
          {step > 1 ? (
            <button
              onClick={() => setStep(step - 1)}
              className="px-4 py-2 bg-[#181F2B] hover:bg-[#20293A] text-[#94A3B8] hover:text-white text-xs font-semibold rounded-lg flex items-center space-x-1"
            >
              <ArrowLeft size={14} />
              <span>Back</span>
            </button>
          ) : (
            <div />
          )}

          {step < 5 ? (
            <button
              onClick={() => setStep(step + 1)}
              className="px-4 py-2 bg-[#8B7CFF] hover:bg-[#7866FF] text-white text-xs font-semibold rounded-lg flex items-center space-x-1"
            >
              <span>Continue</span>
              <ArrowRight size={14} />
            </button>
          ) : (
            <button
              onClick={handleSubmit}
              disabled={submitting}
              className="px-5 py-2.5 bg-gradient-to-r from-[#8B7CFF] to-[#45C7D9] text-black font-bold text-xs rounded-lg shadow-lg hover:opacity-90 transition-all flex items-center space-x-2 disabled:opacity-50"
            >
              <Sparkles size={14} />
              <span>{submitting ? 'Executing Assessment Pipeline...' : 'Launch Assessment'}</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
