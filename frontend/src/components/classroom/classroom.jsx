import { useCallback, useEffect, useRef, useState } from "react";
import { postAttendanceEvent } from "../../api/attendanceApi";
import { apiFetch } from "../../api/client";
import { brand } from "../../branding/Brand";
import Icon from "./ClassroomIcon";
import ClassroomLayoutPicker from "./ClassroomLayoutPicker";
import ParticipantsPanel from "./ParticipantsPanel";
import useLectureCaptions from "./useLectureCaptions";

const scriptPromises = new Map();
const initialTools = {
  audioMuted: null, videoMuted: null, sharing: false, handRaised: false,
  chatOpen: false, unread: 0, tileView: false,
};
const callLabels = {
  loading: "Loading video", connecting: "Connecting", joined: "Live",
  ended: "Class ended", disconnected: "Disconnected", error: "Video unavailable",
};

function MeetingElapsedTime() {
  const [startedAt] = useState(() => Date.now());
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    const clock = window.setInterval(() => setElapsed(Math.floor((Date.now() - startedAt) / 1000)), 1000);
    return () => window.clearInterval(clock);
  }, [startedAt]);

  const seconds = String(elapsed % 60).padStart(2, "0");
  const minutes = String(Math.floor(elapsed / 60)).padStart(2, "0");
  return <span className="classroom-elapsed" title="Time in meeting">
    <Icon name="clock" size={15} />
    <time dateTime={`PT${elapsed}S`} aria-label={`Time in meeting, ${minutes} minutes and ${seconds} seconds`}>{minutes}:{seconds}</time>
  </span>;
}

class JitsiScriptError extends Error {
  constructor(scriptUrl) {
    const server = new URL(scriptUrl);
    const local = server.hostname === "localhost" || server.hostname === "127.0.0.1";
    super(local ? "Open local Jitsi in this browser and check for a certificate or connection warning. Then return here and retry."
      : "The browser could not load the meeting service. Check your connection and try again.");
    this.localServer = local ? server.origin : "";
  }
}

function ToolButton({ icon, label, title, active, disabled, onClick, tone, count, controls, expanded, buttonRef }) {
  return (
    <button ref={buttonRef} type="button" className="classroom-tool" data-tone={tone} title={title || label}
      aria-label={title || (count ? `${label}, ${count} unread` : label)} aria-pressed={active} aria-controls={controls}
      aria-expanded={expanded} disabled={disabled} onClick={onClick}>
      <span className="classroom-tool-icon">
        <Icon name={icon} size={20} />
        {count > 0 && <span className="classroom-unread" aria-hidden="true">{count > 99 ? "99+" : count}</span>}
      </span>
      <span>{label}</span>
    </button>
  );
}

function EndClassDialog({ dialogRef, onConfirm }) {
  return (
    <dialog ref={dialogRef} className="classroom-confirm" aria-labelledby="end-class-title" aria-describedby="end-class-description">
      <span className="classroom-confirm-icon"><Icon name="leave" size={22} /></span>
      <h2 id="end-class-title">End class for everyone?</h2>
      <p id="end-class-description">Everyone will leave the meeting, and students won’t be able to rejoin this session.</p>
      <form method="dialog" className="classroom-confirm-actions">
        <button className="classroom-control" value="cancel" autoFocus>Keep class open</button>
        <button className="classroom-control classroom-confirm-end" value="end" onClick={onConfirm}>End class</button>
      </form>
    </dialog>
  );
}

function loadJitsiScript(scriptUrl) {
  if (scriptPromises.has(scriptUrl)) return scriptPromises.get(scriptUrl);

  const promise = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    const fail = () => {
      window.clearTimeout(timeout);
      script.remove();
      scriptPromises.delete(scriptUrl);
      reject(new JitsiScriptError(scriptUrl));
    };
    const timeout = window.setTimeout(fail, 20000);
    script.addEventListener("load", () => {
      window.clearTimeout(timeout);
      if (window.JitsiMeetExternalAPI) resolve();
      else fail();
    }, { once: true });
    script.addEventListener("error", fail, { once: true });
    script.src = scriptUrl;
    script.async = true;
    document.body.appendChild(script);
  });

  scriptPromises.set(scriptUrl, promise);
  return promise;
}

function describeJitsiError(error) {
  const parts = [error?.type, error?.name, error?.message].filter(Boolean);
  if (error?.details) {
    try {
      parts.push(typeof error.details === "string" ? error.details : JSON.stringify(error.details));
    } catch {
      parts.push("Additional diagnostic details were unavailable.");
    }
  }
  return parts.join(" · ") || "The video service did not provide a disconnect reason.";
}

