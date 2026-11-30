### The op help names both item id forms: `tests/retire-own.sh` (one pinned help line changed, Mon Nov 30th 2026)

`sala op --help` lists the reason door as `op revive --only NAME… --item NAME#N (or board#N) --from YOU`, the same wording the spawn and side help already use. The help check in `tests/retire-own.sh` now pins that line instead of the older `--item board#N` one. No new check; the accepted ids are unchanged.

`spawn`'s usage and help text (`lib/spawn.sh`, the `--side` forms) now names `NAME#N (or board#N)` too, the same wording as `op` and `side`. The `--item` check itself is unchanged.
