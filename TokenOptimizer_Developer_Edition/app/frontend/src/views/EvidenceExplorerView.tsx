import React, { useState } from 'react';
import { OptimizeResponse, ChunkMetadata } from '../types';
import { Search, Filter, ShieldCheck, FileCode, CheckCircle, Info } from 'lucide-react';

interface Props {
  result: OptimizeResponse | null;
}

export const EvidenceExplorerView: React.FC<Props> = ({ result }) => {
  const [filter, setFilter] = useState<'all' | 'selected' | 'excluded' | 'protected' | 'compressed'>('all');
  const [search, setSearch] = useState('');
  const [expandedChunkId, setExpandedChunkId] = useState<string | null>(null);

  if (!result) {
    return (
      <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-12 text-center text-xs text-slate-400">
        No active optimization evidence available. Run an optimization first.
      </div>
    );
  }

  const allChunks: (ChunkMetadata & { is_selected: boolean })[] = [
    ...result.selected_chunks.map((c) => ({ ...c, is_selected: true })),
    ...result.excluded_chunks.map((c) => ({ ...c, is_selected: false })),
  ];

  const filteredChunks = allChunks.filter((c) => {
    if (filter === 'selected' && !c.is_selected) return false;
    if (filter === 'excluded' && c.is_selected) return false;
    if (filter === 'protected' && !c.is_protected) return false;
    if (filter === 'compressed' && (!c.compression_info || !c.compression_info.accepted)) return false;
    if (search) {
      const q = search.toLowerCase();
      return (
        c.chunk_id.toLowerCase().includes(q) ||
        c.category.toLowerCase().includes(q) ||
        c.content.toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight">Evidence Explorer</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Detailed inspection of candidate evidence chunks, priority scores, provenance, and compression actions.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search evidence..."
              className="bg-slate-900 border border-slate-800 rounded-lg pl-8 pr-3 py-1.5 text-xs text-slate-200 outline-none w-48"
            />
          </div>
        </div>
      </div>

      {/* Filter Tabs */}
      <div className="flex gap-2 border-b border-slate-800 pb-2 text-xs font-medium">
        {[
          { id: 'all', label: `All (${allChunks.length})` },
          { id: 'selected', label: `Selected (${result.selected_chunks.length})` },
          { id: 'excluded', label: `Excluded (${result.excluded_chunks.length})` },
          { id: 'protected', label: `Protected (${allChunks.filter((c) => c.is_protected).length})` },
          { id: 'compressed', label: 'Compressed' },
        ].map((tab) => (
          <button
            key={tab.id}
            onClick={() => setFilter(tab.id as any)}
            className={`px-3 py-1 rounded-md transition ${filter === tab.id ? 'bg-cyan-500/10 text-cyan-400 border border-cyan-500/20' : 'text-slate-400 hover:text-slate-200'}`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Chunks List */}
      <div className="space-y-3">
        {filteredChunks.length === 0 ? (
          <div className="text-center py-10 text-xs text-slate-500">No evidence chunks match the current filter.</div>
        ) : (
          filteredChunks.map((chunk) => {
            const isExpanded = expandedChunkId === chunk.chunk_id;
            return (
              <div
                key={chunk.chunk_id}
                className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden transition"
              >
                <div
                  onClick={() => setExpandedChunkId(isExpanded ? null : chunk.chunk_id)}
                  className="px-5 py-3.5 flex items-center justify-between cursor-pointer hover:bg-slate-800/30 transition"
                >
                  <div className="flex items-center gap-3">
                    <span
                      className={`w-2.5 h-2.5 rounded-full ${
                        chunk.is_selected ? 'bg-emerald-400 shadow-sm' : 'bg-slate-600'
                      }`}
                    />
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold text-white">{chunk.chunk_id}</span>
                        {chunk.is_protected && (
                          <span className="px-1.5 py-0.2 text-[10px] bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 rounded font-medium">
                            Protected
                          </span>
                        )}
                        <span className="text-xs text-slate-400 font-mono">[{chunk.category}]</span>
                      </div>
                      <div className="text-xs text-slate-500 mt-0.5">
                        File: {chunk.file_path || 'snippet.py'} &bull; Score: {chunk.score.toFixed(2)}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-4">
                    {chunk.compression_info && chunk.compression_info.accepted && (
                      <span className="text-[11px] text-cyan-400 bg-cyan-500/10 border border-cyan-500/20 px-2 py-0.5 rounded font-mono">
                        Saved {chunk.compression_info.compression_savings} tok
                      </span>
                    )}
                    <div className="text-right">
                      <span className="text-sm font-mono font-bold text-slate-200">{chunk.tokens} tokens</span>
                      <span className="text-[11px] text-slate-500 block">
                        {chunk.is_selected ? 'Retained in context' : 'Excluded by solver'}
                      </span>
                    </div>
                  </div>
                </div>

                {isExpanded && (
                  <div className="p-4 border-t border-slate-800/80 bg-slate-950/70 space-y-3">
                    {chunk.compression_info && (
                      <div className="p-2.5 bg-slate-900 border border-slate-800 rounded text-xs text-slate-300">
                        <span className="font-semibold text-cyan-400">Compression Reason:</span> {chunk.compression_info.reason}
                      </div>
                    )}
                    <div>
                      <span className="text-xs font-semibold text-slate-400 mb-1 block">Chunk Content:</span>
                      <pre className="p-3 bg-slate-950 rounded border border-slate-800 font-mono text-xs text-slate-300 overflow-x-auto leading-relaxed">
                        {chunk.content}
                      </pre>
                    </div>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
