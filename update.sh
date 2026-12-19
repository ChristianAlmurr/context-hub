#!/bin/sh
# Brings this clone of Context Hub up to date with its origin, then copies the kit into your repos and restarts the hub.
#   sh update.sh             fetch what is new, then the two steps after it
#   sh update.sh --finish    only those two, where they are still due: the kit to your repos, and the hub's restart
# Safe to run again: with nothing new, the kit copied and the hub running this version, it says so and changes nothing.
# After a `git pull` of your own it does what is left: the pull brings the files, not the kit and not the restart.
# It refuses, changing nothing, when the clone has
# uncommitted changes, has commits of its own, or can't reach origin. It moves the clone forward only (git merge
# --ff-only), never commits in your repos, and leaves running sessions alone: their terminals live in tmux, which a hub
# restart doesn't touch. A clone on another branch or a detached HEAD, with no commits of its own, is moved to the default
# branch (its own one fast-forwarded, or a new one made); the branch it was on is left as it was. If its own default
# branch has commits origin lacks, it refuses. The hub's Update button runs this same script.
set -u
here=$(cd "$(dirname "$0")" && pwd -P)
kit=$here/agent-memory-kit
say() { printf '%s\n' "$*"; }
job=$HOME/Library/LaunchAgents/ai.agent-hub.plist
# Two copies on one Mac: the hub runs from one, and updating the other changes nothing you can see. Say which it is.
runs=; [ ! -f "$job" ] || runs=$(/usr/bin/python3 -c 'import plistlib, sys
for word in plistlib.load(open(sys.argv[1], "rb")).get("ProgramArguments") or []:
    if word.endswith("/hub/server.py"): print(word[:-len("/hub/server.py")]); break' "$job" 2>/dev/null)
# A path as it can be pasted into a terminal. Folders are compared with -ef: one folder can be typed in two letter cases.
q() { case $1 in *[!A-Za-z0-9/._-]*) printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")" ;; *) printf '%s' "$1" ;; esac; }
at=$(q "$here"); kit_at=$(q "$kit")
other=
if [ -n "$runs" ] && [ ! -d "$runs" ]; then other="The hub's launchd job points to $runs, which isn't there. To run the hub from this copy: sh $at/install.sh"
elif [ -n "$runs" ] && ! [ "$runs" -ef "$here" ]; then other="The hub on this Mac runs from another copy: $runs. To update that one: sh $(q "$runs/update.sh")"
fi
fail() { printf 'update.sh: %s\n' "$*" >&2; [ -z "$other" ] || printf '%s\n' "$other" >&2; exit 1; }
g() { GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=/usr/bin/false GIT_SSH_COMMAND='ssh -o BatchMode=yes -o ConnectTimeout=10' git -C "$here" "$@"; }

