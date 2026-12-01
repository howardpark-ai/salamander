### `tests/motion.sh`: a bare number given to `motion add --item`, new (Tue Dec 1st 2026)

Why: `--item 2170` was read as the id `2170`, which the board does not know, so the lead-moved refusal never fired and the line was stored under an id the item-closed notice cannot read. A bare number of 1 to 6 digits now becomes `board#N` before the read, the refusal and the stored id.

Held: a bare number on an open item moved by a lead session is refused (exit 2, nothing written); with `--asked` it is added and stored as `board#N`; on an item moved by no lead it is added and stored as `board#N`; a bare number and `board#N` give the same exit code, output and refusal text; seven digits is not changed.
