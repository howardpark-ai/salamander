### `tests/singlewriter.sh`: new, 22 (Tue Dec 1st 2026)

The three pages most pull requests edited (`docs/subcommands.md`, `web/README.md`, `tests/help-snapshot.txt`) are made from part
files now (CONTRIBUTING.md, *Generated files*), and `.github/single-writer-files` lists them. The check that holds the list
(`.github/scripts/single-writer.sh`, a step of `tests.yml`'s `changes` job) runs the generator on the pull request's tree and fails
when a listed file differs afterwards. It guards the pages' bytes, not a session or a draft, so this entry says why it stays: a
hand edit of a generated file, or a part changed without regenerating, would be merged silently and the next regeneration would
drop it.
- the combined pages are their parts one after the other, byte for byte, in the order of the names; the list names only paths that
  exist; the check passes on a clean copy of this tree.
- a hand edit of each generated file (`docs/subcommands.md`, `web/README.md`, `tests/help-snapshot.txt`, a per-screen help file), a
  deleted one, and a help file added by hand each fail with the file named and the regenerating command printed, and the command
  makes the check pass.
- a part edited, or a part added at its own number, without regenerating fails; with the command run it passes and the page holds the
  text at the part's place.
- a part with no final newline stops the generator, and so does a file in a parts folder not named `NNN-<words>.md` (a stray
  `README.md` in each folder); a listed path the generator does not make exits 2.
- `tests/help-snapshot.sh` also compares `tests/help-snapshots/` (one file per screen) with the regenerated help, and `--update` writes
  them with the combined file; the combined file's bytes did not change by the move.

Everything runs on a throwaway copy in a locked temporary folder (about 20 s, no tmux, no network).
