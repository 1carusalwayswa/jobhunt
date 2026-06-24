interface Skill {
  name: string;
  level: string;
  evidence_refs: number[];
}

const LEVELS = ["familiar", "working_knowledge", "experienced"];
const LEVEL_COLORS: Record<string, string> = {
  familiar: "bg-slate-600",
  working_knowledge: "bg-amber-600",
  experienced: "bg-green-600",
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
        <h3 className="font-semibold text-blue-400">Skills</h3>
        <button
          onClick={addSkill}
          className="text-sm px-3 py-1 border border-slate-600 rounded-lg text-slate-300 hover:border-slate-500"
        >
          + Add Skill
        </button>
      </div>
      {skills.map((skill, i) => (
        <div key={i} className="flex gap-3 items-center">
          <input
            value={skill.name}
            onChange={(e) => updateSkill(i, "name", e.target.value)}
            placeholder="Skill name"
            className="flex-1 px-3 py-2 bg-slate-800 border border-slate-600 rounded-lg text-sm text-slate-200 focus:border-blue-500 focus:outline-none"
          />
          <div className="flex gap-1">
            {LEVELS.map((level) => (
              <button
                key={level}
                onClick={() => updateSkill(i, "level", level)}
                className={`px-2 py-1 rounded text-xs font-medium ${
                  skill.level === level
                    ? `${LEVEL_COLORS[level]} text-white`
                    : "bg-slate-700 text-slate-400"
                }`}
              >
                {level.replace("_", " ")}
              </button>
            ))}
          </div>
          <button
            onClick={() => removeSkill(i)}
            className="text-slate-500 hover:text-red-400 text-sm"
          >
            ✕
          </button>
        </div>
      ))}
      {skills.length === 0 && (
        <p className="text-slate-500 text-sm">No skills added yet.</p>
      )}
    </div>
  );
}
