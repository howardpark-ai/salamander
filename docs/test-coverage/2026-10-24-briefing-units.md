### Not in this repo: the `briefing-units` provision step (Sat Oct 24th 2026)

The step that installs `contrib/briefing/systemd/` into `~/.config/systemd/user/` lives in a separate provisioning repo,
so its tests live there too (a throwaway HOME with a fake salamander checkout and a fake `systemctl`). Nothing is added to
`tests/briefing.sh` for it. It covers the lean-pair rule (installed only when missing, a
differing copy reported `manual` and never overwritten, the old summary timer not forced on again), a missing checkout
(`skipped`), and check mode changing nothing. Not checked there: a live `systemctl --user`.
