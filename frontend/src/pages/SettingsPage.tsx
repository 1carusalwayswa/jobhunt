import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPut, apiPost } from "../api/client";

interface Settings {
  llm: {
    provider: string;
    api_key: string | null;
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
  const [testResult, setTestResult] = useState<boolean | null>(null);

  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => apiPut("/settings", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["settings"] }),
  });

  if (isLoading || !settings) return <div className="text-slate-400">Loading...</div>;

  const activeProvider = provider || settings.llm.provider;
  const providerConfig = PROVIDERS.find((p) => p.id === activeProvider);

  return (
    <div className="max-w-2xl space-y-8">
      <h1 className="text-xl font-bold">Settings</h1>

      <section className="space-y-4">
        <h2 className="text-lg font-semibold text-blue-400">LLM Provider</h2>
        <div className="grid grid-cols-3 gap-3">
          {PROVIDERS.map((p) => (
            <button
              key={p.id}
              onClick={() => setProvider(p.id)}
              className={`p-4 rounded-lg border text-center font-semibold ${
                activeProvider === p.id
                  ? "border-blue-500 bg-blue-500/10 text-blue-400"
                  : "border-slate-600 text-slate-400 hover:border-slate-500"
              }`}
            >
              {p.name}
            </button>
          ))}
        </div>

        {providerConfig?.needsKey && (
          <div>
            <label className="block text-sm text-slate-400 mb-1">API Key</label>
            <input
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={settings.llm.api_key || "Enter API key"}
              className="w-full px-3 py-2 bg-slate-800 border border-slate-600 rounded-lg text-slate-200 focus:border-blue-500 focus:outline-none"
            />
          </div>
        )}

        <div className="flex gap-3">
          <button
            onClick={() => {
              save.mutate({
                llm: {
                  provider: activeProvider,
                  ...(apiKey ? { api_key: apiKey } : {}),
                },
              });
            }}
            className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-500"
          >
            Save
          </button>
          <button
            onClick={async () => {
              setTestResult(null);
              const res = await apiPost<{ connected: boolean }>(
                "/settings/test-connection",
                {}
              );
              setTestResult(res.connected);
            }}
            className="px-4 py-2 border border-slate-600 text-slate-300 rounded-lg text-sm font-medium hover:border-slate-500"
          >
            Test Connection
          </button>
          {testResult !== null && (
            <span
              className={`self-center text-sm font-medium ${
                testResult ? "text-green-400" : "text-red-400"
              }`}
            >
              {testResult ? "Connected" : "Failed"}
            </span>
          )}
        </div>
      </section>
    </div>
  );
}