/**
 * Jitsi IFrame classroom with authenticated attendance, durable faculty
 * controls, fullscreen enforcement, and visible connection diagnostics.
 */
export default function Classroom({ roomId, courseId, courseName, studentId, studentName, sessionId, isFaculty, onLeave }) {
  const containerRef = useRef(null);
  const wrapperRef = useRef(null);
  const endDialogRef = useRef(null);
  const apiRef = useRef(null);
  const joinedRef = useRef(false);
  const leaveSentRef = useRef(false);
  const intentionalExitRef = useRef(false);
  const lastErrorRef = useRef("");
  const fullscreenRequiredRef = useRef(true);
  const sessionEndedRef = useRef(false);
  const joinTimeoutRef = useRef(null);
  const recordingRequestedRef = useRef(false);
  const recordingModeRef = useRef(null);
  const joinedModeratorRef = useRef(false);

  const [fullscreenRequired, setFullscreenRequired] = useState(true);
  const [isCurrentlyFullscreen, setIsCurrentlyFullscreen] = useState(false);
  const [togglingFullscreen, setTogglingFullscreen] = useState(false);
  const [endingClass, setEndingClass] = useState(false);
  const [callStatus, setCallStatus] = useState("loading");
  const [connectionAttempt, setConnectionAttempt] = useState(0);
  const [mediaIssue, setMediaIssue] = useState("");
  const [diagnostic, setDiagnostic] = useState("");
  const [localJitsiHelp, setLocalJitsiHelp] = useState("");
  const [recordingStatus, setRecordingStatus] = useState("unavailable");
  const [recordingReason, setRecordingReason] = useState("");
  const [meetingModerator, setMeetingModerator] = useState(false);
  const [attendanceConfirmed, setAttendanceConfirmed] = useState(false);
  const [participantCount, setParticipantCount] = useState(null);
  const [layoutMode, setLayoutMode] = useState("auto");
  const [sharingParticipants, setSharingParticipants] = useState([]);
  const [peopleOpen, setPeopleOpen] = useState(false);
  const [participants, setParticipants] = useState([]);
  const [raisedHands, setRaisedHands] = useState({});
  const [localId, setLocalId] = useState("");
  const peopleButtonRef = useRef(null);
  const [tools, setTools] = useState(initialTools);
  const captions = useLectureCaptions(sessionId);
  const connectCaptions = captions.connect;

  const sendAttendance = useCallback(
    (eventType, keepalive = false) => {
      if (isFaculty) return Promise.resolve(null);
      if (eventType === "left") {
        if (!joinedRef.current || leaveSentRef.current) return Promise.resolve(null);
        leaveSentRef.current = true;
      }
      return postAttendanceEvent(
        {
          room_id: roomId,
          course_id: courseId,
          student_id: studentId,
          event_type: eventType,
          timestamp: new Date().toISOString(),
        },
        { keepalive }
      );
    },
    [roomId, courseId, studentId, isFaculty]
  );

  useEffect(() => {
    let cancelled = false;
    const abortController = new AbortController();
    joinedRef.current = false;
    leaveSentRef.current = false;
    intentionalExitRef.current = false;
    sessionEndedRef.current = false;
    lastErrorRef.current = "";
    recordingRequestedRef.current = false;
    recordingModeRef.current = null;
    joinedModeratorRef.current = false;
    setMeetingModerator(false);
    setAttendanceConfirmed(false);
    setParticipantCount(null);
    setSharingParticipants([]);
    setPeopleOpen(false);
    setParticipants([]);
    setRaisedHands({});
    setLocalId("");
    setRecordingStatus("unavailable");
    setRecordingReason("");
    setCallStatus("loading");
    setMediaIssue("");
    setDiagnostic("");
    setLocalJitsiHelp("");
    setTools(initialTools);

    apiFetch(`/attendance/sessions/${sessionId}/connection`, {
      method: "POST", signal: abortController.signal,
    })
      .then(async (connection) => {
        if (cancelled) return;
        await loadJitsiScript(connection.script_url);
        if (cancelled || !containerRef.current) return;
        if (sessionEndedRef.current) {
          setCallStatus("ended");
          return;
        }

        const api = new window.JitsiMeetExternalAPI(connection.domain, {
          roomName: connection.room_name,
          ...(connection.jwt ? { jwt: connection.jwt } : {}),
          parentNode: containerRef.current,
          userInfo: { displayName: studentName },
          width: "100%",
          height: "100%",
          configOverwrite: {
            prejoinConfig: { enabled: false },
            startWithAudioMuted: !isFaculty,
            startWithVideoMuted: !isFaculty,
            ...(connection.provider === "jitsi" && {
              faceLandmarks: {
                enableFaceCentering: localStorage.getItem("ekeekrta-camera-framing:" + studentId) === "on",
                enableFaceExpressionsDetection: false,
                enableDisplayFaceExpressions: false,
                enableRTCStats: false,
              },
            }),
            toolbarButtons: [],
            disableTileView: true,
            disableTileEnlargement: true,
            disabledNotifications: ["notify.raisedHand", "notify.nextToSpeak"],
            conferenceInfo: {
              alwaysVisible: ["recording", "raised-hands-count"],
              autoHide: ["e2ee", "video-quality", "insecure-room"],
            },
          },
          interfaceConfigOverwrite: {
            SHOW_JITSI_WATERMARK: false,
            SHOW_WATERMARK_FOR_GUESTS: false,
            SHOW_BRAND_WATERMARK: false,
            SHOW_POWERED_BY: false,
          },
        });
        apiRef.current = api;
        const updateTools = (values) => setTools(current => ({ ...current, ...values }));
        let localParticipantId;
        let sharingChanged = false;
        api.addEventListener("audioMuteStatusChanged", ({ muted }) => updateTools({ audioMuted: muted }));
        api.addEventListener("videoMuteStatusChanged", ({ muted }) => updateTools({ videoMuted: muted }));
        api.addEventListener("screenSharingStatusChanged", ({ on }) => updateTools({ sharing: on }));
        api.addEventListener("contentSharingParticipantsChanged", ({ data }) => {
          if (Array.isArray(data)) {
            sharingChanged = true;
            setSharingParticipants(data);
          }
        });
        api.addEventListener("raiseHandUpdated", ({ id, handRaised }) => {
          setRaisedHands(current => ({ ...current, [id]: handRaised }));
          if (id === localParticipantId) updateTools({ handRaised: Boolean(handRaised) });
        });
        api.addEventListener("chatUpdated", ({ isOpen, unreadCount }) => {
          updateTools({ chatOpen: isOpen, unread: unreadCount || 0 });
          if (isOpen) setPeopleOpen(false);
        });
        api.addEventListener("tileViewChanged", ({ enabled }) => updateTools({ tileView: enabled }));
        let rosterRequest = 0;
        const updateParticipants = async () => {
          setParticipantCount(api.getNumberOfParticipants());
          if (!localParticipantId) return;
          const request = ++rosterRequest;
          try {
            const { rooms } = await api.getRoomsInfo();
            if (cancelled || request !== rosterRequest) return;
            const room = rooms.find(entry => entry.participants.some(({ id }) => id === localParticipantId));
            const currentRoom = room || rooms.find(entry => entry.isMainRoom);
            setParticipants((currentRoom?.participants ?? []).map(({ id, displayName }) => ({
              id, displayName: displayName?.trim() || "Guest",
            })));
          } catch {
            // Keep the last confirmed roster during a transient connection error.
          }
        };
        api.addEventListener("participantJoined", updateParticipants);
        api.addEventListener("displayNameChange", updateParticipants);
        api.addEventListener("participantLeft", ({ id }) => {
          setRaisedHands(current => {
            const next = { ...current };
            delete next[id];
            return next;
          });
          updateParticipants();
        });
        connectCaptions(api, connection.live_transcription);
        if (isFaculty) {
          setRecordingReason(connection.recording?.reason || "");
          if (connection.recording?.available) {
            recordingModeRef.current = connection.recording.mode || "file";
            setRecordingStatus("ready");
          }
        }
        setCallStatus("connecting");
        joinTimeoutRef.current = window.setTimeout(() => {
          if (!joinedRef.current && !sessionEndedRef.current) {
            setDiagnostic(
              `The room has not connected. ${connection.domain} may be waiting for the instructor or media permission. If your join token expired, reload this page.`
            );
          }
        }, 15000);

        api.addEventListener("videoConferenceJoined", ({ id }) => {
          localParticipantId = id;
          setLocalId(id);
          if (courseName) api.executeCommand("localSubject", courseName);
          updateParticipants();
          api.getContentSharingParticipants?.().then(({ sharingParticipantIds }) => {
            if (!cancelled && !sharingChanged && Array.isArray(sharingParticipantIds)) {
              setSharingParticipants(sharingParticipantIds);
            }
          }).catch(() => {});
          api.isAudioMuted().then(audioMuted => {
            if (!cancelled) updateTools({ audioMuted });
          }).catch(() => {});
          api.isVideoMuted().then(videoMuted => {
            if (!cancelled) updateTools({ videoMuted });
          }).catch(() => {});
          window.clearTimeout(joinTimeoutRef.current);
          joinedRef.current = true;
          leaveSentRef.current = false;
          setCallStatus("joined");
          setDiagnostic("");
          sendAttendance("joined").then(result => {
            if (!cancelled && result) setAttendanceConfirmed(true);
          }).catch(() => {});
          if (!isFaculty && fullscreenRequiredRef.current) {
            wrapperRef.current?.requestFullscreen?.().catch(() => {
              // Browsers may require a direct click; the blocking overlay
              // remains visible and provides that user gesture as fallback.
            });
          }
        });

        api.addEventListener("participantRoleChanged", ({ role }) => {
          joinedModeratorRef.current = role === "moderator";
          setMeetingModerator(joinedModeratorRef.current);
          if (isFaculty && role === "moderator" && connection.recording?.auto_start
              && !recordingRequestedRef.current) {
            recordingRequestedRef.current = true;
            setRecordingStatus("starting");
            api.executeCommand("startRecording", {
              mode: connection.recording.mode || "file",
              shouldShare: false,
              extraMetadata: { ekeekrta_session_id: String(sessionId),
                               ekeekrta_course_id: String(courseId) },
            });
          }
        });

        api.addEventListener("recordingStatusChanged", ({ on, mode, error }) => {
          if (mode && mode !== recordingModeRef.current) return;
          if (error) {
            recordingRequestedRef.current = false;
            setRecordingStatus("failed");
            setDiagnostic(`Server recording failed · ${error}`);
            return;
          }
          setRecordingStatus(on ? "recording" : "stopped");
        });

        api.addEventListener("errorOccurred", (error) => {
          const reason = describeJitsiError(error);
          lastErrorRef.current = reason;
          if (error?.isFatal) {
            setDiagnostic(reason);
            if (!joinedRef.current) setCallStatus("error");
          }
        });

        api.addEventListener("cameraError", (error) => {
          lastErrorRef.current = `Camera error · ${error?.type || "unknown"} · ${error?.message || "No details"}`;
          setDiagnostic(lastErrorRef.current);
        });

        api.addEventListener("micError", (error) => {
          lastErrorRef.current = `Microphone error · ${error?.type || "unknown"} · ${error?.message || "No details"}`;
          setDiagnostic(lastErrorRef.current);
        });

        api.addEventListener("browserSupport", ({ supported }) => {
          if (!supported) {
            lastErrorRef.current = "This browser is not supported by the configured Jitsi service.";
            setDiagnostic(lastErrorRef.current);
          }
        });

        api.addEventListener("notificationTriggered", ({ title, description }) => {
          if (title === "notify.mediaConnectivityRestored") {
            setMediaIssue("");
            return;
          }
          if (title === "notify.mediaConnectivityFailed") {
            setMediaIssue("The classroom opened, but audio and video could not connect. Retry to rejoin this class.");
            return;
          }
          if (title === "notify.mediaConnectivityInterrupted") {
            setMediaIssue("Audio and video stopped. Jitsi is trying to reconnect.");
            return;
          }
          const notification = [title, description].filter(Boolean).join(" · ");
          if (notification) lastErrorRef.current = notification;
        });

        api.addEventListener("peerConnectionFailure", ({ isP2P, wasConnected }) => {
          lastErrorRef.current = `WebRTC connection failure · ${isP2P ? "peer-to-peer" : "video bridge"} · ${
            wasConnected ? "connection was interrupted" : "connection could not be established"
          }`;
          if (!isP2P) {
            setMediaIssue(wasConnected ? "Audio and video stopped. Jitsi is trying to reconnect."
              : "The classroom opened, but audio and video could not connect. Retry to rejoin this class.");
          }
        });
        api.addEventListener("dataChannelOpened", () => setMediaIssue(""));

        api.addEventListener("participantKickedOut", ({ kicked }) => {
          if (kicked?.local) lastErrorRef.current = "You were removed from the class by a moderator.";
        });

        api.addEventListener("videoConferenceLeft", () => {
          sendAttendance("left", true);
          setCallStatus(intentionalExitRef.current ? "ended" : "disconnected");
          if (!intentionalExitRef.current) {
            setDiagnostic(lastErrorRef.current || "The call ended unexpectedly. Jitsi did not provide a disconnect reason.");
          }
        });

        api.addEventListener("readyToClose", () => {
          if (intentionalExitRef.current) setCallStatus("ended");
        });
      })
      .catch((error) => {
        if (!cancelled) {
          setCallStatus("error");
          setDiagnostic(error.message);
          if (error instanceof JitsiScriptError) setLocalJitsiHelp(error.localServer);
        }
      });

    return () => {
      cancelled = true;
      abortController.abort();
      window.clearTimeout(joinTimeoutRef.current);
      sendAttendance("left", true);
      apiRef.current?.dispose();
      apiRef.current = null;
    };
  }, [roomId, courseName, sessionId, studentName, sendAttendance, isFaculty, connectCaptions, connectionAttempt]);

  useEffect(() => {
    const handleFullscreenChange = () => {
      const fullscreenElement = document.fullscreenElement;
      setIsCurrentlyFullscreen(Boolean(fullscreenElement && (
        fullscreenElement === wrapperRef.current || wrapperRef.current?.contains(fullscreenElement)
      )));
    };
    handleFullscreenChange();
    document.addEventListener("fullscreenchange", handleFullscreenChange);
    return () => document.removeEventListener("fullscreenchange", handleFullscreenChange);
  }, []);

  useEffect(() => {
    if (!sessionId) return undefined;

    const checkSession = () =>
      apiFetch(`/attendance/sessions/detail/${sessionId}`)
        .then((session) => {
          fullscreenRequiredRef.current = session.fullscreen_required;
          setFullscreenRequired(session.fullscreen_required);
          if (session.ended_at && !intentionalExitRef.current) {
            sessionEndedRef.current = true;
            intentionalExitRef.current = true;
            setCallStatus("ended");
            setDiagnostic("The instructor ended this class for everyone.");
            apiRef.current?.executeCommand("hangup");
          }
        })
        .catch((error) => {
          lastErrorRef.current = `Session status check failed · ${error.message}`;
        });

    checkSession();
    const interval = setInterval(checkSession, 3000);
    return () => clearInterval(interval);
  }, [sessionId]);

  const enterFullscreen = () => {
    if (!wrapperRef.current?.requestFullscreen || !document.fullscreenEnabled) {
      setDiagnostic("Fullscreen is unavailable in this browser window. Open the LMS in a supported standalone browser and try again.");
      return;
    }
    wrapperRef.current?.requestFullscreen?.().catch((error) => {
      setDiagnostic(`Fullscreen request failed · ${error.message}`);
    });
  };

  const toggleFullscreenRequirement = async () => {
    if (!sessionId) return;
    setTogglingFullscreen(true);
    try {
      const updated = await apiFetch(`/attendance/sessions/${sessionId}/fullscreen`, {
        method: "PATCH",
        body: JSON.stringify({ fullscreen_required: !fullscreenRequired }),
      });
      fullscreenRequiredRef.current = updated.fullscreen_required;
      setFullscreenRequired(updated.fullscreen_required);
    } catch (error) {
      setDiagnostic(`Could not update fullscreen policy · ${error.message}`);
    } finally {
      setTogglingFullscreen(false);
    }
  };

  const leave = () => {
    intentionalExitRef.current = true;
    sendAttendance("left", true);
    apiRef.current?.executeCommand("hangup");
    onLeave();
  };

  const endClass = async () => {
    if (!sessionId || endingClass || sessionEndedRef.current) return;
    setEndingClass(true);
    try {
      try {
        await captions.stop(apiRef.current);
      } catch {
        captions.setError("Some captions could not be saved. You can retry saving them from this tab.");
      }
      if (recordingModeRef.current && recordingRequestedRef.current) {
        setRecordingStatus("stopping");
        apiRef.current?.executeCommand("stopRecording", recordingModeRef.current, false);
        await new Promise(resolve => window.setTimeout(resolve, 1200));
      }
      const notesPending = captions.hasPending();
      const endPath = `/attendance/sessions/${sessionId}/end${notesPending ? "?defer_lecture_notes=true" : ""}`;
      await apiFetch(endPath, { method: "PATCH" });
      sessionEndedRef.current = true;
      intentionalExitRef.current = true;
      setCallStatus("ended");
      setDiagnostic("You ended the class for everyone.");
      apiRef.current?.executeCommand("endConference");
      window.setTimeout(() => apiRef.current?.executeCommand("hangup"), 750);
      captions.prepare().catch(error => captions.setError(error.message));
      setEndingClass(false);
    } catch (error) {
      setDiagnostic(`Could not end the class · ${error.message}`);
      setEndingClass(false);
    }
  };

  const showBlockingOverlay =
    !isFaculty && fullscreenRequired && !isCurrentlyFullscreen && callStatus === "joined";
  const inCall = callStatus === "joined";
  const presenting = tools.sharing || sharingParticipants.length > 0;
  const useGallery = layoutMode === "gallery" ||
    (layoutMode === "auto" && !presenting && participantCount >= 2 && participantCount <= 4);

  useEffect(() => {
    if (inCall && tools.tileView !== useGallery) apiRef.current?.executeCommand("setTileView", useGallery);
  }, [inCall, tools.tileView, useGallery]);

  const controlsDisabled = !inCall || showBlockingOverlay;
  const waiting = callStatus === "loading" || callStatus === "connecting";
  const canRetry = (callStatus === "disconnected" || callStatus === "error" || (waiting && diagnostic)) && !sessionEndedRef.current;
  const retry = () => setConnectionAttempt(value => value + 1);
  const command = (name, ...args) => apiRef.current?.executeCommand(name, ...args);
  const showPeople = peopleOpen && !controlsDisabled;
  const raisedHandCount = participants.filter(({ id }) => raisedHands[id] > 0).length;
  const closePeople = () => {
    setPeopleOpen(false);
    peopleButtonRef.current?.focus();
  };
  const togglePeople = () => {
    if (peopleOpen) {
      closePeople();
      return;
    }
    if (tools.chatOpen) {
      command("toggleChat");
    }
    command("toggleParticipantsPane", false);
    setPeopleOpen(true);
  };
  const openModeration = () => {
    setPeopleOpen(false);
    command("toggleParticipantsPane", true);
  };

  return (
    <div ref={wrapperRef} className="classroom-shell">
      <div className="classroom-session-bar">
        {isCurrentlyFullscreen && <span className="classroom-meet-name">{brand.meetName}</span>}
        <div className="classroom-status" data-status={callStatus} role="status">
          <span className="classroom-status-dot" aria-hidden="true" />{callLabels[callStatus]}
        </div>
        {inCall && <MeetingElapsedTime />}
        {inCall && participantCount !== null && <span className="classroom-session-detail classroom-participant-count">
          <Icon name="users" size={16} />{participantCount} {participantCount === 1 ? "participant" : "participants"}
        </span>}
        {inCall && presenting && <span className="classroom-presentation" role="status">
          <Icon name="screen" size={15} /> {tools.sharing ? "You’re sharing" : "Screen sharing"}
        </span>}
        {captions.transcribing && <span className="classroom-session-detail">Live captions</span>}
        {inCall && attendanceConfirmed && <span className="classroom-attendance"><Icon name="check" size={15} /> Attendance tracked</span>}
      </div>
      <div className="classroom-content" data-people={showPeople}>
        <div className="classroom-stage">
          <div ref={containerRef} className="classroom-frame" aria-hidden={!inCall || showBlockingOverlay}
            inert={!inCall || showBlockingOverlay ? "" : undefined} />

        {inCall && !showBlockingOverlay && (mediaIssue ? (
          <div className="classroom-diagnostic" role="status">
            <Icon name="alert" size={19} />
            <div><strong>Classroom connection</strong><p>{mediaIssue}</p></div>
            <button type="button" className="classroom-control" onClick={retry}>Retry connection</button>
          </div>
        ) : (diagnostic || captions.error) && (
          <div className="classroom-diagnostic" role="status">
            <Icon name="alert" size={19} />
            <div><strong>{diagnostic ? "Classroom notice" : "Lecture note-taker"}</strong>
              <p>{diagnostic || captions.error}</p></div>
            <button type="button" onClick={() => diagnostic ? setDiagnostic("") : captions.setError("")} aria-label="Dismiss message">×</button>
          </div>
        ))}

        {(!inCall || showBlockingOverlay) && (
          <div className="classroom-stage-state">
            <div className="classroom-state-content" data-transient={waiting && !diagnostic}>
              <span className="classroom-state-icon"><Icon name={showBlockingOverlay ? "fullscreen" : waiting ? "video" : callStatus === "ended" ? "check" : "alert"} size={25} /></span>
              <h2>{showBlockingOverlay ? "Enter fullscreen to continue" : waiting ? "Joining your class…" : callLabels[callStatus]}</h2>
              {(!waiting || diagnostic) && <p>{diagnostic || (showBlockingOverlay ? "Your instructor requires fullscreen for this session." :
                callStatus === "ended" ? "This session is closed." : "Check your connection, then try again.")}</p>}
              {showBlockingOverlay && <button type="button" onClick={enterFullscreen} className="classroom-primary">Enter fullscreen</button>}
              {callStatus === "ended" && <button type="button" onClick={leave} className="classroom-primary">Back to dashboard</button>}
              {(localJitsiHelp || canRetry) && <div className="classroom-state-actions">
                {localJitsiHelp && <a href={localJitsiHelp} target="_blank" rel="noopener noreferrer" className="classroom-primary">Open local Jitsi</a>}
                {canRetry && <button type="button" onClick={retry} className="classroom-primary">Retry connection</button>}
              </div>}
            </div>
          </div>
        )}
        </div>
        {showPeople && <ParticipantsPanel participants={participants} raisedHands={raisedHands}
          localId={localId} onClose={closePeople} onModerate={isFaculty && meetingModerator ? openModeration : undefined} />}
      </div>

      <section className="classroom-toolbox" aria-label="Classroom toolbox">
        <div className="classroom-tools">
          <div className="classroom-tool-group classroom-tool-group-media" role="group" aria-label="Audio and video">
          <ToolButton icon={tools.audioMuted ? "mic-off" : "mic"} label={tools.audioMuted ? "Mic off" : "Mic"}
            title={tools.audioMuted ? "Unmute microphone" : "Mute microphone"}
            tone={tools.audioMuted ? "off" : undefined} active={tools.audioMuted === false}
            disabled={controlsDisabled || tools.audioMuted === null} onClick={() => command("toggleAudio")} />
          <ToolButton icon={tools.videoMuted ? "video-off" : "video"} label={tools.videoMuted ? "Camera off" : "Camera"}
            title={tools.videoMuted ? "Turn camera on" : "Turn camera off"}
            tone={tools.videoMuted ? "off" : undefined} active={tools.videoMuted === false}
            disabled={controlsDisabled || tools.videoMuted === null} onClick={() => command("toggleVideo")} />
          <ToolButton icon="screen" label={tools.sharing ? "Stop sharing" : "Share screen"} active={tools.sharing} tone="share"
            disabled={controlsDisabled} onClick={() => command("toggleShareScreen")} />
          </div>
          <div className="classroom-tool-group classroom-tool-group-participation" role="group" aria-label="Participation">
          <ToolButton icon="hand" label={tools.handRaised ? "Lower hand" : "Raise hand"} active={tools.handRaised}
            disabled={controlsDisabled} onClick={() => command("toggleRaiseHand")} />
          <ToolButton icon="chat" label="Chat" count={tools.unread} active={tools.chatOpen}
            disabled={controlsDisabled} onClick={() => {
              setPeopleOpen(false);
              command("toggleChat");
            }} />
          <ToolButton buttonRef={peopleButtonRef} icon="users" label="People" count={raisedHandCount}
            title={raisedHandCount ? `People, ${raisedHandCount} ${raisedHandCount === 1 ? "hand" : "hands"} raised` : undefined}
            controls={showPeople ? "classroom-people" : undefined} expanded={showPeople}
            disabled={controlsDisabled} onClick={togglePeople} />
          </div>
          <div className="classroom-tool-group classroom-tool-group-layout" role="group" aria-label="View controls">
          <ClassroomLayoutPicker value={layoutMode} tileView={tools.tileView} disabled={controlsDisabled} onChange={setLayoutMode} />
          <ToolButton icon={isCurrentlyFullscreen ? "window" : "fullscreen"}
            label={isCurrentlyFullscreen ? "Exit fullscreen" : "Fullscreen"} active={isCurrentlyFullscreen}
            disabled={!inCall || (!isFaculty && fullscreenRequired)}
            onClick={() => isCurrentlyFullscreen ? document.exitFullscreen().catch(() => {}) : enterFullscreen()} />
          </div>
        </div>
        <div className="classroom-leave-group">
          <ToolButton icon={callStatus === "ended" ? "back" : "leave"}
            label={callStatus === "ended" ? "Back" : "Leave"} onClick={leave} tone={callStatus === "ended" ? "return" : "danger"} />
        </div>
        {isFaculty && sessionId && (
        <div className="classroom-controls" role="group" aria-label="Faculty controls">
          <span className="classroom-controls-title">Instructor controls</span>
          {inCall && !captions.canCapture && (
            <div className="classroom-note-taker">
              <button type="button" className="classroom-control" disabled aria-describedby="classroom-note-taker-status">
                Start note-taker
              </button>
              <span id="classroom-note-taker-status" className="classroom-recording-status">
                {captions.available ? "Note-taking requires the meeting moderator." : "Live transcription is not configured."}
              </span>
            </div>
          )}
          {captions.canCapture && <>
            <span className="classroom-recording-status" role="status">
              {captions.status === "draft" ? "Lecture notes draft ready" : captions.status === "preparing"
                ? "Opening saved lecture notes…" : captions.status === "transcript"
                ? "Transcript saved in Lecture notes · too little clear speech to create notes" : captions.status === "starting"
                ? "Waiting for Jitsi captions…" : captions.status === "waiting"
                  ? "Jitsi has not confirmed transcription. Check the private transcriber."
                  : captions.status === "failed" ? `Transcription failed · ${captions.saved} captions saved`
                    : captions.status === "idle" ? "Note-taker ready" : captions.status === "stopping"
                      ? "Saving the last captions…" : `${captions.saved} captions saved`}
            </span>
            {inCall && (captions.latestPreview || captions.latestCaption) && captions.status === "capturing" && <details className="classroom-caption-preview">
              <summary>Check captured words</summary>
              {captions.latestPreview && <p><strong>Still being transcribed</strong> · {captions.latestPreview}</p>}
              {captions.latestCaption && <p><strong>Last finalized caption</strong> · {captions.latestCaption}</p>}
            </details>}
            {!inCall && captions.error && <span className="classroom-recording-status" role="alert">{captions.error}</span>}
            {!inCall && ["draft", "transcript"].includes(captions.status) && <a
              className="classroom-control"
              href={`/faculty/courses/${courseId}#lecture-class-${sessionId}`}>Open Lecture Notes</a>}
            {callStatus === "ended" && captions.status === "prepare-failed" && captions.saved > 0 &&
              <button type="button" className="classroom-control"
                onClick={() => captions.prepare().catch(error => captions.setError(error.message))}>Retry preparing notes</button>}
            {callStatus === "joined" && meetingModerator && (captions.status === "capturing" ?
              <button className="classroom-control" type="button" disabled={endingClass}
                onClick={() => captions.stop(apiRef.current).catch(() => captions.setError("Some captions could not be saved. Retry from this tab."))}>Stop note-taker</button> :
              <button className="classroom-control" type="button" disabled={endingClass || ["starting", "stopping", "waiting"].includes(captions.status)}
                onClick={() => captions.start(apiRef.current)}>{captions.status === "failed" ? "Retry note-taker" : "Start note-taker"}</button>)}
            {captions.status === "waiting" && <button className="classroom-control" type="button" disabled={endingClass}
              onClick={() => captions.stop(apiRef.current).catch(() => captions.setError("Could not save the captions."))}>Cancel note-taker</button>}
            {captions.error && captions.hasPending() && <button className="classroom-control" type="button"
              onClick={captions.retrySave}>Retry saving captions</button>}
          </>}
          {recordingStatus !== "unavailable" && <span className="classroom-recording-status" role="status">Recording: {recordingStatus}</span>}
          {recordingStatus === "unavailable" && recordingReason && <span className="classroom-recording-status" role="status" title={recordingReason}>Recording: setup required</span>}
          <button type="button" onClick={toggleFullscreenRequirement} disabled={togglingFullscreen || endingClass || callStatus === "ended"} className="classroom-control">
            <Icon name="fullscreen" size={15} />
            {fullscreenRequired ? "Allow windowed mode" : "Require fullscreen"}
          </button>
          <button type="button" onClick={() => endDialogRef.current?.showModal()} disabled={endingClass || callStatus === "ended" || captions.status === "stopping"} className="classroom-control classroom-end">
            {callStatus === "ended" ? "Class ended" : endingClass ? "Ending class…" : "End class for everyone"}
          </button>
        </div>
        )}
      </section>
      {isFaculty && <EndClassDialog dialogRef={endDialogRef} onConfirm={endClass} />}
    </div>
  );
}
