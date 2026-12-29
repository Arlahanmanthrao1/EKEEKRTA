import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { apiFetch } from "../api/client";
import { AssignmentSubmissionFile } from "../components/dashboard/AssignmentSubmission";
import DashboardShell, { EmptyState, Icon, StatCard } from "../components/dashboard/DashboardShell";
import { useAuth } from "../context/AuthContext";
import { BrandLoading } from "../branding/Brand";
import { TrainingAttendance } from "../components/dashboard/TrainingAttendance";
import "../styles/dashboard.css";
import "../styles/faculty-catalog.css";

function FacultyCourseCard({ course, assignmentCount, isTraining }) {
  const type = isTraining ? "Training program" : course.course_type === "non_academic" ? "Non-academic" : "Academic";
  const tone = isTraining ? "training" : course.course_type === "non_academic" ? "elective" : "academic";
  const cohort = [course.program, course.semester_number && `Semester ${course.semester_number}`,
    course.batch, course.section && `Section ${course.section}`].filter(Boolean);
  const department = course.department || (isTraining ? "Domain not set" : "Department not set");
  return (
    <article className="faculty-catalog-card" data-tone={tone}>
      <div className="faculty-catalog-cover">
        <span className="faculty-catalog-emblem"><Icon name={isTraining ? "material" : "courses"} size={23} /></span>
        <span className="faculty-catalog-type">{type}</span>
      </div>
      <div className="faculty-catalog-body">
        <div className="faculty-catalog-identity"><span className="faculty-catalog-code">{course.code}</span><span>{department}</span></div>
        <h2>{course.name}</h2>
        {!isTraining && <p className="faculty-catalog-cohort">{cohort.length ? cohort.join(" · ") : "All cohorts"}</p>}
      </div>
      <div className="faculty-catalog-footer">
        <div className="faculty-catalog-meta">
          <span><Icon name="assignments" size={15} />{assignmentCount} {assignmentCount === 1 ? "assignment" : "assignments"}</span>
          {!isTraining && course.credits != null && <span>{course.credits} {course.credits === 1 ? "credit" : "credits"}</span>}
        </div>
        <Link className="faculty-catalog-link" to={`/faculty/courses/${course.id}`}
          aria-label={`Open ${isTraining ? "program" : "course"}: ${course.name}`}>
          Open {isTraining ? "program" : "course"} <span aria-hidden="true">→</span>
        </Link>
      </div>
    </article>
  );
}

