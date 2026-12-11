### `tests/agentnames.sh`: a project's agent-name prefix and front agent come from the project record, not from an agent's name (Fri Dec 11th 2026)

A record entry may carry `agent_prefix`; sala reads it instead of cutting `-main` or `-engineer` off the front agent's or lead's name.

- With the field, renaming the front agent, the lead and an agent that is neither (together, and each alone) leaves every answer unchanged: the stem (`project_record_agent`'s fifth line), `project_for_name`, `agent_role_word`, the register command's role, `side_prefix`, the suggested name's prefix, and `project_front_of_prefix` (which names the renamed front agent). The checks for the combined rename fail on the old code.
- Without the field, five shapes of project (a `-main` front and an `-engineer` lead, a lead alone, two `-main` fronts, a front that is no `-main`, a lead with no ending) give the stem and the owner of a new name that the old rule gave; a prefix that is no name (a number, blank, padded, with a space) is read as none.
- `agent_role_word` and `register_cmd` called with a namer alone still cut the ending, as their older callers do.

Not covered: the reply of `op_tell` to a retired project-name pane (its lookup, `project_front_of_prefix`, is covered, the tmux push is not), and `unregistered_tick`'s and `rename_side_plan`'s calls (they pass the same two lines the checked ones do).
