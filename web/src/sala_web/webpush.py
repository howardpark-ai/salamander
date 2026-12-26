"""Web Push to the owner's browsers and Android app: the VAPID key (RFC 8292), the message encryption (RFC 8291, aes128gcm), the saved
subscriptions and one send.

Under the state dir, each mode 600:
  push-vapid.pem           this server's key pair, made the first time a page asks for the public key. Only the public key ever leaves
                           this module (`Store.public_key`).
  push-subscriptions.json  [{"endpoint", "p256dh", "auth", "lang", "device", "withdraw"?}], one per browser or app that turned notifications on.
                           "framed" is false for a page on an origin that does not serve the board (else absent). "device" is "app" (the Android app), "phone" (a browser on an Android phone) or "browser" (any other);
                           a record saved before devices were marked has none.

So that a phone does not ring twice, the app's subscription replaces every one that may be a phone browser's (a "phone" one, or an
unmarked one), and while the app has one no "phone" subscription is saved. A "browser" one is never dropped for the app. A desktop
browser whose unmarked record was dropped saves it again, marked, the next time one of its pages loads or comes back into view.

An endpoint is a capability (whoever has it can post to that browser), so no log line holds one: a line names the push service's host.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import SplitResult, urlsplit

import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .apphelpers import log

KEY_FILE = "push-vapid.pem"
SUBS_FILE = "push-subscriptions.json"
CONTACT = "mailto:sala-web@example.com"   # the VAPID `sub` claim: who a push service writes to about these sends
MAX_SUBS = 20                     # the oldest goes when one more comes
ENDPOINT_MAX = 2048
RECORD_SIZE = 4096
TTL_S = 24 * 3600                 # how long the push service keeps a message for a device that is off
JWT_LIFE_S = 12 * 3600
TIMEOUT_S = 10.0
GONE = (404, 410)                 # the push service's "this subscription no longer exists"


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def public_bytes(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(plaintext: bytes, ua_public: bytes, auth: bytes, *, sender: ec.EllipticCurvePrivateKey | None = None, salt: bytes | None = None) -> bytes:
    """The body of a push message for the browser that holds `ua_public` and `auth`: one aes128gcm record (RFC 8291). `sender` and `salt` are
    fresh for every message; they are arguments so that the RFC's own example can be reproduced."""
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    as_public = public_bytes(sender.public_key())
    shared = sender.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public))
    ikm = _hkdf(auth, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    key = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    sealed = AESGCM(key).encrypt(nonce, plaintext + b"\x02", None)     # 0x02: the last record
    return salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(as_public)]) + as_public + sealed


