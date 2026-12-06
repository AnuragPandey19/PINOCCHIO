import React, { useEffect, useState } from 'react';
import { OptimizeResponse, SystemDiagnostics } from './types';
import { DashboardView } from './views/DashboardView';
import { PlaygroundView } from './views/PlaygroundView';
import { BudgetExperimentView } from './views/BudgetExperimentView';
import { EvidenceExplorerView } from './views/EvidenceExplorerView';
import { ComparisonView } from './views/ComparisonView';
import { TestCenterView } from './views/TestCenterView';
import { BenchmarkLabView } from './views/BenchmarkLabView';
import { CustomBuilderView } from './views/CustomBuilderView';
import { HistoryView } from './views/HistoryView';
import { ReportExportView } from './views/ReportExportView';
import {
  LayoutDashboard,
  PlayCircle,
  SlidersHorizontal,
  FolderSearch,
  SplitSquareVertical,
  FlaskConical,
  BarChart2,
  FilePlus,
  Clock,
  Download,
  Terminal,
  Activity,
  CheckCircle2,
} from 'lucide-react';

export const App: React.FC = () => {
  const [activeView, setActiveView] = useState<string>('dashboard');
  const [diagnostics, setDiagnostics] = useState<SystemDiagnostics | null>(null);
  const [activeResult, setActiveResult] = useState<OptimizeResponse | null>(null);

  const fetchDiagnostics = async () => {
    try {
      const res = await fetch('/api/system/doctor');
      if (res.ok) {
        const data = await res.json();
        setDiagnostics(data);
      }
    } catch (err) {
      console.error('Failed to fetch doctor diagnostics:', err);
    }
  };

  useEffect(() => {
    fetchDiagnostics();
  }, []);

  const navItems = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'playground', label: 'Playground', icon: PlayCircle },
    { id: 'budget-experiment', label: 'Budget Experiment', icon: SlidersHorizontal },
    { id: 'evidence-explorer', label: 'Evidence Explorer', icon: FolderSearch },
    { id: 'comparison', label: 'Comparison', icon: SplitSquareVertical },
    { id: 'test-center', label: 'Test Center', icon: FlaskConical },
    { id: 'benchmark-lab', label: 'Benchmark Lab', icon: BarChart2 },
    { id: 'custom-builder', label: 'Custom Builder', icon: FilePlus },
    { id: 'history', label: 'History', icon: Clock },
    { id: 'export', label: 'Report Export', icon: Download },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-slate-950 text-slate-100">
      {/* Top Application Header */}
      <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-tr from-cyan-600 to-blue-600 flex items-center justify-center shadow-sm">
              <Terminal className="w-4 h-4 text-white" />
            </div>
            <div>
              <span className="font-bold text-sm tracking-tight text-white block">
                Token Optimizer <span className="text-cyan-400 font-normal">Testing Edition</span>
              </span>
              <span className="text-[10px] text-slate-400 font-mono block">
                v{diagnostics?.package_version || '1.1.0'} &bull; Developer Platform
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="hidden sm:flex items-center gap-2 px-2.5 py-1 bg-slate-800/80 border border-slate-700/80 rounded-full text-xs">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
              <span className="text-slate-300 font-medium">Local Engine Operational</span>
            </div>
          </div>
        </div>

        {/* 10-Screen Navigation Tab Bar */}
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 overflow-x-auto scrollbar-none flex gap-1 py-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = activeView === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setActiveView(item.id)}
                className={`flex items-center gap-2 px-3 py-2 text-xs font-medium rounded-lg whitespace-nowrap transition ${
                  isActive
                    ? 'bg-cyan-500/10 text-cyan-400 border border-cyan-500/20 font-semibold'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
                }`}
              >
                <Icon className={`w-3.5 h-3.5 ${isActive ? 'text-cyan-400' : 'text-slate-500'}`} />
                <span>{item.label}</span>
              </button>
            );
          })}
        </div>
      </header>

      {/* Main Content View Container */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8">
        {activeView === 'dashboard' && (
          <DashboardView
            onNavigate={setActiveView}
            diagnostics={diagnostics}
            onRefreshDiagnostics={fetchDiagnostics}
          />
        )}
        {activeView === 'playground' && (
          <PlaygroundView
            onOptimized={setActiveResult}
            onNavigate={setActiveView}
          />
        )}
        {activeView === 'budget-experiment' && (
          <BudgetExperimentView
            result={activeResult}
            onNavigate={setActiveView}
          />
        )}
        {activeView === 'evidence-explorer' && (
          <EvidenceExplorerView result={activeResult} />
        )}
        {activeView === 'comparison' && (
          <ComparisonView result={activeResult} />
        )}
        {activeView === 'test-center' && <TestCenterView />}
        {activeView === 'benchmark-lab' && <BenchmarkLabView />}
        {activeView === 'custom-builder' && <CustomBuilderView />}
        {activeView === 'history' && (
          <HistoryView
            onSelectExperiment={setActiveResult}
            onNavigate={setActiveView}
          />
        )}
        {activeView === 'export' && <ReportExportView result={activeResult} />}
      </main>

      {/* Footer */}
      <footer className="border-t border-slate-900 bg-slate-950 py-4 text-center text-xs text-slate-500">
        Token Optimizer Developer Testing Edition &bull; Pure Standard Library Knapsack Solver &bull; No API Keys Required
      </footer>
    </div>
  );
};

export default App;
