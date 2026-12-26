import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "../../api/client";

const BATCH_SIZE = 24;
const MAX_QUEUED_CHUNKS = 240;
const FINAL_CAPTION_GRACE_MS = 5000;
const FINAL_CAPTION_QUIET_MS = 1200;

export default function useLectureCaptions(sessionId) {
  const active = useRef(false);
  const monitor = useRef(false);
  const queue = useRef([]);
  const sending = useRef(null);
  const starting = useRef(false);
  const stopping = useRef(false);
  const transcribingRef = useRef(false);
  const unfinished = useRef(new Set());
  const statusTimer = useRef(null);
  const captureStartedAt = useRef(0);
  const [available, setAvailable] = useState(false);
  const [canCapture, setCanCapture] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [status, setStatus] = useState("idle");
  const [saved, setSaved] = useState(0);
  const [latestCaption, setLatestCaption] = useState("");
  const [latestPreview, setLatestPreview] = useState("");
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
      const wasTranscribing = transcribingRef.current;
      transcribingRef.current = Boolean(on);
      setTranscribing(Boolean(on));
      if (on) {
        window.clearTimeout(statusTimer.current);
        if (active.current && !stopping.current) setStatus("capturing");
      } else if (wasTranscribing && active.current && !stopping.current) {
        active.current = false;
        setStatus("paused");
      }
    });
    if (!capabilities.can_capture) return;
    api.addEventListener("notificationTriggered", ({ title }) => {
      if (title !== "transcribing.failed" || !active.current || stopping.current) return;
      active.current = false;
      window.clearTimeout(statusTimer.current);
      setStatus("failed");
    });
    api.addEventListener("transcriptionChunkReceived", (event) => {
      // Some self-hosted Jitsi releases wrap the documented payload in data.
      const { final, stable, unstable, messageID, participant } = event?.data ?? event ?? {};
      if (!active.current || !messageID) return;
      const id = String(messageID);
      const speakerId = typeof participant?.id === "string" ? participant.id.trim().slice(0, 180) || undefined : undefined;
      if (typeof final !== "string" || !final.trim()) {
        const preview = [stable, unstable].filter(value => typeof value === "string" && value.trim()).join(" ").trim();
        if (preview) {
          if (unfinished.current.size < MAX_QUEUED_CHUNKS) {
            unfinished.current.add(id);
          }
          setLatestPreview(preview.slice(0, 2000));
        }
        return;
      }
      unfinished.current.delete(id);
      setLatestPreview("");
      if (queue.current.length >= MAX_QUEUED_CHUNKS) {
        setError("The caption save queue is full. Some captions were missed.");
        return;
      }
      const text = final.trim().slice(0, 2000);
      queue.current.push({ message_id: id, text, speaker_id: speakerId,
        elapsed_ms: Math.max(0, Math.round(performance.now() - captureStartedAt.current)) });
      setLatestCaption(text);
      window.clearTimeout(statusTimer.current);
      if (!stopping.current) setStatus("capturing");
    });
  }, []);

  const start = async (api) => {
    if (!api || starting.current || active.current || stopping.current || !window.confirm(
      "Confirm all participants were informed and this class may be transcribed for private lecture notes."
    )) return;
    starting.current = true;
    setError("");
    setLatestPreview("");
    unfinished.current.clear();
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
      if (transcribingRef.current) {
        setStatus("capturing");
        return;
      }
      api.executeCommand("startRecording", { transcription: true });
      window.clearTimeout(statusTimer.current);
      statusTimer.current = window.setTimeout(() => {
        setStatus(current => current === "starting" ? "waiting" : current);
      }, 12_000);
    } catch (err) {
      active.current = false;
      setStatus("idle");
      setError(err.message);
    } finally {
      starting.current = false;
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
      // Jigasi can send the final text after reporting transcription stopped.
      // Give outstanding captions time to finalize without persisting guesses.
      const began = performance.now();
      while (performance.now() - began < FINAL_CAPTION_GRACE_MS) {
        await new Promise(resolve => window.setTimeout(resolve, 250));
        if (!unfinished.current.size && performance.now() - began >= FINAL_CAPTION_QUIET_MS) break;
      }
    } finally {
      active.current = false;
      stopping.current = false;
      setStatus("paused");
      setLatestPreview("");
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
    setError("");
    await save(true);
    setStatus("preparing");
    try {
      const prepared = await apiFetch(`${endpoint}/prepare`, { method: "POST", signal: AbortSignal.timeout(8000) });
      setStatus(prepared.summary.method === "transcript_only" ? "transcript" : "draft");
    } catch (cause) {
      setStatus("prepare-failed");
      throw cause;
    }
  };

  return { available, canCapture, transcribing, status, saved, latestCaption, latestPreview, error, setError, connect, start, stop,
    prepare, retrySave, hasPending: () => queue.current.length > 0 };
}
