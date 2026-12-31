#!/usr/bin/env python3
"""jobdm.py <job>: post the text on stdin through the board's server, for a machine that holds no Slack key.

lib.sh runs it (_bot_post) only when no Slack app token file is there at all. It sends `POST /client/job-dm` with
{job, text} and this machine's client token; the server picks the recipient (the direct message of the member that
token names) and takes only the job names it lists for the token. The address, the token and the Access headers are
found as holds.py beside this file finds them.

Exit 0 = posted; 1 = not posted, one line on stderr (never the text or the token); 3 = no server address or no
token on this machine, nothing sent. BRIEFING_JOBDM_TIMEOUT (seconds, default 45) is the wait for the answer.
"""
import importlib.util
import json
import os
import sys
import urllib.error
import urllib.request


def _holds():
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "holds.py")
    spec = importlib.util.spec_from_file_location("holds", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class NoRedirect(urllib.request.HTTPRedirectHandler):   # the token goes to the server's address and nowhere else
    def redirect_request(self, *a, **k):
        return None


def main(argv):
    if len(argv) != 2 or not argv[1]:
        print("usage: jobdm.py <job>  (the message on stdin)", file=sys.stderr)
        return 2
    holds = _holds()
    url = holds.server_url()
    try:
        tok = open(os.path.join(holds.DIR, "client.token"), encoding="utf-8").read().strip()
    except OSError:
        tok = ""
    if not url or not tok:
        return 3
    text = sys.stdin.buffer.read().decode("utf-8", "replace")
    req = urllib.request.Request(url + "/client/job-dm", data=json.dumps({"job": argv[1], "text": text}).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json", "User-Agent": "sala-briefing"})
    try:
        try:
            holds.access_headers(req)
        except FileNotFoundError:   # a copy of contrib/briefing alone has no web/ beside it, as for the other posts
            pass
        timeout = float(os.environ.get("BRIEFING_JOBDM_TIMEOUT") or 45)
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as r:
            if json.loads(r.read(10_000)).get("ok") is True:
                return 0
        print("bad_response", file=sys.stderr)
    except urllib.error.HTTPError as e:
        print(f"http_{e.code}", file=sys.stderr)
    except Exception as e:  # the exception's text could name the request: its type alone
        print(f"not_reached_{type(e).__name__}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
