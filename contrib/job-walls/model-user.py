#!/usr/bin/env -S python3 -I
"""The IAM user behind a member's walled model jobs, and its access key (docs/units.md "The model's key").

  model-user.py add --member M --board B [--board B ...] [--delete-key older|newer] -- STORE CMD...
  model-user.py remove --member M

`add` makes the user when it is missing, sets its one inline policy, makes a new access key and hands it to
`STORE CMD --board B --member M bedrock` for each board, as an AWS shared credentials file on stdin. The key is in this
process and that pipe only: nothing prints, logs or saves it, and a store command's output is dropped.
The user has one key for all of the member's boards, so each `add` names every one of them: the boards that may hold a
key are recorded as tags on the user, and an `add` that leaves one out is refused.
It runs the `aws iam` CLI with the caller's own AWS sign-in. Exit 0 done, 1 refused or failed, 2 usage.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime

TIMEOUT = 60
POLICY_NAME = "sala-job-model"
BOARD_TAG = "sala-board:"     # one tag on the user for each board whose store may hold a key
POLICY = {"Version": "2012-10-17", "Statement": [{
    "Effect": "Allow",
    "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
    "Resource": ["arn:aws:bedrock:*:*:inference-profile/global.anthropic.claude-*",
                 "arn:aws:bedrock:*::foundation-model/anthropic.claude-*"]}]}
# lib/jobwall.py's rules: a plain name (boards, and the members who go into an account name as they are) and a member
PLAIN = r"[a-z0-9][a-z0-9_.-]{0,60}"
MEMBER = r"\S(.{0,252}\S)?"


class Failed(Exception):
    """What to tell the caller. It never holds anything a key could be in."""

    def __init__(self, text, code=""):
        super().__init__(text)
        self.code = code


def say(text):
    print("model-user: " + text, file=sys.stderr)


def user_of(member):
    """IAM takes 64 characters and tells no upper case from lower, so only a short plain name goes in as it is."""
    if re.fullmatch(PLAIN, member) and len(member) <= 54:
        return "sala-jobs-" + member
    return "sala-jobs--" + hashlib.sha256(member.encode()).hexdigest()[:12]


def aws(*args):
    return subprocess.run(["aws", *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT,
                          env=dict(os.environ, AWS_PAGER=""))


def iam(verb, *args):
    """The reply of `aws iam VERB`. Of a failure only the error's code is passed on, never the CLI's own text."""
    try:
        done = aws("iam", verb, "--output", "json", *args)
    except subprocess.TimeoutExpired:
        raise Failed("aws iam %s did not answer in %d seconds" % (verb, TIMEOUT)) from None
    if done.returncode:
        found = re.search(rb"An error occurred \((\w+)\)", done.stderr)
        code = found[1].decode() if found else ""
        raise Failed("aws iam %s failed (%s)" % (verb, code or "exit %d" % done.returncode), code)
    try:
        return json.loads(done.stdout or b"{}")
    except ValueError:
        raise Failed("aws iam %s gave a reply that is not JSON" % verb) from None


def exists(user):
    try:
        iam("get-user", "--user-name", user)
    except Failed as e:
        if e.code == "NoSuchEntity":
            return False
        raise
    return True


def keys_of(user):
    """The user's access key ids, oldest first."""
    rows = iam("list-access-keys", "--user-name", user)["AccessKeyMetadata"]
    return [r["AccessKeyId"] for r in sorted(rows, key=lambda r: datetime.fromisoformat(r["CreateDate"]))]


def boards_of(user):
    """The boards recorded on the user."""
    tags = iam("list-user-tags", "--user-name", user)["Tags"]
    return {t["Key"][len(BOARD_TAG):] for t in tags if t["Key"].startswith(BOARD_TAG)}


def check_only_ours(user):
    """A user with a group or another policy is not ours to change. -> nothing; raises Failed."""
    if iam("list-groups-for-user", "--user-name", user)["Groups"]:
        raise Failed("%s is in a group; it must have no permission but its own policy. Nothing is deleted" % user)
    inline = iam("list-user-policies", "--user-name", user)["PolicyNames"]
    attached = iam("list-attached-user-policies", "--user-name", user)["AttachedPolicies"]
    if attached or set(inline) - {POLICY_NAME}:
        raise Failed("%s has a policy other than %s. Nothing is deleted" % (user, POLICY_NAME))


def delete_key(user, key):
    iam("delete-access-key", "--user-name", user, "--access-key-id", key)


def new_key(user):
    """-> (the key's id, the credentials file that holds it)."""
    try:
        key = iam("create-access-key", "--user-name", user)["AccessKey"]
        ident, secret = key["AccessKeyId"], key["SecretAccessKey"]
        text = "[default]\naws_access_key_id = %s\naws_secret_access_key = %s\n" % (ident, secret)
        return ident, text.encode()
    except (Failed, KeyError, TypeError) as e:
        why = str(e) if isinstance(e, Failed) else "aws iam create-access-key gave no key"
        raise Failed(why + "; look at the user's access keys, one may have been made") from None


