import React, { useState } from 'react';
import { OptimizeResponse } from '../types';
import { Download, FileText, Code2, Table, Check } from 'lucide-react';

interface Props {
  result: OptimizeResponse | null;
}

export const ReportExportView: React.FC<Props> = ({ result }) => {
  const [format, setFormat] = useState<'markdown' | 'json' | 'html' | 'csv'>('markdown');

  if (!result) {
    return (
      <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-12 text-center text-xs text-slate-400">
        No experiment record active. Run an optimization to generate an export report.
      </div>
    );
  }

  const handleDownload = () => {
    window.open(`/api/export/${result.experiment_id}?format=${format}`, '_blank');
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight">Report Export</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Export reproducible audit documentation and metrics in Markdown, HTML, CSV, or JSON.
          </p>
        </div>
        <button
          onClick={handleDownload}
          className="flex items-center gap-2 px-4 py-2 bg-cyan-600 hover:bg-cyan-500 text-white font-semibold text-xs rounded-lg transition shadow-sm"
        >
          <Download className="w-3.5 h-3.5" />
          Download {format.toUpperCase()} Report
        </button>
      </div>

      {/* Format Selector Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {[
          { id: 'markdown', label: 'Markdown (.md)', icon: FileText, desc: 'GitHub-flavored documentation' },
          { id: 'html', label: 'HTML Report (.html)', icon: Code2, desc: 'Self-contained styled document' },
          { id: 'csv', label: 'CSV Spreadsheet (.csv)', icon: Table, desc: 'Tabular metric accounting' },
          { id: 'json', label: 'JSON Dataset (.json)', icon: Code2, desc: 'Full structured AST payload' },
        ].map((item) => {
          const Icon = item.icon;
          const isSelected = format === item.id;
          return (
            <div
              key={item.id}
              onClick={() => setFormat(item.id as any)}
              className={`p-4 rounded-xl border cursor-pointer transition ${
                isSelected
                  ? 'bg-cyan-500/10 border-cyan-500/30 text-white shadow-sm'
                  : 'bg-slate-900/50 border-slate-800 text-slate-400 hover:bg-slate-800/40'
              }`}
            >
              <div className="flex items-center justify-between mb-2">
                <Icon className={`w-5 h-5 ${isSelected ? 'text-cyan-400' : 'text-slate-500'}`} />
                {isSelected && <Check className="w-4 h-4 text-cyan-400" />}
              </div>
              <div className="text-xs font-semibold text-slate-200">{item.label}</div>
              <div className="text-[11px] text-slate-500 mt-0.5">{item.desc}</div>
            </div>
          );
        })}
      </div>

      {/* Report Preview */}
      <div className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-800 bg-slate-900 text-xs font-semibold text-slate-300 flex items-center justify-between">
          <span>Report Content Preview ({format.toUpperCase()})</span>
          <span className="font-mono text-slate-500">ID: {result.experiment_id}</span>
        </div>
        <div className="p-4 bg-slate-950 font-mono text-xs text-slate-300 max-h-[450px] overflow-y-auto leading-relaxed">
          {format === 'markdown' && (
            <pre className="whitespace-pre-wrap">
{`# Token Optimizer Experiment Report: ${result.experiment_id}

- **Package Version:** ${result.package_version}
- **Timestamp:** ${result.timestamp}
- **Status:** ${result.status}
- **Budget Compliance:** ${result.is_compliant ? 'COMPLIANT' : 'OVERFLOW'}
- **Requested Budget:** ${result.requested_budget} tokens
- **Effective Budget:** ${result.effective_budget} tokens
- **Retained Tokens:** ${result.retained_tokens} tokens
- **Original Tokens:** ${result.original_tokens} tokens
- **Token Savings:** ${result.token_savings} tokens (${result.compression_pct}%)
- **Overflow:** ${result.overflow_tokens} tokens
- **Runtime:** ${result.runtime_ms} ms

## Serialized Markdown Context
${result.serialized_markdown}`}
            </pre>
          )}

          {format === 'json' && (
            <pre className="whitespace-pre-wrap">
              {JSON.stringify(result, null, 2)}
            </pre>
          )}

          {format === 'csv' && (
            <pre className="whitespace-pre-wrap">
{`Metric,Value
experiment_id,${result.experiment_id}
package_version,${result.package_version}
status,${result.status}
is_compliant,${result.is_compliant}
requested_budget,${result.requested_budget}
effective_budget,${result.effective_budget}
retained_tokens,${result.retained_tokens}
original_tokens,${result.original_tokens}
token_savings,${result.token_savings}
overflow_tokens,${result.overflow_tokens}
runtime_ms,${result.runtime_ms}`}
            </pre>
          )}

          {format === 'html' && (
            <pre className="whitespace-pre-wrap">
{`<!DOCTYPE html>
<html>
<head><title>Token Optimizer Report - ${result.experiment_id}</title></head>
<body>
  <h1>Token Optimizer Report</h1>
  <p>Status: ${result.status}</p>
  <p>Retained Tokens: ${result.retained_tokens} / Budget: ${result.requested_budget}</p>
</body>
</html>`}
            </pre>
          )}
        </div>
      </div>
    </div>
  );
};
