import { useState } from "react";
import { apiFetch } from "../../api/client";
import "../../styles/course-features.css";

const MAX_UPLOAD_BYTES = 3 * 1024 * 1024;

export function AssignmentDetails({ assignment }) {
  return <div className="assignment-details">
    <p className="footnote">{assignment.due_date ? `Due ${new Date(assignment.due_date).toLocaleString()}` : "No deadline"} · {assignment.max_marks} marks</p>
    {assignment.description && <p className="assignment-instructions">{assignment.description}</p>}
    {/^https:\/\//i.test(assignment.resource_url || "") && <a className="btn-text" href={assignment.resource_url} target="_blank" rel="noopener noreferrer">Open assignment brief ↗</a>}
  </div>;
}

export function AssignmentSubmissionForm({ assignment, onSubmitted }) {
  const policy = assignment.submission_mode || "either";
  const [preferredMode, setMode] = useState("file");
  const mode = policy === "either" ? preferredMode : policy;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (assignment.allow_late === false && assignment.due_date && new Date(assignment.due_date).getTime() < Date.now()) {
    return <p className="footnote">Submissions closed at the deadline.</p>;
  }

  const submit = async (event) => {
    event.preventDefault();
    if (busy) return;
    setError("");
    const data = new FormData(event.currentTarget);
    setBusy(true);
    try {
      let submission;
      if (mode === "file") {
        const file = data.get("file");
        if (!file?.size || file.size > MAX_UPLOAD_BYTES) {
          throw new Error("Choose a non-empty file up to 3 MiB.");
        }
        submission = await apiFetch(`/assignments/${assignment.id}/upload`, { method: "POST", body: data });
      } else {
        const url = new URL(data.get("file_url"));
        if (!["https:", "http:"].includes(url.protocol)) throw new Error("Use an HTTP or HTTPS file link.");
        submission = await apiFetch("/assignments/submit", {
          method: "POST", body: JSON.stringify({ assignment_id: assignment.id, file_url: url.href }),
        });
      }
      onSubmitted(submission);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return <form onSubmit={submit} className="assignment-submission">
    <div className="inline-submit">
      <label className="field-label">
        {mode === "file" ? "Assignment file" : "Hosted assignment link"}
        {mode === "file"
          ? <input className="field" type="file" name="file" accept=".pdf,.docx,.png,.jpg,.jpeg" required disabled={busy} />
          : <input className="field" name="file_url" type="url" placeholder="https://…" required disabled={busy} />}
      </label>
      <button className="btn btn-primary" type="submit" disabled={busy}>{busy ? "Submitting…" : "Submit assignment"}</button>
    </div>
    <div className="split-row">
      {mode === "file" && <small>PDF, DOCX, PNG, or JPEG · Up to 3 MiB</small>}
      {policy === "either" && <button className="btn-text" type="button" disabled={busy} onClick={() => { setMode((current) => current === "file" ? "link" : "file"); setError(""); }}>
        {mode === "file" ? "Use a hosted link" : "Upload a file"}
      </button>}
    </div>
    {error && <p className="error-banner" role="alert">{error}</p>}
  </form>;
}

export function AssignmentSubmissionFile({ submission }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (!submission.file_name) {
    return /^https?:\/\//i.test(submission.file_url || "")
      ? <a href={submission.file_url} target="_blank" rel="noreferrer" className="btn-text">View assignment copy</a>
      : <span className="footnote">File unavailable</span>;
  }

  const download = async () => {
    setBusy(true);
    setError("");
    try {
      const file = await apiFetch(`/assignments/submissions/${submission.id}/file`, { responseType: "blob" });
      const url = URL.createObjectURL(file);
      const link = document.createElement("a");
      link.href = url;
      link.download = submission.file_name;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return <div className="assignment-file">
    <button className="btn-text" type="button" onClick={download} disabled={busy}>
      {busy ? "Downloading…" : `Download ${submission.file_name}`}
    </button>
    {error && <p className="error-banner" role="alert">{error}</p>}
  </div>;
}

export function LearnerAssignmentSubmission({ submission, assignment }) {
  const late = submission.submitted_at && assignment.due_date
    && new Date(submission.submitted_at) > new Date(assignment.due_date);
  return <div className="assignment-receipt">
    <AssignmentSubmissionFile submission={submission} />
    {submission.submitted_at && <small>Submitted {new Date(submission.submitted_at).toLocaleString()}{late ? " · After due date" : ""}</small>}
    {submission.feedback && <p className="assignment-instructions"><strong>Feedback</strong><br />{submission.feedback}</p>}
  </div>;
}
