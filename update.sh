#!/bin/sh
# Brings this clone of Context Hub up to date with its origin, then copies the kit into your repos and restarts the hub.
#   sh update.sh             fetch what is new, then the two steps after it
#   sh update.sh --restart   only those two: the kit to your repos, and the hub restarted (the files are here already)
# Safe to run again: with nothing new, the kit copied and the hub running this version, it says so and changes nothing.
# After a `git pull` of your own it does what is left: the pull brings the files, not the kit and not the restart.
# It refuses, changing nothing, when the clone has
# uncommitted changes, is not on its default branch, has commits of its own, or can't reach origin. It moves the clone
# forward only (git merge --ff-only), never commits in your repos, and leaves running sessions alone: their terminals
# live in tmux, which a hub restart doesn't touch. The hub's Update button runs this same script.
set -u
here=$(cd "$(dirname "$0")" && pwd -P)
kit=$here/agent-memory-kit
say() { printf '%s\n' "$*"; }
job=$HOME/Library/LaunchAgents/ai.agent-hub.plist
# Two copies on one Mac: the hub runs from one, and updating the other changes nothing you can see. Say which it is.
runs=; [ ! -f "$job" ] || runs=$(/usr/libexec/PlistBuddy -c 'Print :ProgramArguments:1' "$job" 2>/dev/null | sed 's|/hub/server\.py$||')
[ -n "$runs" ] && runs=$(cd "$runs" 2>/dev/null && pwd -P || printf '%s' "$runs")
other=; [ -z "$runs" ] || [ "$runs" = "$here" ] || other="The hub on this Mac runs from another copy: $runs. To update that one: sh $runs/update.sh"
fail() { printf 'update.sh: %s\n' "$*" >&2; [ -z "$other" ] || printf '%s\n' "$other" >&2; exit 1; }
g() { GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=/usr/bin/false GIT_SSH_COMMAND='ssh -o BatchMode=yes -o ConnectTimeout=10' git -C "$here" "$@"; }

[ -d "$here/.git" ] || fail "$here is not a git clone, so there is nothing to update from. Download a new copy instead."
before=$(g rev-parse HEAD)
if [ "${1:-}" != --restart ]; then
  g remote get-url origin >/dev/null 2>&1 || fail "this clone has no origin to update from."
  branch=$(g symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null | sed 's|^origin/||')
  [ -n "$branch" ] || branch=$(g ls-remote --symref origin HEAD 2>/dev/null | sed -n 's|^ref: refs/heads/\([^	]*\)	HEAD$|\1|p')
  [ -n "$branch" ] || branch=main
  current=$(g symbolic-ref --short -q HEAD) || fail "this clone isn't on a branch (a detached HEAD). Run: git -C $here checkout $branch, then sh update.sh again. Nothing was changed."
  [ "$current" = "$branch" ] || fail "this clone is on $current, not $branch. Switch with: git -C $here checkout $branch, then run sh update.sh again. Nothing was changed."
  dirty=$(g status --porcelain --untracked-files=no | head -5 | cut -c4- | paste -sd, - | sed 's/,/, /g')
  [ -z "$dirty" ] || fail "this clone has uncommitted changes, in $dirty. Commit or stash them, then run sh update.sh again. Nothing was changed."

  said=$(g fetch --quiet --no-tags origin "$branch" 2>&1) || fail "couldn't reach origin ($(g remote get-url origin)). git said: $(printf '%s\n' "$said" | grep . | head -1). Nothing was changed; try again when you're online."
  target=$(g rev-parse FETCH_HEAD)
  if [ "$before" != "$target" ] && ! g merge-base --is-ancestor "$target" "$before"; then
    g merge-base --is-ancestor "$before" "$target" || fail "this clone has commits of its own that origin doesn't have ($(g log -3 --format='%h %s' "$target..HEAD" | paste -sd';' - | sed 's/;/; /g')), so it can't simply move forward. To put them on top of the new version: git -C $here pull --rebase origin $branch, then sh update.sh again. Nothing was changed."
    g merge --ff-only --quiet "$target" || fail "git couldn't move the clone forward. Nothing was changed; see git -C $here status."
    say "Updated Context Hub from $(g log -1 --format=%h "$before") to $(g log -1 --format='%h (%cs)'):"
    g log --format='  %h %s' "$before..HEAD"
  fi
fi
head=$(g rev-parse HEAD)

