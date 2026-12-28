import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import Welcome from "./pages/Welcome";
import Login from "./pages/Login";
const ResetPassword = lazy(() => import("./pages/ResetPassword"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Projects = lazy(() => import("./pages/Projects"));
const ProjectPage = lazy(() => import("./pages/ProjectPage"));
const Team = lazy(() => import("./pages/Team"));
const Calendar = lazy(() => import("./pages/Calendar"));
const Logs = lazy(() => import("./pages/Logs"));
const Meetings = lazy(() => import("./pages/Meetings"));
const MeetingDetail = lazy(() => import("./pages/MeetingDetail"));
const Reports = lazy(() => import("./pages/Reports"));
const Profile = lazy(() => import("./pages/Profile"));
import { useSession } from "./session";

// Pages for members only send visitors to sign in.
function Private({ children }) {
  const { signedIn, loading } = useSession();
  if (loading) return <p className="muted" style={{ padding: 24 }}>Loading…</p>;
  return signedIn ? children : <Navigate to="/login" replace />;
}

export default function App() {
  const { loading } = useSession();
  if (loading) return <p className="muted" style={{ padding: 24 }}>Loading…</p>;
  return (
    <Suspense fallback={<p className="muted" style={{ padding: 24 }}>Loading…</p>}>
    <Routes>
      <Route path="/" element={<Welcome />} />
      <Route path="/login" element={<Login />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route element={<Layout />}>
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="projects" element={<Projects />} />
        <Route path="projects/:id" element={<ProjectPage />} />
        <Route path="team" element={<Team />} />
        <Route path="calendar" element={<Calendar />} />
        <Route path="reports" element={<Reports />} />
        <Route path="profile" element={<Private><Profile /></Private>} />
        <Route path="logs" element={<Private><Logs /></Private>} />
        <Route path="meetings" element={<Private><Meetings /></Private>} />
        <Route path="meetings/:id" element={<Private><MeetingDetail /></Private>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    </Suspense>
  );
}
