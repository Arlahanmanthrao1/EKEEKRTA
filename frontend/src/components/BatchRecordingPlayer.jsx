import { useState } from "react";
import { apiFetch, apiUrl } from "../api/client";

export default function BatchRecordingPlayer({ batchId, sessionId }) {
  const [url, setUrl] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const path = `/training/batches/${batchId}/classes/${sessionId}`;
  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const { ticket } = await apiFetch(`${path}/playback`, { method: "POST" });
      setUrl(apiUrl(`${path}/recording?ticket=${encodeURIComponent(ticket)}`));
    } catch (err) { setError(err.message); }
    finally { setLoading(false); }
  };
  return <div className="batch-recording-player">
    {url ? <video controls preload="metadata" aria-label="Class recording"
      src={url} onError={() => { setUrl(""); setError("Recording could not play. Try opening it again."); }} /> :
      <button className="btn btn-soft" type="button" disabled={loading} onClick={load}>{loading ? "Opening…" : "Watch recording"}</button>}
    {error && <p className="error-banner" role="alert">{error}</p>}
  </div>;
}