# What is left to do is read from two notes, not from whether this run fetched anything: which commit's kit was last
# copied into your repos (kept in this clone's .git), and which commit the running hub started from (it writes that
# itself). With no note, as after an update by an older update.sh, the step is done once more; both do no harm twice.
synced=$here/.git/context-hub-kit
kit_was=$(cat "$synced" 2>/dev/null)
g cat-file -e "$kit_was^{commit}" 2>/dev/null || kit_was=
started=$(/usr/bin/python3 -c 'import json, os
print(json.load(open(os.path.expanduser("~/.local/state/agent-hub/running.json"))).get("commit") or "")' 2>/dev/null)
kit_due=; [ -n "$kit_was" ] && [ -z "$(g diff --name-only "$kit_was" "$head" -- agent-memory-kit | head -1)" ] || kit_due=1
hub_due=; [ "$started" = "$head" ] || hub_due=1
[ "${1:-}" != --restart ] || hub_due=1
if [ "$before" = "$head" ] && [ -z "$kit_due" ] && { [ -z "$hub_due" ] || [ -n "$other" ]; }; then
  say "Context Hub is up to date ($(g log -1 --format='%h, %cs'))."
  [ -z "$other" ] || say "$other"
  exit 0
fi
[ "$before" != "$head" ] || say "The files are up to date ($(g log -1 --format='%h, %cs')). Finishing what comes after them."

# The kit's files are copied into each repo of each store; a store with a dream in progress is left for later.
stores=$HOME/agent-memory
left=  # a store that couldn't have the kit now, so the next run tries again
if [ -n "$kit_due" ] && [ -d "$stores" ]; then
  say ""
  say "Copying the kit into your repos:"
  no_vcs=$(/usr/bin/python3 -c 'import json, os, sys
try: c = json.load(open(os.path.expanduser("~/.config/agent-hub/config.json")))
except Exception: c = {}
for p in c.get("no_vcs") or []:
    if isinstance(p, str): print(os.path.realpath(os.path.join(os.path.expanduser("~"), os.path.expanduser(p))))' 2>/dev/null)
  for store in "$stores"/*/; do
    store=${store%/}; name=$(basename "$store")
    [ -f "$store/roots.txt" ] || continue
    AGENT_MEMORY_DIR=$store python3 "$kit/scripts/dream_owner.py" >/dev/null 2>&1
    if [ $? -eq 4 ]; then  # dream_owner.py exits 4 while someone is dreaming on the store
      say "  skipped $name: a dream is in progress. When it has finished: sh $kit/sync-kit.sh $name"; left=1
      continue
    fi
    if ! sh "$kit/sync-kit.sh" "$name" >/dev/null 2>"$here/.update-sync.err"; then
      say "  $name was not synced: $(head -1 "$here/.update-sync.err"). Fix that, then: sh $kit/sync-kit.sh $name"
      rm -f "$here/.update-sync.err"; left=1; continue
    fi
    rm -f "$here/.update-sync.err"
    while IFS= read -r repo; do
      [ -n "$repo" ] || continue
      if printf '%s\n' "$no_vcs" | grep -qxF "$(cd "$repo" 2>/dev/null && pwd -P)"; then
        say "  synced $repo (listed in no_vcs: not looked at with git)"
      elif [ -n "$(git -C "$repo" status --porcelain -- scripts .claude CLAUDE.md 2>/dev/null)" ]; then
        say "  synced $repo: its kit files changed; commit them there when you're ready"
      else
        say "  synced $repo: nothing to commit"
      fi
    done <"$store/roots.txt"
  done
elif [ -z "$kit_due" ]; then
  say ""
  say "The kit didn't change, so nothing was copied into your repos."
fi

[ -n "$left" ] || printf '%s\n' "$head" >"$synced"

say ""
if [ -n "$other" ]; then
  say "$other"
elif [ -n "$runs" ]; then
  launchctl kickstart -k "gui/$(id -u)/ai.agent-hub" >/dev/null 2>&1 && say "Restarted the hub (ai.agent-hub). Open pages offer to reload; sessions keep running." \
    || fail "the new version is here, but the hub's launchd job didn't restart. Run: launchctl kickstart -k gui/$(id -u)/ai.agent-hub"
else
  say "Restart the hub to run the new version (stop it and start /usr/bin/python3 $here/hub/server.py). Sessions keep running."
fi
