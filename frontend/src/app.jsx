import { BrowserRouter, Routes, Route, Navigate, useParams, useLocation } from "react-router-dom";
import { dashboardPath, isDashboardPage } from "./components/dashboard/navigation";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { BrandLoading } from "./branding/Brand";
import Login from "./pages/login";
import HomePage from "./pages/HomePage";
import InstitutionRegistration from "./pages/InstitutionRegistration";
import InstitutionOnboarding from "./pages/InstitutionOnboarding";
import { institutionHost } from "./api/institutionHost";
import StudentDashboard from "./pages/StudentDashboard";
import FacultyDashboard from "./pages/FacultyDashboard";
import AdminDashboard from "./pages/AdminDashboard";
import HodDashboard from "./pages/HodDashboard";
import ClassroomPage from "./pages/ClassroomPage";
import CalendarPage from "./pages/CalendarPage";
import SchedulePage from "./pages/SchedulePage";
import FacultyCoursePage from "./pages/FacultyCoursePage";
import StudentCoursePage from "./pages/StudentCoursePage";
import ProgrammingAssessmentPage from "./pages/ProgrammingAssessmentPage";
import AIAssistantPage from "./pages/AIAssistantPage";
import AIReviewPage from "./pages/AIReviewPage";
import ChangePasswordPage from "./pages/ChangePasswordPage";
import SettingsPage from "./pages/SettingsPage";
import ForgotPasswordPage from "./pages/ForgotPasswordPage";
import ResetPasswordPage from "./pages/ResetPasswordPage";
import PlatformDashboard from "./pages/PlatformDashboard";
import TrainingBatchesPage from "./pages/TrainingBatchesPage";
import TrainingBatchPage from "./pages/TrainingBatchPage";
import TrainingAttendancePage from "./components/dashboard/TrainingAttendance";
import CourseIntegrations from "./pages/CourseIntegrations";
import RecordedClasses from "./pages/RecordedClasses";
import DataExchangePage from "./pages/DataExchangePage";
import { ThemeProvider } from "./context/ThemeContext";
import "./styles/responsive.css";

function DashboardRouter() {
  const { user } = useAuth();
  const { page = "dashboard" } = useParams();
  if (!isDashboardPage(user.role, page, user.institution?.institution_type)) return <Navigate to={dashboardPath(user.role)} replace />;
  if (page === "settings") return <SettingsPage />;
  if (page === "ai-assistant") return <AIAssistantPage />;
  if (page === "ai-review" && user.role === "admin") return <AIReviewPage />;
  if (page === "onboarding" && user.role === "admin") return <InstitutionOnboarding />;
  if (page === "batches" && user.institution?.institution_type === "training_institution") return <TrainingBatchesPage />;
  if (page === "integrations") return <CourseIntegrations />;
  if (page === "recorded-classes") return <RecordedClasses />;
  if (page === "attendance" && user.institution?.institution_type === "training_institution") return <TrainingAttendancePage />;
  if (page === "data-exchange" && user.role === "faculty" && user.institution?.institution_type === "university") return <DataExchangePage />;
  if (page === "calendar" || (user.role === "student" && page === "timetable")) return <CalendarPage />;
  if (page === "schedule" && user.role === "faculty") return <SchedulePage />;
  if (user.role === "student") return <StudentDashboard />;
  if (user.role === "faculty") return <FacultyDashboard />;
  if (user.role === "admin") return <AdminDashboard />;
  if (user.role === "hod") return <HodDashboard />;
  if (user.role === "platform_admin") return <PlatformDashboard />;
  return <p>Unknown role.</p>;
}

function AppRoutes() {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (location.pathname === "/") {
    if (institutionHost()) return <Navigate to="/login" replace />;
    const dashboard = user?.must_change_password ? "/change-password" : user ? dashboardPath(user.role) : undefined;
    return <HomePage dashboard={dashboard} />;
  }

  if (loading) return <BrandLoading />;

  if (!user) {
    return (
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/platform-login" element={institutionHost() ? <Navigate to="/login" replace /> : <Login platform />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/register-institution" element={institutionHost() ? <Navigate to="/login" replace /> : <InstitutionRegistration />} />
        <Route path="*" element={<Navigate to="/login" state={{ from: location.pathname }} replace />} />
      </Routes>
    );
  }

  if (user.must_change_password) {
    return <Routes><Route path="/change-password" element={<ChangePasswordPage />} /><Route path="*" element={<Navigate to="/change-password" replace />} /></Routes>;
  }

  return (
    <Routes>
      {user.role === "faculty" && <Route path="/faculty/courses/:courseId" element={<FacultyCoursePage />} />}
      {user.role === "student" && <Route path="/student/courses/:courseId" element={<StudentCoursePage />} />}
      {user.role === "student" && <Route path="/student/programming-assessments/:assessmentId" element={<ProgrammingAssessmentPage />} />}
      {user.institution?.institution_type === "training_institution" && ["admin", "faculty", "student"].includes(user.role) &&
        <Route path={`/${user.role}/training-batches/:batchId`} element={<TrainingBatchPage />} />}
      <Route path={user.role === "platform_admin" ? "/platform/:page?" : `/${user.role}/:page?`} element={<DashboardRouter />} />
      {user.role !== "platform_admin" && <Route path="/classroom" element={<ClassroomPage />} />}
      <Route path="*" element={<Navigate to={
        location.pathname === "/login" && location.state?.from?.startsWith(`/${user.role}/`)
          ? location.state.from : dashboardPath(user.role)
      } replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </ThemeProvider>
  );
}
