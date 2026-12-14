"""Start or pause the isolated NovaBank training project on Docker Desktop."""
import argparse
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "secrets" / "pam"
ENV = FOLDER / "desktop.env"
KEY = FOLDER / "operator"
PROJECT = "novabank-pam-desktop"
URL = "http://127.0.0.1:8095/"
FIELDS = ("NB_PAM_DB", "NB_PAM_CACHE", "NB_PAM_KEY", "NB_PAM_BOOTSTRAP")


def call(*args, capture=False):
    result = subprocess.run(args, cwd=ROOT, text=True, check=True,
                            stdout=subprocess.PIPE if capture else None)
    if capture:
        return result.stdout.strip()


def initialize():
    FOLDER.mkdir(mode=0o700, parents=True, exist_ok=True)
    public = KEY.with_suffix(".pub")
    if not ENV.exists() or not KEY.exists() or not public.exists():
        volumes = call("docker", "volume", "ls", "-q", "--filter",
                       f"label=com.docker.compose.project={PROJECT}", capture=True)
        if volumes:
            sys.exit("PAM volumes exist. Restore the matching desktop.env and operator key pair before starting.")
    if not ENV.exists():
        with open(ENV, "x", encoding="ascii", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
            for field in FIELDS:
                f.write(f"{field}={secrets.token_hex(24)}\n")
    lines = ENV.read_text(encoding="ascii").splitlines()
    if len(lines) != len(FIELDS) or any(
        not re.fullmatch(field + "=[0-9a-f]{48}", line) for field, line in zip(FIELDS, lines)
    ):
        sys.exit("Invalid desktop.env. Restore the original generated file.")
    if not KEY.exists() and not public.exists():
        call("ssh-keygen", "-q", "-t", "rsa", "-b", "3072", "-m", "PEM", "-N", "",
             "-C", "novabank-lab", "-f", str(KEY))
    if not (KEY.is_file() and public.is_file()):
        sys.exit("Incomplete PAM key pair. Restore both operator files.")
    derived = call("ssh-keygen", "-y", "-P", "", "-f", str(KEY), capture=True)
    if derived.split()[:2] != public.read_text(encoding="ascii").split()[:2]:
        sys.exit("Mismatched PAM operator keys.")


def compose(*args):
    call("docker", "compose", "-p", PROJECT, "--env-file", str(ENV),
         "-f", "compose.pam.yaml", "-f", "compose.pam.desktop.yaml", *args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["up", "status", "down"])
    action = parser.parse_args().action
    for name in FIELDS:
        os.environ.pop(name, None)
    if action == "up":
        if call("docker", "info", "--format", "{{.OSType}}", capture=True) != "linux":
            sys.exit("Switch Docker Desktop to Linux containers.")
        initialize()
        compose("up", "-d", "--wait", "--wait-timeout", "600")
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(URL, timeout=30) as reply:
            if reply.status != 200:
                sys.exit("Check the JumpServer web container.")
        compose("exec", "-T", "ops01", "ssh-keygen", "-lf", "/var/lib/novabank/host_ed25519.pub")
        print(f"JumpServer: {URL}   Training asset: 172.30.77.10:22 (nbops)")
    elif action == "status":
        compose("ps", "-a")
    else:
        compose("down")


if __name__ == "__main__":
    try:
        main()
    except FileNotFoundError as error:
        sys.exit(f"Missing file or program: {error.filename}. Check Docker, OpenSSH and secrets/pam.")
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"Desktop PAM stopped ({type(error).__name__}). Check Docker Desktop and the preceding output.")
