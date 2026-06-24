interface Skill {
  name: string;
  level: string;
  evidence_refs: number[];
}

const LEVELS = ["familiar", "working_knowledge", "experienced"];
const LEVEL_STYLES: Record<string, { active: string; label: string }> = {
  familiar: { active: "border-ink-100 text-ink-100", label: "familiar" },
  working_knowledge: { active: "border-amber-500 text-amber-400", label: "working" },
  experienced: { active: "border-emerald-500 text-emerald-400", label: "experienced" },
};

interface Props {
  skills: Skill[];
  onChange: (skills: Skill[]) => void;
}

export default function SkillMatrix({ skills, onChange }: Props) {
  const updateSkill = (idx: number, field: keyof Skill, value: string) => {
    const next = [...skills];
    next[idx] = { ...next[idx], [field]: value };
    onChange(next);
  };

  const addSkill = () => {
    onChange([...skills, { name: "", level: "familiar", evidence_refs: [] }]);
  };

  const removeSkill = (idx: number) => {
    onChange(skills.filter((_, i) => i !== idx));
  };

  return (
    <div className="space-y-3">
      <div className="flex justify-between items-center">
        <h3 className="section-label">Skills</h3>
        <button onClick={addSkill} className="btn-ghost text-xs">
          + Add Skill
        </button>
      </div>
      {skills.map((skill, i) => (
        <div key={i} className="flex gap-3 items-center">
          <input
            value={skill.name}
            onChange={(e) => updateSkill(i, "name", e.target.value)}
            placeholder="Skill name"
            className="input-field flex-1"
          />
          <div className="flex gap-1">
            {LEVELS.map((level) => {
              const s = LEVEL_STYLES[level];
              return (
                <button
                  key={level}
                  onClick={() => updateSkill(i, "level", level)}
                  className={`px-2 py-1 rounded-sm text-[11px] font-mono font-medium border transition-colors duration-150 ${
                    skill.level === level
                      ? s.active
                      : "border-transparent text-ink-200 hover:text-ink-100"
                  }`}
                >
                  {s.label}
                </button>
              );
            })}
          </div>
          <button
            onClick={() => removeSkill(i)}
            className="text-ink-200 hover:text-red-400 text-sm transition-colors"
          >
            ✕
          </button>
        </div>
      ))}
      {skills.length === 0 && (
        <p className="text-ink-200 text-sm font-mono">No skills added yet.</p>
      )}
    </div>
  );
}
