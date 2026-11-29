#!/usr/bin/env bash
# pr-title-version.sh — ADVISORY: what a pull request's title says about its version impact (CONTRIBUTING.md, *PR title and version*).
# Usage: PR_TITLE='<the title>' .github/scripts/pr-title-version.sh        (or: pr-title-version.sh '<the title>')
# The daily release job reads merged PR titles as Conventional Commits. In 0.x a breaking change is a minor bump and everything else
# a patch. A title is BREAKING when its type carries a `!` before the colon (`feat(web)!: …`) or it holds `BREAKING CHANGE` /
# `BREAKING-CHANGE` in capitals. It is CONVENTIONAL when it reads `type: subject`, `type(scope): subject`, with or without the `!`.
# Prints one line, `bump=<minor|patch> breaking=<yes|no> conventional=<yes|no>`, then the advice on the lines after it. Under GitHub
# Actions (GITHUB_ACTIONS=true) a title that is not conventional also gets a `::warning::` annotation, and a summary of the verdict goes
# to $GITHUB_STEP_SUMMARY when that is set. It never fails the run: exit 0 whatever the title, even an empty one, because it is a hint
# and not a gate. The title is untrusted text: control characters are dropped before it is echoed, so it cannot start a workflow command.
set -u
title=${1-${PR_TITLE-}}
title=$(printf '%s' "$title" | tr -d '\000-\037\177' | cut -c1-200)

re_conv='^[a-z]+(\([^()]+\))?!?: .+'
re_bang='^[a-z]+(\([^()]+\))?!:'
conv=no; breaking=no
[[ $title =~ $re_conv ]] && conv=yes
{ [[ $title =~ $re_bang ]] || [[ $title == *"BREAKING CHANGE"* ]] || [[ $title == *"BREAKING-CHANGE"* ]]; } && breaking=yes
if [ "$breaking" = yes ]; then bump=minor; else bump=patch; fi

shown=${title//\`/\'}
echo "bump=$bump breaking=$breaking conventional=$conv"
if [ "$conv" = no ]; then
    msg="PR title is not 'type(scope): subject', so the daily release counts it as a patch. Add the type, and a '!' before the colon if it breaks something (minor bump)."
    echo "$msg"
    [ "${GITHUB_ACTIONS-}" = true ] && echo "::warning title=PR title and version::$msg"
elif [ "$breaking" = yes ]; then
    echo "Marked breaking: the daily release counts it as a minor bump."
else
    echo "Not marked breaking: the daily release counts it as a patch. If it breaks a caller, put a '!' before the colon."
fi
if [ -n "${GITHUB_STEP_SUMMARY-}" ]; then
    printf 'PR title `%s`: **%s** bump (breaking: %s, conventional: %s). Advisory only.\n' "$shown" "$bump" "$breaking" "$conv" >> "$GITHUB_STEP_SUMMARY"
fi
exit 0
