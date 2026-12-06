import React, { useState } from 'react';
import { Upload, FileCode, CheckCircle2, AlertCircle, FileText, Package, ArrowRight } from 'lucide-react';

interface Props {
  onOptimized: (res: any) => void;
  onNavigate: (view: string) => void;
}

const SAMPLE_PYTHON = `def calculate_invoice_total(items, tax_rate=0.08, discount=0.0):
    """Calculates final price after applying customer discounts and municipal taxes."""
    assert tax_rate >= 0.0, "Tax rate cannot be negative"
    assert discount >= 0.0 and discount <= 1.0, "Discount must be between 0 and 1"
    
    subtotal = sum(item['price'] * item['quantity'] for item in items)
    if subtotal <= 0:
        return 0.0
        
    discounted = subtotal * (1.0 - discount)
    tax = discounted * tax_rate
    total = discounted + tax
    
    # Audit log entry for tracking
    audit_logger.record_transaction(subtotal=subtotal, tax=tax, total=total)
    return round(total, 2)


def audit_logger_wrapper():
    """Auxiliary logging wrapper."""
    pass
`;

export const PlaygroundView: React.FC<Props> = ({ onOptimized, onNavigate }) => {
  const [activeTab, setActiveTab] = useState<'editor' | 'zip' | 'chunks'>('editor');
  const [sourceCode, setSourceCode] = useState(SAMPLE_PYTHON);
  const [filename, setFilename] = useState('invoice_service.py');
  const [language, setLanguage] = useState('python');
  const [diffText, setDiffText] = useState('--- a/invoice_service.py\n+++ b/invoice_service.py\n@@ -1,3 +1,3 @@\n-def calculate_invoice_total\n+def calculate_invoice_total(items, tax_rate=0.08, discount=0.0):');
  const [tokenBudget, setTokenBudget] = useState(250);
  const [config, setConfig] = useState('CONFIG_C');
  const [isCompressing, setIsCompressing] = useState(true);
  const [loading, setLoading] = useState(false);
  const [parseInfo, setParseInfo] = useState<any>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Parsing preview
  const handleParsePreview = async () => {
    try {
      const res = await fetch('/api/playground/parse', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content: sourceCode, filename, language }),
      });
      const data = await res.json();
      setParseInfo(data);
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  // Run optimization
  const handleRunOptimization = async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetch('/api/optimizer/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          code: sourceCode,
          filename,
          language,
          patch_diff: diffText,
          token_budget: Number(tokenBudget),
          config,
          use_compression: isCompressing,
        }),
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Optimization failed');
      }
      const data = await res.json();
      onOptimized(data);
      onNavigate('budget-experiment');
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  // Handle ZIP upload
  const handleZipUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('file', file);
    setLoading(true);
    setErrorMsg(null);

    try {
      const res = await fetch('/api/playground/upload-zip', {
        method: 'POST',
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Upload failed');
      }
      const data = await res.json();
      // If files extracted, optimize the files
      const optRes = await fetch('/api/optimizer/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          repo_files: data.files,
          token_budget: Number(tokenBudget),
          config,
        }),
      });
      const optData = await optRes.json();
      onOptimized(optData);
      onNavigate('budget-experiment');
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight">Input Playground</h1>
          <p className="text-sm text-slate-400 mt-0.5">
            Supply source code, repository ZIPs, or patch diffs to test AST extraction and budget packing.
          </p>
        </div>
        <div className="flex bg-slate-900 border border-slate-800 rounded-lg p-1">
          <button
            onClick={() => setActiveTab('editor')}
            className={`px-3 py-1.5 text-xs font-medium rounded-md transition ${activeTab === 'editor' ? 'bg-slate-800 text-white shadow-sm' : 'text-slate-400 hover:text-white'}`}
          >
            Code Editor
          </button>
          <button
            onClick={() => setActiveTab('zip')}
            className={`px-3 py-1.5 text-xs font-medium rounded-md transition ${activeTab === 'zip' ? 'bg-slate-800 text-white shadow-sm' : 'text-slate-400 hover:text-white'}`}
          >
            ZIP Repository
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="p-4 bg-rose-500/10 border border-rose-500/20 text-rose-300 rounded-xl flex items-center gap-3 text-sm">
          <AlertCircle className="w-5 h-5 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {activeTab === 'editor' ? (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Main Code Input */}
          <div className="lg:col-span-2 space-y-4">
            <div className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden">
              <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between bg-slate-900/80">
                <div className="flex items-center gap-3">
                  <FileCode className="w-4 h-4 text-cyan-400" />
                  <input
                    type="text"
                    value={filename}
                    onChange={(e) => setFilename(e.target.value)}
                    className="bg-transparent text-xs font-mono text-slate-200 border-none outline-none w-44"
                    placeholder="filename.py"
                  />
                </div>
                <div className="flex items-center gap-2">
                  <select
                    value={language}
                    onChange={(e) => setLanguage(e.target.value)}
                    className="bg-slate-800 text-xs font-medium text-slate-300 rounded px-2.5 py-1 border border-slate-700 outline-none"
                  >
                    <option value="python">Python</option>
                    <option value="javascript">JavaScript</option>
                    <option value="typescript">TypeScript</option>
                    <option value="java">Java</option>
                    <option value="cpp">C / C++</option>
                  </select>
                  <button
                    onClick={handleParsePreview}
                    className="text-xs font-medium text-slate-300 hover:text-white px-2.5 py-1 bg-slate-800 hover:bg-slate-700 border border-slate-700 rounded transition"
                  >
                    Inspect AST
                  </button>
                </div>
              </div>
              <textarea
                value={sourceCode}
                onChange={(e) => setSourceCode(e.target.value)}
                rows={16}
                className="w-full bg-slate-950/80 p-4 font-mono text-xs text-slate-200 outline-none resize-none leading-relaxed"
                placeholder="Paste code snippet here..."
              />
            </div>

            {/* Patch Diff Box */}
            <div className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden">
              <div className="px-4 py-2.5 border-b border-slate-800 bg-slate-900/80 text-xs font-semibold text-slate-300">
                Patch Diff (Anchors Protected Evidence)
              </div>
              <textarea
                value={diffText}
                onChange={(e) => setDiffText(e.target.value)}
                rows={4}
                className="w-full bg-slate-950/80 p-3 font-mono text-xs text-emerald-400/90 outline-none resize-none"
                placeholder="Optional unified diff..."
              />
            </div>
          </div>

          {/* Controls & AST Preview Sidebar */}
          <div className="space-y-4">
            <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-5 space-y-4">
              <h3 className="text-sm font-semibold text-white">Optimization Parameters</h3>
              <div>
                <label className="text-xs font-medium text-slate-400 block mb-1.5">
                  Token Budget Ceiling: <span className="text-cyan-400 font-bold">{tokenBudget}</span>
                </label>
                <div className="flex gap-1.5 flex-wrap">
                  {[100, 250, 500, 1000, 2000].map((b) => (
                    <button
                      key={b}
                      onClick={() => setTokenBudget(b)}
                      className={`px-2.5 py-1 text-xs rounded font-medium transition ${tokenBudget === b ? 'bg-cyan-600 text-white' : 'bg-slate-800 text-slate-400 hover:text-white'}`}
                    >
                      {b}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="text-xs font-medium text-slate-400 block mb-1.5">Configuration</label>
                <select
                  value={config}
                  onChange={(e) => setConfig(e.target.value)}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-xs font-medium text-slate-200 outline-none"
                >
                  <option value="CONFIG_A">CONFIG_A: Full Raw Context</option>
                  <option value="CONFIG_B">CONFIG_B: Budgeted Retrieval</option>
                  <option value="CONFIG_C">CONFIG_C: Semantic Knapsack Lossless</option>
                  <option value="CONFIG_D">CONFIG_D: Complete Syntax-Aware Knapsack</option>
                  <option value="CONFIG_E">CONFIG_E: Oracle Gold Evidence</option>
                </select>
              </div>

              <div className="flex items-center gap-2 pt-1">
                <input
                  type="checkbox"
                  id="comp"
                  checked={isCompressing}
                  onChange={(e) => setIsCompressing(e.target.checked)}
                  className="rounded bg-slate-800 border-slate-700 text-cyan-500 focus:ring-0"
                />
                <label htmlFor="comp" className="text-xs text-slate-300 font-medium">
                  Enable Syntax-Aware Code Compression
                </label>
              </div>

              <button
                onClick={handleRunOptimization}
                disabled={loading}
                className="w-full flex items-center justify-center gap-2 py-2.5 bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 text-white font-semibold text-xs rounded-lg transition shadow-md disabled:opacity-50"
              >
                {loading ? 'Optimizing...' : 'Run Token Optimizer'}
                <ArrowRight className="w-4 h-4" />
              </button>
            </div>

            {/* AST Info Card */}
            {parseInfo && (
              <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4 text-xs space-y-2">
                <div className="font-semibold text-slate-200 flex items-center justify-between">
                  <span>AST Inspection</span>
                  <span className="text-cyan-400">{parseInfo.tokens} tokens</span>
                </div>
                <div className="text-slate-400">
                  <span className="text-slate-300 font-medium">Functions:</span> {parseInfo.functions.join(', ') || 'None'}
                </div>
                <div className="text-slate-400">
                  <span className="text-slate-300 font-medium">Classes:</span> {parseInfo.classes.join(', ') || 'None'}
                </div>
                <div className="text-slate-400">
                  <span className="text-slate-300 font-medium">Imports:</span> {parseInfo.imports.join(', ') || 'None'}
                </div>
              </div>
            )}
          </div>
        </div>
      ) : (
        /* ZIP Repository Upload Tab */
        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-12 text-center space-y-4">
          <div className="w-16 h-16 rounded-full bg-cyan-500/10 border border-cyan-500/20 text-cyan-400 flex items-center justify-center mx-auto">
            <Package className="w-8 h-8" />
          </div>
          <div>
            <h3 className="text-base font-bold text-white">Upload Repository Archive</h3>
            <p className="text-xs text-slate-400 max-w-md mx-auto mt-1">
              Supports .zip archives up to 50MB. Includes path-traversal sanitization, symlink neutralization, and decompression limits.
            </p>
          </div>
          <div className="pt-2">
            <label className="inline-flex items-center gap-2 px-5 py-2.5 bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold rounded-lg cursor-pointer transition shadow-sm">
              <Upload className="w-4 h-4" />
              Select ZIP File
              <input type="file" accept=".zip" onChange={handleZipUpload} className="hidden" />
            </label>
          </div>
        </div>
      )}
    </div>
  );
};
