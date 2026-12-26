import { useEffect, useState } from "react";
import { apiFetch } from "../../api/client";
import { EmptyState } from "./DashboardShell";

function CodeSubmission({ path, attempt }) {
  const [code, setCode] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function open(event) {
    if (!event.currentTarget.open || code !== null || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await apiFetch(`${path}/${attempt.id}`);
      setCode(result.source_code);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <details className="programming-sample" onToggle={open}>
    <summary>{attempt.student_name} · {attempt.score}% · {attempt.passed_count}/{attempt.total_count} passed</summary>
    <p>{attempt.language} · {new Date(attempt.submitted_at).toLocaleString()}</p>
    {busy && <p role="status">Loading submitted code…</p>}
    {error && <p className="error-banner" role="alert">{error}</p>}
    {code !== null && <pre>{code}</pre>}
  </details>;
}

export default function ProgrammingSubmissions({ assessmentId }) {
  const [attempts, setAttempts] = useState(null);
  const [error, setError] = useState("");
  const path = `/programming/assessments/${assessmentId}/submissions`;

  useEffect(() => {
    let active = true;
    apiFetch(path).then(rows => { if (active) setAttempts(rows); })
      .catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [path]);

  if (error) return <p className="error-banner" role="alert">{error}</p>;
  if (!attempts) return <p role="status">Loading programming submissions…</p>;
  if (!attempts.length) return <EmptyState>No graded attempts yet.</EmptyState>;
  return <div className="assignment-grading">
    <h4>Recent graded attempts</h4>
    {attempts.map(attempt => <CodeSubmission key={attempt.id} path={path} attempt={attempt} />)}
  </div>;
}
