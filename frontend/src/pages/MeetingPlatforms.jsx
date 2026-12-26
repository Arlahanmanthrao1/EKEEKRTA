import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import { useAuth } from "../context/AuthContext";

export const meetingNames = { ekeekrta: "Ekeekrta Meet", google_meet: "Google Meet", zoom: "Zoom" };
const providers = ["google_meet", "zoom"];

export function useMeetingProviders() {
  const [connections, setConnections] = useState([]);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    apiFetch("/integrations/meetings", { signal: controller.signal }).then(
      rows => { setConnections(rows); setError(""); },
      err => { if (!controller.signal.aborted) setError(err.message); },
    );
    return () => controller.abort();
  }, [reload]);
  return { connections, error, refresh: () => setReload(count => count + 1) };
}

export function MeetingProviderFields({ form, setForm, busy }) {
  const { connections, error } = useMeetingProviders();
  const { user } = useAuth();
  const training = user?.institution?.institution_type === "training_institution";
  const active = connections.filter(row => row.configured && row.connected);
  return <>
    <label className="field-label">Meeting platform
      <select className="field" value={form.provider} onChange={event => setForm({ ...form, provider: event.target.value })} disabled={busy}>
        <option value="ekeekrta">Ekeekrta Meet</option>
        {active.map(row => <option key={row.provider} value={row.provider}>{meetingNames[row.provider]}</option>)}
      </select>
      <small>{training ? "Meeting accounts are managed by your institution administrator."
        : <a href="/faculty/integrations">Manage connected accounts</a>}</small>
    </label>
    {error && <p className="footnote" role="status">External meeting accounts could not load. Ekeekrta Meet is available.</p>}
    {form.provider === "zoom" && <label className="field-label">Duration (minutes)
      <input className="field" type="number" min={15} max={480} value={form.duration_minutes} disabled={busy} required
        onChange={event => setForm({ ...form, duration_minutes: Number(event.target.value) })} />
    </label>}
    {form.provider !== "ekeekrta" && <p className="footnote">The schedule shares a provider link with learners. The call opens in {meetingNames[form.provider]}; Ekeekrta does not record attendance from that call.</p>}
  </>;
}

export function ExternalMeetingLink({ plan }) {
  return plan?.meeting_url ? <a className="btn btn-primary" href={plan.meeting_url}
    target="_blank" rel="noopener noreferrer">Open {meetingNames[plan.provider]}</a> : null;
}

export default function MeetingPlatforms({ canConnect, training }) {
  return <section className="card panel-card meeting-platforms" aria-labelledby="meeting-platforms-heading">
    <h2 id="meeting-platforms-heading">Meeting platforms</h2>
    <ul>
      <PlatformRow provider="ekeekrta" text="Start or schedule classes in your course or training batch." action={<span className="pill pill-muted">Built-in</span>} />
    </ul>
    {canConnect ? <ConnectedPlatforms /> : <p>{training
      ? "Training institution administrators connect meeting accounts. Trainers select a connected provider when scheduling."
      : "Faculty connect their own meeting accounts."}</p>}
  </section>;
}

function PlatformRow({ provider, text, action }) {
  return <li>
    <span className="meeting-platform-icon" data-platform={provider === "google_meet" ? "google" : provider} aria-hidden="true">{meetingNames[provider][0]}</span>
    <div><h3>{meetingNames[provider]}</h3><p>{text}</p></div>
    {action}
  </li>;
}

function ConnectedPlatforms() {
  const { connections, error: loadError, refresh } = useMeetingProviders();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    const result = new URLSearchParams(window.location.hash.slice(1));
    const provider = result.get("provider");
    const state = result.get("state");
    if (!providers.includes(provider) || !state || !result.has("code")) return;
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
    setBusy(provider);
    apiFetch("/integrations/meetings/" + provider + "/complete", {
      method: "POST", body: JSON.stringify({ state, code: result.get("code") }),
    }).then(() => { setNotice(meetingNames[provider] + " connected."); refresh(); })
      .catch(err => setError(err.message)).finally(() => setBusy(""));
  }, []);

  async function change(provider, connected) {
    setError(""); setNotice(""); setBusy(provider);
    try {
      const prefix = "/integrations/meetings/" + provider;
      if (connected) {
        await apiFetch(prefix + "/connection", { method: "DELETE" });
        setNotice(meetingNames[provider] + " disconnected. Existing meeting links remain on their schedules.");
        refresh();
      } else {
        const result = await apiFetch(prefix + "/connect", { method: "POST" });
        window.location.assign(result.authorization_url);
      }
    } catch (err) { setError(err.message); }
    finally { setBusy(""); }
  }
  return <>
    {(loadError || error) && <p className="error-banner" role="alert">{error || loadError} {loadError && <button className="btn-text" onClick={refresh}>Retry</button>}</p>}
    {notice && <p className="success-banner" role="status">{notice}</p>}
    {!loadError && connections.length === 0 && <p role="status">Loading meeting providers…</p>}
    <ul>{connections.map(({ provider, configured, account_email }) => <PlatformRow key={provider} provider={provider}
      text={account_email || "Generate a meeting link automatically when scheduling a class."}
      action={configured || account_email ? <button type="button" className="btn btn-soft" disabled={Boolean(busy)}
        onClick={() => change(provider, Boolean(account_email))}>{busy === provider ? "Working…" : account_email ? "Disconnect" : "Connect"}</button>
        : <span className="pill pill-muted">Setup required</span>} />)}</ul>
  </>;
}
