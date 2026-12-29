# The releaser on a node

Releases this repository from a machine installed by `contrib/member/install.sh --node`, with a GitHub App that is
installed on this repository and nowhere else. Everything is installed switched off.

## Set up, once

1. `contrib/release-app/install.sh --repo OWNER/NAME --picker /full/path/to/the/picker --unit NAME`
2. `mkdir -m 700 ~/.config/release-app`, then
   `python3 contrib/release-app/register.py --org OWNER --name APP-NAME --public-url https://HOST/release-app --out ~/.config/release-app --notice 'what the App will be able to do'`
3. The owner opens `https://HOST/release-app/`, reads the notice, presses **Continue to GitHub** and **Create GitHub App**, then chooses **Only select
   repositories**, picks this repository and presses **Install**.
4. `python3 contrib/release-app/installation.py check --repo OWNER/NAME`

`install.sh` adds the route `/release-app/*` to the node's HTTPS listener, behind its owner sign-in. A browser reaches
it only through whatever front proxies to that listener, so that front must forward `/release-app/` too.

## The gate

The App's key never leaves `~/.config/release-app`. `gh`, git and both release jobs get a token only from
`installation.py`, which refuses unless the App has one installation, on the owner's account, on this repository
alone, with the permissions registered. A token is kept for 5 minutes at most.

## What runs here

| Job | Unit | Signs in to GitHub with |
| --- | --- | --- |
| Queue ready pull requests, merge and deploy them | `NAME.timer`, `NAME-refill.path` | the App |
| Tag the deployed commit and publish the release | `app-release-daily.timer` | the App |

stackshot's releases do not move here: they keep running where its existing bot token already is, and a stackshot
database change stays its owner's to release. No key of stackshot's comes to this node.

## Add the App to the two rulesets

Not run yet. After the owner has created and installed the App, a session does this through the API, signed in with admin
access to the repository (on the node, `gh` is the App itself, which has none).

1. Read both rulesets, `bot-only-pushes` and `bot-only-tags`: `gh api repos/OWNER/NAME/rulesets` gives their ids,
   `gh api repos/OWNER/NAME/rulesets/ID` each one. Keep both answers.
2. For each, `gh api -X PUT repos/OWNER/NAME/rulesets/ID --input FILE`, where FILE holds only `bypass_actors`: every
   entry just read, unchanged, plus `{"actor_id": APP_ID, "actor_type": "Integration", "bypass_mode": "always"}`.
   `APP_ID` is the `id` in the node's `app.json`.
3. Read both again. The one new entry is the only difference; nothing else changes, in these rulesets or any other.

If the API refuses, stop and report its text.

## Before switching on

Each of these is needed and none is done by `install.sh`.

- The picker takes `--only OWNER/NAME`. Without it both units fail on their arguments, so nothing is released.
- The picker's own needs: the release engine checkout (`~/stackshot`), a board sign-in for the autonomy check, and the
  public scan with its private list.
- The daily release needs its deny list (`lib/release-daily.sh`).
- Not tried: merging a pull request that changes `.github/workflows`. The App has no `workflows` permission, and GitHub
  may refuse it such a merge or push; then someone else merges those. The permission is left out because it would let
  the App rewrite the checks that gate `main`.
- The App can only read commit statuses. `main` requires the `gate` check alone today; if it comes to require a status
  such as `review` that the releaser has to post, it needs `statuses: write` first.
- The App is added to the two rulesets, as below.
- The same jobs are stopped on the machine that runs them now. That machine's checkout then needs another way to follow
  main, because a release deploys only where it runs.
- A second machine drawing the screens (`SALA_SCREEN_SSH`) is updated over ssh by a deploy. This node has no login
  there unless one is given.

Then set `NAME_LIVE=yes` (upper case) in `NAME.service` and enable the two timers and the path unit. A later
run of `install.sh` writes the units switched off again.
