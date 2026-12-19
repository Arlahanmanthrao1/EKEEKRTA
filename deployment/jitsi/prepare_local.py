"""Prepare a private localhost Jitsi stack and a separate EKEEKRTA environment."""

import argparse
import os
from pathlib import Path
import secrets
import shutil
import tempfile
from urllib.request import urlretrieve


RELEASE = "stable-11509-2"
SOURCE_URL = f"https://github.com/jitsi/docker-jitsi-meet/archive/refs/tags/{RELEASE}.zip"
UPSTREAM_FILES = ("docker-compose.yml", "jibri.yml", "transcriber.yml")
CONFIG_DIRECTORIES = (
    "web/custom-ca", "storage/web", "storage/transcripts", "tmp/web-load-test",
    "prosody/config", "prosody/prosody-plugins-custom", "prosody/custom-ca",
    "storage/prosody", "jicofo/custom-ca", "jvb/custom-ca",
    "jibri/custom-ca", "storage/jibri", "jigasi/custom-ca", "storage/jigasi",
)


def copy_upstream(source: Path, runtime: Path) -> None:
    compose = (source / "docker-compose.yml").read_text(encoding="utf-8")
    if f"JITSI_IMAGE_VERSION:-{RELEASE}" not in compose:
        raise ValueError(f"Expected the official {RELEASE} Compose package.")
    for filename in UPSTREAM_FILES:
        shutil.copyfile(source / filename, runtime / filename)


def write_private_env(path: Path, values: dict[str, str]) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as output:
        for key, value in values.items():
            output.write(f"{key}={value}\n")


def write_environments(runtime: Path) -> None:
    stack_file = runtime / ".env"
    backend_file = runtime / ".env.ekeekrta"
    if stack_file.exists() and backend_file.exists():
        return
    if stack_file.exists() or backend_file.exists():
        raise ValueError("One environment file is missing. Restore it from backup or use a fresh runtime directory.")

    app_id = "ekeekrta-local"
    app_secret = secrets.token_hex(32)
    stack = {
        "CONFIG": "./config",
        "COMPOSE_PROJECT_NAME": "ekeekrta-jitsi-local",
        "COMPOSE_FILE": "docker-compose.yml;localhost.yml" if os.name == "nt" else "docker-compose.yml:localhost.yml",
        "JITSI_IMAGE_VERSION": RELEASE,
        "PUBLIC_URL": "https://localhost:8443",
        "HTTP_PORT": "8180",
        "HTTPS_PORT": "8443",
        "JVB_PORT": "10000",
        "LOCAL_JITSI_MEDIA_IP": "127.0.0.1",
        "RESTART_POLICY": "no",
        "ENABLE_AUTH": "1",
        "ENABLE_GUESTS": "0",
        "AUTH_TYPE": "jwt",
        "XMPP_DOMAIN": "meet.jitsi",
        "JWT_APP_ID": app_id,
        "JWT_APP_SECRET": app_secret,
        "JWT_ACCEPTED_ISSUERS": app_id,
        "JWT_ACCEPTED_AUDIENCES": app_id,
        "JWT_ALLOW_EMPTY": "0",
        "JWT_ENABLE_DOMAIN_VERIFICATION": "1",
        "JWT_TOKEN_AUTH_MODULE": "token_verification",
        "ENABLE_AUTO_OWNER": "0",
        "ENABLE_MODERATOR_CHECKS": "1",
        "ENABLE_P2P": "0",
        "ENABLE_PREJOIN_PAGE": "0",
        "ENABLE_LETSENCRYPT": "0",
        "ENABLE_RECORDING": "0",
        "ENABLE_TRANSCRIPTIONS": "0",
    }
    for key in ("JICOFO_AUTH_PASSWORD", "JVB_AUTH_PASSWORD", "JIBRI_XMPP_PASSWORD",
                "JIBRI_RECORDER_PASSWORD", "JIGASI_XMPP_PASSWORD", "JIGASI_TRANSCRIBER_PASSWORD"):
        stack[key] = secrets.token_hex(24)

    write_private_env(stack_file, stack)
    write_private_env(backend_file, {
        "VIDEO_PROVIDER": "jitsi",
        "JITSI_DOMAIN": "localhost:8443",
        "JITSI_JWT_APP_ID": app_id,
        "JITSI_JWT_APP_SECRET": app_secret,
        "JITSI_JWT_SUBJECT": stack["XMPP_DOMAIN"],
        "JITSI_AUTO_RECORDING_ENABLED": "false",
        "JITSI_LIVE_TRANSCRIPTION_ENABLED": "false",
        "DATABASE_URL": f'sqlite:///{(runtime / "pilot.db").as_posix()}',
        "SECRET_KEY": secrets.token_hex(32),
        "ALLOWED_ORIGINS": "http://127.0.0.1:5175,http://localhost:5175",
    })


def main() -> None:
    script_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=script_dir.parents[1] / ".work" / "self-hosted-jitsi")
    parser.add_argument("--upstream", type=Path, help="Already extracted official pinned release")
    args = parser.parse_args()
    runtime = args.runtime.resolve()
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)

    if args.upstream:
        copy_upstream(args.upstream, runtime)
    elif not all((runtime / filename).exists() for filename in UPSTREAM_FILES):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "jitsi.zip"
            urlretrieve(SOURCE_URL, archive)
            shutil.unpack_archive(archive, temp)
            copy_upstream(Path(temp) / f"docker-jitsi-meet-{RELEASE}", runtime)
    shutil.copyfile(script_dir / "localhost.yml", runtime / "localhost.yml")
    for directory in CONFIG_DIRECTORIES:
        (runtime / "config" / directory).mkdir(parents=True, exist_ok=True)
    role_module = "mod_ekeekrta_member_role.lua"
    shutil.copyfile(script_dir / role_module, runtime / "config" / "prosody" / "prosody-plugins-custom" / role_module)
    interface_config = "custom-interface_config.js"
    shutil.copyfile(script_dir / interface_config, runtime / "config" / "web" / interface_config)
    appearance_config = runtime / "config" / "web" / "custom-config.js"
    if not appearance_config.exists():
        shutil.copyfile(script_dir / "classroom-appearance.js", appearance_config)
    write_environments(runtime)
    print(f"Local Jitsi runtime prepared at {runtime}")
    print("In that directory, run: docker compose up -d")


if __name__ == "__main__":
    main()
