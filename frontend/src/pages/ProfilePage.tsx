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

  if (isLoading) return <div className="text-slate-400">Loading...</div>;

  const BASICS_FIELDS = [
    { key: "name", label: "Full Name" },
    { key: "email", label: "Email" },
    { key: "location", label: "Location" },
    { key: "work_permit", label: "Work Permit" },
    { key: "years_exp", label: "Years of Experience" },
  ];

  return (
    <div className="grid grid-cols-3 gap-6">
      <div className="col-span-2 space-y-6">
        <div className="flex justify-between items-center">
          <h1 className="text-xl font-bold">Profile</h1>
          <button
            onClick={handleSave}
            disabled={save.isPending}
            className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-500 disabled:opacity-50"
          >
            {save.isPending ? "Saving..." : "Save"}
          </button>
        </div>

        {/* Basics */}
        <section className="space-y-3">
          <h2 className="font-semibold text-blue-400">Basic Info</h2>
          <div className="grid grid-cols-2 gap-3">
            {BASICS_FIELDS.map((f) => (
              <div key={f.key}>
                <label className="block text-xs text-slate-400 mb-1">
                  {f.label}
                </label>
                <input
                  value={basics[f.key] || ""}
                  onChange={(e) =>
                    setBasics((prev) => ({ ...prev, [f.key]: e.target.value }))
                  }
                  className="w-full px-3 py-2 bg-slate-800 border border-slate-600 rounded-lg text-sm text-slate-200 focus:border-blue-500 focus:outline-none"
                />
              </div>
            ))}
          </div>
        </section>

        {/* Experiences */}
        <section className="space-y-3">
          <div className="flex justify-between items-center">
            <h2 className="font-semibold text-blue-400">Experience</h2>
            <button
              onClick={() =>
                setExperiences((prev) => [
                  ...prev,
                  { company: "", role: "", period: "", bullets: [""], skills_used: [] },
                ])
              }
              className="text-sm px-3 py-1 border border-slate-600 rounded-lg text-slate-300 hover:border-slate-500"
            >
              + Add
            </button>
          </div>
          {experiences.map((exp, i) => (
            <div
              key={i}
              className="bg-slate-800 border border-slate-700 rounded-lg p-4 space-y-2"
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
                  className="px-3 py-2 bg-slate-900 border border-slate-600 rounded-lg text-sm text-slate-200 focus:border-blue-500 focus:outline-none"
                />
                <input
                  value={exp.role}
                  onChange={(e) => {
                    const next = [...experiences];
                    next[i] = { ...next[i], role: e.target.value };
                    setExperiences(next);
                  }}
                  placeholder="Role"
                  className="px-3 py-2 bg-slate-900 border border-slate-600 rounded-lg text-sm text-slate-200 focus:border-blue-500 focus:outline-none"
                />
                <input
                  value={exp.period}
                  onChange={(e) => {
                    const next = [...experiences];
                    next[i] = { ...next[i], period: e.target.value };
                    setExperiences(next);
                  }}
                  placeholder="Period"
                  className="px-3 py-2 bg-slate-900 border border-slate-600 rounded-lg text-sm text-slate-200 focus:border-blue-500 focus:outline-none"
                />
              </div>
              {exp.bullets.map((b, j) => (
                <div key={j} className="flex gap-2">
                  <span className="text-slate-500 mt-2">•</span>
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
                    className="flex-1 px-3 py-2 bg-slate-900 border border-slate-600 rounded-lg text-sm text-slate-200 focus:border-blue-500 focus:outline-none"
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
                className="text-xs text-slate-400 hover:text-slate-300"
              >
                + Add bullet
              </button>
            </div>
          ))}
        </section>

        {/* Skills */}
        <SkillMatrix skills={skills} onChange={setSkills} />
      </div>

      {/* Sidebar: LLM Chat */}
      <div className="space-y-4">
        <div className="bg-slate-800 border border-slate-700 rounded-lg p-3 text-sm">
          <span className="text-slate-400">Completeness: </span>
          <span className="font-bold text-blue-400">
            {profile?.completeness_score ?? 0}%
          </span>
        </div>
        <LLMChat />
      </div>
    </div>
  );
}
