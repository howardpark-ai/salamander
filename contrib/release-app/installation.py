#!/usr/bin/env python3
"""The releaser's gate: the release App's key is used only while the App is installed on one repository and nothing else.

    installation.py check  --repo OWNER/NAME                 ask GitHub now; exit 1 and drop any kept token when it is not so
    installation.py token  --repo OWNER/NAME                 print an installation token (checked at most 5 minutes ago)
    installation.py git-credential --repo OWNER/NAME get      answer git's credential request for that repository only

Every token the releaser uses comes through here, so an App installed on a second repository, on all repositories, on a
second account or with other permissions releases nothing. --dir holds what register.py wrote.
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.request

from register import INFO_NAME, KEY_NAME, PERMISSIONS

KEEP_S = 300  # a kept token stands for this long; after it GitHub is asked again


class Refused(Exception):
    pass


def jwt(folder, now):
    """An App JSON web token, signed by openssl (the standard library has no RSA)."""
    def part(value):
        return base64.urlsafe_b64encode(value).rstrip(b"=")

    with open(os.path.join(folder, INFO_NAME)) as f:
        app_id = json.load(f)["id"]
    signed = part(b'{"alg":"RS256","typ":"JWT"}') + b"." + part(
        json.dumps({"iat": int(now) - 60, "exp": int(now) + 540, "iss": str(app_id)}).encode())
    done = subprocess.run(["openssl", "dgst", "-sha256", "-sign", os.path.join(folder, KEY_NAME)], input=signed,
                          capture_output=True, timeout=30)
    if done.returncode != 0:
        raise Refused("the key could not sign")
    return (signed + b"." + part(done.stdout)).decode()


def call(api, path, bearer, post=False):
    req = urllib.request.Request(api + path, method="POST" if post else "GET", headers={
        "Accept": "application/vnd.github+json", "Authorization": f"Bearer {bearer}", "User-Agent": "release-app"})
    with urllib.request.urlopen(req, timeout=30) as answer:
        return json.load(answer)


def checked_token(api, folder, repo):
    """An installation token, only when the App is installed on `repo` and nothing else."""
    owner = repo.split("/")[0].lower()
    bearer = jwt(folder, time.time())
    installs = call(api, "/app/installations?per_page=100", bearer)
    if len(installs) != 1:
        raise Refused(f"the App has {len(installs)} installations, not 1")
    install = installs[0]
    if install["account"]["login"].lower() != owner:
        raise Refused("the App is installed on another account")
    if install["repository_selection"] != "selected":
        raise Refused("the App is installed on all repositories")
    if install.get("suspended_at"):
        raise Refused("the installation is suspended")
    if {k: v for k, v in install["permissions"].items() if k != "metadata"} != PERMISSIONS:
        raise Refused("the installation's permissions differ from the ones registered")
    # not narrowed to the repository: the list below must show everything the installation reaches
    token = call(api, f"/app/installations/{int(install['id'])}/access_tokens", bearer, post=True)["token"]
    reached = call(api, "/installation/repositories?per_page=100", token)
    names = [r["full_name"].lower() for r in reached["repositories"]]
    if reached["total_count"] != 1 or names != [repo.lower()]:
        raise Refused(f"the App reaches {reached['total_count']} repositories, not {repo} alone")
    return token


def kept_path():
    base = os.environ.get("XDG_RUNTIME_DIR")
    if not base:
        raise Refused("XDG_RUNTIME_DIR is not set")
    return os.path.join(base, "release-app.token")


def drop():
    try:
        os.unlink(kept_path())
    except FileNotFoundError:
        pass


def fresh(api, folder, repo):
    drop()  # first: a check that fails leaves no token behind
    token = checked_token(api, folder, repo)
    part = f"{kept_path()}.{os.getpid()}"
    with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump({"repo": repo, "token": token}, f)
    os.replace(part, kept_path())
    return token


def token_for(api, folder, repo):
    try:
        with open(kept_path()) as f:
            if time.time() - os.fstat(f.fileno()).st_mtime < KEEP_S:
                kept = json.load(f)
                if kept["repo"] == repo:
                    return kept["token"]
    except (OSError, ValueError, KeyError):
        pass
    return fresh(api, folder, repo)


def wanted_by_git(repo, lines):
    asked = dict(line.rstrip("\n").split("=", 1) for line in lines if "=" in line)
    path = asked.get("path", "").strip("/").removesuffix(".git")
    return (asked.get("protocol"), asked.get("host"), path.lower()) == ("https", "github.com", repo.lower())


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("command", choices=("check", "token", "git-credential"))
    p.add_argument("operation", nargs="?", help="git-credential's get, store or erase")
    p.add_argument("--repo", required=True)
    p.add_argument("--dir", default=os.path.join(os.path.expanduser("~"), ".config", "release-app"))
    p.add_argument("--api", default="https://api.github.com", help="for tests")
    args = p.parse_args(argv)
    if args.command == "git-credential" and (args.operation != "get" or not wanted_by_git(args.repo, sys.stdin)):
        return 0  # another host or repository: no answer, so another helper may give one
    try:
        if args.command == "check":
            fresh(args.api, args.dir, args.repo)
            print(f"ok: the App is installed on {args.repo} only")
        elif args.command == "token":
            print(token_for(args.api, args.dir, args.repo))
        else:
            print(f"username=x-access-token\npassword={token_for(args.api, args.dir, args.repo)}")
    except Exception as error:  # an answer may hold a token: name the reason or the kind of failure only
        why = str(error) if isinstance(error, Refused) else type(error).__name__
        print(f"release refused: {why}", file=sys.stderr)
        if args.command == "git-credential":
            print("quit=true")  # never fall through to another credential for this repository
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
