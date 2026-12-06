import React from 'react';
import {
  LayoutDashboard,
  FolderGit2,
  FolderTree,
  FilePlus2,
  History,
  Binary,
  FlaskConical,
  Activity,
  Settings,
  Scale,
  ChevronLeft,
  ChevronRight,
  ShieldCheck,
  Database,
} from 'lucide-react';

export type ActiveTab =
  | 'dashboard'
  | 'projects'
  | 'repositories'
  | 'new_assessment'
  | 'history'
  | 'pipeline'
  | 'evidence'
  | 'verdict'
  | 'evaluation'
  | 'research'
  | 'monitoring'
  | 'settings';

interface SidebarProps {
  activeTab: ActiveTab;
  setActiveTab: (tab: ActiveTab) => void;
  collapsed: boolean;
  setCollapsed: (c: boolean) => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  activeTab,
  setActiveTab,
  collapsed,
  setCollapsed,
}) => {
  const navItems = [
    { id: 'dashboard', label: 'Overview', icon: LayoutDashboard },
    { id: 'projects', label: 'Projects', icon: FolderGit2 },
    { id: 'repositories', label: 'Repository Explorer', icon: FolderTree },
    { id: 'new_assessment', label: 'New Assessment', icon: FilePlus2, highlight: true },
    { id: 'history', label: 'Assessment History', icon: History },
    { id: 'pipeline', label: 'Pipeline Monitor', icon: Activity },
    { id: 'evidence', label: 'Evidence Explorer', icon: Binary },
    { id: 'verdict', label: 'Verdict & Jury', icon: Scale },
    { id: 'evaluation', label: 'Evaluation Lab', icon: FlaskConical },
    { id: 'research', label: 'Research Benchmarks', icon: Database },
    { id: 'monitoring', label: 'System Health', icon: ShieldCheck },
    { id: 'settings', label: 'Settings', icon: Settings },
  ];

  return (
    <aside
      className={`h-screen bg-[#0D1118] border-r border-[#20293A] transition-all duration-300 flex flex-col z-20 select-none ${
        collapsed ? 'w-16' : 'w-64'
      }`}
    >
      {/* Brand Header */}
      <div className="h-16 px-4 flex items-center justify-between border-b border-[#20293A]">
        {!collapsed && (
          <div className="flex items-center space-x-2.5">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-tr from-[#8B7CFF] to-[#45C7D9] flex items-center justify-center font-bold text-black text-sm shadow-md">
              P
            </div>
            <div>
              <div className="font-semibold text-sm tracking-wide text-white flex items-center space-x-1.5">
                <span>PINOCCHIO</span>
                <span className="text-[10px] bg-[#8B7CFF]/20 text-[#8B7CFF] px-1.5 py-0.5 rounded font-mono font-medium">
                  v8.1
                </span>
              </div>
              <div className="text-[10px] text-[#94A3B8] font-mono">AI Patch Assessment</div>
            </div>
          </div>
        )}

        {collapsed && (
          <div className="mx-auto w-8 h-8 rounded-lg bg-gradient-to-tr from-[#8B7CFF] to-[#45C7D9] flex items-center justify-center font-bold text-black text-sm">
            P
          </div>
        )}

        <button
          onClick={() => setCollapsed(!collapsed)}
          className="text-[#94A3B8] hover:text-white p-1 rounded-md hover:bg-[#181F2B] transition-colors"
          title={collapsed ? 'Expand Sidebar' : 'Collapse Sidebar'}
        >
          {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
        </button>
      </div>

      {/* Navigation Links */}
      <nav className="flex-1 px-2.5 py-4 space-y-1 overflow-y-auto">
        {navItems.map((item) => {
          const Icon = item.icon;
          const isActive = activeTab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => setActiveTab(item.id as ActiveTab)}
              className={`w-full flex items-center space-x-3 px-3 py-2.5 rounded-lg text-xs font-medium transition-all ${
                isActive
                  ? 'bg-[#8B7CFF]/15 text-[#8B7CFF] border border-[#8B7CFF]/30'
                  : item.highlight
                  ? 'text-white bg-[#181F2B] hover:bg-[#20293A] border border-[#2A364C]'
                  : 'text-[#94A3B8] hover:text-white hover:bg-[#121722]'
              }`}
              title={collapsed ? item.label : undefined}
            >
              <Icon size={18} className={isActive ? 'text-[#8B7CFF]' : item.highlight ? 'text-[#45C7D9]' : 'text-[#64748B]'} />
              {!collapsed && <span>{item.label}</span>}
              {!collapsed && item.highlight && (
                <span className="ml-auto w-2 h-2 rounded-full bg-[#45C7D9] animate-pulse" />
              )}
            </button>
          );
        })}
      </nav>

      {/* Bottom Status Card */}
      {!collapsed && (
        <div className="p-3 border-t border-[#20293A] m-2 rounded-lg bg-[#121722]/80 border text-[11px]">
          <div className="flex items-center justify-between text-[#94A3B8] mb-1">
            <span>Pilot Mode</span>
            <span className="text-[#35C98A] font-mono text-[10px] bg-[#35C98A]/10 px-1.5 py-0.5 rounded">
              EXPLORATORY
            </span>
          </div>
          <div className="text-[10px] text-[#64748B] font-mono">
            Lossless Knapsack C
          </div>
        </div>
      )}
    </aside>
  );
};