[ -e "$here/.git" ] && gitdir=$(g rev-parse --absolute-git-dir 2>/dev/null) || fail "$here is not a git clone, so there is nothing to update from. Download a new copy instead."
before=$(g rev-parse HEAD)
if [ "${1:-}" != --finish ]; then
  g remote get-url origin >/dev/null 2>&1 || fail "this clone has no origin to update from."
  branch=$(g symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null | sed 's|^origin/||')
  [ -n "$branch" ] || branch=$(g ls-remote --symref origin HEAD 2>/dev/null | sed -n 's|^ref: refs/heads/\([^	]*\)	HEAD$|\1|p')
  [ -n "$branch" ] || branch=main
  # On another branch or a detached HEAD the clone can still move, to the default branch, when that loses nothing: it
  # has no commits of its own (checked below, once the remote is fetched), and the clone's own default branch, if it has
  # one, has none either. The branch it was on is left as it was.
  current=$(g symbolic-ref --short -q HEAD)
  if [ -z "$current" ]; then where="isn't on a branch (a detached HEAD at $(g log -1 --format=%h))"
  elif [ "$current" != "$branch" ]; then where="is on $current, not $branch"
  else where=
  fi
  dirty=$(g status --porcelain --untracked-files=no | head -5 | cut -c4- | paste -sd, - | sed 's/,/, /g')
  [ -z "$dirty" ] || fail "this clone has uncommitted changes, in $dirty. Commit or stash them, then run sh $at/update.sh again. Nothing was changed."

  said=$(g fetch --quiet --no-tags origin "$branch" 2>&1) || fail "couldn't reach origin ($(g remote get-url origin)). git said: $(printf '%s\n' "$said" | grep . | head -1). Nothing was changed; try again when you're online."
  target=$(g rev-parse FETCH_HEAD)
  if [ "$before" != "$target" ] && ! g merge-base --is-ancestor "$target" "$before"; then
    if ! g merge-base --is-ancestor "$before" "$target"; then
      [ -z "$current" ] || [ "$current" = "$branch" ] || fail "this clone $where, and it has commits of its own that origin doesn't have ($(g log -3 --format='%h %s' "$target..HEAD" | paste -sd';' - | sed 's/;/; /g')). Switch with: git -C $at checkout $branch, then run sh $at/update.sh again; $current stays as it is. Nothing was changed."
      keep=keep-$(g rev-parse --short HEAD)
      [ -n "$current" ] || fail "this clone $where, and it has commits of its own that origin doesn't have ($(g log -3 --format='%h %s' "$target..HEAD" | paste -sd';' - | sed 's/;/; /g')). Keep them on a branch, then switch: git -C $at branch $keep HEAD, then git -C $at checkout $branch, then sh $at/update.sh again. Nothing was changed."
      fail "this clone has commits of its own that origin doesn't have ($(g log -3 --format='%h %s' "$target..HEAD" | paste -sd';' - | sed 's/;/; /g')), so it can't simply move forward. To put them on top of the new version: git -C $at pull --rebase origin $branch, then sh $at/update.sh again. Nothing was changed."
    fi
    if [ -z "$where" ]; then
      g merge --ff-only --quiet "$target" || fail "git couldn't move this copy forward. Nothing was changed; see git -C $at status."
    else
      local_was=$(g rev-parse --verify -q "refs/heads/$branch")
      if [ -n "$local_was" ] && ! g merge-base --is-ancestor "$local_was" "$target"; then
        fail "this clone $where, and its own $branch has commits that origin doesn't have ($(g log -3 --format='%h %s' "$target..$local_was" | paste -sd';' - | sed 's/;/; /g')), so it can't simply move there. Run: git -C $at checkout $branch, then git -C $at pull --rebase origin $branch, then sh $at/update.sh again. Nothing was changed."
      fi
      # One step, so a checkout git refuses (a file of yours in the way) leaves everything as it was: the branch is set
      # to the new version and checked out together. Its only commits are ones the new version has (checked above).
      # git won't check out a branch another worktree of this clone has: say which, and change nothing.
      elsewhere=$(g worktree list --porcelain | awk -v want="branch refs/heads/$branch" '/^worktree /{p=substr($0, 10)} $0 == want {print p}' | while IFS= read -r w; do [ "$w" -ef "$here" ] || printf '%s\n' "$w"; done | head -1)
      [ -z "$elsewhere" ] || fail "this clone $where, and $branch is checked out in another worktree, $elsewhere, so it can't switch to it. Update that copy (git -C $(q "$elsewhere") pull --ff-only origin $branch), or switch this one by hand. Nothing was changed."
      said=$(g checkout -q -B "$branch" "$target" 2>&1) || fail "git couldn't switch the clone to $branch: $(printf '%s\n' "$said" | grep . | head -1). Nothing was changed; see git -C $at status."
      if [ -z "$local_was" ]; then
        g config "branch.$branch.remote" origin && g config "branch.$branch.merge" "refs/heads/$branch"
        say "This clone $where. It is on $branch now, a new branch that follows origin's."
      else
        say "This clone $where. It is on $branch now, moved forward from $(g log -1 --format=%h "$local_was")."
      fi
      if [ -n "$current" ]; then say "The branch $current is left as it was, at $(g log -1 --format=%h "$before")."
      else say "The commit it was on ($(g log -1 --format=%h "$before")) is part of the new version."
      fi
    fi
    say "Updated Context Hub from $(g log -1 --format=%h "$before") to $(g log -1 --format='%h (%cs)'):"
    g log --format='  %h %s' "$before..HEAD"
  fi
