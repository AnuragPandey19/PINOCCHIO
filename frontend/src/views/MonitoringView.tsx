import React, { useState, useEffect } from 'react';
import { ShieldCheck, HardDrive, Cpu, Activity, RefreshCw } from 'lucide-react';
import type { SystemHealth } from '../types';
import { api } from '../api/client';

export const MonitoringView: React.FC = () => {
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadHealth();
  }, []);

  const loadHealth = async () => {
    try {
      setLoading(true);
      const h = await api.getSystemHealth();
      setHealth(h);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="p-8 max-w-5xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold text-white tracking-tight">System Health & Telemetry</h2>
          <p className="text-xs text-[#94A3B8] mt-1">
            Real-time backend engine status, database metrics, and resource utilization.
          </p>
        </div>
        <button
          onClick={loadHealth}
          className="px-3.5 py-2 bg-[#181F2B] hover:bg-[#20293A] border border-[#20293A] text-white text-xs font-semibold rounded-lg flex items-center space-x-1.5"
        >
          <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
          <span>Refresh</span>
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        <div className="bg-[#121722] border border-[#20293A] p-5 rounded-xl">
          <div className="flex items-center justify-between text-xs text-[#94A3B8]">
            <span>Engine Version</span>
            <ShieldCheck size={16} className="text-[#35C98A]" />
          </div>
          <div className="text-base font-bold text-white font-mono mt-2 truncate">
            {health?.release_identity?.release_tag || health?.version || 'PINOCCHIO-v8.2'}
          </div>
          <div className="text-[11px] text-[#64748B] mt-1">
            Commit: {health?.release_identity?.git_commit_sha?.slice(0, 7) || 'HEAD'} | Schema: {health?.release_identity?.database_schema_version || '8.2.0'}
          </div>
        </div>

        <div className="bg-[#121722] border border-[#20293A] p-5 rounded-xl">
          <div className="flex items-center justify-between text-xs text-[#94A3B8]">
            <span>Database Storage</span>
            <HardDrive size={16} className="text-[#8B7CFF]" />
          </div>
          <div className="text-base font-bold text-white font-mono mt-2">
            {health?.database.size_bytes ? `${Math.round(health.database.size_bytes / 1024)} KB` : '0 KB'}
          </div>
          <div className="text-[11px] text-[#35C98A] mt-1">SQLite 3 (WAL Mode Active)</div>
        </div>

        <div className="bg-[#121722] border border-[#20293A] p-5 rounded-xl">
          <div className="flex items-center justify-between text-xs text-[#94A3B8]">
            <span>Memory RSS</span>
            <Cpu size={16} className="text-[#45C7D9]" />
          </div>
          <div className="text-base font-bold text-white font-mono mt-2">
            {health?.system_resources.memory_rss_mb || 0} MB
          </div>
          <div className="text-[11px] text-[#64748B] mt-1">
            CPU: {health?.system_resources.cpu_percent || 0}%
          </div>
        </div>
      </div>

      {/* Model Providers */}
      <div className="bg-[#121722] border border-[#20293A] p-6 rounded-xl space-y-4">
        <h3 className="text-xs font-bold text-white uppercase tracking-wider">
          LLM Model Provider Availability
        </h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {Object.entries(health?.llm_providers || {}).map(([provider, available]) => (
            <div key={provider} className="bg-[#181F2B] p-3.5 rounded-lg border border-[#20293A]">
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs font-semibold text-white capitalize">{provider}</span>
                <span
                  className={`w-2 h-2 rounded-full ${available ? 'bg-[#35C98A]' : 'bg-[#64748B]'
                    }`}
                />
              </div>
              <div className="text-[10px] text-[#94A3B8] font-mono mt-2">
                {available ? 'CONFIGURED & READY' : 'NO API KEY DETECTED'}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
