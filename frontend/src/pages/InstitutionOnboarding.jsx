import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api/client";
import DashboardShell, { Icon } from "../components/dashboard/DashboardShell";
import { useAuth } from "../context/AuthContext";
import "../styles/onboarding.css";

export function setupTasks(data, training) {
  const batchPath = data.setup_batch_id ? `/admin/training-batches/${data.setup_batch_id}` : "/admin/batches";
  const common = [
    ["department", training ? "Create a domain" : "Create a department",
      training ? "Organize trainers and learners by subject area." : "Create the department that will own your first course.",
      "Manage " + (training ? "domains" : "departments"), "/admin/departments"],
    ["instructor", training ? "Create a trainer account" : "Create a faculty account",
      "Use the institution email and assign the account to its domain or department.",
      training ? "Create trainer" : "Create faculty", "/admin/register-faculty"],
    ["student", training ? "Register a learner" : "Register a student",
      training ? "Use an official learner ID so the account can be added to a batch." : "Use a roll number and fill in the cohort details used for course eligibility.",
      training ? "Register learner" : "Register student", "/admin/register-student"],
  ];
  const delivery = training ? [
    ["program", "Create a training program", "In Training Batches, expand Create a training program and choose its domain.", "Set up a program", "/admin/batches"],
    ["batch", "Create a batch and assign a trainer", "Select the program, trainer, start and end dates, and capacity.", "Manage batches", "/admin/batches"],
    ["enrollment", "Enroll your first learner in a batch", "Open a batch workspace and enroll registered learners individually or with a CSV.", "Open batch workspace", batchPath],
    ["lesson", "Publish a lesson in a batch", "Create a published module and add a lesson learners can open.", "Manage batch content", batchPath],
  ] : [
    ["course", "Create the first course with a faculty member",
      "Ask a faculty member to sign in, open Create Course, and select the intended cohort and enrollment mode.",
      "View institution courses", "/admin/courses"],
    ["enrollment", "Confirm your first course enrollment",
      "A student can enroll in an eligible elective. Compulsory courses enroll matching students automatically.",
      "View institution courses", "/admin/courses"],
  ];
  return [...common, ...delivery];
}

export function SetupGuide({ data, training, refresh }) {
  const tasks = setupTasks(data, training);
  const completed = tasks.filter(([id]) => data[id]).length;
  const next = tasks.find(([id]) => !data[id]);
  const optional = [
    [data.logo ? "Added" : "Optional", "Add your institution logo", "Update the portal logo and official contact information.", "Edit institution profile", "/admin/institution"],
    [data.login_address.configured ? "Mapped in EKEEKRTA" : "Optional", "Connect your institution login address",
      `Ask your domain administrator and the EKEEKRTA team to connect ${data.login_address.url} and verify it in a browser.`,
      "View login address", "/admin/institution"],
    ["Optional", "Set up accounts from a CSV", "Download the account template and preview accounts before creating them.", "Open bulk account builder", "/admin/ai-assistant"],
    ...(!training ? [
      [data.hod ? "Added" : "Optional", "Create an HOD account", "Give an HOD a read-only view of their department’s faculty and students.", "Create HOD", "/admin/register-hod"],
      [data.erp_enabled && data.erp_test_success ? "Enabled · last test passed" : data.erp_test_success === false ? "Last test failed" : "Optional",
        "Connect your university ERP", "Configure the ERP connection, test it, and review any users before importing them.", "Open ERP integration", "/admin/erp"],
    ] : [
      ["Optional", "Set batch certificate rules", "Open a batch to set completion and attendance thresholds.", "Manage batches", "/admin/batches"],
    ]),
  ];
  return <>
    <section className="card panel-card onboarding-progress">
      <div className="onboarding-progress-heading"><div>
        <p className="section-eyebrow">{training ? "Training institution" : "University"}</p>
        <h2>{next ? `${completed} of ${tasks.length} core steps complete` : "Core setup complete"}</h2>
      </div><button className="btn btn-soft" type="button" onClick={refresh}>Refresh progress</button></div>
      <progress value={completed} max={tasks.length} aria-label="Core setup progress" />
      <p>{next ? `Next up: ${next[1]}.` : "Your first learning workspace is ready. You can continue with optional setup below."}</p>
    </section>
    <section className="card panel-card onboarding-checklist">
      <h2 className="section-title">Core setup</h2>
      <ol>{tasks.map(([id, title, description, action, path]) => <li key={id} className={next?.[0] === id ? "onboarding-next-task" : ""}>
        <span className={data[id] ? "onboarding-task-icon done" : "onboarding-task-icon"} aria-hidden="true"><Icon name={data[id] ? "check" : "courses"} size={18} /></span>
        <div><h3>{title}</h3><p>{description}</p><span className={`pill ${data[id] ? "pill-ok" : "pill-muted"}`}>{data[id] ? "Complete" : next?.[0] === id ? "Next step" : "To do"}</span></div>
        <Link className="btn btn-soft" to={path}>{action}</Link>
      </li>)}</ol>
    </section>
    <section className="card panel-card onboarding-checklist">
      <h2 className="section-title">Optional setup</h2>
      <ul>{optional.map(([status, title, description, action, path]) => <li key={title}>
        <div><h3>{title}</h3><p>{description}</p><span className="pill pill-muted">{status}</span></div>
        <Link className="btn btn-soft" to={path}>{action}</Link>
      </li>)}</ul>
    </section>
    {data.requested_features.length > 0 && <section className="card panel-card onboarding-preferences">
      <h2 className="section-title">Requested at registration</h2>
      <p>Use these preferences when planning which tools to set up. Services such as Google sign-in, email recovery, video and code execution require their own configuration.</p>
      <ul>{data.requested_features.map(feature => <li key={feature.id} className="pill pill-muted">{feature.label}</li>)}</ul>
    </section>}
  </>;
}

export default function InstitutionOnboarding() {
  const { user, logout } = useAuth();
  const training = user.institution?.institution_type === "training_institution";
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const refresh = () => { setError(""); setAttempt(value => value + 1); };

  useEffect(() => {
    const controller = new AbortController();
    apiFetch("/institutions/current/onboarding", { signal: controller.signal })
      .then(value => { if (!controller.signal.aborted) setData(value); })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [attempt, user.institution_id]);

  return <DashboardShell user={user} title="Setup guide" roleLabel="Administrator" onLogout={logout} activePage="onboarding">
    <section className="page-hero"><div><p className="section-eyebrow">{user.institution?.name}</p><h1>Set up your institution</h1>
      <p>{training ? "Build your first batch and give learners access to their lessons." : "Set up your academic structure, accounts and first course."}</p></div></section>
    {error && <div className="error-banner" role="alert"><p>{error}</p><button className="btn btn-soft" onClick={refresh} type="button">Try again</button></div>}
    {!data && !error && <p role="status">Loading setup progress…</p>}
    {data && <SetupGuide data={data} training={training} refresh={refresh} />}
  </DashboardShell>;
}
