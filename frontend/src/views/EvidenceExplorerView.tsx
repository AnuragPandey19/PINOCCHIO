import React, { useState, useEffect } from 'react';
import {
  Binary,
  ShieldCheck,
  FileCode,
  Tag,
  Search,
  ExternalLink,
  ChevronRight,
  Sparkles,
  Layers,
  Coins,
  Cpu,
  Info,
} from 'lucide-react';
import Editor from '@monaco-editor/react';
import type { EvidenceItem, AssessmentSummary } from '../types';
import { api } from '../api/client';

interface EvidenceExplorerViewProps {
  assessmentId: string | null;
  onSelectAssessmentId?: (id: string) => void;
}

export const EvidenceExplorerView: React.FC<EvidenceExplorerViewProps> = ({
  assessmentId,
  onSelectAssessmentId,
}) => {
  const [assessments, setAssessments] = useState<AssessmentSummary[]>([]);
  const [selectedAsmId, setSelectedAsmId] = useState<string>(assessmentId || '');
  const [evidenceItems, setEvidenceItems] = useState<EvidenceItem[]>([]);
  const [selectedItem, setSelectedItem] = useState<EvidenceItem | null>(null);
  const [searchFilter, setSearchFilter] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    // Load assessments list for dropdown selector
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
      loadEvidence(selectedAsmId);
    }
  }, [selectedAsmId]);

  const loadEvidence = async (id: string) => {
    try {
      setLoading(true);
      const items = await api.getEvidenceItems(id);
      setEvidenceItems(items);
      if (items.length > 0) {
        setSelectedItem(items[0]);
      } else {
        setSelectedItem(null);
      }
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  const filteredItems = evidenceItems.filter((item) => {
    const chunkMatch = (item.chunk_id || '').toLowerCase().includes(searchFilter.toLowerCase());
    const pathMatch = (item.file_path || '').toLowerCase().includes(searchFilter.toLowerCase());
    const symbolMatch = (item.symbol_name || '').toLowerCase().includes(searchFilter.toLowerCase());
    return chunkMatch || pathMatch || symbolMatch;
  });

  return (
    <div className="p-8 max-w-7xl mx-auto space-y-6">
      {/* Top Header with Assessment Selector */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 bg-[#121722] border border-[#20293A] p-5 rounded-xl">
        <div>
          <h2 className="text-xl font-bold text-white tracking-tight">Evidence Explorer</h2>
          <p className="text-xs text-[#94A3B8] mt-1">
            Three-panel AST evidence inspection workspace with exact knapsack value scores and protected test provenance.
          </p>
        </div>

        <div className="flex items-center space-x-2 text-xs">
          <span className="text-[#64748B]">Assessment:</span>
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
      </div>

      {loading ? (
        <div className="p-16 text-center text-xs text-[#94A3B8]">
          <div className="animate-spin w-6 h-6 border-2 border-[#8B7CFF] border-t-transparent rounded-full mx-auto mb-2" />
          Loading evidence chunks...
        </div>
      ) : evidenceItems.length === 0 ? (
        <div className="bg-[#121722] border border-[#20293A] rounded-xl p-12 text-center text-xs text-[#64748B]">
          No evidence items recorded for this assessment. Verify that the repository AST analysis completed.
        </div>
      ) : (
        /* Three-Panel Workspace */
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 h-[650px]">
          {/* Panel 1: File & Chunk Navigator (3 cols) */}
          <div className="lg:col-span-3 bg-[#121722] border border-[#20293A] rounded-xl p-3.5 flex flex-col h-full overflow-hidden">
            <div className="relative mb-3">
              <Search size={13} className="absolute left-2.5 top-2.5 text-[#64748B]" />
              <input
                type="text"
                placeholder="Search chunks & symbols..."
                value={searchFilter}
                onChange={(e) => setSearchFilter(e.target.value)}
                className="w-full bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg pl-8 pr-2.5 py-1.5 focus:outline-none focus:border-[#8B7CFF]"
              />
            </div>

            <div className="text-[10px] font-mono uppercase tracking-wider text-[#64748B] mb-2 px-1">
              Retained Chunks ({filteredItems.length})
            </div>

            <div className="flex-1 overflow-y-auto space-y-1.5 pr-1">
              {filteredItems.map((item) => (
                <div
                  key={item.chunk_id}
                  onClick={() => setSelectedItem(item)}
                  className={`p-2.5 rounded-lg border cursor-pointer transition-all ${
                    selectedItem?.chunk_id === item.chunk_id
                      ? 'bg-[#8B7CFF]/15 border-[#8B7CFF]'
                      : 'bg-[#181F2B] border-[#20293A] hover:border-[#2A364C]'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-semibold text-white truncate max-w-[140px]">
                      {item.symbol_name || item.chunk_id}
                    </span>
                    {item.is_protected && (
                      <span className="text-[9px] bg-[#35C98A]/20 text-[#35C98A] px-1.5 py-0.5 rounded font-mono font-medium">
                        GUARD
                      </span>
                    )}
                  </div>
                  <div className="text-[10px] text-[#94A3B8] truncate mt-0.5">{item.file_path}</div>
                  <div className="flex items-center justify-between text-[10px] font-mono text-[#64748B] mt-1.5 pt-1.5 border-t border-[#20293A]/60">
                    <span>Score: {(item.score || 0).toFixed(2)}</span>
                    <span className="text-[#45C7D9]">{item.tokens} tok</span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Panel 2: Monaco Code Viewer (6 cols) */}
          <div className="lg:col-span-6 bg-[#121722] border border-[#20293A] rounded-xl flex flex-col h-full overflow-hidden">
            <div className="h-10 px-4 bg-[#181F2B] border-b border-[#20293A] flex items-center justify-between">
              <div className="flex items-center space-x-2 text-xs truncate">
                <FileCode size={14} className="text-[#8B7CFF] shrink-0" />
                <span className="text-white font-mono font-medium truncate">
                  {selectedItem ? selectedItem.file_path : 'No chunk selected'}
                </span>
              </div>
              {selectedItem && (
                <span className="text-[11px] font-mono text-[#94A3B8]">
                  Lines {selectedItem.start_line}–{selectedItem.end_line}
                </span>
              )}
            </div>

            <div className="flex-1 bg-[#090B10]">
              {selectedItem ? (
                <Editor
                  height="100%"
                  language="java"
                  theme="vs-dark"
                  value={selectedItem.content}
                  options={{
                    readOnly: true,
                    fontSize: 12,
                    minimap: { enabled: false },
                    scrollBeyondLastLine: false,
                    lineNumbers: 'on',
                    renderWhitespace: 'none',
                  }}
                />
              ) : (
                <div className="h-full flex items-center justify-center text-xs text-[#64748B]">
                  Select a chunk to view code context.
                </div>
              )}
            </div>
          </div>

          {/* Panel 3: Metadata, Score & Provenance (3 cols) */}
          <div className="lg:col-span-3 bg-[#121722] border border-[#20293A] rounded-xl p-4 flex flex-col justify-between h-full space-y-4">
            {selectedItem ? (
              <div className="space-y-4">
                <div className="border-b border-[#20293A] pb-3">
                  <span className="text-[10px] font-mono uppercase tracking-wider text-[#64748B]">
                    Evidence Metadata
                  </span>
                  <div className="text-sm font-bold text-white font-mono mt-1 break-all">
                    {selectedItem.chunk_id}
                  </div>
                </div>

                <div className="space-y-2.5 text-xs font-mono">
                  <div className="bg-[#181F2B] p-2.5 rounded-lg border border-[#20293A]">
                    <span className="text-[#64748B] block text-[10px]">Knapsack Utility Score</span>
                    <span className="text-lg font-bold text-[#8B7CFF]">
                      {(selectedItem.score || 0).toFixed(4)}
                    </span>
                  </div>

                  <div className="bg-[#181F2B] p-2.5 rounded-lg border border-[#20293A]">
                    <span className="text-[#64748B] block text-[10px]">Token Cost</span>
                    <span className="text-lg font-bold text-[#45C7D9]">
                      {selectedItem.tokens} tokens
                    </span>
                  </div>

                  <div className="bg-[#181F2B] p-2.5 rounded-lg border border-[#20293A]">
                    <span className="text-[#64748B] block text-[10px]">Protection Status</span>
                    <div className="mt-1">
                      {selectedItem.is_protected ? (
                        <span className="inline-flex items-center space-x-1 text-[#35C98A] text-xs font-semibold">
                          <ShieldCheck size={13} />
                          <span>MANDATORY RECOVERY GUARD</span>
                        </span>
                      ) : (
                        <span className="text-[#94A3B8] text-xs">Standard Knapsack Item</span>
                      )}
                    </div>
                  </div>

                  <div className="bg-[#181F2B] p-2.5 rounded-lg border border-[#20293A]">
                    <span className="text-[#64748B] block text-[10px]">Category</span>
                    <span className="text-white text-xs">{selectedItem.category || 'AST Chunk'}</span>
                  </div>
                </div>
              </div>
            ) : (
              <div className="text-xs text-[#64748B] text-center my-auto">
                No item selected.
              </div>
            )}

            <div className="pt-3 border-t border-[#20293A] text-[10px] text-[#64748B] flex items-center space-x-1.5">
              <Info size={12} className="shrink-0" />
              <span>Selected via Exact 0-1 Knapsack Optimization</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
