### The app's Sign out and Switch account end the app's session: `web/tests/test_app_google.py` (+5 tests, 1 pin widened) (Fri Dec 4th 2026)

The cause: the menu's two rows pointed at the gate's `/oauth2/sign_out` paths. In the Android app's WebView the account is the app's own `__Host-sala_app` cookie, which the gate's sign-out does not clear, and the gate's sign-in page after it cannot run in a WebView. So Switch account did nothing useful there. `GET /api/account` now answers `/app-signin/signout` for both rows when the address came from the app cookie, and that route expires the cookie and answers a 303 to `/`, where the app shows its own sign-in.

New:
  - an app session gets `/app-signin/signout` for `signOut` and `switch`; a request with no app session keeps the gate's paths;
  - the route answers 303 to `/`, `Set-Cookie: __Host-sala_app=` with `Max-Age=0`, `Secure`, `HttpOnly`, and `no-store`, with a good cookie and with none;
  - the route is a 404 with the app sign-in off.

Pins changed: the 405 table of `test_only_the_documented_methods_answer` and the route set of `web/tests/test_app_signin.py` (`test_the_two_paths_are_the_only_new_routes_and_nothing_stores_to_disk`) gain the new route (GET only).

Not covered, and why: the app's own screen after the 303 (the Android app is not in this repository); a copy of the cookie kept elsewhere stays valid until its expiry (self-contained cookie, stated in the readme).
