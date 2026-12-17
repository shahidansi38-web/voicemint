#!/usr/bin/env python3
"""Read-only US Plivo preflight; does not dial, buy numbers or alter VoiceMint."""
import base64
import getpass
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.error
import urllib.request

CONFIG = Path("/etc/voicemint/plivo.json")

def verify(auth_id, auth_token, number):
    if not re.fullmatch(r"[A-Za-z0-9]{5,80}", auth_id):
        raise ValueError("Invalid Auth ID")
    if not auth_token or any(c in auth_token for c in "\r\n"):
        raise ValueError("Invalid Auth Token")
    number = number.removeprefix("+")
    if not re.fullmatch(r"1[2-9][0-9]{9}", number):
        raise ValueError("Enter the purchased +1 US number, digits only")
    token = base64.b64encode(f"{auth_id}:{auth_token}".encode()).decode()
    req = urllib.request.Request(
        f"https://api.plivo.com/v1/Account/{auth_id}/Number/{number}/",
        headers={"Authorization": "Basic " + token, "Accept": "application/json"},
    )
    # Do not follow redirects carrying credentials.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=20) as response:
        result = json.load(response)
    if str(result.get("number", "")).removeprefix("+") != number:
        raise ValueError("Provider returned a different number")
    if result.get("voice_enabled") is not True:
        raise ValueError("Purchased number does not have voice enabled")
    if "UNITED STATES" not in str(result.get("region", "")).upper():
        raise ValueError("US number region could not be verified")
    return number, result

def save_config(auth_id, auth_token, number):
    CONFIG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if CONFIG.parent.is_symlink() or CONFIG.parent.stat().st_uid != os.geteuid():
        raise ValueError("Unsafe configuration directory ownership")
    os.chmod(CONFIG.parent, 0o700)
    with tempfile.NamedTemporaryFile(mode="w", dir=CONFIG.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            os.fchmod(handle.fileno(), 0o600)
            json.dump({"auth_id": auth_id, "auth_token": auth_token,
                       "from_number": "+" + number, "telephone_enabled": False}, handle)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(tmp, CONFIG)
        finally:
            tmp.unlink(missing_ok=True)

def main():
    print("VoiceMint: Plivo US number preflight (read-only; no calls or purchases)")
    if os.geteuid() != 0:
        print("Run as root on the ANSI VPS to save private configuration.")
        return 1
    auth_id = getpass.getpass("Plivo Auth ID (hidden): ").strip()
    auth_token = getpass.getpass("Plivo Auth Token (hidden): ").strip()
    number = input("Purchased US phone number (+1...): ").strip()
    try:
        number, details = verify(auth_id, auth_token, number)
        print("PASS: credentials and owned US voice-enabled number verified.")
        print("Number type:", details.get("number_type", "unknown"))
        print("Monthly rental USD:", details.get("monthly_rental_rate", "unknown"))
        if input("Save private config for the telephone pilot? [y/N]: ").strip().lower() != "y":
            print("Not saved; no changes.")
            return 0
        save_config(auth_id, auth_token, number)
    except urllib.error.HTTPError as exc:
        print("FAIL: Plivo HTTP status", exc.code, "- check credentials, number and account verification.")
        return 1
    except (ValueError, OSError, TimeoutError) as exc:
        # Avoid printing network exception strings or credential-containing URLs.
        print("FAIL:", type(exc).__name__, "- check US number details, connectivity and permissions.")
        return 1
    print("Private config saved at", CONFIG, "(0600).")
    print("Telephone calls remain disabled; no Docker changes, no API charges from calls.")
    print("Next: configure the public HTTPS answer callback and secure WSS media endpoint.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
