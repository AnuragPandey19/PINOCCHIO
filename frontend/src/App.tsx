import React, { useState, useEffect } from 'react';
import { Sidebar, type ActiveTab } from './components/Sidebar';
import { Header } from './components/Header';
import { DashboardView } from './views/DashboardView';
import { ProjectsView } from './views/ProjectsView';
import { RepositoryExplorerView } from './views/RepositoryExplorerView';
import { NewAssessmentView } from './views/NewAssessmentView';
import { AnalysisHistoryView } from './views/AnalysisHistoryView';
import { PipelineMonitorView } from './views/PipelineMonitorView';
import { EvidenceExplorerView } from './views/EvidenceExplorerView';
import { VerdictView } from './views/VerdictView';
import { EvaluationLabView } from './views/EvaluationLabView';
import { ResearchBenchmarksView } from './views/ResearchBenchmarksView';
import { MonitoringView } from './views/MonitoringView';
import { SettingsView } from './views/SettingsView';
import type { Project, Repository, SystemHealth } from './types';
import { api } from './api/client';

export function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>('dashboard');
  const [collapsed, setCollapsed] = useState(false);
  const [projects, setProjects] = useState<Project[]>([]);
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [selectedProject, setSelectedProject] = useState<Project | null>(null);
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [activeAssessmentId, setActiveAssessmentId] = useState<string | null>(null);

  useEffect(() => {
    loadInitialData();
  }, []);

  const loadInitialData = async () => {
    try {
      const [projs, repos, h] = await Promise.all([
        api.getProjects().catch(() => []),
        api.getRepositories().catch(() => []),
        api.getSystemHealth().catch(() => null),
      ]);
      setProjects(projs);
      setRepositories(repos);
      setHealth(h);
    } catch (e) {
      console.error('Failed to load initial data', e);
    }
  };

  const handleAssessmentCreated = (id: string) => {
    setActiveAssessmentId(id);
    setActiveTab('pipeline');
  };

  const handleNavigateToAssessment = (id: string) => {
    setActiveAssessmentId(id);
    setActiveTab('pipeline');
  };

  const handleNavigateToVerdict = (id: string) => {
    setActiveAssessmentId(id);
    setActiveTab('verdict');
  };

  const handleNavigateToEvidence = (id: string) => {
    setActiveAssessmentId(id);
    setActiveTab('evidence');
  };

  const handleSelectFromHistory = (id: string, targetView: 'pipeline' | 'evidence' | 'verdict') => {
    setActiveAssessmentId(id);
    setActiveTab(targetView);
  };

  const tabTitles: Record<ActiveTab, string> = {
    dashboard: 'Platform Overview',
    projects: 'Project Workspaces',
    repositories: 'Repository Explorer',
    new_assessment: 'New Patch Assessment',
    history: 'Assessment Audit Ledger',
    pipeline: 'Real-Time Pipeline Monitor',
    evidence: 'Evidence Explorer',
    verdict: 'Jury Deliberation & Verdict',
    evaluation: 'T8 Evaluation Lab',
    research: 'Research Benchmarks & Provenance',
    monitoring: 'System Health & Telemetry',
    settings: 'System Settings',
  };

  return (
    <div className="flex h-screen bg-[#090B10] text-[#E2E8F0] overflow-hidden">
      {/* Sidebar */}
      <Sidebar
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        collapsed={collapsed}
        setCollapsed={setCollapsed}
      />

      {/* Main App Container */}
      <div className="flex-1 flex flex-col h-screen overflow-hidden">
        {/* Header */}
        <Header
          projects={projects}
          selectedProject={selectedProject}
          onSelectProject={setSelectedProject}
          health={health}
          activeTabTitle={tabTitles[activeTab]}
        />

        {/* View Content */}
        <main className="flex-1 overflow-y-auto">
          {activeTab === 'dashboard' && (
            <DashboardView
              onNavigateToAssessment={handleNavigateToAssessment}
              onNewAssessment={() => setActiveTab('new_assessment')}
            />
          )}

          {activeTab === 'projects' && (
            <ProjectsView
              projects={projects}
              repositories={repositories}
              onProjectCreated={(p) => setProjects([p, ...projects])}
              onSelectProject={(p) => setSelectedProject(p)}
              onNavigateToRepoExplorer={() => setActiveTab('repositories')}
            />
          )}

          {activeTab === 'repositories' && (
            <RepositoryExplorerView
              repositories={repositories}
              selectedProject={selectedProject}
              onRepositoryUploaded={(r) => setRepositories([r, ...repositories])}
            />
          )}

          {activeTab === 'new_assessment' && (
            <NewAssessmentView
              projects={projects}
              repositories={repositories}
              selectedProject={selectedProject}
              onAssessmentCreated={handleAssessmentCreated}
            />
          )}

          {activeTab === 'history' && (
            <AnalysisHistoryView
              onSelectAssessment={handleSelectFromHistory}
              onNewAssessment={() => setActiveTab('new_assessment')}
            />
          )}

          {activeTab === 'pipeline' && (
            <PipelineMonitorView
              assessmentId={activeAssessmentId}
              onNavigateToVerdict={handleNavigateToVerdict}
              onNavigateToEvidence={handleNavigateToEvidence}
              onSelectAssessment={(id) => setActiveAssessmentId(id)}
            />
          )}

          {activeTab === 'evidence' && (
            <EvidenceExplorerView assessmentId={activeAssessmentId} />
          )}

          {activeTab === 'verdict' && (
            <VerdictView
              assessmentId={activeAssessmentId}
              onNavigateToEvidence={handleNavigateToEvidence}
            />
          )}

          {activeTab === 'evaluation' && <EvaluationLabView />}

          {activeTab === 'research' && <ResearchBenchmarksView />}

          {activeTab === 'monitoring' && <MonitoringView />}

          {activeTab === 'settings' && <SettingsView />}
        </main>
      </div>
    </div>
  );
}

export default App;
