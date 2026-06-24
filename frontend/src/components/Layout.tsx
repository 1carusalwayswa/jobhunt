import { NavLink, Outlet } from "react-router-dom";

const tabs = [
  { to: "/", label: "PROFILE" },
  { to: "/scanner", label: "SCANNER" },
  { to: "/apply", label: "APPLY" },
  { to: "/settings", label: "SETTINGS" },
];

export default function Layout() {
  return (
    <div className="min-h-screen flex flex-col">
      <nav className="border-b border-cy-border px-6 bg-ink-500/50 backdrop-blur-sm sticky top-0 z-50">
        <div className="max-w-7xl mx-auto flex items-center">
          <span className="py-3 pr-10 font-display font-bold text-cy text-base tracking-wide">
            JOB<span className="text-ink-50">HUNT</span>
          </span>
          <div className="flex">
            {tabs.map((t) => (
              <NavLink
                key={t.to}
                to={t.to}
                end={t.to === "/"}
                className={({ isActive }) =>
                  `px-5 py-3 text-xs font-display font-medium tracking-[0.12em] border-b-2 transition-colors duration-200 ${
                    isActive
                      ? "border-cy text-cy"
                      : "border-transparent text-ink-100 hover:text-ink-50"
                  }`
                }
              >
                {t.label}
              </NavLink>
            ))}
          </div>
        </div>
      </nav>
      <main className="flex-1 max-w-7xl w-full mx-auto p-6">
        <Outlet />
      </main>
    </div>
  );
}
