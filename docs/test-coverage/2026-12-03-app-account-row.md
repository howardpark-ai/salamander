### The menu's account row names the app's signed-in account: `web/tests/test_app_google.py` (+4 tests) (Thu Dec 3rd 2026)

The cause: `GET /api/account` asked the sign-in proxy's userinfo with the request's gate cookies only. The Android app's WebView signs in natively and carries sala's own `__Host-sala_app` cookie and no gate cookie, so the row read "not signed in here" while the app's own panel said signed in and chat worked. `Account.answer` now falls back to the address of the app cookie (`AppGoogle.email_of_cookie`, only when the app sign-in is on) when the gate gives none. The gate's answer still wins when there is one.

New (the real app in process, the account source pointed at a socket nobody listens on, so only the app cookie can name the account):
  - a request with the app cookie and no gate cookie gets the signed-in address and `source: true` (failed before the fix: the address was null);
  - a request with no cookie, an unrelated cookie, an empty app cookie, a forged signature or an expired session gets a null address;
  - an app cookie sent to a server whose app sign-in is off gets a null address;
  - with no account source set the answer is still `{"email": null, "source": false}` for an app cookie.

Pins changed: none.

Not covered, and why: the menu drawn for the app (`test_account_ui.py` is browser-only and unchanged; the page reads the same JSON); a request carrying both a gate cookie and an app cookie (the gate's answer is tried first, covered by the existing gate tests, the order is one `or`).
