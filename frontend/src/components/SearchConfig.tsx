import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPost, apiPut, apiDelete } from "../api/client";

interface SearchConfigData {
  occupation_field: string;
  municipality_ids: string;
  fetch_limit: number;
}

interface Lane {
  id: number;
  name: string;
  keywords: string;
  threshold: number;
  enabled: number;
}

interface TargetCompany {
  id: number;
  name: string;
  careers_url: string;
  note: string;
  platform: string;
  enabled: number;
}

export default function SearchConfig() {
  return (
    <div className="space-y-8">
      <h2 className="font-display font-bold text-ink-50">Search Config</h2>
      <SearchConfigSection />
      <LanesSection />
      <TargetCompaniesSection />
    </div>
  );
}

function SearchConfigSection() {
  const qc = useQueryClient();
  const { data: config } = useQuery<SearchConfigData>({
    queryKey: ["search-config"],
    queryFn: () => apiFetch("/search-config"),
  });

  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ occupation_field: "", municipality_ids: "", fetch_limit: 100 });

  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => apiPut("/search-config", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["search-config"] });
      setEditing(false);
    },
  });

  if (!config) return null;

  if (!editing) {
    const munis = (() => {
      try { return JSON.parse(config.municipality_ids); } catch { return []; }
    })();
    return (
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="section-label">JobTech API</h3>
          <button onClick={() => {
            setForm({
              occupation_field: config.occupation_field,
              municipality_ids: Array.isArray(munis) ? munis.join(", ") : config.municipality_ids,
              fetch_limit: config.fetch_limit,
            });
            setEditing(true);
          }} className="text-xs text-cy hover:text-cyan-300 font-mono transition-colors">Edit</button>
        </div>
        <div className="card p-3 space-y-1 text-sm">
          <p><span className="text-ink-200 font-mono text-[11px] uppercase tracking-wider">Field</span> <span className="text-ink-50 ml-2 font-mono text-xs">{config.occupation_field}</span></p>
          <p><span className="text-ink-200 font-mono text-[11px] uppercase tracking-wider">Municipalities</span> <span className="text-ink-50 ml-2 font-mono text-xs">{munis.length ? munis.join(", ") : "All"}</span></p>
          <p><span className="text-ink-200 font-mono text-[11px] uppercase tracking-wider">Limit</span> <span className="text-ink-50 ml-2 font-mono text-xs">{config.fetch_limit}</span></p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <h3 className="section-label">JobTech API</h3>
      <div className="card p-3 space-y-3">
        <div>
          <label className="text-[11px] font-mono text-ink-200 uppercase tracking-wider">Occupation Field ID</label>
          <input value={form.occupation_field} onChange={(e) => setForm({ ...form, occupation_field: e.target.value })} className="input-field mt-1" />
        </div>
        <div>
          <label className="text-[11px] font-mono text-ink-200 uppercase tracking-wider">Municipality IDs (comma-sep)</label>
          <input value={form.municipality_ids} onChange={(e) => setForm({ ...form, municipality_ids: e.target.value })} className="input-field mt-1" />
        </div>
        <div>
          <label className="text-[11px] font-mono text-ink-200 uppercase tracking-wider">Fetch Limit per Query</label>
          <input type="number" value={form.fetch_limit} onChange={(e) => setForm({ ...form, fetch_limit: Number(e.target.value) })} className="input-field mt-1" />
        </div>
        <div className="flex gap-2">
          <button onClick={() => save.mutate({
            occupation_field: form.occupation_field,
            municipality_ids: form.municipality_ids.split(",").map((s) => s.trim()).filter(Boolean),
            fetch_limit: form.fetch_limit,
          })} className="btn-primary text-xs">Save</button>
          <button onClick={() => setEditing(false)} className="btn-ghost text-xs">Cancel</button>
        </div>
      </div>
    </div>
  );
}

