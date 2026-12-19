# EKEEKRTA self-hosted classroom

EKEEKRTA uses its existing course, batch and session records. The application
authorizes each join and signs a short-lived, room-specific JWT. The embedded
Jitsi client provides audio, video, chat, screen sharing and raised hands.
EKEEKRTA's classroom toolbox contains the call buttons and faculty controls.
The chat and participant panels open inside the video area.
Students start muted with video off. These are initial settings. Faculty can
end the class for everyone through EKEEKRTA.

This setup adapts [Jitsi-for-Ekeekrta](https://github.com/Arlahanmanthrao1/Jitsi-for-Ekeekrta)
to EKEEKRTA's existing backend. It uses official
[`docker-jitsi-meet` stable-11509-2](https://github.com/jitsi/docker-jitsi-meet/releases/tag/stable-11509-2).

## Windows localhost pilot

Start Docker Desktop with Linux containers. Use Docker Compose v2.24.4 or newer
and the Python environment from the normal EKEEKRTA setup. In PowerShell at the
EKEEKRTA repository root, run:

```powershell
$project = (Get-Location).Path
$runtime = Join-Path $project '.work/self-hosted-jitsi'
& "$project/backend/.venv/Scripts/python.exe" "$project/deployment/jitsi/prepare_local.py" --runtime $runtime
Set-Location $runtime
docker compose config --quiet
docker compose up -d --wait
docker compose ps
```

The setup script downloads the pinned package, generates matching secrets for
both services and preserves them on subsequent runs. Keep the two environment
files private. The pilot uses localhost ports 8180 and 8443 for the web service
and port 10000/UDP for media. Use `docker compose down` in the runtime folder
to stop Jitsi.

If the room opens but Jitsi shows **Unable to connect**, check the media
address. Chromium can exclude the loopback interface from WebRTC. Run
`ipconfig` on the Windows host and set `LOCAL_JITSI_MEDIA_IP` in the runtime
`.env` to the current private IPv4 address of its Wi-Fi or Ethernet adapter.
Run `docker compose up -d --no-deps jvb` from the runtime directory, then
leave and rejoin the class in both browser profiles. Update the value if the
adapter address changes. The web service and LMS stay on localhost. This
setting binds only the media port to the selected adapter. It needs no router
port forwarding for a same-laptop test.

Open [Jitsi on localhost](https://localhost:8443) first. The development
certificate may prompt the browser for confirmation. For a persistent setup,
install a trusted certificate for the actual Jitsi hostname. Join through the
LMS so the iframe receives valid credentials.

On Windows, if the classroom reports **Video unavailable** and the local Jitsi
page shows a certificate warning, you can create a certificate specifically
for this pilot. From the EKEEKRTA repository root, with `$runtime` set as above:

```powershell
& "$project/backend/.venv/Scripts/python.exe" "$project/deployment/jitsi/create_local_certificate.py" --runtime $runtime
Set-Location $runtime
docker compose restart web
Import-Certificate -FilePath (Join-Path $runtime 'config/web/keys/cert.crt') -CertStoreLocation 'Cert:\CurrentUser\Root'
```

The import may display a Windows confirmation. It trusts the generated
localhost server certificate for the current user. Keep the private key in the
runtime folder. Refresh the classroom and use **Retry connection**.

Run the backend in a second PowerShell window from the repository root:

```powershell
$project = (Get-Location).Path
$runtime = Join-Path $project '.work/self-hosted-jitsi'
New-Item -ItemType Directory -Force (Join-Path $runtime 'app') | Out-Null
Set-Location (Join-Path $runtime 'app')
& "$project/backend/.venv/Scripts/python.exe" -m uvicorn app.main:app --app-dir "$project/backend" --env-file "$runtime/.env.ekeekrta" --host 127.0.0.1 --port 8002
```

Run the frontend in a third terminal from the repository root:

```powershell
Set-Location frontend
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8002'
npm run dev -- --host 127.0.0.1 --port 5175 --strictPort
```

Open [EKEEKRTA local pilot](http://127.0.0.1:5175/login). The pilot uses its
own SQLite database. Test with an authorized faculty account and an enrolled
student in separate browser profiles. Start a class as faculty, join as the
student, test screen sharing and chat, and confirm that the student cannot
moderate or end class for everyone. Then end the class as faculty and check
course history and attendance. Also test with the student reaching Jitsi first
and with a token for the wrong room. Confirm the correct role after the teacher
joins and confirm Jitsi refuses the wrong room and direct anonymous access.

## Required production topology

- A public DNS name such as `meet.institution.edu` with a valid HTTPS certificate.
- Jitsi web, Prosody, Jicofo and at least one JVB from the official package.
- JWT authentication with anonymous fallback disabled and a reviewed
  `token_affiliation` Prosody module. EKEEKRTA is the only JWT issuer; it signs
  `owner` only for an authorized faculty/admin manager and `member` for students.
  Test role behavior on the exact stable release before production; plain JWT
  authentication alone is not sufficient to enforce EKEEKRTA moderator roles.
- A Jibri machine or container with at least 2 GB shared memory and writable
  private storage. One Jibri handles one simultaneous recording, so concurrent
  recorded classes require a pool and real load testing.
- A separate EKEEKRTA worker with access to the finalized Jibri storage,
  database and private recording directory. Never put these videos in Vercel.

## Jitsi environment alignment

For Linux, extract the pinned package, copy its `env.example` to `.env`, run
`./gen-passwords.sh` and create the configuration directories required by the
[official Docker guide](https://jitsi.github.io/handbook/docs/devops-guide/devops-guide-docker/).
Set the values below. Generate the JWT secret with `openssl rand -hex 32` and
limit read access to the environment files. Use base upstream Compose on Linux
for a public service. The localhost override binds to loopback.

```dotenv
PUBLIC_URL=https://meet.institution.edu
HTTP_PORT=80
HTTPS_PORT=443
# Replace the documentation address with the host's reachable media IP.
JVB_ADVERTISE_IPS=203.0.113.10
ENABLE_AUTH=1
ENABLE_GUESTS=0
AUTH_TYPE=jwt
XMPP_DOMAIN=meet.jitsi
JWT_APP_ID=ekeekrta
JWT_APP_SECRET=replace-with-a-long-random-secret
JWT_ACCEPTED_ISSUERS=ekeekrta
JWT_ACCEPTED_AUDIENCES=ekeekrta
JWT_ALLOW_EMPTY=0
JWT_ENABLE_DOMAIN_VERIFICATION=1
JWT_TOKEN_AUTH_MODULE=token_verification
XMPP_MUC_MODULES=token_affiliation,ekeekrta_member_role
ENABLE_AUTO_OWNER=0
ENABLE_MODERATOR_CHECKS=1
JICOFO_ENABLE_AUTH=0
ENABLE_P2P=0
ENABLE_LETSENCRYPT=1
LETSENCRYPT_DOMAIN=meet.institution.edu
LETSENCRYPT_EMAIL=operator@institution.edu
ENABLE_RECORDING=0
ENABLE_TRANSCRIPTIONS=0
```

Point the DNS name to the Linux host, allow TCP 80 and 443 for HTTPS and
certificate issuance, and open UDP 10000 for JVB media. Forward these ports
if there is a router and check the router's WAN address against its externally
visible address. A WAN address in `100.64.0.0/10` or a private range, or a
different address than the public one, can indicate upstream NAT. Ask the ISP
or campus network team for a reachable address and inbound port access.
If HTTPS terminates at an existing reverse proxy, follow the upstream proxy
instructions and keep the JVB media path reachable separately.

Copy `mod_ekeekrta_member_role.lua` into
`${CONFIG}/prosody/prosody-plugins-custom/`. The module normalizes student
room roles and requires a signed owner claim for Jitsi's end-conference command.
Prosody handles JWT authentication and role assignment. Keep Jicofo's separate
authentication authority disabled for this setup.
Copy `custom-interface_config.js` into `${CONFIG}/web/` to hide the default
Jitsi meeting watermark. Restart the Jitsi web service after changing this file.
For slate-colored initials and a charcoal video background, add
`classroom-appearance.js` to `${CONFIG}/web/custom-config.js` and apply it on
the next Jitsi web restart. Keep any other settings in your existing file.
Run `docker compose config --quiet` and `docker compose up -d --wait`.
Run the two-account checklist above before adding recording or transcription.

## Matching EKEEKRTA backend configuration

```dotenv
VIDEO_PROVIDER=jitsi
JITSI_DOMAIN=meet.institution.edu
JITSI_JWT_APP_ID=ekeekrta
JITSI_JWT_APP_SECRET=replace-with-the-same-secret
JITSI_JWT_SUBJECT=meet.jitsi
JITSI_AUTO_RECORDING_ENABLED=false
JIBRI_RECORDINGS_DIR=/srv/jitsi-recordings
RECORDING_STORAGE_DIR=/srv/ekeekrta-private-recordings
NATIVE_SPEECH_MODEL_EXECUTABLE=/opt/ekeekrta-models/stt
NATIVE_SPEECH_MODEL_ID=ekeekrta-stt-v1
NATIVE_SLIDE_OCR_EXECUTABLE=/opt/ekeekrta-models/slide-ocr
NATIVE_SLIDE_OCR_MODEL_ID=ekeekrta-slide-ocr-v1
```

`JITSI_AUTO_RECORDING_ENABLED` must remain false until Jibri actually works.
To add Jibri, set `ENABLE_RECORDING=1` and
`JIBRI_RECORDING_DIR=/storage/recordings` in the Jitsi environment and run
`docker compose -f docker-compose.yml -f jibri.yml up -d` on the Linux host
after provisioning the recording directories. Configure an import watcher or
perform the handoff documented below. Enable `JITSI_AUTO_RECORDING_ENABLED=true`
after verifying a real recording and finalization.
The iframe waits for the server-confirmed moderator role, starts file recording,
shows real recording status, and stops recording before faculty ends the class.
Training batch recordings use EKEEKRTA's private storage. The trainer can
share the finalized video with enrolled learners from the batch workspace.
Make the storage volume available to the self-hosted API as well as the worker.

## Live classroom note-taker

Use the official [Jitsi transcription setup](https://jitsi.github.io/handbook/docs/devops-guide/devops-guide-docker/#transcription-configuration)
for your tagged release, including its `transcriber.yml` override and
`ENABLE_TRANSCRIPTIONS=1`. Configure Jigasi with a speech recognizer hosted on
your own infrastructure. The [Jigasi documentation](https://github.com/jitsi/jigasi#using-jigasi-to-transcribe-a-jitsi-meet-conference)
lists the private service options. An evaluated EKEEKRTA-owned speech recognizer
is still a separate deliverable. Avoid using a cloud speech provider for this
feature if your institution requires processing on its own infrastructure.

For a private smoke test, one supported option is a network-local Vosk
WebSocket service. On releases with the documented Jigasi options, set the
following on the Jitsi stack. Replace the example hostname with the private
service name reachable by the transcriber container. This uses a local Vosk
model for testing the integration, independently of EKEEKRTA's own notes ranker.

```dotenv
ENABLE_TRANSCRIPTIONS=1
JIGASI_TRANSCRIBER_CUSTOM_SERVICE=org.jitsi.jigasi.transcription.VoskTranscriptionService
JIGASI_TRANSCRIBER_VOSK_URL=ws://private-vosk:2700
JIGASI_TRANSCRIBER_ADVERTISE_URL=false
JIGASI_TRANSCRIBER_ENABLE_SAVING=false
JIGASI_TRANSCRIBER_SEND_TXT=false
JIGASI_TRANSCRIBER_RECORD_AUDIO=false
```

Copy `vosk-pilot.yml` from this folder into the downloaded official Compose
project. In that directory run
`docker compose -f docker-compose.yml -f transcriber.yml -f vosk-pilot.yml up -d`.
Use the upstream transcriber service name and options from your selected release.
The sample Vosk service has no published host port. Verify it produces English
captions inside Jitsi before enabling capture in EKEEKRTA. Pin a reviewed
image digest and validate the language model before a client release.

```dotenv
VIDEO_PROVIDER=jitsi
JITSI_LIVE_TRANSCRIPTION_ENABLED=true
```

Restart the EKEEKRTA backend after setting the flag and its existing Jitsi JWT
configuration. In a private test class, the instructor clicks **Start
note-taker** after informing participants and confirming permission. Speak
several complete sentences and check that the count of saved captions rises.
Keep the instructor's classroom tab open. When the instructor ends class,
EKEEKRTA attempts to prepare a private notes draft. If the tab is closed or
preparation fails, the course's **Lecture notes** page can prepare a draft from
already saved captions or discard the saved buffer.

Jitsi performs speech recognition through the configured transcriber. EKEEKRTA
only receives finalized text through the [IFrame event API](https://jitsi.github.io/handbook/docs/dev-guide/dev-guide-iframe-events/#transcriptionchunkreceived).
Timestamps mark caption arrival relative to capture start. Caption buffers are
private, have a size limit, and are cleared on successful preparation. Review
the draft before publication. JaaS credentials alone do not enable this path.
This feature is independent of Jibri video recording.

## Finalized recording handoff

Jitsi receives `ekeekrta_session_id` as recording metadata. On the private host,
import a finalized directory (or invoke this command from a reviewed host-side
finalizer/watcher):

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\import_jibri_recording.py `
  --recording-directory "C:\private\jibri\recording-directory" `
  --permissions-confirmed
```

The importer accepts only a child of `JIBRI_RECORDINGS_DIR`, exactly one MP4 or
WebM, a completed EKEEKRTA session and confirmed institutional permission. It
copies the file to opaque private storage and queues the processing worker:

```powershell
.\.venv\Scripts\python.exe scripts\run_recording_worker.py --max-jobs 10
```

After finalization, the trainer can choose **Share with learners** on the batch
page. An operator may pass `--share-with-learners` at import if the institution
has already approved sharing that class. Unshared imports and earlier recordings
remain private. The normal processing worker does not send media to Google Drive.

If Jibri does not retain the custom metadata in its JSON, pass the authenticated
EKEEKRTA session explicitly with `--session-id`. Do not infer it from a display
name or accept it from a public browser callback.

## Not optional before a real class

Verify DNS, HTTPS, JWT rejection, firewall rules (including the JVB media port),
NAT/CGNAT, recording consent, retention and deletion, disk monitoring, and
backups. Test two real devices on separate networks first, then run classes
of 10, 30, 75 and 150 using realistic student mute and instructor audio/screen
sharing. Repeat with the expected number of concurrent classes and recording
enabled if required. Track join failures, packet loss, screen-share quality,
CPU, RAM and peak upload. Record the exact CPU, sustained upload, public IP
availability, domain, host disk speed and expected concurrency before sizing
production. Treat 150 students per class as a target pending those tests.
