import { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPut } from "../api/client";
import SkillMatrix from "../components/SkillMatrix";
import LLMChat from "../components/LLMChat";

interface Experience {
  company: string;
  role: string;
  period: string;
  bullets: string[];
  skills_used: string[];
}

interface Profile {
  id: number | null;
  basics: Record<string, string | number>;
  experiences: Experience[];
  education: Array<Record<string, string>>;
  skills: Array<{ name: string; level: string; evidence_refs: number[] }>;
  completeness_score: number;
}

export default function ProfilePage() {
  const qc = useQueryClient();
  const { data: profile, isLoading } = useQuery<Profile | null>({
    queryKey: ["profile"],
    queryFn: () => apiFetch("/profile"),
  });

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
    mutationFn: (data: Partial<Profile>) => apiPut("/profile", data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["profile"] }),
  });

  const handleSave = () => {
    save.mutate({
      basics,
      experiences,
      education: profile?.education ?? [],
      skills,
    });
  };

  if (isLoading) return <div className="text-ink-100 font-mono text-sm">Loading...</div>;

  const BASICS_FIELDS = [
    { key: "name", label: "Full Name" },
    { key: "email", label: "Email" },
    { key: "location", label: "Location" },
    { key: "work_permit", label: "Work Permit" },
    { key: "years_exp", label: "Years of Experience" },
  ];

  const completeness = profile?.completeness_score ?? 0;

  return (
    <div className="grid grid-cols-3 gap-6">
      <div className="col-span-2 space-y-6">
        <div className="flex justify-between items-center">
          <h1 className="text-xl font-display font-bold text-ink-50">Profile</h1>
          <button
            onClick={handleSave}
            disabled={save.isPending}
            className="btn-primary"
          >
            {save.isPending ? "Saving..." : "Save"}
          </button>
        </div>

        <section className="space-y-3">
          <h2 className="section-label">Basic Info</h2>
          <div className="grid grid-cols-2 gap-3">
            {BASICS_FIELDS.map((f) => (
              <div key={f.key}>
                <label className="block text-[11px] font-mono text-ink-200 mb-1 uppercase tracking-wider">
                  {f.label}
                </label>
                <input
                  value={basics[f.key] || ""}
                  onChange={(e) =>
                    setBasics((prev) => ({ ...prev, [f.key]: e.target.value }))
                  }
                  className="input-field"
                />
              </div>
            ))}
          </div>
        </section>

        <section className="space-y-3">
          <div className="flex justify-between items-center">
            <h2 className="section-label">Experience</h2>
            <button
              onClick={() =>
                setExperiences((prev) => [
                  ...prev,
                  { company: "", role: "", period: "", bullets: [""], skills_used: [] },
                ])
              }
              className="btn-ghost text-xs"
            >
              + Add
            </button>
          </div>
          {experiences.map((exp, i) => (
            <div
              key={i}
              className="card p-4 space-y-2"
            >
              <div className="grid grid-cols-3 gap-2">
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
              {exp.bullets.map((b, j) => (
                <div key={j} className="flex gap-2">
                  <span className="text-ink-200 mt-2 font-mono text-xs">•</span>
                  <input
                    value={b}
                    onChange={(e) => {
                      const next = [...experiences];
                      const bullets = [...next[i].bullets];
                      bullets[j] = e.target.value;
                      next[i] = { ...next[i], bullets };
                      setExperiences(next);
                    }}
                    placeholder="Achievement / responsibility"
                    className="input-field flex-1"
                  />
                </div>
              ))}
              <button
                onClick={() => {
                  const next = [...experiences];
                  next[i] = {
                    ...next[i],
                    bullets: [...next[i].bullets, ""],
                  };
                  setExperiences(next);
                }}
                className="text-xs text-ink-100 hover:text-cy font-mono transition-colors"
              >
                + Add bullet
              </button>
            </div>
          ))}
        </section>

        <SkillMatrix skills={skills} onChange={setSkills} />
      </div>

      <div className="space-y-4">
        <div className="card p-4">
          <div className="section-label mb-3">Completeness</div>
          <div className="flex items-end gap-3">
            <span className="text-3xl font-mono font-bold text-cy">
              {completeness}
            </span>
            <span className="text-ink-100 text-sm font-mono mb-1">/ 100</span>
          </div>
          <div className="mt-3 h-1 bg-ink-300 rounded-sm overflow-hidden">
            <div
              className="h-full bg-cy transition-all duration-500"
              style={{ width: `${completeness}%` }}
            />
          </div>
        </div>
        <LLMChat />
      </div>
    </div>
  );
}
