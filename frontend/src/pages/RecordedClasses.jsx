import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api/client";
import BatchRecordingPlayer from "../components/BatchRecordingPlayer";
import DashboardShell, { EmptyState } from "../components/dashboard/DashboardShell";
import { useAuth } from "../context/AuthContext";
import "../styles/training.css";

export default function RecordedClasses() {
  const { user, logout } = useAuth();
  const [rows, setRows] = useState([]);
  const [next, setNext] = useState(null);
  const [before, setBefore] = useState(null);
  const [reload, setReload] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    apiFetch(`/training/recordings${before ? `?before=${before}` : ""}`, { signal: controller.signal })
      .then(data => {
        setRows(current => before ? [...current, ...data.recordings] : data.recordings);
        setNext(data.next_before);
      })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [before, reload]);

  return <DashboardShell user={user} onLogout={logout} title="Recorded Classes" roleLabel="Learner" activePage="recorded-classes">
    <section className="card panel-card">
      <h1>Recorded Classes</h1>
      <p>Watch recordings shared with your batches.</p>
      {loading && <p role="status">Loading recordings…</p>}
      {error && <p className="error-banner" role="alert">{error} <button className="btn-text" type="button" onClick={() => setReload(value => value + 1)}>Retry</button></p>}
      {!loading && !error && !rows.length && !next && <EmptyState>No class recordings have been shared with your batches yet.</EmptyState>}
      <div className="recorded-class-grid">
        {rows.map(row => <article className="card panel-card" key={row.session_id}>
          <Link to={`/student/batches/${row.batch_id}`}>{row.batch_name}</Link>
          <h2>{row.title}</h2>
          {row.scheduled_at && <time dateTime={row.scheduled_at}>{new Date(row.scheduled_at).toLocaleString()}</time>}
          <BatchRecordingPlayer batchId={row.batch_id} sessionId={row.session_id} />
        </article>)}
      </div>
      {next && !loading && !error && <button className="btn btn-soft" type="button" onClick={() => setBefore(next)}>Load more</button>}
    </section>
  </DashboardShell>;
}