fi
head=$(g rev-parse HEAD)

# What is left to do is read from two notes, not from whether this run fetched anything: which commit's kit was last
# copied into your repos (kept in this clone's .git), and which commit the running hub started from (it writes that
# itself). With no note, as after an update by an older update.sh, the step is done once more; both do no harm twice.
synced=$gitdir/context-hub-kit
kit_was=$(cat "$synced" 2>/dev/null)
g cat-file -e "$kit_was^{commit}" 2>/dev/null || kit_was=
started=$(/usr/bin/python3 -c 'import json, os
print(json.load(open(os.path.expanduser("~/.local/state/agent-hub/running.json"))).get("commit") or "")' 2>/dev/null)
kit_due=; [ -n "$kit_was" ] && [ -z "$(g diff --name-only "$kit_was" "$head" -- agent-memory-kit | head -1)" ] && [ ! -f "$synced-left" ] || kit_due=1
hub_due=; [ "$started" = "$head" ] || hub_due=1
if [ "$before" = "$head" ] && [ -z "$kit_due" ] && { [ -z "$hub_due" ] || [ -n "$other" ]; }; then
  say "Context Hub is up to date ($(g log -1 --format='%h, %cs'))."
  [ -z "$other" ] || say "$other"
  exit 0
fi
[ "$before" != "$head" ] || say "The files are up to date ($(g log -1 --format='%h, %cs')). Finishing what comes after them."

# The kit's files are copied into each repo of each store; a store with a dream in progress is left for later.
stores=$HOME/agent-memory
left=  # stores that couldn't have the kit now, and why: kept for the page, and the next run tries again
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
      line="$name was skipped: a dream is in progress. When it has finished: sh $kit_at/sync-kit.sh $name"
      say "  $line"; left="$left$line
"
      continue
    fi
    if ! sh "$kit/sync-kit.sh" "$name" >/dev/null 2>"$here/.update-sync.err"; then
      line="$name was not synced: $(head -1 "$here/.update-sync.err"). Fix that, then: sh $kit_at/sync-kit.sh $name"
      say "  $line"; left="$left$line
"
      rm -f "$here/.update-sync.err"; continue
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

if [ -n "$left" ]; then printf '%s' "$left" >"$synced-left"
else rm -f "$synced-left"; printf '%s\n' "$head" >"$synced"
fi

say ""
if [ -n "$other" ]; then
  say "$other"
elif [ -z "$hub_due" ]; then
  say "The hub runs this version already."
elif [ -n "$runs" ]; then
  # A job that isn't loaded can't be kicked, only loaded, which starts it.
  if launchctl kickstart -k "gui/$(id -u)/ai.agent-hub" >/dev/null 2>&1; then say "Restarted the hub (ai.agent-hub). Open pages offer to reload; sessions keep running."
  elif launchctl bootstrap "gui/$(id -u)" "$job" >/dev/null 2>&1; then say "Started the hub's launchd job, which wasn't loaded. If you run the hub by hand too, stop that one."
  else fail "the new version is here, but the hub's launchd job didn't restart. Run: launchctl bootstrap gui/$(id -u) $(q "$job")"
  fi
else
  say "Restart the hub to run the new version (stop it and start /usr/bin/python3 $at/hub/server.py). Sessions keep running."
fi