def give(store, board, member, credentials):
    """True: the store took the key (exit 0). False: it did not (exit 1 to 123). None: it may have: it was stopped, or
    ended 124 or above, as `timeout` and `ssh` do when they lose a command that had already written."""
    try:
        done = subprocess.run([*store, "--board", board, "--member", member, "bedrock"], input=credentials,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        say("%s: the store command did not end in %d seconds" % (board, TIMEOUT))
        return None
    except OSError as e:
        say("%s: the store command did not start (%s)" % (board, type(e).__name__))
        return False
    if done.returncode:
        say("%s: the store command exited %d (its output is not shown)" % (board, done.returncode))
    if done.returncode == 0:
        return True
    return False if 0 < done.returncode < 124 else None


def add(member, boards, delete, store):
    if not shutil.which(store[0]):
        raise Failed("the store command is not a program that can be run")
    # the CLI's history file would keep the reply that holds the new key
    if aws("configure", "get", "cli_history").stdout.strip() == b"enabled":
        raise Failed("the AWS CLI's cli_history is enabled and would save the new key: turn it off first")
    user = user_of(member)
    if not exists(user):
        iam("create-user", "--user-name", user)
        say("%s: user made" % user)
    check_only_ours(user)
    keys, recorded = keys_of(user), boards_of(user)
    if recorded - set(boards):
        raise Failed("%s also has the board %s, which would lose its key: name every board (to drop one, remove the "
                     "user and add it again)" % (user, ", ".join(sorted(recorded - set(boards)))))
    if keys and not recorded:
        raise Failed("%s has a key and no recorded board, so who uses it is not known: remove the user first" % user)
    if len(keys) >= 2 and not delete:
        raise Failed("%s has two access keys: say which to delete with --delete-key older|newer" % user)
    iam("put-user-policy", "--user-name", user, "--policy-name", POLICY_NAME, "--policy-document", json.dumps(POLICY))
    if len(keys) >= 2:
        delete_key(user, keys.pop(0 if delete == "older" else -1))
        say("%s: the %s key is deleted" % (user, delete))
    ident, credentials = new_key(user)
    taken, unsure = [], []
    pending = None
    new = [b for b in boards if b not in recorded]
    try:
        # recorded before a store can hold the key, so that no interrupted run leaves one unrecorded
        if new:
            iam("tag-user", "--user-name", user, "--tags", *["Key=%s%s,Value=1" % (BOARD_TAG, b) for b in new])
        for board in boards:
            pending = board
            took = give(store, board, member, credentials)
            pending = None
            if took:
                taken.append(board)
            elif took is None:
                unsure.append(board)
    finally:
        # also on an interrupt: a key that no store can be holding is of no use to anyone
        if not taken and not unsure and pending is None:
            delete_key(user, ident)
            say("%s: no store took the new key, so it is deleted" % user)
    # a board new to the record whose store did not take the key holds none: a mistyped one does not stay
    empty = [BOARD_TAG + b for b in new if b not in taken and b not in unsure]
    if empty:
        iam("untag-user", "--user-name", user, "--tag-keys", *empty)
    if len(taken) < len(boards):
        if taken or unsure:
            say("%s: not every store is known to have taken the new key, so no key is deleted. Boards that did not "
                "take it still use what they had; run add again for all of them with --delete-key" % user)
        return 1
    for old in keys:
        delete_key(user, old)
    say("%s: the new key is stored for %s" % (user, ", ".join(boards)))
    return 0


def remove(member):
    user = user_of(member)
    if not exists(user):
        say("%s: there is no such user" % user)
        return 0
    check_only_ours(user)
    for key in keys_of(user):
        delete_key(user, key)
    try:
        iam("delete-user-policy", "--user-name", user, "--policy-name", POLICY_NAME)
    except Failed as e:
        if e.code != "NoSuchEntity":
            raise
    iam("delete-user", "--user-name", user)
    say("%s: removed, with its keys" % user)
    return 0


def parse(argv):
    """-> the options, with .store the words after `--`. A usage error exits 2."""
    cut = argv.index("--") if "--" in argv else len(argv)
    ap = argparse.ArgumentParser(prog="model-user.py", allow_abbrev=False, description="A member's IAM user for walled model jobs.",
                                 epilog="add ends with: -- STORE CMD...")
    sub = ap.add_subparsers(dest="verb", required=True)
    a = sub.add_parser("add", allow_abbrev=False, epilog="Ends with: -- STORE CMD...")
    a.add_argument("--member", required=True)
    a.add_argument("--board", action="append", required=True)
    a.add_argument("--delete-key", choices=("older", "newer"))
    sub.add_parser("remove", allow_abbrev=False).add_argument("--member", required=True)
    args = ap.parse_args(argv[:cut])
    args.store = argv[cut + 1:]
    if not re.fullmatch(MEMBER, args.member) or not args.member.isprintable():
        ap.error("--member is not a member's name")
    if args.member == "ops":
        ap.error("`ops` is no member: it names a board's operations wall")
    if args.verb == "add":
        if not all(re.fullmatch(PLAIN, b) for b in args.board):
            ap.error("--board is not a board's name")
        if not args.store:
            ap.error("add needs `-- STORE CMD...`")
    elif args.store:
        ap.error("remove takes no store command")
    return args


def main(argv):
    args = parse(argv)
    try:
        if args.verb == "remove":
            return remove(args.member)
        return add(args.member, list(dict.fromkeys(args.board)), args.delete_key, args.store)
    except Failed as e:
        say(str(e))
    except BaseException as e:  # no traceback: nothing an exception carries is shown
        say("stopped by %s" % type(e).__name__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
