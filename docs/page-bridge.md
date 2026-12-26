# The page contract: the web side

What the web app's pages rely on from the Android app, and what they send it.
The app lives in another repository, which describes its own half in a file of the same name.
`tests/pagebridge.sh` holds the names and message shapes here to the web code, so change both together.

## The user agent token

The app's WebView adds ` salaapp/<version>` to its user agent.
`static/v3.js` and `clientkind.py` read the version with `\bsalaapp\/([0-9][0-9A-Za-z.\-+]*)` and keep its first 24 characters.
`static/address.js` looks for `salaapp/` alone, with or without a version.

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
- The page writes the `push` messages with `JSON.stringify`, with the keys in this order.
- `id` counts up from 1 on each page load.
- `<key>` is the server's public push key, from `api/push/key`.

### App to page

```json
{"type":"push","id":2,"on":true,"subscription":{"endpoint":"...","keys":{"p256dh":"...","auth":"..."}},"withdraw":true,"error":"failed"}
```

- The page matches `type` and `id` to its question, and ignores any other message, text that is not JSON included.
- The page hands `subscription` to the server as it is, and names its `endpoint` to drop it.
- The server reads `endpoint`, `keys.p256dh` and `keys.auth` from it (`webpush.py`).
- A `withdraw` that is true is passed to the server with the subscription.
- When `on` was asked, an `error` of `blocked` shows the blocked line, and any other error or a missing `subscription` shows the failed one.
- The page waits 10 seconds for `status` and `off`, 120 seconds for `on` after a press of the switch, and 30 seconds for `on` as the page opens.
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
- `percent` is rounded and held between -1 and 100, and anything but a number counts as -1.
- `text` is drawn as plain text, cut at 120 characters, and the page draws its own line for the state when it is empty.
- `action` is the button's label, cut at 30 characters, and an empty one hides the button.
- `latest` is cut at 24 characters and goes into the page's own line.
- Runs of white space in `text`, `action` and `latest` become one space.
