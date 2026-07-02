import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPut, apiPost } from "../api/client";

interface Settings {
  llm: {
    provider: string;
    api_key: string | null;
    claude_url: string | null;
    ollama_url: string | null;
    models: { scoring: string | null; generation: string | null };
  };
  scanner: { auto_scan: boolean; interval_hours: number };
}

const PROVIDERS = [
  { id: "claude", name: "Claude", needsKey: true },
  { id: "openai", name: "OpenAI", needsKey: true },
  { id: "ollama", name: "Ollama", needsKey: false },
];

export default function SettingsPage() {
  const qc = useQueryClient();
  const { data: settings, isLoading } = useQuery<Settings>({
    queryKey: ["settings"],
    queryFn: () => apiFetch("/settings"),
  });

  const [provider, setProvider] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [claudeUrl, setClaudeUrl] = useState("");
  const [ollamaUrl, setOllamaUrl] = useState("");
  const [testResult, setTestResult] = useState<{ connected: boolean; error?: string } | null>(null);

  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => apiPut("/settings", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["settings"] }),
  });

  if (isLoading || !settings) return <div className="text-ink-100 font-mono text-sm">Loading...</div>;

  const activeProvider = provider || settings.llm.provider;
  const providerConfig = PROVIDERS.find((p) => p.id === activeProvider);

  return (
    <div className="max-w-2xl space-y-8">
      <h1 className="text-xl font-display font-bold text-ink-50">Settings</h1>

      <section className="space-y-4">
        <h2 className="section-label">LLM Provider</h2>
        <div className="grid grid-cols-3 gap-3">
          {PROVIDERS.map((p) => (
            <button
              key={p.id}
              onClick={() => setProvider(p.id)}
              className={`card p-4 text-center font-display font-semibold transition-all duration-150 ${
                activeProvider === p.id
                  ? "border-cy-active bg-cy-dim text-cy"
                  : "text-ink-100 hover:border-cy-active hover:text-ink-50"
              }`}
            >
              {p.name}
            </button>
          ))}
        </div>

        {providerConfig?.needsKey && (
          <div>
            <label className="block text-[11px] font-mono text-ink-200 mb-1 uppercase tracking-wider">API Key</label>
            <input
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={settings.llm.api_key || "Enter API key"}
              className="input-field"
            />
          </div>
        )}

        {activeProvider === "claude" && (
          <div>
            <label className="block text-[11px] font-mono text-ink-200 mb-1 uppercase tracking-wider">
              Claude API URL
            </label>
            <input
              type="text"
              value={claudeUrl}
              onChange={(e) => setClaudeUrl(e.target.value)}
              placeholder={settings.llm.claude_url || "Default (api.anthropic.com)"}
              className="input-field"
            />
            <p className="text-[11px] text-ink-200 mt-1 font-mono">
              Optional. For the local proxy (Claude Max, no API key): http://localhost:8900 with API key "proxy"
            </p>
          </div>
        )}

        {activeProvider === "ollama" && (
          <div>
            <label className="block text-[11px] font-mono text-ink-200 mb-1 uppercase tracking-wider">
              Ollama URL
            </label>
            <input
              type="text"
              value={ollamaUrl}
              onChange={(e) => setOllamaUrl(e.target.value)}
              placeholder={settings.llm.ollama_url || "http://localhost:11434"}
              className="input-field"
            />
          </div>
        )}

        <div className="flex gap-3 items-center">
          <button
            onClick={() => {
              save.mutate({
                llm: {
                  provider: activeProvider,
                  ...(apiKey ? { api_key: apiKey } : {}),
                  ...(claudeUrl.trim() ? { claude_url: claudeUrl.trim() } : {}),
                  ...(ollamaUrl.trim() ? { ollama_url: ollamaUrl.trim() } : {}),
                },
              });
            }}
            className="btn-primary"
          >
            Save
          </button>
          <button
            onClick={async () => {
              setTestResult(null);
              try {
                const res = await apiPost<{ connected: boolean; error?: string }>(
                  "/settings/test-connection",
                  {}
                );
                setTestResult(res);
              } catch (e) {
                setTestResult({ connected: false, error: (e as Error).message });
              }
            }}
            className="btn-ghost"
          >
            Test Connection
          </button>
          {testResult !== null && (
            <span
              className={`text-sm font-mono font-medium ${
                testResult.connected ? "text-emerald-400" : "text-red-400"
              }`}
            >
              {testResult.connected ? "Connected" : testResult.error || "Failed"}
            </span>
          )}
        </div>
      </section>
    </div>
  );
}
