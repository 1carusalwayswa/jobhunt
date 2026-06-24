import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPost, apiPut, apiDelete } from "../api/client";

interface Rule {
  id: number;
  type: string;
  name: string;
  description: string;
  enabled: number;
  config: string;
  is_builtin: number;
}

export default function ScoringRules() {
  const qc = useQueryClient();
  const { data: rules = [] } = useQuery<Rule[]>({
    queryKey: ["scoring-rules"],
    queryFn: () => apiFetch("/scoring-rules"),
  });

  const [showAdd, setShowAdd] = useState(false);
  const [newRule, setNewRule] = useState({ type: "gate", name: "", description: "", field: "", op: "contains", value: "" });

  const toggle = useMutation({
    mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) =>
      apiPut(`/scoring-rules/${id}/toggle`, { enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["scoring-rules"] }),
  });

  const deleteRule = useMutation({
    mutationFn: (id: number) => apiDelete(`/scoring-rules/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["scoring-rules"] }),
  });

  const addRule = useMutation({
    mutationFn: () =>
      apiPost("/scoring-rules", {
        type: newRule.type,
        name: newRule.name,
        description: newRule.description,
        config: JSON.stringify({ field: newRule.field, op: newRule.op, value: newRule.value }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["scoring-rules"] });
      setShowAdd(false);
      setNewRule({ type: "gate", name: "", description: "", field: "", op: "contains", value: "" });
    },
  });

  const gateRules = rules.filter((r) => r.type === "gate");
  const capTierRules = rules.filter((r) => r.type !== "gate");

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-bold">Scoring Rules</h2>
        <button
          onClick={() => setShowAdd(!showAdd)}
          className="text-sm px-3 py-1 bg-blue-600 text-white rounded hover:bg-blue-500"
        >
          + Add Rule
        </button>
      </div>

      {showAdd && (
        <div className="p-4 bg-slate-800 rounded-lg space-y-3 border border-slate-700">
          <div className="grid grid-cols-2 gap-3">
            <select
              value={newRule.type}
              onChange={(e) => setNewRule({ ...newRule, type: e.target.value })}
              className="px-3 py-2 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200"
            >
              <option value="gate">Gate</option>
              <option value="cap">Cap</option>
              <option value="tier">Tier</option>
            </select>
            <input
              placeholder="Rule name"
              value={newRule.name}
              onChange={(e) => setNewRule({ ...newRule, name: e.target.value })}
              className="px-3 py-2 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200"
            />
          </div>
          <input
            placeholder="Description"
            value={newRule.description}
            onChange={(e) => setNewRule({ ...newRule, description: e.target.value })}
            className="w-full px-3 py-2 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200"
          />
          {newRule.type === "gate" && (
            <div className="grid grid-cols-3 gap-3">
              <select
                value={newRule.field}
                onChange={(e) => setNewRule({ ...newRule, field: e.target.value })}
                className="px-3 py-2 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200"
              >
                <option value="">Field...</option>
                <option value="jd_text">JD Text</option>
                <option value="company">Company</option>
                <option value="title">Title</option>
                <option value="location">Location</option>
              </select>
              <select
                value={newRule.op}
                onChange={(e) => setNewRule({ ...newRule, op: e.target.value })}
                className="px-3 py-2 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200"
              >
                <option value="contains">Contains</option>
                <option value="not_contains">Not Contains</option>
                <option value="equals">Equals</option>
                <option value="is_swedish">Is Swedish</option>
              </select>
              <input
                placeholder="Value"
                value={newRule.value}
                onChange={(e) => setNewRule({ ...newRule, value: e.target.value })}
                className="px-3 py-2 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200"
              />
            </div>
          )}
          <button
            onClick={() => addRule.mutate()}
            disabled={!newRule.name}
            className="px-4 py-2 bg-green-600 text-white rounded text-sm font-medium hover:bg-green-500 disabled:opacity-50"
          >
            Create Rule
          </button>
        </div>
      )}

      <div>
        <h3 className="text-sm font-semibold text-slate-400 mb-2 uppercase tracking-wide">Gate Rules</h3>
        <div className="space-y-1">
          {gateRules.map((rule) => (
            <div key={rule.id} className="flex items-center gap-3 py-2 px-3 bg-slate-800/50 rounded">
              <input
                type="checkbox"
                checked={!!rule.enabled}
                onChange={(e) => toggle.mutate({ id: rule.id, enabled: e.target.checked })}
                className="rounded"
              />
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-sm text-slate-200 font-medium">{rule.name}</span>
                  {rule.is_builtin ? (
                    <span className="text-[10px] px-1.5 py-0.5 bg-slate-700 text-slate-400 rounded">builtin</span>
                  ) : (
                    <span className="text-[10px] px-1.5 py-0.5 bg-blue-900/30 text-blue-400 rounded">custom</span>
                  )}
                </div>
                <p className="text-xs text-slate-500 truncate">{rule.description}</p>
              </div>
              {!rule.is_builtin && (
                <button
                  onClick={() => deleteRule.mutate(rule.id)}
                  className="text-red-400 hover:text-red-300 text-sm"
                >
                  ✕
                </button>
              )}
            </div>
          ))}
        </div>
      </div>

      <div>
        <h3 className="text-sm font-semibold text-slate-400 mb-2 uppercase tracking-wide">Cap / Tier Rules</h3>
        <div className="space-y-1">
          {capTierRules.map((rule) => (
            <div key={rule.id} className="flex items-center gap-3 py-2 px-3 bg-slate-800/50 rounded">
              <input
                type="checkbox"
                checked={!!rule.enabled}
                onChange={(e) => toggle.mutate({ id: rule.id, enabled: e.target.checked })}
                className="rounded"
              />
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-sm text-slate-200 font-medium">{rule.name}</span>
                  <span className={`text-[10px] px-1.5 py-0.5 rounded ${
                    rule.type === "cap" ? "bg-orange-900/30 text-orange-400" : "bg-purple-900/30 text-purple-400"
                  }`}>
                    {rule.type}
                  </span>
                </div>
                <p className="text-xs text-slate-500 truncate">{rule.description}</p>
              </div>
              {!rule.is_builtin && (
                <button
                  onClick={() => deleteRule.mutate(rule.id)}
                  className="text-red-400 hover:text-red-300 text-sm"
                >
                  ✕
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
