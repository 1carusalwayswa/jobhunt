import { useState, useEffect, useRef, useCallback } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPut } from "../api/client";
import { apiStream } from "../api/sse";
import SkillMatrix from "../components/SkillMatrix";

interface Experience {
  company: string;
  role: string;
  period: string;
  bullets: string[];
  skills_used: string[];
}

interface Narrative {
  career_story: string;
  validated_claims: string[];
  skill_depths: Record<string, string>;
  career_direction: string;
  interview_phase: string;
}

interface ProfileData {
  id: number | null;
  basics: Record<string, string | number>;
  experiences: Experience[];
  education: Array<Record<string, string>>;
  skills: Array<{ name: string; level: string; evidence_refs: number[] }>;
  narrative: Narrative;
  completeness_score: number;
}

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

const STORAGE_KEY = "jobhunt-profile-chat";

function loadMessages(): ChatMessage[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function saveMessages(msgs: ChatMessage[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(msgs));
}

export default function ProfilePage() {
  const qc = useQueryClient();
  const [view, setView] = useState<"chat" | "form">("chat");
  const { data: profile, isLoading } = useQuery<ProfileData | null>({
    queryKey: ["profile"],
    queryFn: () => apiFetch("/profile"),
  });

  // --- Chat State ---
  const [messages, setMessages] = useState<ChatMessage[]>(loadMessages);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const chatEndRef = useRef<HTMLDivElement>(null);
  const hasAutoStarted = useRef(false);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    saveMessages(messages);
  }, [messages]);

  const replaceLastAssistant = (
    msgs: ChatMessage[],
    content: string
  ): ChatMessage[] => {
    const next = [...msgs];
    next[next.length - 1] = { role: "assistant", content };
    return next;
  };

  const runChat = useCallback(
    async (history: ChatMessage[]) => {
      setSending(true);
      setMessages([...history, { role: "assistant", content: "" }]);
      let streamed = "";
      try {
        await apiStream(
          "/profile/chat",
          { messages: history, stream: true },
          {
            onDelta: (t) => {
              streamed += t;
              setMessages((prev) => replaceLastAssistant(prev, streamed));
            },
            onDone: (data) => {
              const d = data as { reply: string };
              setMessages((prev) => replaceLastAssistant(prev, d.reply));
              qc.invalidateQueries({ queryKey: ["profile"] });
            },
            onError: (msg) =>
              setMessages((prev) =>
                replaceLastAssistant(prev, `Error: ${msg}`)
              ),
          }
        );
      } catch {
        setMessages((prev) =>
          replaceLastAssistant(prev, "Error: could not reach LLM.")
        );
      }
      setSending(false);
    },
    [qc]
  );

  const sendChat = useCallback(() => {
    const text = input.trim();
    if (!text || sending) return;
    setInput("");
    runChat([...messages, { role: "user", content: text }]);
  }, [input, messages, sending, runChat]);

  useEffect(() => {
    if (
      !hasAutoStarted.current &&
      !isLoading &&
      view === "chat" &&
      messages.length === 0
    ) {
      const phase = profile?.narrative?.interview_phase ?? "not_started";
      if (phase !== "complete") {
        hasAutoStarted.current = true;
        runChat(messages);
      }
    }
  }, [isLoading, profile, view, messages, runChat]);

  // --- Form State ---
  const [basics, setBasics] = useState<Record<string, string>>({});
  const [experiences, setExperiences] = useState<Experience[]>([]);
  const [skills, setSkills] = useState<
    Array<{ name: string; level: string; evidence_refs: number[] }>
  >([]);

  useEffect(() => {
    if (profile) {
      setBasics(
        Object.fromEntries(
          Object.entries(profile.basics).map(([k, v]) => [k, String(v ?? "")])
        )
      );
      setExperiences(profile.experiences);
      setSkills(profile.skills);
    }
  }, [profile]);

  const save = useMutation({
    mutationFn: (data: Partial<ProfileData>) => apiPut("/profile", data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["profile"] }),
  });

  const fileRef = useRef<HTMLInputElement>(null);
  const [importing, setImporting] = useState(false);

  const handleImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setImporting(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const resp = await fetch("/api/profile/import", {
        method: "POST",
        body: fd,
      });
      if (!resp.ok) throw new Error("Import failed");
      qc.invalidateQueries({ queryKey: ["profile"] });
    } finally {
      setImporting(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const handleSave = () => {
    save.mutate({
      basics,
      experiences,
      education: profile?.education ?? [],
      skills,
    });
  };

  if (isLoading)
    return (
      <div className="text-ink-100 font-mono text-sm">Loading...</div>
    );

  const completeness = profile?.completeness_score ?? 0;
  const phase = profile?.narrative?.interview_phase ?? "not_started";

  const BASICS_FIELDS = [
    { key: "name", label: "Full Name" },
    { key: "email", label: "Email" },
    { key: "location", label: "Location" },
    { key: "work_permit", label: "Work Permit" },
    { key: "years_exp", label: "Years of Experience" },
  ];

  return (
    <div className="flex flex-col h-[calc(100vh-64px)]">
      {/* Top bar */}
      <div className="flex items-center justify-between px-2 py-2 border-b border-cy-border shrink-0">
        <div className="flex items-center gap-4">
          <h1 className="text-lg font-display font-semibold text-ink-50">
            Profile
          </h1>
          <span className="text-xs font-mono text-ink-200">
            Phase: <span className="text-cy">{phase}</span>
          </span>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1 text-xs font-mono text-ink-200">
            <span className="text-cy font-bold">{completeness}</span>/100
            <div className="w-16 h-1 bg-ink-300 rounded-sm overflow-hidden ml-1">
              <div
                className="h-full bg-cy transition-all duration-500"
                style={{ width: `${completeness}%` }}
              />
            </div>
          </div>
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.txt,.doc,.docx"
            className="hidden"
            onChange={handleImport}
          />
          <button
            onClick={() => fileRef.current?.click()}
            disabled={importing}
            className="btn-ghost text-xs"
          >
            {importing ? "Importing..." : "Import CV"}
          </button>
          <button
            onClick={() => setView(view === "chat" ? "form" : "chat")}
            className="btn-ghost text-xs"
          >
            {view === "chat" ? "Form View" : "Chat View"}
          </button>
        </div>
      </div>

      {/* Content */}
      {view === "chat" ? (
        <div className="flex flex-col flex-1 min-h-0">
          {/* Messages */}
          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            {messages.map((m, i) =>
              m.content ? (
                <div
                  key={i}
                  className={`max-w-[70%] rounded-sm px-4 py-3 text-sm whitespace-pre-wrap ${
                    m.role === "user"
                      ? "ml-auto bg-cy text-ink-900 font-medium"
                      : "mr-auto bg-ink-400 text-ink-50"
                  }`}
                >
                  {m.content}
                </div>
              ) : null
            )}
            {sending && (
              <div className="mr-auto bg-ink-400 text-ink-100 text-sm rounded-sm px-4 py-3 max-w-[70%] animate-pulse font-mono">
                Thinking...
              </div>
            )}
            <div ref={chatEndRef} />
          </div>

          {/* Input bar */}
          <div className="shrink-0 border-t border-cy-border p-3 flex gap-2">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && sendChat()}
              placeholder="Tell me about your experience..."
              className="input-field flex-1"
              disabled={sending}
            />
            <button
              onClick={() => sendChat()}
              disabled={sending || !input.trim()}
              className="btn-primary"
            >
              Send
            </button>
            {messages.length > 0 && (
              <button
                onClick={() => {
                  setMessages([]);
                  hasAutoStarted.current = false;
                }}
                className="btn-ghost text-xs text-red-400"
                title="Clear chat history"
              >
                Clear
              </button>
            )}
          </div>
        </div>
      ) : (
        /* Form View */
        <div className="flex-1 overflow-y-auto p-4">
          <div className="max-w-3xl mx-auto space-y-8">
            <div className="flex justify-end">
              <button
                onClick={handleSave}
                disabled={save.isPending}
                className="btn-primary text-xs"
              >
                {save.isPending ? "Saving..." : "Save"}
              </button>
            </div>

            <section className="space-y-3">
              <h2 className="section-label border-b border-cy-border pb-2">
                Basic Info
              </h2>
              <div className="grid grid-cols-2 gap-x-4 gap-y-3">
                {BASICS_FIELDS.slice(0, 4).map((f) => (
                  <div key={f.key}>
                    <label className="block text-[10px] font-mono text-ink-200 mb-1 uppercase tracking-wider">
                      {f.label}
                    </label>
                    <input
                      value={basics[f.key] || ""}
                      onChange={(e) =>
                        setBasics((prev) => ({
                          ...prev,
                          [f.key]: e.target.value,
                        }))
                      }
                      className="input-field"
                    />
                  </div>
                ))}
                <div>
                  <label className="block text-[10px] font-mono text-ink-200 mb-1 uppercase tracking-wider">
                    {BASICS_FIELDS[4].label}
                  </label>
                  <input
                    value={basics[BASICS_FIELDS[4].key] || ""}
                    onChange={(e) =>
                      setBasics((prev) => ({
                        ...prev,
                        [BASICS_FIELDS[4].key]: e.target.value,
                      }))
                    }
                    className="input-field w-1/2"
                  />
                </div>
              </div>
            </section>

            <section className="space-y-3">
              <div className="flex justify-between items-center border-b border-cy-border pb-2">
                <h2 className="section-label">Experience</h2>
                <button
                  onClick={() =>
                    setExperiences((prev) => [
                      ...prev,
                      {
                        company: "",
                        role: "",
                        period: "",
                        bullets: [""],
                        skills_used: [],
                      },
                    ])
                  }
                  className="btn-ghost text-xs py-1"
                >
                  + Add
                </button>
              </div>
              <div className="space-y-3">
                {experiences.map((exp, i) => (
                  <div key={i} className="card p-4 space-y-3">
                    <div className="grid grid-cols-[1fr_1fr_120px] gap-3">
                      <input
                        value={exp.company}
                        onChange={(e) => {
                          const next = [...experiences];
                          next[i] = { ...next[i], company: e.target.value };
                          setExperiences(next);
                        }}
                        placeholder="Company"
                        className="input-field"
                      />
                      <input
                        value={exp.role}
                        onChange={(e) => {
                          const next = [...experiences];
                          next[i] = { ...next[i], role: e.target.value };
                          setExperiences(next);
                        }}
                        placeholder="Role"
                        className="input-field"
                      />
                      <input
                        value={exp.period}
                        onChange={(e) => {
                          const next = [...experiences];
                          next[i] = { ...next[i], period: e.target.value };
                          setExperiences(next);
                        }}
                        placeholder="Period"
                        className="input-field"
                      />
                    </div>
                    <div className="space-y-1.5 pl-3 border-l-2 border-cy-border">
                      {exp.bullets.map((b, j) => (
                        <input
                          key={j}
                          value={b}
                          onChange={(e) => {
                            const next = [...experiences];
                            const bullets = [...next[i].bullets];
                            bullets[j] = e.target.value;
                            next[i] = { ...next[i], bullets };
                            setExperiences(next);
                          }}
                          placeholder="Achievement / responsibility"
                          className="input-field"
                        />
                      ))}
                    </div>
                    <button
                      onClick={() => {
                        const next = [...experiences];
                        next[i] = {
                          ...next[i],
                          bullets: [...next[i].bullets, ""],
                        };
                        setExperiences(next);
                      }}
                      className="text-[11px] text-ink-100 hover:text-cy font-mono transition-colors pl-3"
                    >
                      + add bullet
                    </button>
                  </div>
                ))}
              </div>
            </section>

            <SkillMatrix skills={skills} onChange={setSkills} />
          </div>
        </div>
      )}
    </div>
  );
}
