# The page contract: the web side

What the web app's pages rely on from the Android app, and what they send it.
The app lives in another repository, where a file of the same name for the app's half arrives with the app change.
`tests/pagebridge.sh` holds the names and message shapes here to the web code, so change both together.

## The user agent token

The app's WebView adds ` salaapp/<version>` to its user agent.
`static/v3.js` and `clientkind.py` read the version with `\bsalaapp\/([0-9][0-9A-Za-z.\-+]*)` and keep its first 24 characters.
`static/address.js` and `static/app.js` look for `salaapp/` alone, with or without a version; `app.js` keeps Android's Back stack for it.
`clientkind.py` searches only the first 200 characters when it says which client a request came from, which `account.py`, `signin_check.py` and `routes_outbox.py` ask.
Its `is_app` searches the whole text, and `applinks.py` uses it to give the app's page `data-boards`.

## `window.salaApp`

A page takes itself to be in the app when `window.salaApp` exists.
It calls `postMessage(string)` and hears answers on `onmessage`.

### Page to app

```json
{"type":"call"}
{"type":"push","do":"status","id":1}
{"type":"push","do":"on","id":2,"key":"<key>"}
{"type":"push","do":"off","id":3}
```

- `call` is sent by the bar's call button, and the page expects no answer.
- `status` is sent as the Settings box is built, and again in the resume below.
- A resume sends `status`, then `on` when the answer says the app's notifications are on.
- The page resumes once the row is drawn and each time it comes back into view, and on a language change while the switch is on.
- A press of the switch sends `on`, or to turn it off `status` first, to learn the subscription to drop, then `off`.
- The page writes the `push` messages with `JSON.stringify`, with the keys in this order.
- `id` counts up from 1 on each page load.
- `<key>` is the server's public push key, from `api/push/key`.

### App to page

```json
{"type":"push","id":2,"on":true,"subscription":{"endpoint":"...","keys":{"p256dh":"...","auth":"..."}},"withdraw":true,"error":"failed"}
```

- The page matches `type` and `id` to its question, and ignores any other message, text that is not JSON included.
- `on` says whether the app's notifications are on; the page reads it only from the answer to `status`, and sets the switch by it on a resume.
- The page hands `subscription` to the server as it is, and names its `endpoint` to drop it.
- The server reads `endpoint`, `keys.p256dh` and `keys.auth` from it (`webpush.py`).
- A `withdraw` that is true is passed to the server with the subscription.
- When `on` was asked, an `error` of `blocked` shows the blocked line, and any other error or a missing `subscription` shows the failed one.
- The page waits 10 seconds for `status` and `off`, 120 seconds for `on` after a press of the switch, and 30 seconds for `on` in a resume.
- An app that does not answer the first `status` gets no notifications row.

## `window.SalaAppBridge`

The app's own update, shown in the web sidebar.
The page uses it when it is an object with a `state` function, and draws no update row otherwise.

| Method | When the page calls it |
|---|---|
| `state()` | to draw the row while the sidebar is open, and takes back the JSON below as a string |
| `check()` | once each time the sidebar opens |
| `install()` | on a press of the row's button |

The page ignores what `check()` and `install()` return.

```json
{"update":"downloading","latest":"1.2.4","percent":50,"text":"...","action":"..."}
```

The page reads these fields and no others.

- `update` is one of `none`, `checking`, `available`, `downloading`, `verifying`, `permission`, `installing`, `failed`.
- `none`, or a word not in that list, draws no row.
- `percent` is rounded and held between -1 and 100, anything but a number counts as -1, and only the page's own downloading line shows it.
- In `text`, `action` and `latest`, each run of white space becomes one space, the ends are trimmed, and anything but a string counts as empty.
- After that, `text` is cut at 120 characters, `action` at 30 and `latest` at 24.
- `text` is drawn as plain text, and when it is empty the page draws its own line for the state, with `latest` in the line for `available`.
- `action` is the button's label, and an empty one hides the button.
