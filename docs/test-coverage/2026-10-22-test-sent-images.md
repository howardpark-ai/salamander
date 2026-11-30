### `web/tests/test_sent_images.py`: new, 15 (Thu Oct 22nd 2026)

The images a session sends to the owner with `SendUserFile`, shown inline in the chat (`web/README.md`, *What it can and
cannot do*, "Images a session sends"). Neither of the rule's losses applies to how a reply is drawn; what these checks
keep guards the one new way a browser can make this machine read a file: `/api/file-image` serves a file from disk on
the strength of a transcript line, so a path outside the home directory, a hidden or secret-named one, a file that is
not an image or one too large must never reach the page. The line shapes come from a fixture in the CLI's shape (`web/tests/fixtures/send-user-file.jsonl`: a `SendUserFile` call with a png, a docx and a jpg and its result line). Parser: one `file_image` block for each image among the files
(the docx none; the URL's `k` counts every file), the caption once, on the first image; no path anywhere in the block;
the result line stays an ordinary tool result; only an assistant's `SendUserFile` call makes a block (not a `Read`, not
a `files` that is no list, objects with a `path` read, numbers and nulls dropped); `find_sent_file` finds the k-th file
of the block at i of the line with that uuid and nothing for a tool result, a missing block or file, an unknown uuid.
Reader: the four types served by their first bytes (an upper-case extension too); a script, an svg, a text file under an
image's name, an image under a `.txt` or `.svg` name, a pdf and an empty file refused; a path outside the roots, one that
climbs out with `..`, hidden directories and files under a root (`.ssh`, `.config`, `.claude`, `.local/state`), names
that say secret (token, credentials, secrets, password, id_rsa), the root itself and a NUL in the path refused, an
ordinary path served as the control; a link out of the roots, one into a hidden directory under the root and one to a
directory outside refused, one that stays inside served; a relative path read against the line's working directory
(none given: refused; one that climbs out: refused) and `~` against `$HOME`; the size cap at exactly its edge; the default roots (home and `/tmp/claude-<uid>`) and the environment setting that overrides them. Route (the app through a test client): type,
`nosniff`, the sandboxing policy and private caching; the docx, a file number past the call's, a block that is not
there, a tool result, an unknown uuid and no transcript, a non-number and a negative index (never Python's last file),
and a file that has gone, all 404; a transcript that names a file outside the roots, a hidden one, `/etc/passwd.png` or a
`..` path gets no image. Page (headless Chromium at 390 px, dark): the image is in the reply with the tool folds hidden
(the default), `loading="lazy"`, decoded at its natural width, no wider than the screen, no sideways scroll, a link to
the full image in a new tab with `noopener`, the caption under it; an image that does not decode shows "Image not
available: detail.jpg" in place of a broken icon, and so does a file that does not exist. Mutation checked once: with
the hidden and secret test off, three of these fail. Not checked: a real phone (the width is emulated), the tap
opening a new tab, the production service, an image over a slow network (lazy loading is the browser's), and what a live Claude Code does when `SendUserFile` refuses a path.
