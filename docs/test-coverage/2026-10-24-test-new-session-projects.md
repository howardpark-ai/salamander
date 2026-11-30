### `web/tests/test_new_session_projects.py`: new, 79 (Sat Oct 24th 2026); 84 after the all scope

Added with the *all* scope: `all` is accepted as the scope of the list query alone (trimmed and lowercased like the
others; the rows of every scope by key, each with its own `scope`, the hidden matches of every scope with a query; `scopes` stays work, home and lab even if stackshot sends `all` in it), and refused as the scope of `post project` and
`post project-list` (400, the error naming work, home and lab only, nothing reaching stackshot); `all;id`, `all,work` and
`ALL!` stay refused for the query (the old case that expected `all` refused now stands for these). Retired projects: with
`fake_stackshot.retired_rows()` (`status: archived` in any case, `retired: true`, one hidden, and one row with no mark) the
marked rows never reach the page, listed or hidden, and the unmarked one still does ("do not invent other filtering");
`clean_projects` keeps rows with another status, `retired: false`, a `null` status or a string "true". Not checked: that stackshot ever sends such a mark.

The server half of the scope picker (`web/src/sala_web/projpick.py` and its routes; `web/README.md`, *New session* and the
API table). What a wrong answer costs is a project, a page or an agent the owner did not ask for, a stackshot call under
another label than `sala-web`, a token or the stackshot address shown to the page, or a page left waiting for an answer that a proxy cut at its request timeout. Every call goes to `web/tests/fake_stackshot.py`, a real HTTP server on 127.0.0.1 that
answers in stackshot's shapes (client.py, server.py) and refuses a `project-agent` that no project or list call of label
`sala-web` has marked; nothing reaches the live stackshot, a page store or a session. List proxy: the scope's rows reduced to
the fields the form uses, a query passed on, a bad scope (a capital, a path, `all` joined to anything) or a query off the shape refused
before stackshot, a stackshot 4xx, 5xx, a bad JSON body or no server answered as 502 in words with no token or address in
it. Token: the file read each call, a missing or empty token file said as such, a bearer header the fake checks, no token in
any response, log line or record. New project: 202 with a job id, the job polled to done with the page's key, a second
start while one runs 409, the stackshot refusals (409 exists, 502 page store, 400, unreachable) kept on the job with their
words, the job kept an hour and 20 at most. Bodies: the unknown field (a `sender` from the page among them) refused, a key
or ref off the shape, a title with a control character refused and one with line breaks collapsed to spaces, a scope outside work, home and lab, a non-object. List again and project-agent: the label always `sala-web`, `front` and `role`
passed on, the mandate one line of at most 600 characters, `pageOwed` and `pageYaml` returned, stackshot's 403 (the name
proves nothing) answered as `not-allowed`. The POST guards (a cross-origin Origin, text/plain, a body over 16 KB) as for
every POST. After a stackshot change: the owed `page_yaml` is entries only, with no `agents:`
header, when the page has an agents map already (the fake answers so; passed on as it is, the note says which); a 409
"being made" answers as `in-progress` (a wait), not `exists`; a mandate with a control character is refused here with 400
before stackshot. Not checked: the live stackshot and page store.
