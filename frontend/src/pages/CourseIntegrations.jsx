import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api/client";
import DashboardShell from "../components/dashboard/DashboardShell";
import { useAuth } from "../context/AuthContext";
import MeetingPlatforms from "./MeetingPlatforms";
import TrainingRecordingDrive from "../components/TrainingRecordingDrive";
import "../styles/course-features.css";

const emptyForm = { course_id: "", kind: "meeting", title: "", url: "" };
const labels = { meeting: "Meeting", assignment: "Assignment", quiz: "Quiz" };

export default function CourseIntegrations() {
  const { user, logout } = useAuth();
  const training = user.institution?.institution_type === "training_institution";
  const manage = user.role === "admin" || user.role === "faculty";
  const [links, setLinks] = useState(null);
  const [courses, setCourses] = useState([]);
  const [form, setForm] = useState(emptyForm);
  const [editing, setEditing] = useState(null);
  const [filter, setFilter] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reload, setReload] = useState(0);
  const courseLabel = training ? "Program" : "Course";
  const courseLookup = new Map(courses.map(course => [course.id, course]));

  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    setError("");
    Promise.all([apiFetch("/course-integrations/", options), apiFetch(manage ? "/courses/" : "/courses/enrolled", options)])
      .then(([rows, authorizedCourses]) => { setLinks(rows); setCourses(authorizedCourses); })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [manage, reload]);

  function startEdit(link) {
    setEditing(link.id);
    setForm({ course_id: String(link.course_id), kind: link.kind, title: link.title, url: link.url });
    setError("");
    setNotice("");
    document.getElementById("new-course-integration")?.scrollIntoView({ block: "start", behavior: "smooth" });
  }

  function resetForm() {
    setForm(emptyForm);
    setEditing(null);
  }

  async function save(event) {
    event.preventDefault();
    if (busy) return;
    setError("");
    setNotice("");
    setBusy(true);
    const { course_id, kind, title, url } = form;
    try {
      const saved = await apiFetch(`/course-integrations/${course_id}${editing ? `/${editing}` : ""}`, {
        method: editing ? "PATCH" : "POST", body: JSON.stringify({ kind, title: title.trim(), url: url.trim() }),
      });
      setLinks(rows => editing ? rows.map(row => row.id === editing ? saved : row) : [saved, ...rows]);
      setFilter("");
      resetForm();
      setNotice(editing ? "Link updated." : "Link shared with enrolled learners.");
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function remove(link) {
    if (busy || !window.confirm(`Remove “${link.title}” from this course?`)) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await apiFetch(`/course-integrations/${link.course_id}/${link.id}`, { method: "DELETE" });
      setLinks(rows => rows.filter(row => row.id !== link.id));
      if (link.id === editing) resetForm();
      setNotice("Link removed.");
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  const visibleLinks = links?.filter(link => !filter || filter === link.kind) || [];
  const roleLabel = user.role === "admin" ? "Administrator" : user.role === "student"
    ? (training ? "Learner" : "Student") : (training ? "Trainer" : "Faculty");
  return <DashboardShell user={user} onLogout={logout} title="Integrations" roleLabel={roleLabel} activePage="integrations">
    <p className="feature-intro">Open external meetings, assignments and quizzes shared with your {training ? "programs" : "courses"}. Activity and results stay with the external service.</p>
    {error && <div className="error-banner" role="alert">{error} {links === null && <button type="button" className="btn-text" onClick={() => setReload(value => value + 1)}>Retry</button>}</div>}
    {notice && <p className="success-banner" role="status">{notice}</p>}
    {manage && <MeetingPlatforms training={training} canConnect={user.role === (training ? "admin" : "faculty")} />}
    {training && user.role === "faculty" && <TrainingRecordingDrive />}
    <div className="integrations-layout">
      <section className="card panel-card">
        <div className="section-title-row feature-flex"><h2>Shared links</h2>
          <label className="field-label">Filter by type<select className="field" value={filter} onChange={event => setFilter(event.target.value)}>
            <option value="">All types</option>{Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select></label>
        </div>
        {links === null && !error && <p role="status">Loading shared links…</p>}
        {links !== null && !visibleLinks.length && <p>No shared links {filter ? "of this type" : "yet"}.</p>}
        <ul className="feature-records">
          {visibleLinks.map(link => <li key={link.id}>
            <div><span className="pill pill-muted">{labels[link.kind]}</span><h3>{link.title}</h3>
              <p>{courseLookup.get(link.course_id)?.name || courseLabel} · {new URL(link.url).hostname}</p>
            </div>
            <div className="feature-actions">
              <a className="btn btn-soft" href={link.url} target="_blank" rel="noopener noreferrer">Open {labels[link.kind].toLowerCase()} <span aria-hidden="true">↗</span></a>
              {manage && <><button type="button" className="btn-text" disabled={busy} onClick={() => startEdit(link)}>Edit</button>
                <button type="button" className="btn-text" disabled={busy} onClick={() => remove(link)}>Remove</button></>}
            </div>
          </li>)}
        </ul>
      </section>
      {manage && <section id="new-course-integration" className="card panel-card">
        <h2>{editing ? "Edit external link" : "Share an external link"}</h2>
        {links !== null && courses.length === 0 ? <p>Create a {courseLabel.toLowerCase()} before sharing links. <Link to={training ? `/${user.role}/batches` : `/${user.role}/courses`}>View {training ? "batches" : "courses"}</Link></p> :
          <form className="feature-form" onSubmit={save}>
            <fieldset disabled={busy || links === null}>
              <label className="field-label">{courseLabel}<select className="field" disabled={Boolean(editing)} value={form.course_id} onChange={event => setForm({ ...form, course_id: event.target.value })} required>
                <option value="">Select {courseLabel.toLowerCase()}</option>{courses.map(course => <option value={course.id} key={course.id}>{course.code} · {course.name}</option>)}
              </select></label>
              <label className="field-label">Type<select className="field" value={form.kind} onChange={event => setForm({ ...form, kind: event.target.value })}>
                {Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
              </select></label>
              <label className="field-label">Title<input className="field" maxLength={160} value={form.title} onChange={event => setForm({ ...form, title: event.target.value })} required /></label>
              <label className="field-label">HTTPS link<input className="field" type="url" maxLength={2048} placeholder="https://" value={form.url} onChange={event => setForm({ ...form, url: event.target.value })} required /></label>
              <div className="feature-actions"><button className="btn btn-primary" type="submit">{busy ? "Saving…" : editing ? "Save changes" : "Share link"}</button>
                {editing && <button className="btn btn-soft" type="button" onClick={resetForm}>Cancel</button>}</div>
            </fieldset>
          </form>}
      </section>}
    </div>
  </DashboardShell>;
}