export function CreateAssignmentForm({ courses, fixedCourse, assignment, onCreated, onCancel }) {
  const [form, setForm] = useState(() => {
    const due = assignment?.due_date ? new Date(assignment.due_date) : null;
    const localDue = due && new Date(due.getTime() - due.getTimezoneOffset() * 60000);
    return {
      course_id: fixedCourse?.id || "",
      title: assignment?.title || "",
      description: assignment?.description || "",
      max_marks: assignment?.max_marks ?? 100,
      due_date: localDue?.toISOString().slice(0, 16) || "",
      submission_mode: assignment?.submission_mode || "either",
      allow_late: assignment?.allow_late ?? true,
      resource_url: assignment?.resource_url || "",
    };
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      const details = {
        title: form.title.trim(), description: form.description.trim() || null,
        max_marks: Number(form.max_marks), due_date: form.due_date ? new Date(form.due_date).toISOString() : null,
        submission_mode: form.submission_mode, allow_late: form.allow_late, resource_url: form.resource_url.trim() || null,
      };
      if (!details.title) throw new Error("Enter an assignment title.");
      const saved = await apiFetch(assignment ? `/assignments/${assignment.id}` : "/assignments/", {
        method: assignment ? "PATCH" : "POST",
        body: JSON.stringify(assignment ? details : { ...details, course_id: Number(fixedCourse?.id || form.course_id) }),
      });
      onCreated(saved);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="programming-builder assignment-setup">
      <h3>{assignment ? "Edit assignment setup" : "Assignment setup"}</h3>
      {fixedCourse && <p className="fixed-course-label"><span>Course</span><strong>{fixedCourse.code} · {fixedCourse.name}</strong></p>}
      <fieldset className="assessment-fields form-grid" disabled={busy}>
        {!fixedCourse && <label className="field-label wide">Course
          <select className="field" value={form.course_id} onChange={(e) => setForm({ ...form, course_id: e.target.value })} required>
            <option value="">Select a course</option>
            {courses.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </label>}
        <label className="field-label wide">Title
          <input className="field" value={form.title} maxLength={200} onChange={(e) => setForm({ ...form, title: e.target.value })} required />
        </label>
        <label className="field-label wide">Instructions
          <textarea className="field" value={form.description} maxLength={10000} onChange={(e) => setForm({ ...form, description: e.target.value })} rows={5} placeholder="Describe the task, what to submit, and how it will be graded." />
        </label>
        <label className="field-label">Maximum marks
          <input className="field" type="number" min="0.01" step="any" value={form.max_marks} onChange={(e) => setForm({ ...form, max_marks: e.target.value })} required />
        </label>
        <label className="field-label">Due date and time (optional)
          <input className="field" type="datetime-local" value={form.due_date} onChange={(e) => setForm({ ...form, due_date: e.target.value, allow_late: e.target.value ? form.allow_late : true })} />
          <small>Set in your local time and shown in the course calendar.</small>
        </label>
        <label className="field-label wide">Assignment brief or resource link (optional)
          <input className="field" type="url" maxLength={2048} placeholder="https://" value={form.resource_url} onChange={event => setForm({ ...form, resource_url: event.target.value })} />
        </label>
        <label className="field-label">Submission format
          <select className="field" value={form.submission_mode} onChange={event => setForm({ ...form, submission_mode: event.target.value })}>
            <option value="either">File upload or link</option><option value="file">File upload only</option><option value="link">Hosted link only</option>
          </select>
        </label>
        <label className="field-label">After the deadline
          <select className="field" value={form.allow_late ? "allow" : "close"} onChange={event => setForm({ ...form, allow_late: event.target.value === "allow" })}>
            <option value="allow">Allow late submissions</option><option value="close" disabled={!form.due_date}>Close submissions</option>
          </select>
        </label>
      </fieldset>
      {form.submission_mode !== "link" && <p className="footnote">File uploads accept PDF, DOCX, PNG or JPEG up to 3 MiB.</p>}
      <div className="form-row">
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : assignment ? "Save changes" : "Post assignment"}</button>
        {onCancel && <button type="button" className="btn btn-soft" disabled={busy} onClick={onCancel}>Cancel</button>}
      </div>
      {error && <p className="error-banner" role="alert">{error}</p>}
    </form>
  );
}

export function CourseTypeField({ value, onChange }) {
  return <label className="field-label">Course type
    <select className="field" value={value} onChange={onChange} required>
      <option value="academic">Academic</option>
      <option value="non_academic">Non-Academic</option>
    </select>
    <small>This decides where students find the course in their portal.</small>
  </label>;
}

export function CreateQuizForm({ courses, fixedCourse, onCreated }) {
  const [courseId, setCourseId] = useState(fixedCourse?.id || "");
  const [title, setTitle] = useState("");
  const [questions, setQuestions] = useState([{ text: "", options: ["", ""], correct_option: 0 }]);
  const [error, setError] = useState("");

  const updateQuestion = (i, patch) => {
    const next = [...questions];
    next[i] = { ...next[i], ...patch };
    setQuestions(next);
  };

  const updateOption = (qi, oi, value) => {
    const next = [...questions];
    next[qi].options = next[qi].options.map((o, idx) => (idx === oi ? value : o));
    setQuestions(next);
  };

  const addQuestion = () => setQuestions([...questions, { text: "", options: ["", ""], correct_option: 0 }]);

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await apiFetch("/quizzes/", {
        method: "POST",
        body: JSON.stringify({ course_id: Number(courseId), title, total_marks: 100, questions }),
      });
      setCourseId(fixedCourse?.id || "");
      setTitle("");
      setQuestions([{ text: "", options: ["", ""], correct_option: 0 }]);
      onCreated();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <form onSubmit={submit} className="card">
      <div className="form-row" style={{ marginBottom: 14 }}>
        {fixedCourse ? <p className="fixed-course-label"><span>Posting to</span><strong>{fixedCourse.code} · {fixedCourse.name}</strong></p> : <select className="field" value={courseId} onChange={(e) => setCourseId(e.target.value)} required>
          <option value="">Course</option>
          {courses.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>}
        <input className="field" placeholder="Quiz title" value={title} onChange={(e) => setTitle(e.target.value)} required style={{ flex: 1, minWidth: 160 }} />
      </div>

      {questions.map((q, qi) => (
        <div key={qi} className="quiz-question">
          <input
            className="field"
            placeholder={`Question ${qi + 1}`}
            value={q.text}
            onChange={(e) => updateQuestion(qi, { text: e.target.value })}
            required
            style={{ width: "100%", marginBottom: 8, boxSizing: "border-box" }}
          />
          {q.options.map((opt, oi) => (
            <div key={oi} className="option-row">
              <input type="radio" checked={q.correct_option === oi} onChange={() => updateQuestion(qi, { correct_option: oi })} title="Mark as correct answer" />
              <input
                className="field"
                placeholder={`Option ${oi + 1}`}
                value={opt}
                onChange={(e) => updateOption(qi, oi, e.target.value)}
                required
                style={{ flex: 1 }}
              />
            </div>
          ))}
          <button type="button" className="add-btn" onClick={() => updateQuestion(qi, { options: [...q.options, ""] })}>
            + option
          </button>
        </div>
      ))}

      <div className="form-row" style={{ marginTop: 4 }}>
        <button type="button" className="btn btn-ghost" onClick={addQuestion}>+ Add question</button>
        <button type="submit" className="btn btn-secondary">Post quiz</button>
      </div>
      {error && <p className="error-banner" style={{ marginTop: 12, marginBottom: 0 }}>{error}</p>}
    </form>
  );
}

export function GradingPanel({ assignment, onGraded }) {
  const [submissions, setSubmissions] = useState(null);
  const [drafts, setDrafts] = useState({});
  const [saving, setSaving] = useState(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    apiFetch(`/assignments/${assignment.id}/submissions`).then(rows => {
      if (active) setSubmissions(rows);
    }).catch(err => {
      if (active) setError(err.message);
    });
    return () => { active = false; };
  }, [assignment.id]);

  const grade = async (event, submission, draft) => {
    event.preventDefault();
    if (saving !== null) return;
    setSaving(submission.id);
    setError("");
    setNotice("");
    try {
      const saved = await apiFetch(`/assignments/submissions/${submission.id}/grade`, {
        method: "POST",
        body: JSON.stringify({ marks: Number(draft.marks), feedback: draft.feedback }),
      });
      setSubmissions(rows => rows.map(row => row.id === saved.id ? { ...saved, student_name: row.student_name } : row));
      setNotice("Grade saved.");
      onGraded?.();
    } catch (err) { setError(err.message); }
    finally { setSaving(null); }
  };

  return (
    <div className="assignment-grading">
      {error && <p className="error-banner" role="alert">{error}</p>}
      {notice && <p className="success-banner" role="status">{notice}</p>}
      {!submissions && !error && <p role="status">Loading submissions…</p>}
      {submissions?.length === 0 && <EmptyState>No submissions yet.</EmptyState>}
      {submissions?.map(submission => {
        const draft = drafts[submission.id] || { marks: submission.marks_obtained ?? "", feedback: submission.feedback || "" };
        const change = values => setDrafts(current => ({ ...current, [submission.id]: { ...draft, ...values } }));
        return <form key={submission.id} onSubmit={event => grade(event, submission, draft)}>
          <div className="split-row">
            <div><strong>{submission.student_name || `Student #${submission.student_id}`}</strong>
              {submission.submitted_at && <p className="footnote">Submitted {new Date(submission.submitted_at).toLocaleString()}</p>}
            </div>
            <AssignmentSubmissionFile submission={submission} />
          </div>
          <fieldset className="assessment-fields form-grid" disabled={saving !== null}>
            <label className="field-label">Marks out of {assignment.max_marks}
              <input className="field" type="number" min="0" max={assignment.max_marks} step="any" value={draft.marks} onChange={event => change({ marks: event.target.value })} required />
            </label>
            <label className="field-label">Feedback
              <textarea className="field" rows={2} maxLength={2000} value={draft.feedback} onChange={event => change({ feedback: event.target.value })} />
            </label>
          </fieldset>
          <button className="btn btn-soft" disabled={saving !== null}>{saving === submission.id ? "Saving…" : "Save grade"}</button>
        </form>;
      })}
    </div>
  );
}

