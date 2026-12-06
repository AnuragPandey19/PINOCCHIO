import React, { useState } from 'react';
import { FolderGit2, Plus, Calendar, Tag, Layers, ArrowRight } from 'lucide-react';
import type { Project, Repository } from '../types';
import { api } from '../api/client';

interface ProjectsViewProps {
  projects: Project[];
  repositories: Repository[];
  onProjectCreated: (proj: Project) => void;
  onSelectProject: (proj: Project) => void;
  onNavigateToRepoExplorer: () => void;
}

export const ProjectsView: React.FC<ProjectsViewProps> = ({
  projects,
  repositories,
  onProjectCreated,
  onSelectProject,
  onNavigateToRepoExplorer,
}) => {
  const [showModal, setShowModal] = useState(false);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [tagsInput, setTagsInput] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;

    try {
      setSubmitting(true);
      const tags = tagsInput
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean);
      const created = await api.createProject({ name, description, tags });
      onProjectCreated(created);
      setName('');
      setDescription('');
      setTagsInput('');
      setShowModal(false);
    } catch (err: any) {
      alert(err.message || 'Failed to create project');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="p-8 max-w-7xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold text-white tracking-tight">Projects</h2>
          <p className="text-xs text-[#94A3B8] mt-1">
            Organize patch evaluations, bug reports, and target repositories into isolated workspaces.
          </p>
        </div>
        <button
          onClick={() => setShowModal(true)}
          className="px-3.5 py-2 bg-[#8B7CFF] hover:bg-[#7866FF] text-white text-xs font-semibold rounded-lg flex items-center space-x-1.5 shadow"
        >
          <Plus size={15} />
          <span>New Project</span>
        </button>
      </div>

      {projects.length === 0 ? (
        <div className="bg-[#121722] border border-[#20293A] rounded-xl p-12 text-center">
          <FolderGit2 className="mx-auto text-[#64748B] mb-3" size={36} />
          <h3 className="text-sm font-semibold text-white">No Projects Yet</h3>
          <p className="text-xs text-[#94A3B8] max-w-sm mx-auto mt-1 mb-4">
            Create your first project to organize repository codebases and run candidate patch evaluations.
          </p>
          <button
            onClick={() => setShowModal(true)}
            className="px-4 py-2 bg-[#8B7CFF] text-white text-xs font-semibold rounded-lg"
          >
            Create Project
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {projects.map((p) => {
            const linkedRepo = repositories.find((r) => r.id === p.repository_id);
            return (
              <div
                key={p.id}
                className="bg-[#121722] border border-[#20293A] hover:border-[#8B7CFF]/50 p-5 rounded-xl flex flex-col justify-between transition-all group"
              >
                <div>
                  <div className="flex items-start justify-between">
                    <h3 className="text-sm font-bold text-white group-hover:text-[#8B7CFF] transition-colors">
                      {p.name}
                    </h3>
                    <span className="text-[10px] font-mono bg-[#181F2B] text-[#94A3B8] px-2 py-0.5 rounded">
                      {p.id}
                    </span>
                  </div>
                  <p className="text-xs text-[#94A3B8] mt-2 line-clamp-2 leading-relaxed">
                    {p.description || 'No description provided.'}
                  </p>

                  {/* Linked Repository Pill */}
                  <div className="mt-4 pt-3 border-t border-[#20293A] flex items-center justify-between text-xs">
                    <span className="text-[#64748B] flex items-center space-x-1.5">
                      <Layers size={13} />
                      <span>Repository:</span>
                    </span>
                    {linkedRepo ? (
                      <span className="text-[#45C7D9] font-mono text-[11px] truncate max-w-[140px]">
                        {linkedRepo.name}
                      </span>
                    ) : (
                      <span className="text-[#64748B] italic text-[11px]">None linked</span>
                    )}
                  </div>
                </div>

                <div className="mt-5 pt-3 border-t border-[#20293A] flex items-center justify-between text-[11px] text-[#64748B]">
                  <div className="flex items-center space-x-1">
                    <Calendar size={12} />
                    <span>{new Date(p.created_at).toLocaleDateString()}</span>
                  </div>
                  <button
                    onClick={() => onSelectProject(p)}
                    className="text-[#8B7CFF] font-medium hover:underline flex items-center space-x-1"
                  >
                    <span>Open Scope</span>
                    <ArrowRight size={12} />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Create Project Modal */}
      {showModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <div className="bg-[#121722] border border-[#20293A] rounded-xl max-w-md w-full p-6 shadow-2xl">
            <h3 className="text-base font-bold text-white">Create New Project</h3>
            <p className="text-xs text-[#94A3B8] mt-1 mb-4">
              Enter details for the patch evaluation workspace.
            </p>
            <form onSubmit={handleCreate} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-[#94A3B8] mb-1">Project Name *</label>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Commons-Lang Bug Fix Verification"
                  className="w-full bg-[#181F2B] border border-[#20293A] rounded-lg px-3 py-2 text-xs text-white focus:outline-none focus:border-[#8B7CFF]"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-[#94A3B8] mb-1">Description</label>
                <textarea
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Project goal, dataset source or benchmark notes..."
                  className="w-full bg-[#181F2B] border border-[#20293A] rounded-lg px-3 py-2 text-xs text-white focus:outline-none focus:border-[#8B7CFF]"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-[#94A3B8] mb-1">Tags (comma separated)</label>
                <input
                  type="text"
                  value={tagsInput}
                  onChange={(e) => setTagsInput(e.target.value)}
                  placeholder="java, defects4j, t8-pilot"
                  className="w-full bg-[#181F2B] border border-[#20293A] rounded-lg px-3 py-2 text-xs text-white focus:outline-none focus:border-[#8B7CFF]"
                />
              </div>

              <div className="flex items-center justify-end space-x-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowModal(false)}
                  className="px-3.5 py-2 bg-[#181F2B] hover:bg-[#20293A] text-xs text-[#94A3B8] rounded-lg font-medium"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="px-4 py-2 bg-[#8B7CFF] hover:bg-[#7866FF] text-xs text-white font-semibold rounded-lg shadow disabled:opacity-50"
                >
                  {submitting ? 'Creating...' : 'Create Project'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
