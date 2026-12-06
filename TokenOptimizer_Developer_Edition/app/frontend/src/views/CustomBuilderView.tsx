import React, { useEffect, useState } from 'react';
import { CustomTestCase } from '../types';
import { Plus, Trash2, Play, CheckCircle2, XCircle, Code2, Save } from 'lucide-react';

export const CustomBuilderView: React.FC = () => {
  const [cases, setCases] = useState<CustomTestCase[]>([]);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [language, setLanguage] = useState('python');
  const [sourceCode, setSourceCode] = useState('def custom_target_method(data):\n    assert data is not None\n    return data * 2\n');
  const [patchDiff, setPatchDiff] = useState('');
  const [tokenBudget, setTokenBudget] = useState(250);
  const [config, setConfig] = useState('CONFIG_C');
  const [expectedStatus, setExpectedStatus] = useState('SUCCESS_WITHIN_BUDGET');
  const [loading, setLoading] = useState(false);

  const loadCases = async () => {
    try {
      const res = await fetch('/api/custom-cases');
      const data = await res.json();
      setCases(data);
    } catch (err) {
      console.error(err);
    }
  };

  useEffect(() => {
    loadCases();
  }, []);

  const handleSaveCase = async () => {
    if (!title.trim() || !sourceCode.trim()) {
      alert('Please provide a title and source code.');
      return;
    }
    const newCase: Partial<CustomTestCase> = {
      title,
      description,
      language,
      source_code: sourceCode,
      patch_diff: patchDiff,
      token_budget: Number(tokenBudget),
      config,
      expected_status: expectedStatus,
    };
    try {
      await fetch('/api/custom-cases', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newCase),
      });
      setTitle('');
      setDescription('');
      loadCases();
    } catch (err: any) {
      alert(`Save failed: ${err.message}`);
    }
  };

  const handleDeleteCase = async (id: string) => {
    try {
      await fetch(`/api/custom-cases/${id}`, { method: 'DELETE' });
      loadCases();
    } catch (err: any) {
      alert(`Delete failed: ${err.message}`);
    }
  };

  const handleRunCase = async (id: string) => {
    try {
      await fetch(`/api/custom-cases/${id}/run`, { method: 'POST' });
      loadCases();
    } catch (err: any) {
      alert(`Execution failed: ${err.message}`);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-white tracking-tight">Custom Test Case Builder</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Build, persist, and execute your own custom edge-case scenarios locally.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Case Creation Form */}
        <div className="lg:col-span-2 bg-slate-900/60 border border-slate-800 rounded-xl p-5 space-y-4">
          <h2 className="text-sm font-semibold text-white">Create Test Case</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="text-xs font-medium text-slate-400 block mb-1">Title</label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Memory allocator bounds check"
                className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none"
              />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-400 block mb-1">Language</label>
              <select
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none font-medium"
              >
                <option value="python">Python</option>
                <option value="javascript">JavaScript</option>
                <option value="typescript">TypeScript</option>
                <option value="java">Java</option>
                <option value="cpp">C / C++</option>
              </select>
            </div>
          </div>

          <div>
            <label className="text-xs font-medium text-slate-400 block mb-1">Description / Test Goal</label>
            <input
              type="text"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="What boundary condition or recovery path is this case asserting?"
              className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none"
            />
          </div>

          <div>
            <label className="text-xs font-medium text-slate-400 block mb-1">Source Code</label>
            <textarea
              value={sourceCode}
              onChange={(e) => setSourceCode(e.target.value)}
              rows={8}
              className="w-full bg-slate-950 border border-slate-800 rounded-lg p-3 font-mono text-xs text-slate-200 outline-none resize-none leading-relaxed"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div>
              <label className="text-xs font-medium text-slate-400 block mb-1">Token Budget</label>
              <input
                type="number"
                value={tokenBudget}
                onChange={(e) => setTokenBudget(Number(e.target.value))}
                className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none font-mono"
              />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-400 block mb-1">Configuration</label>
              <select
                value={config}
                onChange={(e) => setConfig(e.target.value)}
                className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none"
              >
                <option value="CONFIG_A">CONFIG_A</option>
                <option value="CONFIG_B">CONFIG_B</option>
                <option value="CONFIG_C">CONFIG_C</option>
                <option value="CONFIG_D">CONFIG_D</option>
              </select>
            </div>
            <div>
              <label className="text-xs font-medium text-slate-400 block mb-1">Expected Status</label>
              <select
                value={expectedStatus}
                onChange={(e) => setExpectedStatus(e.target.value)}
                className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none font-mono"
              >
                <option value="SUCCESS_WITHIN_BUDGET">SUCCESS_WITHIN_BUDGET</option>
                <option value="PROTECTED_EVIDENCE_OVERFLOW">PROTECTED_EVIDENCE_OVERFLOW</option>
                <option value="RECOVERY_SUCCEEDED">RECOVERY_SUCCEEDED</option>
                <option value="RECOVERY_FAILED">RECOVERY_FAILED</option>
              </select>
            </div>
          </div>

          <button
            onClick={handleSaveCase}
            className="flex items-center gap-2 px-4 py-2 bg-cyan-600 hover:bg-cyan-500 text-white font-semibold text-xs rounded-lg transition"
          >
            <Save className="w-3.5 h-3.5" />
            Save Test Case
          </button>
        </div>

        {/* Saved Cases List */}
        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Saved Test Cases ({cases.length})</h2>
          </div>

          <div className="space-y-2.5 max-h-[500px] overflow-y-auto pr-1">
            {cases.length === 0 ? (
              <div className="text-xs text-slate-500 py-6 text-center">No custom test cases saved yet.</div>
            ) : (
              cases.map((c) => (
                <div key={c.case_id} className="p-3 bg-slate-950/70 border border-slate-800 rounded-lg space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-white truncate max-w-[160px]">{c.title}</span>
                    <div className="flex items-center gap-1">
                      <button
                        onClick={() => handleRunCase(c.case_id)}
                        className="p-1 hover:bg-slate-800 text-cyan-400 rounded transition"
                        title="Run Case"
                      >
                        <Play className="w-3.5 h-3.5" />
                      </button>
                      <button
                        onClick={() => handleDeleteCase(c.case_id)}
                        className="p-1 hover:bg-slate-800 text-rose-400 rounded transition"
                        title="Delete Case"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                  <div className="text-[11px] text-slate-400 flex items-center justify-between font-mono">
                    <span>{c.token_budget} tok &bull; {c.config}</span>
                    {c.last_run_result && (
                      <span className={c.last_run_result.passed ? 'text-emerald-400' : 'text-rose-400'}>
                        {c.last_run_result.passed ? 'PASSED' : 'FAILED'}
                      </span>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