function LanesSection() {
  const qc = useQueryClient();
  const { data: lanes = [] } = useQuery<Lane[]>({
    queryKey: ["search-lanes"],
    queryFn: () => apiFetch("/search-lanes"),
  });

  const [showAdd, setShowAdd] = useState(false);
  const [newLane, setNewLane] = useState({ name: "", keywords: "", threshold: 65 });

  const create = useMutation({
    mutationFn: (body: Record<string, unknown>) => apiPost("/search-lanes", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["search-lanes"] });
      setShowAdd(false);
      setNewLane({ name: "", keywords: "", threshold: 65 });
    },
  });

  const suggest = useMutation({
    mutationFn: () => apiPost<Array<{ name: string; keywords: string[]; threshold: number }>>("/search-lanes/suggest", {}),
    onSuccess: async (suggested) => {
      for (const lane of suggested) {
        await apiPost("/search-lanes", lane);
      }
      qc.invalidateQueries({ queryKey: ["search-lanes"] });
    },
  });

  const toggle = useMutation({
    mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) =>
      apiPut(`/search-lanes/${id}`, { enabled: enabled ? 1 : 0 }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["search-lanes"] }),
  });

  const remove = useMutation({
    mutationFn: (id: number) => apiDelete(`/search-lanes/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["search-lanes"] }),
  });

  const parseKeywords = (kw: string): string[] => {
    try { return JSON.parse(kw); } catch { return []; }
  };

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <h3 className="section-label">Search Lanes</h3>
        <div className="flex gap-2">
          <button
            onClick={() => suggest.mutate()}
            disabled={suggest.isPending}
            className="text-xs text-emerald-400 hover:text-emerald-300 font-mono transition-colors"
          >
            {suggest.isPending ? "Generating..." : "⚡ Auto"}
          </button>
          <button onClick={() => setShowAdd(!showAdd)} className="text-xs text-cy hover:text-cyan-300 font-mono transition-colors">+ Add</button>
        </div>
      </div>
      {suggest.isError && (
        <p className="text-xs text-red-400 font-mono">Failed to generate lanes. Make sure your profile has skills.</p>
      )}

      {showAdd && (
        <div className="card p-3 space-y-3">
          <input placeholder="Lane name" value={newLane.name} onChange={(e) => setNewLane({ ...newLane, name: e.target.value })} className="input-field" />
          <input placeholder="Keywords (comma-sep)" value={newLane.keywords} onChange={(e) => setNewLane({ ...newLane, keywords: e.target.value })} className="input-field" />
          <input type="number" placeholder="Threshold" value={newLane.threshold} onChange={(e) => setNewLane({ ...newLane, threshold: Number(e.target.value) })} className="input-field" />
          <div className="flex gap-2">
            <button onClick={() => create.mutate({
              name: newLane.name,
              keywords: newLane.keywords.split(",").map((s) => s.trim()).filter(Boolean),
              threshold: newLane.threshold,
            })} disabled={!newLane.name || !newLane.keywords} className="btn-primary text-xs">Create</button>
            <button onClick={() => setShowAdd(false)} className="btn-ghost text-xs">Cancel</button>
          </div>
        </div>
      )}

      <div className="space-y-1">
        {lanes.map((lane) => (
          <div key={lane.id} className="flex items-center gap-3 py-2 px-3 card hover:border-cy-active transition-colors">
            <input
              type="checkbox"
              checked={!!lane.enabled}
              onChange={(e) => toggle.mutate({ id: lane.id, enabled: e.target.checked })}
              className="rounded-sm accent-cyan-400"
            />
            <div className="flex-1 min-w-0">
              <span className="text-sm text-ink-50 font-medium">{lane.name}</span>
              <div className="flex flex-wrap gap-1 mt-1">
                {parseKeywords(lane.keywords).map((kw) => (
                  <span key={kw} className="px-1.5 py-0.5 border border-cy-border text-ink-100 text-[10px] font-mono rounded-sm">{kw}</span>
                ))}
              </div>
            </div>
            <span className="text-[10px] font-mono text-ink-200">{lane.threshold}</span>
            <button onClick={() => remove.mutate(lane.id)} className="text-red-400 hover:text-red-300 text-sm transition-colors">x</button>
          </div>
        ))}
        {lanes.length === 0 && <p className="text-xs text-ink-200 font-mono py-2">No lanes configured</p>}
      </div>
    </div>
  );
}

function TargetCompaniesSection() {
  const qc = useQueryClient();
  const { data: companies = [] } = useQuery<TargetCompany[]>({
    queryKey: ["target-companies"],
    queryFn: () => apiFetch("/target-companies"),
  });

  const [showAdd, setShowAdd] = useState(false);
  const [newCo, setNewCo] = useState({ name: "", careers_url: "", note: "" });

  const create = useMutation({
    mutationFn: (body: Record<string, unknown>) => apiPost("/target-companies", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["target-companies"] });
      setShowAdd(false);
      setNewCo({ name: "", careers_url: "", note: "" });
    },
  });

  const toggle = useMutation({
    mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) =>
      apiPut(`/target-companies/${id}`, { enabled: enabled ? 1 : 0 }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["target-companies"] }),
  });

  const remove = useMutation({
    mutationFn: (id: number) => apiDelete(`/target-companies/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["target-companies"] }),
  });

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <h3 className="section-label">Target Companies</h3>
        <button onClick={() => setShowAdd(!showAdd)} className="text-xs text-cy hover:text-cyan-300 font-mono transition-colors">+ Add</button>
      </div>

      {showAdd && (
        <div className="card p-3 space-y-3">
          <input placeholder="Company name" value={newCo.name} onChange={(e) => setNewCo({ ...newCo, name: e.target.value })} className="input-field" />
          <input placeholder="Careers page URL" value={newCo.careers_url} onChange={(e) => setNewCo({ ...newCo, careers_url: e.target.value })} className="input-field" />
          <input placeholder="Note (e.g. platform hint)" value={newCo.note} onChange={(e) => setNewCo({ ...newCo, note: e.target.value })} className="input-field" />
          <div className="flex gap-2">
            <button onClick={() => create.mutate(newCo)} disabled={!newCo.name || !newCo.careers_url} className="btn-primary text-xs">Create</button>
            <button onClick={() => setShowAdd(false)} className="btn-ghost text-xs">Cancel</button>
          </div>
        </div>
      )}

      <div className="space-y-1">
        {companies.map((co) => (
          <div key={co.id} className="flex items-center gap-3 py-2 px-3 card hover:border-cy-active transition-colors">
            <input
              type="checkbox"
              checked={!!co.enabled}
              onChange={(e) => toggle.mutate({ id: co.id, enabled: e.target.checked })}
              className="rounded-sm accent-cyan-400"
            />
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2">
                <span className="text-sm text-ink-50 font-medium">{co.name}</span>
                {co.platform && (
                  <span className="text-[10px] font-mono text-ink-200 uppercase tracking-wider">{co.platform}</span>
                )}
              </div>
              <p className="text-xs text-ink-200 font-mono truncate">{co.careers_url}</p>
            </div>
            <button onClick={() => remove.mutate(co.id)} className="text-red-400 hover:text-red-300 text-sm transition-colors">x</button>
          </div>
        ))}
        {companies.length === 0 && <p className="text-xs text-ink-200 font-mono py-2">No target companies</p>}
      </div>
    </div>
  );
}
