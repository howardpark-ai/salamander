### `web/tests/test_lane_rename.py`: new, 10 (awsplatform → aws-platform, Mon Oct 26th 2026)

sala-web's side of the rename: it reads sala's files written before (lane-state.tsv keyed by the old word, lanes.log, lanes.tsv,
lane-default, the registry's lane, the saved sightings in `spend-lanes.json`) and counts them for the new lane, so a month's spend
figure does not lose the messages recorded under the old name; the lane table and the details route answer the old word as the new
lane; a spawn payload from a form loaded before takes it and a wrong word is still refused; `LANE_LABEL` quotes its hyphenated key,
the CSS keeps `.lane-awsplatform` beside `.lane-aws-platform`, and `laneNorm` is run in node; a saved link `#lane=awsplatform`
opens the lane's page in the browser. Not checked: how the pill looks on a screen.
