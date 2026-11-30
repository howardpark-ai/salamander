### The printed retire and register hints run through the key wrapper: `tests/retire.sh` +1 (plus 2 on existing checks), `tests/spawn.sh` +1, `tests/unregistered.sh` +1 (Mon Nov 30th 2026)

Every command sala prints for a person to run (`ask again`, `take it off with`, the blind forget-row warning, the `REGISTER:` command, the unregistered-agent post) goes out through `python3 <lib/stackshot_form.py> run <client.py> post …`, so the call carries sala's own key instead of the machine token.

Kept: the `retire` blind warning and the `forget-row` blind warning (`tests/retire.sh`) each also check that the printed command has the wrapper and not the bare `python3 <client> post project-agent-retire`; a forget-row against a stub that answers 502 checks the same for the `ask again` hint (new, +1); `tests/spawn.sh` checks the `REGISTER:` command the same way (+1) and `tests/unregistered.sh` the post's command (+1).

Changed: the register-command literals in `tests/spawn.sh` and `tests/stackshotpath.sh` begin `python3 <repo>/lib/stackshot_form.py run ~/stackshot/…`.

Not covered: the web form's copy of the `REGISTER:` block, which the web suites feed from a fake spawn.