def write_private(path: Path, data: bytes) -> None:
    """`data` at `path`, mode 600, replaced in one step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def public_host(parts: SplitResult) -> bool:
    """Whether an endpoint's host can be a push service's: not `localhost`, and not an address (however it is written) that is loopback,
    link-local, private or otherwise not on the public internet. A name is taken as it is: it is not looked up."""
    if not parts.netloc.isascii() or any(c in parts.netloc for c in "%@\\"):     # urllib can read another host out of these
        return False
    host = (parts.hostname or "").rstrip(".")
    if not host or host == "localhost" or host.endswith(".localhost"):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        try:
            ip = ipaddress.ip_address(socket.inet_aton(host))     # "127.1", "2130706433": a resolver takes these for addresses
        except (OSError, ValueError):
            return True
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast


def device_of(in_app: object, user_agent: str) -> str:
    """What a subscription belongs to. The page inside the Android app says so itself; a browser is a phone's when its user agent says
    both Android and Mobile (an Android tablet's has no "Mobile")."""
    if in_app is True:
        return "app"
    return "phone" if "Android" in user_agent and "Mobile" in user_agent else "browser"


def parse_subscription(doc: object, lang: object = "en", device: str = "browser", withdraw: object = False) -> dict | None:
    """A browser's PushSubscription.toJSON() as the record kept, or None when it is not one: an https endpoint on a public host and the two
    keys of the right size."""
    if not isinstance(doc, dict) or not isinstance(doc.get("keys"), dict):
        return None
    endpoint, p256dh, auth = doc.get("endpoint"), doc["keys"].get("p256dh"), doc["keys"].get("auth")
    if not all(isinstance(v, str) for v in (endpoint, p256dh, auth)) or len(endpoint) > ENDPOINT_MAX:
        return None
    try:
        parts = urlsplit(endpoint)
        point, secret = unb64u(p256dh), unb64u(auth)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
    except ValueError:
        return None
    if parts.scheme != "https" or not public_host(parts) or len(point) != 65 or len(secret) != 16:
        return None
    record = {"endpoint": endpoint, "p256dh": p256dh, "auth": auth, "lang": "ko" if lang == "ko" else "en", "device": device}
    if withdraw is True and device == "app":
        record["withdraw"] = True      # this app closes a notice on a message that shows none (pushwithdraw.py)
    return record


class Store:
    def __init__(self, state_dir: Path):
        self.key_path = state_dir / KEY_FILE
        self.subs_path = state_dir / SUBS_FILE
        self._lock = threading.Lock()

    def private_key(self) -> ec.EllipticCurvePrivateKey:
        """The server's key pair, made and saved on the first call. A saved file that cannot be read raises: it is never replaced, since every
        subscription is bound to the key it was made with."""
        with self._lock:
            try:
                pem = self.key_path.read_bytes()
            except FileNotFoundError:
                key = ec.generate_private_key(ec.SECP256R1())
                write_private(self.key_path, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
                log.info("push: made a new VAPID key pair")
                return key
        return serialization.load_pem_private_key(pem, password=None)

    def public_key(self) -> str:
        """The public key as a page passes it to pushManager.subscribe (applicationServerKey)."""
        return b64u(public_bytes(self.private_key().public_key()))

    def subscriptions(self) -> list[dict]:
        try:
            doc = json.loads(self.subs_path.read_text())
        except (OSError, ValueError):
            return []
        return [s for s in doc if isinstance(s, dict) and all(isinstance(s.get(k), str) for k in ("endpoint", "p256dh", "auth"))] if isinstance(doc, list) else []

    def _save(self, subs: list[dict]) -> None:
        write_private(self.subs_path, json.dumps(subs).encode())

    def add(self, sub: dict) -> bool:
        """Saves a subscription by the one-ring rule in this module's note. False: not saved, it is a phone browser's and the app has one."""
        device, host = sub.get("device"), urlsplit(sub["endpoint"]).netloc
        with self._lock:
            subs = self.subscriptions()
            others = [s for s in subs if s["endpoint"] != sub["endpoint"]]
            new = len(others) == len(subs)
            if device == "phone" and any(s.get("device") == "app" for s in others):
                if not new:
                    self._save(others)
                log.info("push: phone browser not registered, the app has notifications: service=%s", host)
                return False
            kept = [s for s in others if s.get("device") in ("app", "browser")] if device == "app" else others
            self._save([*kept, sub][-MAX_SUBS:])
        replaced = len(others) - len(kept)
        if new or replaced:     # a page saving again what is already held, as each one does when it opens, is not logged
            log.info("push: registered: device=%s service=%s replaced=%d", device, host, replaced)
        return True

    def remove(self, endpoint: str) -> bool:
        with self._lock:
            subs = self.subscriptions()
            kept = [s for s in subs if s["endpoint"] != endpoint]
            if len(kept) == len(subs):
                return False
            self._save(kept)
            return True

    def remove_device(self, device: str, who: str | None = None) -> int:
        """Removes every subscription of one device kind ("app", "browser"), of one identity when `who` names it, and returns how many went. The file is
        read on each call, never held."""
        with self._lock:
            subs = self.subscriptions()
            kept = [s for s in subs if s.get("device") != device or (who is not None and s.get("who") != who)]
            if len(kept) < len(subs):
                self._save(kept)
            return len(subs) - len(kept)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def send(store: Store, sub: dict, payload: bytes, kind: str, *, topic: str | None = None, urgency: str = "high") -> int:
    """One message to one subscription; the push service's status (0 when it was not reached). A subscription the service says is gone is
    removed. Logs the outcome with the kind of event and the service's host, never the message or the endpoint."""
    host = urlsplit(sub["endpoint"]).netloc
    try:
        key = store.private_key()
        parts = urlsplit(sub["endpoint"])
        token = jwt.encode({"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + JWT_LIFE_S, "sub": CONTACT}, key, algorithm="ES256")
        request = urllib.request.Request(sub["endpoint"], data=encrypt(payload, unb64u(sub["p256dh"]), unb64u(sub["auth"])), method="POST", headers={
            "Authorization": f"vapid t={token}, k={b64u(public_bytes(key.public_key()))}",
            "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": str(TTL_S), "Urgency": urgency,
            **({"Topic": topic} if topic else {})})
        try:
            with _OPENER.open(request, timeout=TIMEOUT_S) as answer:
                status = answer.status
        except urllib.error.HTTPError as e:
            status = e.code
            e.close()
    except Exception as e:     # the network, a damaged key or subscription: the error's text could hold the endpoint, so only its type is said
        log.warning("push failed: kind=%s service=%s error=%s", kind, host, type(e).__name__)
        return 0
    if 200 <= status < 300:
        log.info("push sent: kind=%s service=%s status=%d", kind, host, status)
    elif status in GONE:
        store.remove(sub["endpoint"])
        log.info("push: subscription gone, removed: service=%s status=%d", host, status)
    else:
        log.warning("push failed: kind=%s service=%s status=%d", kind, host, status)
    return status
