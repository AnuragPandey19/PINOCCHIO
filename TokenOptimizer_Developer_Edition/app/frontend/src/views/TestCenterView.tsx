import React, { useState } from 'react';
import { RunTestsResponse } from '../types';
import { Play, CheckCircle2, XCircle, AlertCircle, Clock, Terminal, RefreshCw } from 'lucide-react';

export const TestCenterView: React.FC = () => {
  const [suite, setSuite] = useState('all');
  const [loading, setLoading] = useState(false);
  const [testResult, setTestResult] = useState<RunTestsResponse | null>(null);
  const [showLogs, setShowLogs] = useState(false);

  const handleRunTests = async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/tests/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ suite, verbose: true }),
      });
      const data = await res.json();
      setTestResult(data);
    } catch (err: any) {
      alert(`Test run failed: ${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight">Automated Test Center</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Execute isolated test suites in a controlled subprocess with strict timeouts.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <select
            value={suite}
            onChange={(e) => setSuite(e.target.value)}
            className="bg-slate-900 border border-slate-800 text-xs text-slate-200 rounded-lg px-3 py-1.5 outline-none font-medium"
          >
            <option value="all">Full Suite (All 30 Tests)</option>
            <option value="unit">Unit Tests Only</option>
            <option value="integration">Integration Tests</option>
            <option value="budget">10 Protected Recovery Scenarios</option>
            <option value="compression">Syntax Compression</option>
            <option value="parsers">AST Parsers</option>
            <option value="cli">CLI Commands</option>
          </select>
          <button
            onClick={handleRunTests}
            disabled={loading}
            className="flex items-center gap-2 px-4 py-1.5 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white font-semibold text-xs rounded-lg transition shadow-sm"
          >
            {loading ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
            {loading ? 'Running Tests...' : 'Run Test Suite'}
          </button>
        </div>
      </div>

      {/* Execution Summary Cards */}
      {testResult && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
          <div className="bg-slate-900/50 border border-slate-800 rounded-xl p-4">
            <span className="text-xs text-slate-500 font-medium block">COLLECTED</span>
            <span className="text-xl font-bold text-white mt-1 block">{testResult.total_collected} items</span>
            <span className="text-xs text-slate-500">pytest test cases</span>
          </div>

          <div className="bg-slate-900/50 border border-slate-800 rounded-xl p-4">
            <span className="text-xs text-slate-500 font-medium block">PASSED</span>
            <span className="text-xl font-bold text-emerald-400 mt-1 block">{testResult.passed} passed</span>
            <span className="text-xs text-slate-500">
              {((testResult.passed / max(1, testResult.total_collected)) * 100).toFixed(0)}% passing rate
            </span>
          </div>

          <div className="bg-slate-900/50 border border-slate-800 rounded-xl p-4">
            <span className="text-xs text-slate-500 font-medium block">FAILED / ERRORS</span>
            <span className={`text-xl font-bold mt-1 block ${testResult.failed === 0 ? 'text-slate-400' : 'text-rose-400'}`}>
              {testResult.failed} failed
            </span>
            <span className="text-xs text-slate-500">{testResult.skipped} skipped</span>
          </div>

          <div className="bg-slate-900/50 border border-slate-800 rounded-xl p-4">
            <span className="text-xs text-slate-500 font-medium block">DURATION</span>
            <span className="text-xl font-bold text-cyan-400 mt-1 block">{testResult.duration_seconds}s</span>
            <span className="text-xs text-slate-500">subprocess execution</span>
          </div>
        </div>
      )}

      {/* Test List Table */}
      {testResult && (
        <div className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden">
          <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Executed Tests ({testResult.tests.length})</h2>
            <button
              onClick={() => setShowLogs(!showLogs)}
              className="text-xs text-cyan-400 hover:text-cyan-300 font-medium flex items-center gap-1.5"
            >
              <Terminal className="w-3.5 h-3.5" />
              {showLogs ? 'Hide Raw Logs' : 'View Raw Logs'}
            </button>
          </div>

          {showLogs ? (
            <div className="p-4 bg-slate-950 font-mono text-xs text-slate-300 overflow-x-auto max-h-96">
              <pre>{testResult.stdout || testResult.stderr || 'No stdout output'}</pre>
            </div>
          ) : (
            <div className="divide-y divide-slate-800/60 max-h-[500px] overflow-y-auto">
              {testResult.tests.map((t, idx) => (
                <div key={idx} className="px-6 py-3 flex items-center justify-between hover:bg-slate-800/20 transition">
                  <div className="flex items-center gap-3">
                    {t.status === 'PASSED' ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                    ) : (
                      <XCircle className="w-4 h-4 text-rose-400 shrink-0" />
                    )}
                    <div>
                      <div className="text-xs font-semibold text-slate-200">{t.name}</div>
                      <div className="text-[11px] text-slate-500 font-mono">{t.test_id}</div>
                    </div>
                  </div>
                  <div className="flex items-center gap-4 text-xs">
                    <span className="font-mono text-slate-400">{t.duration_s}s</span>
                    <span
                      className={`px-2 py-0.5 rounded text-[11px] font-semibold border ${
                        t.status === 'PASSED'
                          ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                          : 'bg-rose-500/10 text-rose-400 border-rose-500/20'
                      }`}
                    >
                      {t.status}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

function max(a: number, b: number) {
  return a > b ? a : b;
}
