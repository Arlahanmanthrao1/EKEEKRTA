import { useEffect, useState } from "react";
import { apiFetch } from "../../api/client";
import { EmptyState } from "./DashboardShell";
import "../../styles/faculty-course.css";

export const preparationLabel = recording => {
  const job = recording.preparation;
  if (job?.status === "failed") return `processing failed (${job.error_code || "media_preparation_failed"})`;
  if (recording.status === "transcript_draft_ready") return "private transcript and notes draft ready for faculty review";
  if (recording.status === "media_prepared") return "audio and frames prepared; transcription model not connected";
  if (!job) return "recording uploaded; preparation not requested";
  if (job.status === "queued") return "queued for the private institution worker";
  if (job.status === "processing") return "private worker is preparing audio and frames";
  if (job.status === "cancelled") return "preparation cancelled";
  return job.stage.replaceAll("_", " ");
};

const noteReference = note => `Transcript statement ${note.statement_number}${note.timestamp ? ` · ${note.timestamp}` : ""}`;
const sourceLabels = {
  faculty_text: "Faculty-provided transcript",
  ekeekrta_local_models: "EKEEKRTA local-model draft",
  faculty_corrected_local_model: "Faculty-corrected local-model transcript",
  jitsi_live_captions: "Captured from live class captions",
  faculty_corrected_jitsi: "Faculty-corrected class captions",
};

function CapturedTranscript({ lecture }) {
  const { raw_caption_transcript, vocabulary_adjustments } = lecture.summary;
  return <>
    <details>
      <summary>{raw_caption_transcript ? "View transcript with technical corrections" : "View captured transcript"}</summary>
      <pre className="lecture-captured-transcript">{lecture.transcript}</pre>
    </details>
    {raw_caption_transcript && <details>
      <summary>View original speech captions</summary>
      <pre className="lecture-captured-transcript">{raw_caption_transcript}</pre>
      {!!vocabulary_adjustments?.length && <ul>
        {vocabulary_adjustments.map(({ recognized, term }, index) =>
          <li key={index}>{recognized} → {term}</li>)}
      </ul>}
    </details>}
  </>;
}

export function LectureReviewControls({ lecture, busy, onReview, onEdit, onPublication }) {
  const candidates = lecture.summary.candidate_notes || lecture.summary.notes || [];
  const candidateTopics = lecture.summary.candidate_topics || lecture.summary.topics || [];
  const [selectedNotes, setSelectedNotes] = useState(() => (lecture.summary.notes || []).map(note => note.statement_number));
  const [selectedTopics, setSelectedTopics] = useState(() => lecture.summary.topics || []);
  const [transcriptChecked, setTranscriptChecked] = useState(false);
  const needsTranscriptCheck = lecture.transcript_source === "jitsi_live_captions";
  const sameSelection = (selected, approved) => selected.length === approved.length
    && selected.every(item => approved.includes(item));
  const selectionSaved = sameSelection(selectedNotes, (lecture.summary.notes || []).map(note => note.statement_number))
    && sameSelection(selectedTopics, lecture.summary.topics || []);
  const toggleNote = number => setSelectedNotes(current => current.includes(number)
    ? current.filter(item => item !== number) : [...current, number]);
  const toggleTopic = topic => setSelectedTopics(current => current.includes(topic)
    ? current.filter(item => item !== topic) : [...current, topic]);

  return <div className="lecture-review-controls">
    {lecture.status !== "published" && <>
      <fieldset><legend>Approve transcript statements</legend><p>Exclude anything inaccurate or sensitive. Only selected statements can appear in the published summary and notes.</p>
        {candidates.map(note => <label className="check-row" key={note.statement_number}><input type="checkbox" checked={selectedNotes.includes(note.statement_number)} onChange={() => toggleNote(note.statement_number)} />{noteReference(note)}: {note.text}</label>)}
      </fieldset>
      {candidateTopics.length > 0 && <fieldset><legend>Approve topic labels</legend><div className="lecture-topic-options">{candidateTopics.map(topic => <label className="check-row" key={topic}><input type="checkbox" checked={selectedTopics.includes(topic)} onChange={() => toggleTopic(topic)} />{topic}</label>)}</div></fieldset>}
      {needsTranscriptCheck && <label className="check-row lecture-transcript-confirmation">
        <input type="checkbox" checked={transcriptChecked} onChange={event => setTranscriptChecked(event.target.checked)} />
        I checked the captured transcript and the selected excerpts against what was taught.
      </label>}
      <div className="lecture-review-actions"><button className="btn btn-soft" type="button" disabled={busy || !selectedNotes.length || (needsTranscriptCheck && !transcriptChecked)} onClick={() => onReview(lecture, selectedNotes, selectedTopics, transcriptChecked)}>{busy ? "Saving…" : "Save reviewed selection"}</button><button className="btn btn-soft" type="button" disabled={busy} onClick={() => onEdit(lecture)}>Correct transcript</button>{lecture.status === "reviewed" && <button className="btn btn-primary" type="button" disabled={busy || !selectionSaved} onClick={() => onPublication(lecture, true)}>Publish approved notes</button>}</div>
      {lecture.status === "reviewed" && !selectionSaved && <p role="status">Save your changed selection before publishing.</p>}
    </>}
    {lecture.status === "published" && <div className="lecture-review-actions"><button className="btn btn-soft" type="button" disabled={busy} onClick={() => onPublication(lecture, false)}>Unpublish</button></div>}
  </div>;
}

