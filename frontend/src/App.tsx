import { Routes, Route } from "react-router-dom";
import Layout from "./components/Layout";
import ProfilePage from "./pages/ProfilePage";
import SettingsPage from "./pages/SettingsPage";

function Placeholder({ name }: { name: string }) {
  return (
    <div className="text-slate-400 text-center mt-20">
      {name} — coming soon
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<ProfilePage />} />
        <Route path="/scanner" element={<Placeholder name="Scanner" />} />
        <Route path="/apply" element={<Placeholder name="Apply" />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>
    </Routes>
  );
}
