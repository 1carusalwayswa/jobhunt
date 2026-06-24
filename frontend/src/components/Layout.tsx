import { NavLink, Outlet } from "react-router-dom";

const tabs = [
  { to: "/", label: "Profile" },
  { to: "/scanner", label: "Scanner" },
  { to: "/apply", label: "Apply" },
  { to: "/settings", label: "Settings" },
];

export default function Layout() {
  return (
    <div className="min-h-screen flex flex-col">
      <nav className="border-b border-slate-700 px-6">
        <div className="max-w-6xl mx-auto flex gap-0">
          <span className="py-3 pr-8 font-bold text-blue-400 text-lg">
            JobHunt
          </span>
          {tabs.map((t) => (
            <NavLink
              key={t.to}
              to={t.to}
              end={t.to === "/"}
              className={({ isActive }) =>
                `px-4 py-3 text-sm font-medium border-b-2 ${
                  isActive
                    ? "border-blue-500 text-blue-400"
                    : "border-transparent text-slate-400 hover:text-slate-200"
                }`
              }
            >
              {t.label}
            </NavLink>
          ))}
        </div>
      </nav>
      <main className="flex-1 max-w-6xl w-full mx-auto p-6">
        <Outlet />
      </main>
    </div>
  );
}