export default function LectureNotesPanel({ courseId, sessions, manager = false }) {
  const [lectures, setLectures] = useState([]);
  const [sessionId, setSessionId] = useState("");
  const [transcript, setTranscript] = useState("");
  const [editingTranscript, setEditingTranscript] = useState(false);
  const [permissionsConfirmed, setPermissionsConfirmed] = useState(false);
  const [recordingCapabilities, setRecordingCapabilities] = useState(null);
  const [recordings, setRecordings] = useState([]);
  const [captures, setCaptures] = useState([]);
  const [recordingSessionId, setRecordingSessionId] = useState("");
  const [recordingFile, setRecordingFile] = useState(null);
  const [recordingConsent, setRecordingConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const completed = sessions.filter(session => session.ended_at);

  useEffect(() => {
    const target = window.location.hash.slice(1);
    if (lectures.some(lecture => target === `lecture-class-${lecture.session_id}`)) {
      document.getElementById(target)?.scrollIntoView({ block: "start" });
    }
  }, [lectures]);

  const load = async () => {
    const [lectureRows, recordingRows, captionRows] = await Promise.all([
      apiFetch(`/ai/lectures/course/${courseId}`),
      manager ? apiFetch(`/ai/lectures/recordings/course/${courseId}`) : Promise.resolve([]),
      manager ? apiFetch(`/ai/lectures/live-captions/course/${courseId}`) : Promise.resolve([]),
    ]);
    setLectures(lectureRows); setRecordings(recordingRows); setCaptures(captionRows);
  };
  useEffect(() => { let active = true; Promise.all([
    apiFetch(`/ai/lectures/course/${courseId}`),
    manager ? apiFetch(`/ai/lectures/recordings/course/${courseId}`) : Promise.resolve([]),
    manager ? apiFetch("/ai/lectures/recording-capabilities") : Promise.resolve(null),
    manager ? apiFetch(`/ai/lectures/live-captions/course/${courseId}`) : Promise.resolve([]),
  ]).then(([lectureRows, recordingRows, capabilities, captionRows]) => {
    if (active) { setLectures(lectureRows); setRecordings(recordingRows); setRecordingCapabilities(capabilities); setCaptures(captionRows); }
  }).catch(requestError => { if (active) setError(requestError.message); });
    return () => { active = false; }; }, [courseId, manager]);
  useEffect(() => {
    if (!manager) return undefined;
    const timer = window.setInterval(() => {
      apiFetch(`/ai/lectures/recordings/course/${courseId}`).then(setRecordings).catch(() => {});
      apiFetch(`/ai/lectures/live-captions/course/${courseId}`).then(setCaptures).catch(() => {});
    }, 10000);
    return () => window.clearInterval(timer);
  }, [courseId, manager]);

  const finishCapture = async (id, discard = false) => {
    if (discard && !window.confirm("Discard the saved captions for this class?")) return;
    setBusy(true); setError(""); setMessage("");
    const endpoint = `/ai/lectures/sessions/${id}/live-captions`;
    try {
      const prepared = await apiFetch(discard ? endpoint : `${endpoint}/prepare`, { method: discard ? "DELETE" : "POST" });
      setMessage(discard ? "Saved captions discarded." : prepared.summary.method === "transcript_only"
        ? "Private transcript saved. Correct or add lecture content to prepare notes."
        : "Private notes draft prepared from class captions.");
      await load();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };

  const uploadRecording = async event => {
    event.preventDefault(); const formElement = event.currentTarget;
    setBusy(true); setError(""); setMessage("");
    try {
      const body = new FormData();
      body.append("file", recordingFile);
      body.append("permissions_confirmed", String(recordingConsent));
      await apiFetch(`/ai/lectures/sessions/${recordingSessionId}/recording`, { method: "POST", body });
      setRecordingSessionId(""); setRecordingFile(null); setRecordingConsent(false);
      formElement.reset();
      setMessage("Private recording saved. It has not been transcribed; provide and verify the lecture transcript before preparing notes.");
      await load();
    } catch (requestError) { setError(requestError.message); }
    finally { setBusy(false); }
  };
  const removeRecording = async recording => {
    if (!window.confirm(`Permanently remove the private recording for class #${recording.session_id}? Published notes will remain.`)) return;
    setBusy(true); setError(""); setMessage("");
    try {
      await apiFetch(`/ai/lectures/recordings/${recording.id}`, { method: "DELETE" });
      setMessage("Private recording removed. Reviewed notes, if any, remain available according to their publication status.");
      await load();
    } catch (requestError) { setError(requestError.message); }
    finally { setBusy(false); }
  };
  const queuePreparation = async recording => {
    setBusy(true); setError(""); setMessage("");
    try {
      await apiFetch(`/ai/lectures/recordings/${recording.id}/prepare`, { method: "POST" });
      setMessage("Recording queued for the private institution worker. This prepares audio and frames only; it does not create a transcript or notes.");
      await load();
    } catch (requestError) { setError(requestError.message); }
    finally { setBusy(false); }
  };

  const prepare = async event => {
    event.preventDefault(); setBusy(true); setError(""); setMessage("");
    try {
      await apiFetch(`/ai/lectures/sessions/${sessionId}/transcript`, {
        method: "POST", body: JSON.stringify({ transcript, transcript_source: "faculty_text", permissions_confirmed: permissionsConfirmed }),
      });
      setTranscript(""); setSessionId(""); setEditingTranscript(false); setPermissionsConfirmed(false); setMessage("Extractive summary and notes prepared. Review every statement before publishing.");
      await load();
    } catch (requestError) { setError(requestError.message); }
    finally { setBusy(false); }
  };
  const publication = async (lecture, publish) => {
    setBusy(true); setError(""); setMessage("");
    try {
      await apiFetch(`/ai/lectures/${lecture.id}/publication`, {
        method: "PATCH", body: JSON.stringify({ publish }),
      });
      setMessage(publish ? "Lecture notes published to enrolled students and course AI sources." : "Lecture notes removed from student access.");
      await load();
    } catch (requestError) { setError(requestError.message); }
    finally { setBusy(false); }
  };
  const review = async (lecture, included_statement_numbers, included_topics, transcript_checked) => {
    setBusy(true); setError(""); setMessage("");
    try {
      await apiFetch(`/ai/lectures/${lecture.id}/review`, {
        method: "PATCH", body: JSON.stringify({ included_statement_numbers, included_topics, transcript_checked }),
      });
      setMessage("Selection saved. Check the revised summary below before publishing.");
      await load();
    } catch (requestError) { setError(requestError.message); }
    finally { setBusy(false); }
  };
  const editTranscript = lecture => {
    setSessionId(String(lecture.session_id)); setTranscript(lecture.transcript || "");
    setEditingTranscript(true);
    setPermissionsConfirmed(false);
    setMessage("Correct the captured words, then prepare a new private draft. Use sentence breaks to help the note-taker identify complete statements.");
    document.getElementById("lecture-transcript-input")?.focus();
  };

  return <section className="card panel-card course-workspace-section lecture-notes-panel" id="lecture-notes">
    <div className="section-title-row"><div><p className="section-eyebrow">AI Stage 4 · Completed classes</p><h2>Lecture summaries & notes</h2></div><span className="pill pill-info">{manager ? "Faculty review required" : "Faculty approved"}</span></div>
    {manager && <>
      <p>Automatic capture requires the private self-hosted Jitsi/Jibri worker. Training batch recordings can be shared from the batch page.</p>
      <div className="lecture-recording-intake">
        <div className="section-title-row"><div><h3>Private class recordings</h3><p>Raw video stays outside student access. Automatic transcription runs only when an institution-reviewed EKEEKRTA model executable is configured.</p></div><span className="pill pill-muted">{recordings.length} stored</span></div>
        {recordingCapabilities?.automatic_transcription_available && <p className="lecture-recording-capability">Local speech model connected{recordingCapabilities.slide_ocr_available ? " · slide OCR connected" : " · slide OCR not connected"}. Every generated statement still requires faculty review.</p>}
        {recordingCapabilities?.local_upload_available && completed.length > 0 && <form className="lecture-transcript-form" onSubmit={uploadRecording}>
          <label className="field-label">Completed class<select className="field" value={recordingSessionId} onChange={event => setRecordingSessionId(event.target.value)} required><option value="">Choose a class</option>{completed.map(session => <option key={session.id} value={session.id}>Class #{session.id} · ended {new Date(session.ended_at).toLocaleString()}</option>)}</select></label>
          <label className="field-label">MP4 or WebM class recording<input className="field" type="file" accept=".mp4,.webm,video/mp4,video/webm" onChange={event => setRecordingFile(event.target.files?.[0] || null)} required /></label>
          <p>Local limit: {recordingCapabilities.maximum_upload_mb} MB. Keep recording access and participant consent aligned with your institution policy.</p>
          <label className="check-row"><input type="checkbox" checked={recordingConsent} onChange={event => setRecordingConsent(event.target.checked)} required />I confirm participants were informed and this recording may be privately processed.</label>
          <button className="btn btn-soft" disabled={busy || !recordingFile || !recordingConsent}>{busy ? "Saving…" : "Save private recording"}</button>
        </form>}
        {recordingCapabilities && !recordingCapabilities.local_upload_available && <p className="lecture-recording-unavailable">This public backend cannot store class videos. Recording upload requires a private institution worker; automatic Jitsi recording is not connected yet.</p>}
        {!recordings.length ? <EmptyState>No private class recording is registered for this course.</EmptyState> : <div className="lecture-recording-list">{recordings.map(recording => {
          const activeJob = ["queued", "processing"].includes(recording.preparation?.status);
          const canContinuePrepared = recording.status === "media_prepared" && recordingCapabilities?.automatic_transcription_available && !recording.notes_status;
          const canPrepare = recordingCapabilities?.preparation_queue_available && recording.status !== "transcript_draft_ready" && (recording.status !== "media_prepared" || canContinuePrepared) && !activeJob;
          const prepareLabel = canContinuePrepared ? "Create transcript draft" : recording.preparation?.status === "failed" ? "Retry processing" : "Prepare recording";
          return <article key={recording.id}><div><strong>Class #{recording.session_id} · {recording.original_filename}</strong><p>{(recording.size_bytes / (1024 * 1024)).toFixed(1)} MB · {preparationLabel(recording)} · notes {recording.notes_status || "not prepared"}</p>{recording.drive_upload_status !== "not_applicable" && <p>Drive: {recording.drive_upload_status}{recording.drive_error_code ? ` (${recording.drive_error_code})` : ""}{recording.drive_web_url && <> · <a href={recording.drive_web_url} target="_blank" rel="noreferrer">Open recording</a></>}</p>}</div><div className="lecture-recording-actions">{canPrepare && <button type="button" className="btn btn-soft" disabled={busy} onClick={() => queuePreparation(recording)}>{prepareLabel}</button>}{recordingCapabilities?.local_upload_available && <button type="button" className="btn btn-soft" disabled={busy} onClick={() => removeRecording(recording)}>Remove recording</button>}</div></article>;
        })}</div>}
      </div>
      {captures.map(capture => <div className="split-row" key={capture.session_id}>
        <p>Class #{capture.session_id} · {capture.saved_chunks} finalized captions saved</p>
        <div className="lecture-review-actions">
          <button className="btn btn-soft" type="button" disabled={busy || !capture.saved_chunks}
            onClick={() => finishCapture(capture.session_id)}>Prepare notes from class</button>
          <button className="btn-text" type="button" disabled={busy}
            onClick={() => finishCapture(capture.session_id, true)}>Discard saved captions</button>
        </div>
      </div>)}
      {!completed.length ? <EmptyState>End a class before preparing lecture notes.</EmptyState> : <form className="lecture-transcript-form" onSubmit={prepare}>
        <label className="field-label">Completed class<select className="field" value={sessionId} onChange={event => { setSessionId(event.target.value); if (editingTranscript) { setTranscript(""); setEditingTranscript(false); setPermissionsConfirmed(false); } }} required><option value="">Choose a class</option>{completed.map(session => <option key={session.id} value={session.id}>Class #{session.id} · ended {new Date(session.ended_at).toLocaleString()}</option>)}</select></label>
        <label className="field-label">Verified lecture transcript<textarea id="lecture-transcript-input" className="field" rows="8" minLength={editingTranscript ? 90 : 180} maxLength="100000" value={transcript} onChange={event => setTranscript(event.target.value)} placeholder="Paste the actual lecture transcript. Check personal information and errors before submitting." required /></label>
        <label className="check-row"><input type="checkbox" checked={permissionsConfirmed} onChange={event => setPermissionsConfirmed(event.target.checked)} required />I confirm this lecture text may be processed and I removed sensitive personal details.</label>
        <button className="btn btn-primary" disabled={busy || !permissionsConfirmed}>{busy ? "Preparing…" : "Prepare review draft"}</button>
      </form>}
    </>}
    {error && <div className="error-banner" role="alert">{error}</div>}
    {message && <div className="success-banner" role="status">{message}</div>}
    {!lectures.length && <EmptyState>{manager ? "No lecture digest has been prepared for this course." : "Faculty has not published lecture notes for this course yet."}</EmptyState>}
    <div className="lecture-digest-list">{lectures.map(lecture => lecture.summary.method === "transcript_only" ? (
      <article key={lecture.id} id={`lecture-class-${lecture.session_id}`}>
        <div className="section-title-row"><h3>Class #{lecture.session_id}</h3><span className="pill pill-muted">Private transcript</span></div>
        <p>We saved the captions, but there wasn’t enough clear lecture content to create notes.</p>
        <CapturedTranscript lecture={lecture} />
        <button type="button" className="btn btn-soft" disabled={busy} onClick={() => editTranscript(lecture)}>Correct transcript</button>
      </article>
    ) : <article key={lecture.id} id={`lecture-class-${lecture.session_id}`}>
      <div className="section-title-row"><div><h3>Class #{lecture.session_id}</h3><p>{sourceLabels[lecture.transcript_source] || lecture.transcript_source} · {lecture.summary.statement_count} source statements</p></div><span className={`pill ${lecture.status === "published" ? "pill-ok" : lecture.status === "reviewed" ? "pill-info" : "pill-muted"}`}>{lecture.status === "published" ? "Published" : lecture.status === "reviewed" ? "Reviewed · private" : "Private draft"}</span></div>
      {manager && lecture.summary.model_provenance && <p className="lecture-model-provenance">Speech model: {lecture.summary.model_provenance.speech_model_id} · segments {lecture.summary.model_provenance.segment_count} · average confidence {Math.round(lecture.summary.model_provenance.average_confidence * 100)}% · slide evidence {lecture.summary.model_provenance.slide_count || 0}{lecture.summary.model_provenance.corrected_by_faculty ? " · faculty corrected" : ""}</p>}
      {manager && lecture.summary.notes_model_id && <p className="lecture-model-provenance">Notes model · {lecture.summary.notes_model_id}</p>}
      {manager && lecture.transcript_source === "jitsi_live_captions" && <>
        <p className="footnote">{lecture.summary.vocabulary_adjustments?.length
          ? "Technical vocabulary resolved some sound-alike words. Compare the two transcripts before approving the notes."
          : "These excerpts use the words recognized in the meeting. Review them before approving the notes."}</p>
        <CapturedTranscript lecture={lecture} />
      </>}
      {(lecture.transcript_source !== "jitsi_live_captions" || lecture.status === "published") &&
        <p className="lecture-summary">{lecture.summary.summary}</p>}
      {lecture.summary.topics?.length > 0 && <div className="lecture-topics">{lecture.summary.topics.map(topic => <span className="pill pill-muted" key={topic}>{topic}</span>)}</div>}
      <div className="lecture-note-list">{lecture.summary.notes?.map(note => <blockquote key={note.statement_number}><p>{note.text}</p><cite>{noteReference(note)}</cite></blockquote>)}</div>
      {manager && <LectureReviewControls key={`${lecture.id}-${lecture.status}-${lecture.summary.summary}`} lecture={lecture} busy={busy} onReview={review} onEdit={editTranscript} onPublication={publication} />}
    </article>)}</div>
  </section>;
}
