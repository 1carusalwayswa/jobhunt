import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPost, apiPut, apiDelete } from "../api/client";

interface Lesson {
  id: number;
  scope: string;
  rule: string;
  source: string;
  enabled: number;
}

export default function LessonsPanel() {
  const qc = useQueryClient();
  const [newRule, setNewRule] = useState("");
  const [newScope, setNewScope] = useState("apply");

  const { data: lessons = [] } = useQuery<Lesson[]>({
    queryKey: ["lessons"],
    queryFn: () => apiFetch("/lessons"),
  });

  const toggleLesson = useMutation({
    mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) =>
      apiPut(`/lessons/${id}/toggle`, { enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["lessons"] }),
  });

  const addLesson = useMutation({
    mutationFn: (body: { scope: string; rule: string }) =>
      apiPost("/lessons", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["lessons"] });
      setNewRule("");
    },
  });

  const deleteLesson = useMutation({
    mutationFn: (id: number) => apiDelete(`/lessons/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["lessons"] }),
  });

  const sourceLabel = (s: string) =>
    s === "builtin" ? "BUILT-IN" : s === "hr_gate" ? "HR GATE" : "USER";

  return (
    <div className="space-y-3">
      <h3 className="section-label">Generation Rules</h3>

      <div className="space-y-1 max-h-80 overflow-y-auto">
        {lessons.map((l) => (
          <div
            key={l.id}
            className={`flex items-start gap-2 p-2 rounded-sm text-xs transition-colors ${
              l.enabled ? "text-ink-50" : "text-ink-200 opacity-60"
            }`}
          >
            <input
              type="checkbox"
              checked={!!l.enabled}
              onChange={(e) =>
                toggleLesson.mutate({ id: l.id, enabled: e.target.checked })
              }
              className="mt-0.5 rounded-sm accent-cyan-400 shrink-0"
            />
            <div className="flex-1 min-w-0">
              <p className="break-words">{l.rule}</p>
              <span className="text-[9px] font-mono text-ink-200 uppercase tracking-wider">
                {l.scope} · {sourceLabel(l.source)}
              </span>
            </div>
            {l.source !== "builtin" && (
              <button
                onClick={() => deleteLesson.mutate(l.id)}
                className="text-ink-200 hover:text-red-400 shrink-0 transition-colors"
              >
                ✕
              </button>
            )}
          </div>
        ))}
      </div>

      <div className="border-t border-cy-border pt-2 space-y-2">
        <div className="flex gap-2">
          <select
            value={newScope}
            onChange={(e) => setNewScope(e.target.value)}
            className="px-2 py-1 text-xs font-mono bg-transparent border border-cy-border rounded-sm text-ink-100"
          >
            <option value="apply">apply</option>
            <option value="resume">resume</option>
            <option value="cover_letter">cover_letter</option>
          </select>
          <input
            value={newRule}
            onChange={(e) => setNewRule(e.target.value)}
            onKeyDown={(e) =>
              e.key === "Enter" &&
              !addLesson.isPending &&
              newRule.trim() &&
              addLesson.mutate({ scope: newScope, rule: newRule.trim() })
            }
            placeholder="Add a rule..."
            className="input-field flex-1 text-xs"
          />
          <button
            onClick={() =>
              !addLesson.isPending &&
              newRule.trim() &&
              addLesson.mutate({ scope: newScope, rule: newRule.trim() })
            }
            disabled={!newRule.trim() || addLesson.isPending}
            className="btn-ghost text-xs"
          >
            {addLesson.isPending ? "Adding..." : "Add"}
          </button>
        </div>
      </div>
    </div>
  );
}
