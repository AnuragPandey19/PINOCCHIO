import React from 'react';
import { FolderGit2, ShieldCheck, Sparkles, AlertCircle } from 'lucide-react';
import type { Project, SystemHealth } from '../types';

interface HeaderProps {
  projects: Project[];
  selectedProject: Project | null;
  onSelectProject: (proj: Project | null) => void;
  health: SystemHealth | null;
  activeTabTitle: string;
}

export const Header: React.FC<HeaderProps> = ({
  projects,
  selectedProject,
  onSelectProject,
  health,
  activeTabTitle,
}) => {
  return (
    <header className="h-16 px-6 bg-[#0D1118]/80 backdrop-blur border-b border-[#20293A] flex items-center justify-between sticky top-0 z-10">
      <div className="flex items-center space-x-4">
        <h1 className="text-base font-semibold text-white tracking-tight">{activeTabTitle}</h1>
        <div className="h-4 w-[1px] bg-[#20293A]" />
        
        {/* Project Selector Dropdown */}
        <div className="flex items-center space-x-2 text-xs">
          <FolderGit2 size={15} className="text-[#8B7CFF]" />
          <span className="text-[#94A3B8]">Scope:</span>
          <select
            value={selectedProject?.id || ''}
            onChange={(e) => {
              const found = projects.find((p) => p.id === e.target.value);
              onSelectProject(found || null);
            }}
            className="bg-[#121722] border border-[#20293A] text-white text-xs rounded-md px-2.5 py-1 focus:outline-none focus:border-[#8B7CFF]"
          >
            <option value="">All Projects (Global)</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="flex items-center space-x-3 text-xs">
        {/* Health status badge */}
        <div className="flex items-center space-x-2 bg-[#121722] border border-[#20293A] px-3 py-1.5 rounded-full">
          <span className="w-2 h-2 rounded-full bg-[#35C98A] animate-ping" />
          <span className="text-[#94A3B8]">Engine:</span>
          <span className="text-white font-mono font-medium">
            {health?.status === 'healthy' ? 'Active' : 'Initializing'}
          </span>
        </div>

        {/* Oracle Sealed Badge */}
        <div className="flex items-center space-x-1.5 bg-[#181F2B] border border-[#2A364C] text-[#45C7D9] px-3 py-1.5 rounded-full font-mono text-[11px]">
          <ShieldCheck size={14} />
          <span>Oracle Sealed</span>
        </div>
      </div>
    </header>
  );
};
