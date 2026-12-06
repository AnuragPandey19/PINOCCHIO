import React from 'react';
import {
  FlaskConical,
  ShieldCheck,
  Lock,
  Layers,
  Database,
  CheckCircle2,
  AlertTriangle,
  ExternalLink,
  Coins,
} from 'lucide-react';

export const ResearchBenchmarksView: React.FC = () => {
  const verifiedCohorts = [
    {
      dataset: 'Defects4J (Java)',
      version: 'v1.2.0 / v2.0.0',
      verifiedCount: 45,
      description: 'Historical Defects4J bug fixes across Commons-Lang, Math, Chart, Time, and Closure.',
      status: 'VERIFIED LOCAL REPOSITORY ARCHIVE',
    },
    {
      dataset: 'QuixBugs (Java)',
      version: 'v1.0.0',
      verifiedCount: 10,
      description: 'Algorithmic programs (BucketSort, QuickSort, DepthFirstSearch, LevDistance, etc.).',
      status: 'VERIFIED LOCAL REPOSITORY ARCHIVE',
    },
    {
      dataset: 'QuixBugs (Python)',
      version: 'v1.0.0',
      verifiedCount: 10,
      description: 'Polyglot Python algorithms for cross-ecosystem AST adapter verification.',
      status: 'RESEARCH INVENTORY (SEPARATED)',
    },
    {
      dataset: 'Bugs.jar / Bears / ManyBugs',
      version: 'Multi-Benchmark',
      verifiedCount: 35,
      description: 'External multi-language evaluation benchmarks for Tier-1 static widening comparison.',
      status: 'RESEARCH INVENTORY (SEPARATED)',
    },
  ];

  return (
    <div className="p-8 max-w-7xl mx-auto space-y-8">
      {/* Top Banner */}
      <div className="bg-gradient-to-r from-[#121722] via-[#181F2B] to-[#121722] border border-[#20293A] p-6 rounded-xl flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <h2 className="text-xl font-bold text-white tracking-tight">Research Benchmarks & Provenance</h2>
            <span className="text-[10px] bg-[#F3B95F]/20 text-[#F3B95F] px-2 py-0.5 rounded font-mono font-medium">
              EXPLORATORY PILOT ONLY
            </span>
          </div>
          <p className="text-xs text-[#94A3B8] mt-1 max-w-2xl leading-relaxed">
            PINOCCHIO T8 benchmark evaluation enforces physical oracle isolation, HMAC-SHA256 pseudonymization,
            and strict manifest verification to guarantee zero candidate-patch label leakage.
          </p>
        </div>

        <div className="flex items-center space-x-2 bg-[#181F2B] border border-[#2A364C] px-3.5 py-2 rounded-lg font-mono text-xs text-[#35C98A] shrink-0">
          <ShieldCheck size={16} />
          <span>Oracle Leakage Guard: ACTIVE</span>
        </div>
      </div>

      {/* Security Invariants Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        <div className="bg-[#121722] border border-[#20293A] p-5 rounded-xl space-y-2">
          <div className="flex items-center space-x-2 text-white font-semibold text-xs">
            <Lock size={15} className="text-[#8B7CFF]" />
            <span>Physical Oracle Separation</span>
          </div>
          <p className="text-xs text-[#94A3B8] leading-relaxed">
            The sealed oracle (<code className="text-[#45C7D9] font-mono text-[11px]">t8_sealed_oracle_manifest.json</code>)
            is isolated from runtime execution containers. Zero ground-truth labels are ever exposed to the evidence jury.
          </p>
        </div>

        <div className="bg-[#121722] border border-[#20293A] p-5 rounded-xl space-y-2">
          <div className="flex items-center space-x-2 text-white font-semibold text-xs">
            <Coins size={15} className="text-[#45C7D9]" />
            <span>Factorial Token Budget Accounting</span>
          </div>
          <p className="text-xs text-[#94A3B8] leading-relaxed">
            Strict evidence budgets ($T \in [500, 2000]$ tokens) enforce exact 0-1 Knapsack optimization,
            preventing evidence bloat while preserving mandatory protected regression test chunks.
          </p>
        </div>

        <div className="bg-[#121722] border border-[#20293A] p-5 rounded-xl space-y-2">
          <div className="flex items-center space-x-2 text-white font-semibold text-xs">
            <FlaskConical size={15} className="text-[#35C98A]" />
            <span>Statistical Power Protocol</span>
          </div>
          <p className="text-xs text-[#94A3B8] leading-relaxed">
            Confirmatory comparisons require exact conditional McNemar power analysis with small-cluster finite-sample
            corrections. Scope is strictly governed by Protocol v2.5.
          </p>
        </div>
      </div>

      {/* Cohort Inventory Breakdown */}
      <div className="bg-[#121722] border border-[#20293A] rounded-xl p-6 space-y-5">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-bold text-white uppercase tracking-wider">
            T8 Benchmark Cohort Inventory (100 Records)
          </h3>
          <span className="text-xs text-[#64748B] font-mono">
            55 Verified Local • 45 External Research Inventory
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {verifiedCohorts.map((c) => (
            <div key={c.dataset} className="bg-[#181F2B] border border-[#20293A] p-4 rounded-lg space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-white">{c.dataset}</span>
                <span className="text-[10px] font-mono font-semibold text-[#8B7CFF] bg-[#8B7CFF]/15 px-2 py-0.5 rounded">
                  {c.verifiedCount} Instances
                </span>
              </div>
              <p className="text-xs text-[#94A3B8] leading-relaxed">{c.description}</p>
              <div className="pt-2 border-t border-[#20293A] flex items-center justify-between text-[10px] font-mono">
                <span className="text-[#64748B]">{c.version}</span>
                <span
                  className={
                    c.status.includes('VERIFIED') ? 'text-[#35C98A]' : 'text-[#F3B95F]'
                  }
                >
                  {c.status}
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
