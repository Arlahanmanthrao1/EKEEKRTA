import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../../api/client";
import { useAuth } from "../../context/AuthContext";
import DashboardShell, { StatCard } from "./DashboardShell";
import "../../styles/course-features.css";

const percentage = value => value === null ? "—" : `${value}%`;

export function TrainingAttendance({ detailed = false }) {
  const { user } = useAuth();
  const own = user.role === "student";
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    apiFetch(`/training/attendance${detailed ? "?detailed=true" : ""}`, { signal: controller.signal }).then(setData)
      .catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [attempt, detailed]);
  return <section className="training-attendance" aria-label={own ? "My batch attendance" : "Training attendance"}>
    <div className="section-title-row feature-flex"><h2>{own ? "My batch attendance" : "Training attendance"}</h2>
      {!detailed && <Link className="btn btn-soft" to={`/${user.role}/attendance`}>View attendance</Link>}
    </div>
    {error && <div className="error-banner" role="alert">Couldn’t load attendance. {error} <button className="btn-text" onClick={() => setAttempt(value => value + 1)}>Retry</button></div>}
    {!data && !error && <p role="status">Loading attendance…</p>}
    {data && <>
      <div className="training-attendance-grid">
        <StatCard icon="calendar" label="Total classes held" value={data.held} />
        <StatCard icon="check" label={own ? "Classes attended" : "Learner attendances"} value={data.attended} tone="green" />
        <StatCard icon="alert" label={own ? "Classes missed" : "Learner absences"} value={data.missed} tone="amber" />
        <StatCard icon="chart" label="Attendance rate" value={percentage(data.percentage)} tone="purple" />
      </div>
      {detailed && <>
        <p className="footnote">{own
          ? "Only finished batch classes held after you enrolled count toward attendance."
          : "Each learner is counted for each finished class held after their enrollment. A class with 20 enrolled learners can have up to 20 attendances."}</p>
        {!data.batches.length && <p>No batches in your attendance view yet.</p>}
        <ul className="feature-records">{data.batches.map(batch => <li key={batch.batch_id}>
          <div><h3><Link to={`/${user.role}/training-batches/${batch.batch_id}`}>{batch.name}</Link></h3><p>{batch.code}</p></div>
          <dl><div><dt>Classes held</dt><dd>{batch.held}</dd></div><div><dt>{own ? "Attended" : "Learner attendances"}</dt><dd>{batch.attended}</dd></div>
            <div><dt>{own ? "Missed" : "Learner absences"}</dt><dd>{batch.missed}</dd></div><div><dt>Attendance rate</dt><dd>{percentage(batch.percentage)}</dd></div></dl>
          {!own && batch.learners.length > 0 && <details className="attendance-learners">
            <summary>View learner breakdown ({batch.learners.length})</summary>
            <ul>{batch.learners.map(learner => <li key={learner.id}>
              <strong>{learner.name}</strong><span>{learner.attended} of {learner.expected} attended · {learner.missed} missed · {percentage(learner.percentage)}</span>
            </li>)}</ul>
          </details>}
        </li>)}</ul>
      </>}
    </>}
  </section>;
}

export default function TrainingAttendancePage() {
  const { user, logout } = useAuth();
  const labels = { admin: "Administrator", faculty: "Trainer", student: "Learner" };
  return <DashboardShell user={user} title="Attendance" roleLabel={labels[user.role]} onLogout={logout} activePage="attendance">
    <TrainingAttendance detailed />
  </DashboardShell>;
}
