import { useCallback } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { dashboardPath } from "../components/dashboard/navigation";
import Classroom from "../components/classroom/classroom";
import { participantInitials } from "../components/classroom/ParticipantsPanel";
import Icon from "../components/classroom/ClassroomIcon";
import { brand, usePageTitle } from "../branding/Brand";
import "../styles/classroom.css";

export default function ClassroomPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const session = location.state;
  const { user } = useAuth();
  const dashboard = dashboardPath(user.role);
  const leaveClassroom = useCallback(() => {
    if (!session || location.key === "default") navigate(dashboard, { replace: true });
    else navigate(-1);
  }, [dashboard, location.key, navigate, session]);
  usePageTitle(session?.courseName ? `${session.courseName} — ${brand.meetName}` : brand.meetName);

  if (!session) {
    return (
      <main className="classroom-page empty-classroom">
        <span className="classroom-state-icon"><Icon name="video" size={24} /></span>
        <h1>No active class session</h1>
        <p>To open {brand.meetName}, join or start a live class from your dashboard.</p>
        <button className="btn btn-primary" onClick={leaveClassroom}>Back to dashboard</button>
      </main>
    );
  }

  return (
    <div className="classroom-page">
      <header className="classroom-topbar">
        <div className="classroom-course">
          <span className="classroom-heading-icon"><Icon name="video" size={21} /></span>
          <div className="classroom-course-title">
            <span>{brand.meetName}</span>
            <h1 title={session.courseName}>{session.courseName}</h1>
          </div>
        </div>
        <div className="classroom-profile">
          <span className="classroom-avatar" aria-hidden="true">{participantInitials(session.studentName)}</span>
          <div className="classroom-profile-details">
            <strong>{session.studentName}</strong>
            <span>{session.isFaculty ? "Instructor" : "Learner"}</span>
          </div>
        </div>
      </header>
      <main className="classroom-layout">
        <Classroom key={session.sessionId} roomId={session.roomId} courseId={session.courseId}
          courseName={session.courseName} studentId={session.studentId} studentName={session.studentName}
          sessionId={session.sessionId} isFaculty={session.isFaculty} onLeave={leaveClassroom} />
      </main>
    </div>
  );
}