export default function FacultyDashboard() {
  const { user, logout } = useAuth();
  const isTraining = user.institution?.institution_type === "training_institution";
  const staffLabel = isTraining ? "Trainer" : "Faculty";
  const { page = "dashboard" } = useParams();

  const [courses, setCourses] = useState([]);
  const [assignmentsByCourse, setAssignmentsByCourse] = useState({});
  const [students, setStudents] = useState([]);
  const [attendanceSummaries, setAttendanceSummaries] = useState({});
  const [error, setError] = useState("");
  const emptyCourse = { name: "", code: "", department: user.department || "", course_type: "academic", program: "", batch: "", semester_number: "", section: "", enrollment_mode: "compulsory", credits: "", recording_drive_folder_id: "" };
  const [newCourse, setNewCourse] = useState(emptyCourse);
  const [gradingAssignmentId, setGradingAssignmentId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");

  const loadCourses = async () => {
    const all = await apiFetch("/courses/");
    const owned = isTraining ? all : all.filter((course) => course.faculty_id === user.id);
    setCourses(owned);
    const assignmentEntries = await Promise.all(
      owned.map((c) => apiFetch(`/assignments/course/${c.id}`).then((a) => [c.id, a]))
    );
    setAssignmentsByCourse(Object.fromEntries(assignmentEntries));
  };

  const loadRoster = async () => {
    const roster = await apiFetch("/users/").catch(() => []);
    const studentUsers = roster.filter((u) => u.role === "student");
    setStudents(studentUsers);

    const summaries = await Promise.all(
      studentUsers.map((s) => apiFetch(`/attendance/summary/${s.id}`).then((sum) => [s.id, sum]))
    );
    setAttendanceSummaries(Object.fromEntries(summaries));
  };

  useEffect(() => {
    async function load() {
      try {
        await loadCourses();
        await loadRoster();
      } catch (err) {
        setError(err.message);
      } finally { setLoading(false); }
    }
    load();
  }, []);

  const handleCreateCourse = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await apiFetch("/courses/", { method: "POST", body: JSON.stringify({ ...newCourse,
        semester_number: newCourse.semester_number ? Number(newCourse.semester_number) : null,
        credits: newCourse.credits ? Number(newCourse.credits) : null,
        recording_drive_folder_id: newCourse.recording_drive_folder_id || null }) });
      setNewCourse(emptyCourse);
      await loadCourses();
    } catch (err) {
      setError(err.message);
    }
  };

  const assignmentCount = Object.values(assignmentsByCourse).flat().length;
  const atRiskStudents = students.filter((student) => {
    const percentage = attendanceSummaries[student.id]?.percent;
    return percentage !== null && percentage !== undefined && percentage < 75;
  });
  const recordedPercentages = students.map((student) => attendanceSummaries[student.id]?.percent).filter((value) => value !== null && value !== undefined);
  const averageAttendance = recordedPercentages.length ? Math.round(recordedPercentages.reduce((sum, value) => sum + value, 0) / recordedPercentages.length) : null;
  const filteredCourses = useMemo(() => courses.filter((course) => `${course.name} ${course.code} ${course.department || ""}`.toLowerCase().includes(search.toLowerCase())), [courses, search]);
  const filteredStudents = useMemo(() => students.filter((student) => `${student.name} ${student.email} ${student.department || ""}`.toLowerCase().includes(search.toLowerCase())), [students, search]);

  if (loading) return <BrandLoading>Preparing the {staffLabel.toLowerCase()} console…</BrandLoading>;

  return (
    <DashboardShell user={user} title={`${staffLabel} Portal`} roleLabel={staffLabel} onLogout={logout} searchValue={search} onSearch={setSearch} searchPlaceholder="Search courses or students…">
      {page === "dashboard" && (<section className="page-hero" id="dashboard"><div><h1>Good day, {user.name}! <span className="wave">👋</span></h1><p>Manage classes, coursework, grading, and student attendance.</p></div></section>)}
      {error && <p className="error-banner">{error}</p>}
      {page === "dashboard" && <section className="stats-grid">
        <StatCard icon="courses" label={isTraining ? "Programs" : "Your courses"} value={courses.length} tone="blue" />
        <StatCard icon="users" label="Students" value={students.length} tone="purple" />
        <StatCard icon="assignments" label="Assignments" value={assignmentCount} tone="amber" />
        {!isTraining && <StatCard icon="alert" label="At-risk students" value={atRiskStudents.length} tone="red" detail={averageAttendance === null ? "No attendance recorded" : `${averageAttendance}% roster average`} />}
      </section>}
      {page === "dashboard" && isTraining && <TrainingAttendance />}
      {page === "dashboard" && <div className="page-actions"><Link className="btn btn-primary" to={isTraining ? "/faculty/batches" : "/faculty/courses"}>Open your {isTraining ? "batches" : "courses"}</Link>{!isTraining && <Link className="btn btn-soft" to="/faculty/schedule">Schedule a class</Link>}<Link className="btn btn-soft" to="/faculty/create-course">Create a {isTraining ? "program" : "course"}</Link><Link className="btn btn-soft" to="/faculty/roster">View student roster</Link></div>}

      <div className="page-grid">
        <div className="content-stack">
          {page === "courses" && <section className="section" aria-label={isTraining ? "Programs" : "Courses"}>
            {filteredCourses.length ? <div className="faculty-catalog-grid">
              {filteredCourses.map(course => <FacultyCourseCard key={course.id} course={course} isTraining={isTraining}
                assignmentCount={assignmentsByCourse[course.id]?.length || 0} />)}
            </div> : <EmptyState>{search ? `No ${isTraining ? "program" : "course"} matches your search.`
              : <Link to="/faculty/create-course">Create your first {isTraining ? "program" : "course"}</Link>}</EmptyState>}
          </section>}
          {page === "grading" && <section className="section" id="courses">
            <div className="section-title-row"><div><p className="section-eyebrow">{isTraining ? "Training catalog" : "Live classroom"}</p><h2 className="section-title">Grade assignments by course</h2></div></div>
            {!filteredCourses.length && <EmptyState>{search ? `No ${isTraining ? "program" : "course"} matches your search.` : `Create your first ${isTraining ? "program" : "course"} to get started.`}</EmptyState>}
            <div className="course-list">{filteredCourses.map((course) => {
              const assignments = assignmentsByCourse[course.id] || [];
              return <article key={course.id} className="card course-card"><div className="course-row"><div><div className="course-title-line"><span className="course-name">{course.name}</span>{!isTraining && <span className="pill pill-muted">{course.course_type === "non_academic" ? "Non-Academic" : "Academic"}</span>}</div><span className="course-code">{course.code}</span><div className="course-meta">{isTraining ? <><span>{course.department || "Domain not set"}</span><span>Reusable training program</span></> : <><span>{course.credits ? `${course.credits} credits` : "Credits not configured"}</span><span>{course.department || "Department not set"}</span><span>{course.program || "All programs"}</span><span>{course.semester_number ? `Semester ${course.semester_number} · Year ${Math.ceil(course.semester_number / 2)}` : "All semesters"}</span><span>{course.batch || "All batches"}</span><span>{course.section ? `Section ${course.section}` : "All sections"}</span></>}<span>{assignments.length} assignment{assignments.length === 1 ? "" : "s"}</span></div></div></div>
                {assignments.length > 0 && <div className="assignment-list"><p className="mini-heading">Grading</p>{assignments.map((assignment) => <div key={assignment.id} className="item-row"><div className="split-row"><span>{assignment.title}</span><button onClick={() => setGradingAssignmentId(gradingAssignmentId === assignment.id ? null : assignment.id)} className="btn-text">{gradingAssignmentId === assignment.id ? "Hide submissions" : "Grade submissions →"}</button></div>{gradingAssignmentId === assignment.id && <GradingPanel assignment={assignment} onGraded={loadCourses} />}</div>)}</div>}
                {!assignments.length && <p className="footnote">No assignments posted for this course.</p>}
              </article>;
            })}</div>
          </section>}

        </div>

        <aside className="content-stack">
          {page === "create-course" && isTraining && (<section className="card panel-card create-panel"><div className="section-title-row"><div><p className="section-eyebrow">Training catalog</p><h3>Create a reusable program</h3></div><Icon name="courses" /></div><p className="footnote">A program describes what is taught. After creating it, open Training Batches to add dates, a trainer, learners, capacity and recording storage.</p><form onSubmit={handleCreateCourse} className="form-grid one-column"><label className="field-label">Program name<input className="field" placeholder="Full Stack Web Development" value={newCourse.name} onChange={(event) => setNewCourse({ ...newCourse, name: event.target.value })} required /></label><label className="field-label">Program code<input className="field" placeholder="FSWD" value={newCourse.code} onChange={(event) => setNewCourse({ ...newCourse, code: event.target.value.toUpperCase() })} required /></label><label className="field-label">Domain<input className="field" value={newCourse.department} readOnly required /></label><button type="submit" className="btn btn-primary">Create program</button><Link className="btn btn-soft" to="/faculty/batches">Manage training batches</Link></form></section>)}
          {page === "create-course" && !isTraining && (<section className="card panel-card create-panel"><div className="section-title-row"><div><p className="section-eyebrow">Course setup</p><h3>Create a course</h3></div><Icon name="courses" /></div><form onSubmit={handleCreateCourse} className="form-grid one-column"><label className="field-label">Course name<input className="field" placeholder="Cloud Computing" value={newCourse.name} onChange={(event) => setNewCourse({ ...newCourse, name: event.target.value })} required /></label><label className="field-label">Course code<input className="field" placeholder="CS401" value={newCourse.code} onChange={(event) => setNewCourse({ ...newCourse, code: event.target.value })} required /></label><CourseTypeField value={newCourse.course_type} onChange={(event) => setNewCourse({ ...newCourse, course_type: event.target.value })} /><label className="field-label">Credits<input className="field" type="number" min="0.5" max="50" step="0.5" placeholder="4" value={newCourse.credits} onChange={(event) => setNewCourse({ ...newCourse, credits: event.target.value })} required={newCourse.course_type === "academic"} /></label><label className="field-label">Department<input className="field" value={newCourse.department} readOnly required /></label><label className="field-label">Program<input className="field" placeholder="B.Tech Computer Science" value={newCourse.program} onChange={(event) => setNewCourse({ ...newCourse, program: event.target.value })} required={newCourse.course_type === "academic"} /></label><label className="field-label">Batch<input className="field" placeholder="2026–2030" value={newCourse.batch} onChange={(event) => setNewCourse({ ...newCourse, batch: event.target.value })} required={newCourse.course_type === "academic"} /></label><label className="field-label">Semester<select className="field" value={newCourse.semester_number} onChange={(event) => setNewCourse({ ...newCourse, semester_number: event.target.value })} required={newCourse.course_type === "academic"}><option value="">All semesters</option>{Array.from({ length: 8 }, (_, index) => <option key={index + 1} value={index + 1}>Semester {index + 1}</option>)}</select></label><label className="field-label">Section<input className="field" value={newCourse.section} onChange={(event) => setNewCourse({ ...newCourse, section: event.target.value })} /></label><label className="field-label">Enrollment<select className="field" value={newCourse.enrollment_mode} onChange={(event) => setNewCourse({ ...newCourse, enrollment_mode: event.target.value })}><option value="compulsory">Compulsory</option><option value="elective">Elective</option></select></label><button type="submit" className="btn btn-primary">Create course</button></form></section>)}
          {page === "dashboard" && !isTraining && (<section className="card panel-card"><div className="section-title-row"><h3>Attendance snapshot</h3><Icon name="chart" /></div><div className="attendance-number">{averageAttendance === null ? "—" : `${averageAttendance}%`}</div><p className="footnote">Average across students with recorded attendance.</p><div className="progress-track"><div className={`progress-fill ${averageAttendance !== null && averageAttendance < 75 ? "risk" : ""}`} style={{ width: `${averageAttendance || 0}%` }} /></div></section>)}
          {page === "dashboard" && !isTraining && atRiskStudents.length > 0 && <section className="card panel-card risk-panel"><div className="section-title-row"><h3>Needs attention</h3><Icon name="alert" /></div>{atRiskStudents.slice(0, 5).map((student) => <div className="item-row split-row" key={student.id}><span>{student.name}</span><span className="pill pill-risk">{attendanceSummaries[student.id].percent}%</span></div>)}</section>}
        </aside>
      </div>

      {page === "roster" && (<section className="section" id="roster"><div className="section-title-row"><div><p className="section-eyebrow">Enrolled students</p><h2 className="section-title">Student roster ({filteredStudents.length})</h2></div></div><div className="ledger-wrap" tabIndex={0} role="region" aria-label="Scrollable table"><table className="ledger"><thead><tr><th>Student</th><th>Email</th><th>Program</th><th>Batch</th><th>Semester</th><th>Section</th><th>Attendance</th></tr></thead><tbody>{filteredStudents.map((student) => { const percentage = attendanceSummaries[student.id]?.percent; const atRisk = percentage !== null && percentage !== undefined && percentage < 75; return <tr key={student.id}><td><div className="person-cell"><span className="person-initial">{student.name.split(" ").map((part) => part[0]).join("").slice(0, 2)}</span><strong>{student.name}</strong></div></td><td className="mono-cell">{student.email}</td><td>{student.program || "—"}</td><td>{student.batch || "—"}</td><td>{student.semester_number ? `${student.semester_number} · Year ${Math.ceil(student.semester_number / 2)}` : "—"}</td><td>{student.section || "—"}</td><td>{percentage === null || percentage === undefined ? <span className="pill pill-muted">No data</span> : <span className={`pill ${atRisk ? "pill-risk" : "pill-ok"}`}>{percentage}%{atRisk ? " · at risk" : ""}</span>}</td></tr>; })}</tbody></table></div></section>)}
    </DashboardShell>
  );
}
