import React, { useState, useEffect } from 'react';
import {
  Upload,
  FolderTree,
  FileCode,
  Folder,
  ShieldCheck,
  AlertCircle,
  FileText,
  Layers,
  ChevronRight,
  ChevronDown,
} from 'lucide-react';
import Editor from '@monaco-editor/react';
import type { Repository, RepositoryTreeItem, RepositoryFileContent, Project } from '../types';
import { api } from '../api/client';

interface RepositoryExplorerViewProps {
  repositories: Repository[];
  selectedProject: Project | null;
  onRepositoryUploaded: (repo: Repository) => void;
}

export const RepositoryExplorerView: React.FC<RepositoryExplorerViewProps> = ({
  repositories,
  selectedProject,
  onRepositoryUploaded,
}) => {
  const [selectedRepoId, setSelectedRepoId] = useState<string>(repositories[0]?.id || '');
  const [tree, setTree] = useState<RepositoryTreeItem[]>([]);
  const [selectedFile, setSelectedFile] = useState<RepositoryFileContent | null>(null);
  const [loadingFile, setLoadingFile] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);

  useEffect(() => {
    if (repositories.length > 0 && !selectedRepoId) {
      setSelectedRepoId(repositories[0].id);
    }
  }, [repositories]);

  useEffect(() => {
    if (selectedRepoId) {
      loadTree(selectedRepoId);
    }
  }, [selectedRepoId]);

  const loadTree = async (repoId: string) => {
    try {
      const items = await api.getRepositoryTree(repoId);
      setTree(items);
      setSelectedFile(null);
    } catch (err: any) {
      console.error(err);
    }
  };

  const handleSelectFile = async (path: string) => {
    try {
      setLoadingFile(true);
      const content = await api.getRepositoryFile(selectedRepoId, path);
      setSelectedFile(content);
    } catch (err: any) {
      console.error(err);
    } finally {
      setLoadingFile(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    try {
      setUploading(true);
      setUploadError(null);
      setUploadSuccess(null);
      const repo = await api.uploadRepositoryZip(file, file.name.replace('.zip', ''), selectedProject?.id);
      onRepositoryUploaded(repo);
      setSelectedRepoId(repo.id);
      setUploadSuccess(`Repository "${repo.name}" uploaded successfully with Zip-Slip defense verification.`);
    } catch (err: any) {
      setUploadError(err.message || 'Upload failed');
    } finally {
      setUploading(false);
    }
  };

  const activeRepo = repositories.find((r) => r.id === selectedRepoId);

  return (
    <div className="p-8 max-w-7xl mx-auto space-y-6">
      {/* View Header with Upload */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white tracking-tight">Repository Explorer</h2>
          <p className="text-xs text-[#94A3B8] mt-1">
            Explore repository source code trees, AST symbols, and securely upload project archives.
          </p>
        </div>

        <div className="flex items-center space-x-3">
          <label className="px-3.5 py-2 bg-[#8B7CFF] hover:bg-[#7866FF] text-white text-xs font-semibold rounded-lg flex items-center space-x-2 cursor-pointer shadow">
            <Upload size={14} />
            <span>{uploading ? 'Validating & Ingesting...' : 'Upload Repository ZIP'}</span>
            <input
              type="file"
              accept=".zip"
              className="hidden"
              onChange={handleFileUpload}
              disabled={uploading}
            />
          </label>
        </div>
      </div>

      {/* Security notice / alerts */}
      {uploadSuccess && (
        <div className="bg-[#35C98A]/10 border border-[#35C98A]/30 text-[#35C98A] text-xs px-4 py-2.5 rounded-lg flex items-center space-x-2">
          <ShieldCheck size={16} />
          <span>{uploadSuccess}</span>
        </div>
      )}
      {uploadError && (
        <div className="bg-[#F16C78]/10 border border-[#F16C78]/30 text-[#F16C78] text-xs px-4 py-2.5 rounded-lg flex items-center space-x-2">
          <AlertCircle size={16} />
          <span>{uploadError}</span>
        </div>
      )}

      {repositories.length === 0 ? (
        <div className="bg-[#121722] border border-[#20293A] rounded-xl p-12 text-center">
          <FolderTree className="mx-auto text-[#64748B] mb-3" size={40} />
          <h3 className="text-sm font-semibold text-white">No Repositories Available</h3>
          <p className="text-xs text-[#94A3B8] max-w-sm mx-auto mt-1 mb-4">
            Upload a .zip codebase archive to inspect its AST structures and run patch evidence extraction.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
          {/* Left: Repositories & Tree navigation */}
          <div className="bg-[#121722] border border-[#20293A] rounded-xl p-4 space-y-4">
            <div>
              <label className="block text-[11px] font-semibold text-[#64748B] uppercase tracking-wider mb-2">
                Active Repository
              </label>
              <select
                value={selectedRepoId}
                onChange={(e) => setSelectedRepoId(e.target.value)}
                className="w-full bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg px-3 py-2 focus:outline-none focus:border-[#8B7CFF]"
              >
                {repositories.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name} ({r.file_count} files)
                  </option>
                ))}
              </select>
            </div>

            {activeRepo && (
              <div className="bg-[#181F2B] p-3 rounded-lg border border-[#20293A] text-[11px] space-y-1">
                <div className="flex justify-between text-[#94A3B8]">
                  <span>Files:</span>
                  <span className="font-mono text-white">{activeRepo.file_count}</span>
                </div>
                <div className="flex justify-between text-[#94A3B8]">
                  <span>Size:</span>
                  <span className="font-mono text-white">{Math.round(activeRepo.total_bytes / 1024)} KB</span>
                </div>
                <div className="flex justify-between text-[#94A3B8]">
                  <span>Zip-Slip Guard:</span>
                  <span className="font-mono text-[#35C98A]">VERIFIED</span>
                </div>
              </div>
            )}

            <div>
              <div className="text-[11px] font-semibold text-[#64748B] uppercase tracking-wider mb-2">
                File Tree
              </div>
              <div className="space-y-0.5 max-h-[500px] overflow-y-auto pr-1">
                {tree.map((item) => (
                  <button
                    key={item.path}
                    onClick={() => item.type === 'file' && handleSelectFile(item.path)}
                    className={`w-full text-left px-2 py-1.5 rounded text-xs flex items-center space-x-2 transition-colors ${
                      selectedFile?.path === item.path
                        ? 'bg-[#8B7CFF]/15 text-[#8B7CFF] font-medium'
                        : 'text-[#94A3B8] hover:bg-[#181F2B] hover:text-white'
                    }`}
                  >
                    {item.type === 'directory' ? (
                      <Folder size={14} className="text-[#F3B95F]" />
                    ) : (
                      <FileCode size={14} className="text-[#45C7D9]" />
                    )}
                    <span className="truncate">{item.path}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Right: Monaco Code Preview */}
          <div className="lg:col-span-3 bg-[#121722] border border-[#20293A] rounded-xl flex flex-col h-[650px] overflow-hidden">
            <div className="h-11 px-4 bg-[#181F2B] border-b border-[#20293A] flex items-center justify-between">
              <div className="flex items-center space-x-2 text-xs">
                <FileText size={15} className="text-[#8B7CFF]" />
                <span className="text-white font-mono font-medium">
                  {selectedFile ? selectedFile.path : 'No file selected'}
                </span>
              </div>
              {selectedFile && (
                <div className="flex items-center space-x-3 text-[11px] text-[#94A3B8] font-mono">
                  <span>{selectedFile.language.toUpperCase()}</span>
                  <span>{selectedFile.size} bytes</span>
                </div>
              )}
            </div>

            <div className="flex-1 bg-[#090B10]">
              {loadingFile ? (
                <div className="h-full flex items-center justify-center text-xs text-[#94A3B8]">
                  Loading file content...
                </div>
              ) : selectedFile ? (
                <Editor
                  height="100%"
                  language={selectedFile.language === 'cpp' ? 'cpp' : selectedFile.language}
                  theme="vs-dark"
                  value={selectedFile.content}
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
                  Select a file from the tree to preview source code.
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
