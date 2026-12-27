## The chat session's picture and name

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_profile.py`, `test_profile_ui.py`

The avatar in the header's pill, on the chat session, is a button for the owner. It opens a sheet (a bottom sheet on a
phone, a card on a wide screen) with the picture, the name and a way back to each: **Choose a picture**, **Previous**,
**Remove**, and **Use the default name**. A chosen photo is framed in a round crop (Cropt, vendored under
`static/vendor/cropt/` with its licence; drag, pinch, wheel or the slider) and sent as a 512 px square JPEG. The server
decodes it and writes it again, so no place or other metadata is kept; SVG is refused. A picture placed by hand in
`avatars/` beside sala's config is never written or deleted: the newer of it and the page's last change shows, and
**Remove** goes back to it (the letter is for a session with neither).

The name is at most 10 characters and replaces `SALA_CHAT_NAME` everywhere the page and the notifications draw it; the
session's own name does not change. Both are stored beside sala's config, keyed by the chat session's registry id (`profile/`),
so `sala rename` keeps them; a hand-placed file is addressed by the session's name and the rename moves it.
