import React, { useState, useEffect } from 'react';
import { Settings, Save, Check } from 'lucide-react';
import type { SystemSettings } from '../types';
import { api } from '../api/client';

export const SettingsView: React.FC = () => {
  const [settings, setSettings] = useState<SystemSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    loadSettings();
  }, []);

  const loadSettings = async () => {
    try {
      const s = await api.getSettings();
      setSettings(s);
    } catch (e) {
      console.error(e);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;

    try {
      setSaving(true);
      await api.updateSettings(settings);
      setSaved(true);
      setTimeout(() => setSaved(false), 2500);
    } catch (e: any) {
      alert(e.message || 'Failed to save settings');
    } finally {
      setSaving(false);
    }
  };

  if (!settings) return null;

  return (
    <div className="p-8 max-w-3xl mx-auto space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white tracking-tight">System Settings</h2>
        <p className="text-xs text-[#94A3B8] mt-1">
          Configure default evidence token budgets, optimization algorithms, and decision thresholds.
        </p>
      </div>

      <form onSubmit={handleSave} className="bg-[#121722] border border-[#20293A] rounded-xl p-6 space-y-5">
        <div>
          <label className="block text-xs font-medium text-[#94A3B8] mb-1">
            Default Token Budget
          </label>
          <input
            type="number"
            value={settings.default_token_budget}
            onChange={(e) =>
              setSettings({ ...settings, default_token_budget: Number(e.target.value) })
            }
            className="w-full bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg px-3 py-2 focus:outline-none focus:border-[#8B7CFF]"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-[#94A3B8] mb-1">
            Default Optimizer Configuration
          </label>
          <select
            value={settings.default_optimizer_config}
            onChange={(e) =>
              setSettings({ ...settings, default_optimizer_config: e.target.value })
            }
            className="w-full bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg px-3 py-2 focus:outline-none focus:border-[#8B7CFF]"
          >
            <option value="config_c">Configuration C (Lossless Knapsack Baseline)</option>
            <option value="config_d">Configuration D (Syntax-Aware Experimental)</option>
          </select>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-[#94A3B8] mb-1">
              Accept Threshold (tau_high)
            </label>
            <input
              type="number"
              step="0.05"
              min="0.5"
              max="1.0"
              value={settings.decision_threshold_accept}
              onChange={(e) =>
                setSettings({ ...settings, decision_threshold_accept: Number(e.target.value) })
              }
              className="w-full bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg px-3 py-2 focus:outline-none focus:border-[#8B7CFF]"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-[#94A3B8] mb-1">
              Reject Threshold (tau_low)
            </label>
            <input
              type="number"
              step="0.05"
              min="0.0"
              max="0.5"
              value={settings.decision_threshold_reject}
              onChange={(e) =>
                setSettings({ ...settings, decision_threshold_reject: Number(e.target.value) })
              }
              className="w-full bg-[#181F2B] border border-[#20293A] text-white text-xs rounded-lg px-3 py-2 focus:outline-none focus:border-[#8B7CFF]"
            />
          </div>
        </div>

        <div className="pt-4 border-t border-[#20293A] flex items-center justify-between">
          {saved ? (
            <span className="text-xs text-[#35C98A] flex items-center space-x-1">
              <Check size={14} />
              <span>Settings saved successfully</span>
            </span>
          ) : (
            <div />
          )}
          <button
            type="submit"
            disabled={saving}
            className="px-4 py-2 bg-[#8B7CFF] hover:bg-[#7866FF] text-white text-xs font-semibold rounded-lg flex items-center space-x-1.5 shadow"
          >
            <Save size={14} />
            <span>{saving ? 'Saving...' : 'Save Settings'}</span>
          </button>
        </div>
      </form>
    </div>
  );
};
