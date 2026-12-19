import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "../../api/client";

const BATCH_SIZE = 24;
const MAX_QUEUED_CHUNKS = 240;

export default function useLectureCaptions(sessionId) {
  const active = useRef(false);
  const monitor = useRef(false);
  const queue = useRef([]);
  const sending = useRef(null);
  const stopping = useRef(false);
  const statusTimer = useRef(null);
  const captureStartedAt = useRef(0);
  const [available, setAvailable] = useState(false);
  const [canCapture, setCanCapture] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [status, setStatus] = useState("idle");
  const [saved, setSaved] = useState(0);
  const [error, setError] = useState("");
  const endpoint = `/ai/lectures/sessions/${sessionId}/live-captions`;

  const save = useCallback(async (drain = false) => {
    // A periodic save and the end-class flush can overlap. Only one may consume the queue.
    do {
      if (sending.current) {
        await sending.current;
      } else if (queue.current.length) {
        const chunks = queue.current.slice(0, BATCH_SIZE);
        sending.current = apiFetch(endpoint, {
          method: "POST",
          body: JSON.stringify({ chunks }),
          signal: AbortSignal.timeout(8000),
        }).then(result => {
          queue.current.splice(0, chunks.length);
          setSaved(result.saved_chunks);
        }).finally(() => { sending.current = null; });
        await sending.current;
      }
    } while (drain && queue.current.length);
  }, [endpoint]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (queue.current.length) {
        save().catch(() => setError("Some captions are waiting to be saved. Keep this tab open."));
      }
    }, 3000);
    return () => {
      window.clearInterval(timer);
      window.clearTimeout(statusTimer.current);
    };
  }, [save]);

  const connect = useCallback((api, capabilities) => {
    setAvailable(Boolean(capabilities?.available));
    setCanCapture(Boolean(capabilities?.can_capture));
    if (!capabilities?.available) return;
    api.addEventListener("transcribingStatusChanged", ({ on }) => {
      setTranscribing(Boolean(on));
      if (on) window.clearTimeout(statusTimer.current);
      if (active.current && !stopping.current) setStatus(on ? "capturing" : "paused");
    });
    if (!capabilities.can_capture) return;
    api.addEventListener("transcriptionChunkReceived", ({ final, messageID }) => {
      if (!active.current || typeof final !== "string" || !final.trim() || !messageID) return;
      if (queue.current.length >= MAX_QUEUED_CHUNKS) {
        setError("The caption save queue is full. Some captions were missed.");
        return;
      }
      queue.current.push({ message_id: String(messageID), text: final.trim().slice(0, 2000),
        elapsed_ms: Math.round(performance.now() - captureStartedAt.current) });
      window.clearTimeout(statusTimer.current);
      if (!stopping.current) setStatus("capturing");
    });
  }, []);

  const start = async (api) => {
    if (!api || stopping.current || !window.confirm(
      "Confirm all participants were informed and this class may be transcribed for private lecture notes."
    )) return;
    setError("");
    setStatus("starting");
    try {
      const capture = await apiFetch(`${endpoint}/start`, {
        method: "POST", body: JSON.stringify({ permissions_confirmed: true }),
        signal: AbortSignal.timeout(8000),
      });
      active.current = true;
      monitor.current = true;
      captureStartedAt.current = performance.now() - capture.elapsed_ms;
      setSaved(capture.saved_chunks);
      api.executeCommand("startRecording", { transcription: true });
      window.clearTimeout(statusTimer.current);
      statusTimer.current = window.setTimeout(() => {
        setStatus(current => current === "starting" ? "waiting" : current);
      }, 12_000);
    } catch (err) {
      active.current = false;
      setStatus("idle");
      setError(err.message);
    }
  };

  const stop = async (api) => {
    if (!active.current || stopping.current) return;
    window.clearTimeout(statusTimer.current);
    stopping.current = true;
    setStatus("stopping");
    try {
      // Jitsi requires a mode. "local" leaves a simultaneous Jibri file
      // recording alone, and this classroom does not start local recordings.
      api?.executeCommand("stopRecording", "local", true);
      await new Promise(resolve => window.setTimeout(resolve, 1200));
    } finally {
      active.current = false;
      stopping.current = false;
      setStatus("paused");
    }
    await save(true);
  };

  const retrySave = async () => {
    try {
      await save(true);
      setError("");
    } catch {
      setError("Some captions could not be saved. Check your connection and retry.");
    }
  };

  const prepare = async () => {
    if (!monitor.current) return;
    await save(true);
    await apiFetch(`${endpoint}/prepare`, { method: "POST" });
    setStatus("draft");
  };

  return { available, canCapture, transcribing, status, saved, error, setError, connect, start, stop,
    prepare, retrySave, hasPending: () => queue.current.length > 0 };
}
