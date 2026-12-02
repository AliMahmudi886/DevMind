import argparse
from getpass import getpass
import re
import time
from urllib.parse import urlsplit

import httpx

LOGIN = "https://github.com/login"
DEVICE = LOGIN + "/device/code"
VERIFY = LOGIN + "/device"
EXCHANGE = LOGIN + "/oauth/access_token"

def proof(client, client_id):
    headers = {"Accept": "application/json"}
    response = client.post(DEVICE, data={"client_id": client_id}, headers=headers)
    response.raise_for_status()
    device = response.json()
    code, shown = device.get("device_code"), device.get("user_code")
    expiry, interval = device.get("expires_in"), device.get("interval")
    if (device.get("verification_uri") != VERIFY or not isinstance(code, str)
            or not isinstance(shown, str) or not re.fullmatch(r"[A-Z0-9-]{4,24}", shown)
            or type(expiry) is not int or type(interval) is not int or expiry <= 0 or interval <= 0):
        raise RuntimeError("GitHub did not issue a valid device authorization.")
    print(f"Open {VERIFY} in your browser and enter the code {shown}. Confirm using the repository admin account.")
    end = time.monotonic() + min(expiry, 900)
    frequency = max(5, interval)
    while time.monotonic() + frequency < end:
        time.sleep(frequency)
        response = client.post(EXCHANGE, data={"client_id": client_id, "device_code": code,
                                               "grant_type": "urn:ietf:params:oauth:grant-type:device_code"},
                               headers=headers)
        response.raise_for_status()
        data = response.json()
        token = data.get("access_token")
        error = data.get("error")
        if isinstance(token, str) and token:
            return token
        if error == "slow_down":
            received = data.get("interval")
            frequency = max(frequency + 5, received if type(received) is int else 0)
        elif error != "authorization_pending":
            raise RuntimeError("GitHub device authorization did not complete.")
    raise RuntimeError("GitHub device authorization expired.")

def main():
    parser = argparse.ArgumentParser(description="Connect one GitHub public sandbox repository to local DevMind.")
    parser.add_argument("--client-id", required=True, help="GitHub App Client ID, distinct from its numeric App ID")
    parser.add_argument("--installation-id", type=int, required=True)
    parser.add_argument("--repository", required=True, help="GitHub owner/name of the selected public sandbox repo")
    parser.add_argument("--local-url", default="http://127.0.0.1:3000")
    args = parser.parse_args()
    base = urlsplit(args.local_url)
    if base.scheme != "http" or base.hostname != "127.0.0.1" or not base.port or (
        base.path not in ("", "/") or base.query or base.fragment or base.username or base.password
    ):
        parser.error("--local-url must be a loopback http://127.0.0.1:<port> URL.")
    if not re.fullmatch(r"[A-Za-z0-9._-]{6,80}", args.client_id) or args.installation_id <= 0:
        parser.error("Use a valid Client ID and numeric installation ID.")
    key = getpass("Local DevMind owner key: ")
    if len(key) < 32 or not key.isascii():
        parser.error("Use the configured high-entropy ASCII owner key.")
    try:
        with httpx.Client(timeout=12, follow_redirects=False, trust_env=False) as client:
            token = proof(client, args.client_id)
            response = client.post(args.local_url.rstrip("/") + "/api/github/connect",
                                   headers={"Authorization": "Bearer " + key, "X-DevMind-GitHub-Proof": token},
                                   json={"installation_id": args.installation_id, "repository": args.repository})
            if response.status_code != 201:
                detail = response.json().get("detail")
                raise RuntimeError(detail if isinstance(detail, str) else "DevMind rejected the enrollment.")
            data = response.json()
            print(f"Connected {data['repository']} and queued its first immutable scan.")
    except (httpx.HTTPError, ValueError):
        parser.exit(1, "Could not finish enrollment. Check the local DevMind app and GitHub settings.\n")
    except RuntimeError as error:
        parser.exit(1, str(error) + "\n")

if __name__ == "__main__":
    main()
