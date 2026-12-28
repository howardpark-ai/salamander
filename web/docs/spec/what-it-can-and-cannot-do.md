## What it can and cannot do

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_chat_links.py`, `test_md_rules.py`, `test_md_images.py`, `test_sent_images.py`, `test_overview.py`, `test_prefs.py`

- **It creates sessions only through the New session form, and only via sala's queue (`sala op spawn`, [*New session*](new-session.md); the form also asks stackshot to make a project and its page, or to list one again, and to add the
  agent to the project, before it queues the session); it never kills, renames or restarts a tmux session, window or pane, or a Claude session, and it
  never starts one itself.** The only write to tmux is a paste plus Enter into the selected session's own pane
  (`tmux load-buffer`, `tmux paste-buffer -p`, `tmux send-keys Enter`), the keys that empty that pane's input box when the page's
  *Replace* asks for it (`tmux send-keys` of `C-u`, `End` and `Delete`, nothing else; below), or one keypress answering a dialog open
  there (below), and Ctrl+X Ctrl+S for *Send now*, in the one case where it loses nothing (below). Everything else is read-only (`display-message`, `capture-pane`). **The one exception is the shell
  drawer's own session, `SALA_SHELL_SESSION` (default `sala-shell`; *The shell drawer*):** the app makes that one tmux session itself
  (`tmux new-session -d -s <SALA_SHELL_SESSION> bash -l`, only when it does not exist) and sends fixed key names to it
  (`tmux send-keys`, an allowlist, never free text). It is a plain bash, never a Claude pane, and nothing here reads or
  sends to any other session through it.
- Before pasting, it checks that:
  1. the pane on record (`%N` from the session's `tmux` field) exists and its process is the session's pid or an
     ancestor of it, because a `%N` alone does not say which tmux server it is on (a probe on a private server
     records `%0` too);
  2. the pane shows Claude Code's input box (a `❯` line between two horizontal rules). A rule is a line that is
     mostly `─`, or one that starts with a run of `─` (3 or more) and ends with one or more, around up to three
     labels (a short label, or one word up to 64 characters, which is how a session name reads) separated by runs of
     2 or more `─`, since Claude Code draws the session name in the rule above the box, with `↑ N more` in front of
     it once a long message has scrolled the box, and a long name or a narrow pane leaves little of the line as `─`. In
     shell mode (after `!` is typed) the box's first glyph is `!`, not `❯`, and a command sent then loses its own
     leading `!` so the box does not get a second one. A long message makes the box scroll: its top rule then says
     `↑ N more` and the `❯` line is out of view, which still counts as a box (holding text) when a rule closes it, so
     a long message is pasted and submitted like any other. A permission dialog or menu
     has no such box, so nothing is pasted into it. If the pane shows a numbered selection dialog instead (a focused
     `❯ 1. Yes` line and the options `2.`, `3.`... below the last rule above it), a message that is exactly one of
     the option numbers is sent as that one digit (`tmux send-keys <digit>`, no Enter: Claude Code's selection
     dialogs pick an option on its number key), and `esc` is sent as Escape (cancel). Anything else, a number not
     offered, or an image, is refused with the options listed ("a dialog is open in the pane: answer with one of 1,
     2, 3, or esc; nothing sent"). The page drops the message bubble of an answer and says what it sent;
  3. the input box is empty. Dim text is the placeholder suggestion and counts as empty, and so does the placeholder's first character, which Claude Code draws reverse-video as the cursor cell just before the dim rest. If the owner (or anything
     else) left text there, the send is refused with 409 "pane input box is not empty; nothing sent", and the answer carries
     what the box holds: `boxText` (the lines as the owner typed them, without Claude Code's two-space indent), `boxHidden`
     (lines are out of view in the pane) and `boxChanged` (false here). **A send never clears the box by itself** (the outbox does, below: an ordinary message goes through it). The page's
     failed bubble shows `boxText` and offers *Replace* beside *Retry* and *Edit*; Replace sends the same message again with
     `"replace": "<the text it showed>"`. The server then reads the box again: when it still equals `replace` exactly, it
     empties it and pastes the message into the empty box as any send does; when it differs, the answer is a new 409 with the
     box's new text (`boxChanged: true`) and **nothing is cleared or typed**, so the user decides again on what is there now.
     The box is emptied with `Ctrl+U`, which in Claude Code deletes from the cursor to the start of its line and, at a line's
     start, the newline before it (a box of N lines takes 2N-1 presses from its end; measured on Claude Code 2.1.330 in a
     pane of its own, nothing submitted), with `End` when the cursor sits inside the text and `Delete` when text lies after
     it. The box is read after every key and the keys stop as soon as it reads empty (also with no blank row left behind,
     which would start the message on a second line). After 120 keys, or when no key changes the box, or when the box goes
     away, the answer is a 409 ("... nothing typed") and the message is **never pasted into a half-cleared box**. `Ctrl+C` is
     not used: it also stops a running turn. What `Ctrl+U` removes stays in Claude Code's kill buffer (`Ctrl+Y` in the pane
     pastes it back). The numbered-dialog answers and the shell-mode (`!`) handling below run on the emptied box as on any
     other. sala's own `tui_send` (the typed commands of the shell scripts) is not this path and still refuses a box with
     real text.
     Apart from Replace, the one exception is the page's *Retry* of a message that failed (the request carries `"retry": true`): when the
     box already holds that very message (equal to it, ignoring whitespace), it is not pasted again, only Enter is sent.
     A box that shows only part of a long message counts when the part is at least 12 characters and its own rule says
     that side is hidden: its tail when the top rule says `↑ N more`, its head when the bottom rule says `↓ N more`,
     a slice from the middle when both do. A fully visible box must equal the message, so the owner's own shorter
     text, even when it is the head or tail of the retried message, is never submitted. Any other text in the box is
     still refused (with its text, for Replace).
     **When the screen cannot be read as a box, the pane's mod is asked what the box holds** (`modbox.py`). A box that scrolled, or a
     layout the reader does not know, reads "missing" after the paste (the message is in the pane, unsent), and before it a Retry
     of that message found no box either. The in-session mod (`mod/`, loaded into every pane sala launches or resumes) answers a
     `draft` request with the prompt box's own text, no screen involved: the server finds the session's registry row
     (`<claude dir>/sessions/<pid>.json`), checks the mod's presence stamp (`$XDG_RUNTIME_DIR/sala/mod/<session id>.json`, else
     `<sala state>/mod/`: present, for that session, version 1 or later, written no earlier than 2 s before the process started,
     the tests sala's shell side makes), pushes one `[sala-mod] draft <id>` line to the session's messaging socket and waits at
     most 2 s for the reply file, without holding the event loop. Enter is pressed only when the screen shows no numbered dialog
     (an Enter would answer it) and the mod's text is exactly what was pasted, compared as a Retry compares (whitespace ignored:
     the box's text has no indent and no wraps). The Enter is logged (`send: the input box was not readable on the screen (paste)
     ...`, or `(retry)`, never the text) and the answer carries `"confirmedByMod": true`. A Retry reaches this only for a message
     with no files and no `replace`. Everything else is refused exactly as before: a pane with no stamp, an old one or an old mod,
     no socket, no reply in time, a reply that is not ok, or any other text. The box's text for a pasted-text chip
     (`[Pasted text #1 +N lines]`), an attached image (`[Image #1]`) or shell mode (the `!` is not part of it) is not the message
     either, so those are refused too. Nothing else asks the mod, and no key is sent but that one Enter.
     **A pane whose mod can fill the box is not read off the screen at all (`modbox.fill`, the mod's `fill` verb).** The screen
     misread the box three times (a scrolled box, a placeholder, a top rule with two labels), so a Send or a Retry first asks the
     mod, through `$.prompt.fill`, with an empty text and mode `insert`: a probe that changes nothing and answers the box's own
     text and whether a dialog holds the keys (`refusal: "dialog"`: the typed dialogs `/model`, `/help`, `/config`, `/resume`,
     `/status`, `/theme`, `/hooks`, `/memory`, `/usage`, `/rewind`, `/plugin`, `/permissions`, the Esc-Esc rewind and the
     permission dialog). The text and the mode go to the mod in a small owner-only file beside the reply
     (`<session id>.<id>.fill.json`, written whole and removed by both sides), never on the socket line, so any text survives
     (newlines, quotes, Korean, emoji, 5 KB); a mod older than the verb answers `unknown` or nothing, which reads as no answer,
     and the send then goes the screen-reading way above, exactly as for a pane with no mod. When the mod answers: (1) a
     refusal `dialog`, or a screen that positively shows something over the box (`tmuxio.overlay`: a numbered dialog with
     nothing under it, or the last line of the screen saying `Esc to cancel` (the model picker on `Alt+P`, the prompt history
     search on `Ctrl+R`) or `Showing detailed transcript` (`Ctrl+O`), all read on Claude Code 2.1.332), is refused in the
     dialog's own words, and a lone option number still answers a numbered dialog; **a screen where no box can be found is no
     reason to refuse**. (2) A draft in the box keeps today's rule: refused with its text for Replace (a pasted-text chip and an
     `[Image #N]` marker count as a draft), cleared first when Replace carries exactly that text, and a Retry of that very message
     presses only Enter. (3) The message is put in with `fill` (mode `replace`: no pasted-text chip comes up, however many lines),
     and the text the box answers is compared with the message after what the CLI does to it (`modbox.normalize`: CRLF to LF,
     zero-width characters, NUL, BEL and ESC dropped, trailing whitespace trimmed); a difference, or a box that did not take
     it, clears the box and the answer is the paste path's 409 "pasted but not submitted". (4) Enter is pressed through tmux
     once. (5) The box is read again through the mod for up to 1.5 s: not holding the message any more means it went in
     (`"confirmedByMod": true`); still holding it means an overlay took the Enter, so the text is cleared, the same 409 is
     answered, and **Enter is never pressed a second time**. Files, a `!` command, a message over 16000 characters and a pane
     already in shell mode are not taken by this path and are pasted as before (a pasted file path becomes an image chip only by
     paste, and a filled `!` line would be sent as a plain prompt). The messages the owner sees are the same ones as before.
- **Older messages load as the chat is scrolled to its top.** A session's chat opens with the last 200 messages of its
  transcript (`TAIL_N`, `transcript.read_tail_page`); the stream's `reset` also carries `before`, a cursor (the byte offset
  in the transcript where those messages begin), and `start` (the file's start is already in). A line at the top of the
  chat is watched (an `IntersectionObserver` on the chat pane, 300 px ahead of the view, so a touch scroll on a phone
  triggers it as well as a wheel): when it comes into reach the page fetches `GET /api/s/<pid>/transcript?before=<cursor>`,
  the 200 messages that end before it and the next cursor (`transcript.read_before`: it reads the file backwards from the
  offset in 1 MB chunks, never whole, with read_tail's parsing), and puts them above the oldest one shown with the
  message in view kept where it was on the screen. One fetch at a time, the line reads *Loading older messages…* while it
  runs, and *Start of this conversation* once the file's start is reached, after which nothing more is fetched. The
  cursor is checked on the server (an integer, within the file's complete lines, at a line's start; else 400), and the
  file is always the session's own: no path comes from the page. A reconnect's reset shows the last 200 again. The
  chat view's stream is asked for with `?backlog=0` (its layer draws the thread from `api/chat/thread`): its reset holds no old message, only the session and the model
  and effort of the last reply that names one. Not
  loaded: an earlier conversation before a `/clear` (another transcript file). A chat opened at a Search result far back
  (*Search*) also has a line at its bottom: `GET /api/s/<pid>/transcript?around=<cursor>` gave the page around the entry with
  `before` and `after` (`transcript.read_around`), and `?after=<cursor>` brings the next newer page (`transcript.read_after`,
  forwards in 1 MB chunks) until `end`, the live end, is reached; the cursors are checked as `before`'s is.
- **A running `!` command.** Claude Code writes a `!` command's output to the transcript
  only when the command ends or times out (a `gh auth refresh` shows nothing while it waits, and its one-time code is only in the
  terminal view), and the chat reads only the transcript. So while a command runs, the stream also watches the pane:
  - *Running* is read from the pane (Claude Code 2.1.312, a pane check: the transcript gets no `<bash-input>` record while
    the command runs, `bash-` lines come only when it ends, and the pane **keeps its input box**, so the two gates of an earlier version, a
    transcript record and a pane with no input box, never held). The pane shows a running `!` command when (1) above the input
    box the nearest line that starts a turn at column 0 is the command's echo `! <command>` (a reply `●`, a tool call `⏺` or a
    prompt `❯` nearer than the echo means something else), (2) under the echo is the `(ctrl+b ctrl+b (twice) to run in
    background)` hint or an elapsed-time line (`+N lines (Ns)`, a bare `(Ns)` after short output, `Running… (Ns)` for a quiet command), and (3) `esc to interrupt` is on the screen under the echo
    (`tmuxio.bang_pane`). A reply, or a model's own Bash call, shows `esc to interrupt` and the same hint but no `! ` echo as its
    nearest turn, so it is not taken for one; a finished command shows neither the hint nor a counter (its fold ends in
    `(ctrl+o to expand)`), and a stopped one is back in a shell-mode box with no `esc to interrupt`. The stream makes one
    `capture-pane` about every 2 s while it is open and nothing is seen running (a `!` command leaves nothing in the transcript
    to say it started), about every 0.75 s while one is. The transcript is a fallback only: if its latest `!` record is a
    `<bash-input>` with no `<bash-stdout>` / `<bash-stderr>` after it (`transcript.bang_running`, kept up to date by `bang_scan`)
    and the pane shows no input box at all, that is a running command too (the screen as `tmuxio.live_text` cuts it), and
    the record's uuid goes into the event; a stale record (three looks that find nothing) costs no more than the 2 s look.
  - The stream sends `event: live` with `{"running": true, "command", "uuid", "text"}` whenever the text changes: `command` from
    the pane's echo, `text` the output lines between the echo and the input box as plain text (`tmuxio.plain`), the last 40
    lines, without the rules, the input box, the footer, the hint and the elapsed-time line (which ticks every second and would
    make every capture a change). When the pane no longer shows it (the output record landed, or the prompt is back) it sends
    `{"running": false}`. A stream that opens or reconnects during a command sends the block right after its `reset`, so a
    refresh shows it again.
  - The page shows it as a block at the bottom of the chat, under the command's line, with a **Stop** button; the
    command's output box (next bullet) replaces it when the command ends: the output record removes the live block in the
    same tick that draws the box, so no frame has both, and the box lands where the live block was, under the command's
    line. Their heights differ (the live block shows up to 40 lines in a scrolling area, the box 12 lines), but both sit at
    the end of the chat, so nothing above them moves.
  - **The output of a finished `!` command shows open.** `transcript.py` turns a
    `<bash-stdout>` / `<bash-stderr>` record into a block of its own kind, `bang_output` (`text`: the stdout, then the stderr,
    clipped at `TEXT_LIMIT`; `truncated`; the page counts the lines). The record holds both tags; the match is greedy and
    anchored on the other stream's tag, so output that contains the closing tag as text is not cut short, and a record with
    an unmatched tag shows its text without the tags. The page draws it under the command's `! <cmd>` line in a box headed
    "Output · N lines" with a **Fold output** button (a `<button>` element, `aria-expanded` carries the state, `aria-controls`
    its body; the label stays the same and an arrow shows the state) that closes and opens it. Up to 12 lines show all of
    it; over 12, the first 12 show and a "Show all N lines" button opens the rest in place (focus moves to the Fold button
    as that button goes). The text is a keyboard-scrollable region (`tabindex="0"`). A clipped output keeps its
    "(truncated)" note; a command that printed nothing shows "(no output)". Everything else that was a "command output" or machine notice stays a closed fold: a slash command's
    output (`<local-command-stdout>`), a message from another session, a task notification.
  - **Stop** posts to `/api/s/<pid>/stop`: Escape into the session's own pane (same pane and ownership check as a send,
    under the same per-pane lock), and if the command still runs a second later, Ctrl-C. Refused with 409 and nothing sent
    when no `!` command runs (the same pane check; a model turn showing `esc to interrupt` is not one: 409
    "no ! command is running in this session; nothing sent"). One Ctrl-C at most per click: Claude Code asks for a second Ctrl-C to exit when its input box is idle.
  - There is no answer box: a running command cannot be answered from the page yet (a send is still refused with "no input
    box in the pane"), and the terminal tab is the way to type to it.
- Sending is allowed while the session is busy: Claude Code queues the prompt.
- Images and files: pasted into the composer, dropped on the page while the composer is on it (on a page without the composer, the chat composer takes no dropped file and does not open it, while a note box on a board page still takes files dropped on it), or picked with the attach button beside it (a file chooser
  for any file; on Android (its user agent) or any touch-first device (a coarse primary pointer, as a tablet whose Chrome sends a desktop agent has) the attach button opens a three-entry menu instead: "Photos and videos" (`#photo-input`,
  `accept="image/*,video/*"`, which Chrome shows as the photo picker), "Files and camera" (`#file-input`, no accept
  list, the chooser with the camera) and "Paste image" (`#attach-paste`: `navigator.clipboard.read()` inside the tap, one
  picture per clipboard item, the same upload path; an empty clipboard, a refused read and a browser with no clipboard API each
  say so in the status line). The menu (`#attach-menu`, `role="menu"`) is a popup over the composer that closes on an
  outside tap, Escape or focus leaving it, and does not move the composer. Android is detected by the user agent
  (`/\bAndroid\b/` on `navigator.userAgent`); every other platform's tap goes straight to the chooser, as before.
  `window.__salaPasteLog` (in the browser console) lists the last 40 `paste`, `beforeinput` and `input` events that carried a
  paste, a drop or a replacement: type, `inputType`, the `kind:type` of each `dataTransfer` item and the number of `<img>` in the editable (no
  file bytes; kept in memory only). It shows what a phone's long-press Paste delivers to the composer. A paste
  or a drop does not reach the composer there). A paste takes its images from `clipboardData.files`, and reads `.items` only when
  files is empty: Chromium makes a new `File` for every `getAsFile()` call (`image.png`, `lastModified` = now), so
  reading both attached two chips for one paste. One gesture is one chip whichever
  events deliver it: the paste event, `beforeinput` and the `<img>` the browser inserts are the links of one chain, and
  a later link skips the bytes an earlier one attached within the second (size and type; two pastes in a row are two
  chips). The window counts from when the later link began, not from the end of its read of the files (a 3000 x 4000 clipboard
  image is encoded as a PNG of 19 MB each time `files` is read, a second or more, which let the next link look like a new
  gesture). One event is one gesture on its own side as well: the image Files of one paste or `beforeinput` that hold the same
  bytes (same type and size, then the bytes compared; a clipboard that offers the picture twice, as `image.png` and under
  another name) make one chip, and files that are not images are never merged (`distinctPictures` in `static/attach.js`;
  `tests/test_paste_one_chip.py`). All three feed the same path: uploaded to `$XDG_STATE_HOME/sala-web/uploads/`
  (default `~/.local/state/sala-web/uploads/`) under a random name, then their paths are pasted with **bracketed paste**. Claude Code turns a bracketed-pasted image
  path into an `[Image #N]` chip; the same path typed with `send-keys -l` stays raw text (tested on Claude Code
  2.1.296). Uploads older than 30 days are deleted at startup.
  **An image always fits.** `addImage` (`static/attach.js`) reads the file's bytes first (`arrayBuffer()`, once more after 150 ms when the
  first read is empty) and says "That image came through empty" when the second is empty too, instead of sending a body the
  server refuses. An image over the server's limit (`max_upload_bytes`, 20 MB) or longer than 4000 px on its long side is then
  redrawn on a canvas, at most 4000 px (under the 4096 px side mobile canvases allow), and re-encoded before it is sent: a PNG
  when any pixel is see-through (JPEG has no alpha), otherwise a JPEG at quality 0.92. Claude scales an image itself, so the session
  sees the same picture. **A big PNG or WebP is re-encoded even within the limit:** one over 5 MB (`limits.reencodeOver`) with no
  see-through pixel goes up as a JPEG, stepping the quality (0.92, 0.85, 0.75, 0.6) toward 5 MB and sending the smallest result
  when none gets there, never a smaller picture for a size the pane shrinks itself. A Ctrl+V of a photo hands over its
  pixels as a PNG (a 3000 x 4000 photo of 5 MB as JPEG is 19 MB as a PNG), and such a PNG never reached the session. Why 5 MB: the
  pane's Claude Code (2.1.330) limits an image to 5 MB as base64 (3.75 MB of bytes) and 2000 px a side, shrinks a bigger one itself
  and refuses it ("Unable to resize image") when that fails. What was seen: a PNG of 19 MB pasted into a pane never reached the model (the send answered 200 and
  the transcript held only the text), and a JPEG of 2.9 MB sent next did; where between those two sizes a pane stops
  attaching, and what inside Claude Code dropped the PNG, was not observed, so 5 MB is the conservative limit read from its code. A PNG that holds a see-through pixel, a
  JPEG and a GIF go up as they are when they fit the limit. A result still over the limit steps the JPEG quality down (0.85, 0.75, 0.6) and then the size (to
  75% a step), and an image that cannot be made to fit under the limit is refused in words ("could not be made small enough to
  attach"). A small image, a file the browser cannot decode but the server takes, and an image whose re-encode would not be
  smaller than a file within the limit go up untouched. A GIF that is shrunk loses its animation (the canvas draws one frame).
  **A refused send or upload is logged.** `send` and `upload` run inside `logged()` (`apphelpers.py`): every answer of 400 or more, and every
  error raised inside, writes one line to stderr (the journal, under systemd) with the request path, the status and the reason,
  e.g. `WARNING:     sala-web: send refused: /api/s/<pid>/send 409 pane input box is not empty; nothing sent`. The reason is the
  response's own `error` text on one line, cut at 300 characters; the text that was typed, the text the pane's box held
  (`boxText`) and the bytes of a file are never written. uvicorn's access line says only "409 Conflict".
  On the page, a failed message's line words the refusal's `why` code in the page's language; an answer with no reason says so ("the server answered 409 Conflict
  and gave no reason") and a request that got no answer says "the connection to the server was lost before it answered".
  The server's own 413 names the limit ("that image is over the limit of 20 MB for one image") for a body that still arrives
  over it. `tests/test_image_shrink.py` (headless Chromium) pins each of these.
- **Any file, not only images.** The attach button's chooser takes everything (on Android the menu's "Files and camera" entry; its "Photos and videos" entry takes only images and videos, and a video it picks is uploaded like any other file, since the server takes any file), a drop takes
  every file, and a paste takes every `File` on the clipboard (`clipboardFiles`; `clipboardImages` is its image subset);
  a png, jpeg, gif or webp keeps the image path above (thumbnail, flat random name, 20 MB). **An on-screen keyboard's
  image** (its clipboard, image suggestions, stickers, GIFs):
  the keyboard hands the editable a `File` of no type or no name, or only in `clipboardData.items`. A file with no name
  is named `pasted-<time>.<ext>` from its type (`.bin` when the type says nothing); a file of no type that is a png,
  jpeg, gif or webp by its first bytes goes up as an image; and a `beforeinput` whose `File` has no bytes, or no type
  and no real file extension, is left to the browser, whose own `<img>` insertion `liftImage` attaches (a paste event takes every file: the editor cancels a text-less paste itself, so no `<img>` would follow).
  Any other file shows as a
  chip with a generic file icon, its name and its size (the bar and "Uploading 42% of 640 MB" while it goes up, from an
  `XMLHttpRequest`'s progress; "Failed: <reason>" on the chip when it does not), with the same remove button (which
  also stops an upload still going). It goes up as the raw body of `POST /api/upload?name=<its name>` (a file over 32 MiB in
  pieces of 8 MiB through `/api/upload/chunked`, because a proxy in front may refuse one request over 100 MB; the same stored
  file and answer) and is
  **streamed to disk** in 1 MB pieces, never held whole in memory: at most **500 MB** (`max_file_upload_bytes`; the
  page refuses a bigger file before sending it), refused with 413 the moment the running size passes the limit, and
  with 507 when it would leave under **2 GB** free (`min_free_bytes`, checked up front and every 64 MB); the folder
  of a refused or broken upload is removed. Stored as `uploads/<32 hex>/<safe name>`: the folder is random per upload
  (names never collide and a name cannot leave its folder), mode 0700, the file 0600, written as `.partial` and
  renamed when whole. The pane gets the file's full path, like an image's (no chip is drawn for it, so send does not wait
  for one: the reply has `imagesPasted` for images and `filesPasted` for the rest). **The safe name** (`safe_upload_name`):
  Unicode NFC; only the part after the last `/` or `\`; control characters dropped; whitespace and every character that
  is not a letter (any script), digit, `.`, `-` or `_` becomes `_`; runs of `_` become one, runs of dots one dot; no
  leading dot; at most 120 characters and 240 bytes, cut from the stem so the extension (up to 20 characters) stays;
  nothing left means `file`. So `a b(c).pdf` is `a_b_c_.pdf` and the path needs no quoting in the pane. `send` takes the
  reference `<hex>/<name>` back only when `valid_file_ref` accepts it (32 lowercase hex, one `/`, a name
  `safe_upload_name` would have made, no `..`) and the resolved path lies inside `uploads/` and is a file. The owner's
  chat reads a stored file back with `GET /api/upload/<hex>/<name>` (the owner only, like the call record; the same reference check, and
  a path that resolves outside `uploads/` or is no file is refused: 400 for a bad reference, 404 for a missing file). A **video** (`.mp4`,
  `.m4v`, `.webm`, `.mov`) is answered inline with its video type and byte ranges (200, `206` with `Accept-Ranges`, `416` out of range),
  which is what a player seeks with; any other file is answered as a download of type `application/octet-stream`, never as a page, and
  every answer carries `nosniff` and a policy that lets nothing run. In the chat thread the message that carried the file is drawn with the
  file instead of its stored path (the terminal types the path as plain text, so the transcript's copy of the message opens with it, which the
  thread takes off by the store line's `uploads`): a video as a player (`<video controls preload="metadata" playsinline>` whose first
  frame is its poster, as wide as the bubble column and 320 px at most), any other file as a chip with its name that downloads it. A
  waiting message with a file shows the same card, and is marked delivered when the transcript has its row (the path or paths, then the text).
  Not verified: behind an access proxy (the *Hosts* setup) a request body may also be capped by the proxy's own plan, so a file over that size is refused at the edge before it reaches the app, whatever `max_file_upload_bytes` says. The folders are deleted after 30 days (their own mtime), a
  half-written one (holding `.partial`) after one day, by the same prune at startup.
- **Images a session sends show inline in its reply.** A session delivers a file to the owner with the `SendUserFile` tool: the transcript holds
  the paths as the call's input (`files`, `caption`), the file stays on disk. The parser gives an assistant `SendUserFile`
  call one `file_image` block for each png, jpeg, gif or webp among its files (the other files stay in the tool call; the
  caption goes with the first image), and the page draws it under the call, visible with the tool folds hidden: lazy
  loaded, at most 480 px wide and 60% of the screen high, a tap opens the full image in a new tab, the caption under it;
  a file that cannot be served shows "Image not available: <name>". The image comes from `GET
  /api/file-image/<sessionId>/<uuid>/<i>/<k>`: the URL names a place in the transcript (the line, the content block, the
  k-th file of the call) and the server reads the path from there, so a request never carries a path and cannot ask for
  a file the session did not send. What it serves (`sentimages.py`, the uploads route's guard turned around): only
  png, jpeg, gif and webp, by extension and by the file's first bytes (the type sent is the sniffed one; svg and
  everything else is refused); at most 15 MB, a regular file; the real path (links resolved) and the path as written
  both inside an allowed root, the home directory or `/tmp/claude-<uid>` (Claude Code's scratch directory, where the
  sessions write most of what they send; `SALA_WEB_IMAGE_ROOTS` replaces the list, colon-separated), with no component
  below the root that starts with a dot (`~/.ssh`, `~/.config`, `~/.claude`, `~/.local/state`) or that names a token,
  secret, credential, password, key or certificate; every refusal is a plain 404. The answer carries
  `X-Content-Type-Options: nosniff` and a sandboxing `Content-Security-Policy`, `Cache-Control: private, max-age=300`.
  Not shown as an image: a path a reply merely mentions in its text (only the markdown form below draws), the files
  of other kinds a session sends, and an image a tool returns (a screenshot, a Read of an image file): that one is the
  tool result's thumbnail inside the call's fold, as before.
- **A markdown image of a file on this machine shows inline in the reply.** An agent shows the owner an image by writing
  it in its reply text as a markdown image whose destination is an absolute path on this machine, or `~/…`:
  `![a short caption](/srv/demo/work/mockup.png)` (`<…>` around the path when it holds a space). The page draws the
  image at that spot in the reply, lazy loaded, at most 480 px wide and 60% of the screen high and never wider than the
  column (no sideways scroll at 390 px), a tap opens the full image in a new tab, the caption (the text in the
  brackets) under it. Only that form draws: a bare path, a relative path (`shots/a.png`), a link (`[x](/p.png)`),
  and an image in a code block or code span stay text; `http(s)` and `data:` images load from their URL as before; an
  image inside a tool call stays in the call, hidden with the tool calls. The parser gives each local image of an
  assistant text block a URL, `GET /api/md-image/<sessionId>/<uuid>/<i>/<n>` (the line, the text block, the n-th local
  image of that text, counted by `sentimages.md_image_paths`); the server reads the reply's text from the transcript,
  takes the n-th path from it, and serves it with the rules of a sent file above (png, jpeg, gif and webp by extension
  and first bytes, never svg; 15 MB; inside the home directory or `/tmp/claude-<uid>`; nothing under a dot-folder or a
  secret-named one; links resolved before the check). A request carries no path, so a crafted URL reaches no file a
  reply did not name in an image of its own text; a user's text and a narration line name none. When the server
  refuses the file or cannot find it (a 404 whose `error` says why: "file not found", "inside a hidden or secret-named
  folder", "outside the folders that can be shown", "not a png, jpeg, gif or webp image", "file too large"), the reply
  shows one muted line, "image not shown: <reason>", where the image would be, with the caption under it; there is no
  broken-image icon. The refusal text is for this route only; `/api/file-image` still answers a plain 404.

