import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";

const pickerKey = import.meta.env?.VITE_GOOGLE_PICKER_API_KEY || "";
const driveAppId = import.meta.env?.VITE_GOOGLE_DRIVE_APP_ID || "";

function loadPicker() {
  return new Promise((resolve, reject) => {
    const ready = () => window.gapi.load("picker", { callback: resolve, onerror: reject });
    if (window.gapi) return ready();
    const existing = document.querySelector('script[data-ekeekrta-google-api="true"]');
    if (existing) {
      existing.addEventListener("load", ready, { once: true });
      existing.addEventListener("error", reject, { once: true });
      return;
    }
    const script = document.createElement("script");
    script.src = "https://apis.google.com/js/api.js";
    script.async = true;
    script.dataset.ekeekrtaGoogleApi = "true";
    script.onload = ready;
    script.onerror = () => {
      script.remove();
      reject(new Error("Google Drive could not load. Try again."));
    };
    document.head.appendChild(script);
  });
}

export function GoogleDrivePicker({ kind, onSelect, disabled, uploadFolderId }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const folder = kind === "folder";

  async function open() {
    setBusy(true);
    setError("");
    try {
      if (!pickerKey || !driveAppId) throw new Error("Google Picker needs to be configured by the Ekeekrta operator.");
      const token = await apiFetch("/integrations/google-drive/access-token", { method: "POST" });
      await loadPicker();
      const { DocsView, DocsUploadView, ViewId, PickerBuilder, Action } = window.google.picker;
      const view = new DocsView(folder ? ViewId.FOLDERS : ViewId.DOCS);
      if (folder) view.setIncludeFolders(true).setSelectFolderEnabled(true);
      else view.setMimeTypes("video/mp4,video/webm");
      const builder = new PickerBuilder()
        .setOAuthToken(token.access_token).setDeveloperKey(pickerKey).setAppId(driveAppId)
        .setOrigin(window.location.origin);
      if (uploadFolderId) builder.addView(new DocsUploadView().setParent(uploadFolderId));
      else builder.addView(view);
      builder
        .setTitle(folder ? "Choose the batch recording folder" : "Choose a class recording")
        .setCallback(async data => {
          if (data.action === Action.CANCEL) setBusy(false);
          if (data.action !== Action.PICKED) return;
          try { await onSelect(data.docs[0].id); }
          catch (err) { setError(err.message); }
          finally { setBusy(false); }
        }).build().setVisible(true);
    } catch (err) {
      setError(err.message || "Could not open Google Drive.");
      setBusy(false);
    }
  }

  return <div>
    <button className="btn btn-soft" type="button" disabled={busy || disabled} onClick={open}>
      {busy ? "Opening Drive…" : uploadFolderId ? "Upload recording to Drive"
        : folder ? "Choose folder from My Drive" : "Choose recording from My Drive"}
    </button>
    {error && <p className="error-banner" role="alert">{error}</p>}
  </div>;
}

export default function TrainingRecordingDrive() {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    apiFetch("/integrations/google-drive/status", { signal: controller.signal })
      .then(setStatus).catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [reload]);

  async function changeConnection() {
    if (status.connected && !window.confirm("Disconnect Google Drive? Learners will lose access to recordings stored in this account until you reconnect it.")) return;
    setBusy(true);
    setError("");
    try {
      if (status.connected) {
        await apiFetch("/integrations/google-drive/connection", { method: "DELETE" });
        setStatus({ ...status, connected: false, google_email: null });
      } else {
        const result = await apiFetch("/integrations/google-drive/connect", { method: "POST" });
        window.location.assign(result.authorization_url);
      }
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <section className="card panel-card" aria-labelledby="recording-drive-title">
    <h2 id="recording-drive-title">Google Drive for class recordings</h2>
    <p>Connect your own Google account. In a batch, choose a folder for finalized recordings or attach a video already in your Drive to an ended class.</p>
    {status?.connected && <p><strong>Connected as {status.google_email}</strong></p>}
    {status && !status.oauth_configured && <p>Google Drive needs to be configured by the Ekeekrta operator.</p>}
    {status && <button className="btn btn-soft" type="button" disabled={busy || (!status.connected && !status.oauth_configured)} onClick={changeConnection}>
      {busy ? "Please wait…" : status.connected ? "Disconnect Google Drive" : "Connect my Google Drive"}
    </button>}
    {!status && !error && <p role="status">Checking Google Drive connection…</p>}
    {error && <p className="error-banner" role="alert">{error} {!status && <button type="button" className="btn-text" onClick={() => { setError(""); setReload(value => value + 1); }}>Retry</button>}</p>}
  </section>;
}
