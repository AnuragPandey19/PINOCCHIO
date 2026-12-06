import type {
  Project,
  Repository,
  RepositoryTreeItem,
  RepositoryFileContent,
  AssessmentSummary,
  ExecutionTrace,
  EvidenceItem,
  TokenMetrics,
  JuryOpinion,
  VerdictDetail,
  DashboardSummary,
  BenchmarkCohortResponse,
  SystemHealth,
  SystemSettings,
} from '../types';

const API_BASE = '/api';

export const api = {
  // Projects
  async getProjects(): Promise<Project[]> {
    const res = await fetch(`${API_BASE}/projects`);
    if (!res.ok) throw new Error('Failed to fetch projects');
    return res.json();
  },

  async createProject(data: { name: string; description?: string; tags?: string[] }): Promise<Project> {
    const res = await fetch(`${API_BASE}/projects`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error('Failed to create project');
    return res.json();
  },

  // Repositories
  async getRepositories(): Promise<Repository[]> {
    const res = await fetch(`${API_BASE}/repositories`);
    if (!res.ok) throw new Error('Failed to fetch repositories');
    return res.json();
  },

  async uploadRepositoryZip(file: File, name?: string, projectId?: string): Promise<Repository> {
    const formData = new FormData();
    formData.append('file', file);
    if (name) formData.append('name', name);
    const url = projectId
      ? `${API_BASE}/repositories/${projectId}/upload-zip`
      : `${API_BASE}/repositories/upload`;
    const res = await fetch(url, {
      method: 'POST',
      body: formData,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Upload failed' }));
      throw new Error(err.detail || 'Failed to upload repository');
    }
    return res.json();
  },

  async getRepositoryTree(repoId: string): Promise<RepositoryTreeItem[]> {
    const res = await fetch(`${API_BASE}/repositories/${repoId}/tree`);
    if (!res.ok) throw new Error('Failed to fetch repository tree');
    return res.json();
  },

  async getRepositoryFile(repoId: string, path: string): Promise<RepositoryFileContent> {
    const res = await fetch(`${API_BASE}/repositories/${repoId}/file?path=${encodeURIComponent(path)}`);
    if (!res.ok) throw new Error('Failed to fetch file content');
    return res.json();
  },

  // Assessments
  async getAssessments(limit = 50, offset = 0): Promise<AssessmentSummary[]> {
    const res = await fetch(`${API_BASE}/assessments?limit=${limit}&offset=${offset}`);
    if (!res.ok) throw new Error('Failed to fetch assessments');
    return res.json();
  },

  async getAssessment(id: string): Promise<any> {
    const res = await fetch(`${API_BASE}/assessments/${id}`);
    if (!res.ok) throw new Error(`Assessment ${id} not found`);
    return res.json();
  },

  async createAssessment(payload: {
    project_id?: string;
    repository_id?: string;
    title: string;
    patch_diff: string;
    issue_text?: string;
    token_budget?: number;
    config_name?: string;
  }): Promise<any> {
    const res = await fetch(`${API_BASE}/assessments`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error('Failed to create assessment');
    return res.json();
  },

  async executeAssessment(id: string): Promise<any> {
    const res = await fetch(`${API_BASE}/assessments/${id}/execute`, { method: 'POST' });
    if (!res.ok) throw new Error('Failed to trigger execution');
    return res.json();
  },

  async cancelAssessment(id: string): Promise<any> {
    const res = await fetch(`${API_BASE}/assessments/${id}/cancel`, { method: 'POST' });
    if (!res.ok) throw new Error('Failed to cancel assessment');
    return res.json();
  },

  // Execution & Evidence Details
  async getExecutionTrace(assessmentId: string): Promise<ExecutionTrace> {
    const res = await fetch(`${API_BASE}/assessments/${assessmentId}/trace`);
    if (!res.ok) throw new Error('Failed to fetch trace');
    return res.json();
  },

  async getEvidenceItems(assessmentId: string): Promise<EvidenceItem[]> {
    const res = await fetch(`${API_BASE}/assessments/${assessmentId}/evidence`);
    if (!res.ok) throw new Error('Failed to fetch evidence items');
    return res.json();
  },

  async getTokenMetrics(assessmentId: string): Promise<TokenMetrics | null> {
    const res = await fetch(`${API_BASE}/assessments/${assessmentId}/metrics`);
    if (!res.ok) return null;
    return res.json();
  },

  async getJuryOpinions(assessmentId: string): Promise<JuryOpinion[]> {
    const res = await fetch(`${API_BASE}/assessments/${assessmentId}/jury`);
    if (!res.ok) throw new Error('Failed to fetch jury opinions');
    return res.json();
  },

  async getVerdict(assessmentId: string): Promise<VerdictDetail> {
    const res = await fetch(`${API_BASE}/assessments/${assessmentId}/verdict`);
    if (!res.ok) throw new Error('Failed to fetch verdict');
    return res.json();
  },

  // Dashboard & System Monitoring
  async getDashboardSummary(): Promise<DashboardSummary> {
    const res = await fetch(`${API_BASE}/dashboard`);
    if (!res.ok) throw new Error('Failed to fetch dashboard summary');
    return res.json();
  },

  async getSystemHealth(): Promise<SystemHealth> {
    const res = await fetch(`${API_BASE}/system/health`);
    if (!res.ok) throw new Error('Failed to fetch system health');
    return res.json();
  },

  async getSettings(): Promise<SystemSettings> {
    const res = await fetch(`${API_BASE}/settings`);
    if (!res.ok) throw new Error('Failed to fetch settings');
    return res.json();
  },

  async updateSettings(settings: Partial<SystemSettings>): Promise<SystemSettings> {
    const res = await fetch(`${API_BASE}/settings`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(settings),
    });
    if (!res.ok) throw new Error('Failed to update settings');
    return res.json();
  },

  // Evaluation Lab
  async getBenchmarkCohort(): Promise<BenchmarkCohortResponse> {
    const res = await fetch(`${API_BASE}/evaluation/cohort`);
    if (!res.ok) throw new Error('Failed to fetch benchmark cohort');
    return res.json();
  },

  async runEvaluationExperiment(req: {
    config_name: string;
    token_budget: number;
    instance_ids?: string[];
  }): Promise<any> {
    const res = await fetch(`${API_BASE}/evaluation/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    });
    if (!res.ok) throw new Error('Failed to run evaluation experiment');
    return res.json();
  },

  // Real-time SSE Connection Helper
  connectToEventStream(assessmentId: string, onMessage: (event: any) => void, onError?: (err: any) => void): EventSource {
    const eventSource = new EventSource(`${API_BASE}/assessments/${assessmentId}/events`);
    eventSource.onmessage = (msg) => {
      try {
        const data = JSON.parse(msg.data);
        onMessage(data);
      } catch (e) {
        onMessage(msg.data);
      }
    };
    if (onError) eventSource.onerror = onError;
    return eventSource;
  },
};
