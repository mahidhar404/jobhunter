#!/usr/bin/env bash
# Deploy origin/main onto the Orange Pi runtime tree.
#
# The git checkout is /home/yoges/job-hunter-src (read-only GitHub deploy key).
# Runtime data stays in /home/yoges/job-hunter-staging and is never checked in:
# jobs.db, logs/, listings/, resumes/, .env, credentials, profiles, Chrome data.
# Only git-tracked files are copied, and alias_state.json is left on disk
# because it holds address aliases.
#
# Pause:  touch /home/yoges/job-hunter-deploy.pause
# Resume: rm or move that file aside (trash, do not shred).
# Lock:   flock on /home/yoges/job-hunter-deploy.lock (manual work and the timer share it).
# Log:    /home/yoges/job-hunter-deploy.log
#
# On a failed health check the script restores the pre-copy bytes of every
# file it changed, moves the deploy clone back to the previous commit, and
# will not retry that commit until main moves again.

set -u

PATH="/usr/bin:/bin:${PATH:-}"
SRC="/home/yoges/job-hunter-src"
STAGING="/home/yoges/job-hunter-staging"
PAUSE="/home/yoges/job-hunter-deploy.pause"
LOCK="/home/yoges/job-hunter-deploy.lock"
LOG="/home/yoges/job-hunter-deploy.log"
KEY="/home/yoges/.ssh/jobhunter_github_deploy"
BIN_COPY="/home/yoges/bin/pi_deploy.sh"
BACKUP_ROOT="/home/yoges/job-hunter-deploy-backups"
TRASH_ROOT="/home/yoges/job-hunter-deploy-trash"
UNIT_DIR="${HOME}/.config/systemd/user"

export GIT_SSH_COMMAND="ssh -i ${KEY} -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes"

mkdir -p "$(dirname "$LOG")" "$BACKUP_ROOT" "$TRASH_ROOT" /home/yoges/bin

log() {
  printf '%s %s\n' "$(date -Is)" "$*" | tee -a "$LOG"
}

exec 9>"$LOCK"
if ! flock -n 9; then
  log "skip: another deploy holds ${LOCK}"
  exit 0
fi

if [[ -e "$PAUSE" ]]; then
  log "skip: pause file exists (${PAUSE})"
  exit 0
fi

if [[ ! -d "$SRC/.git" ]]; then
  log "fail: missing git checkout ${SRC}"
  exit 1
fi
if [[ ! -d "$STAGING" ]]; then
  log "fail: missing staging tree ${STAGING}"
  exit 1
fi
if [[ ! -f "$KEY" ]]; then
  log "fail: missing deploy key ${KEY}"
  exit 1
fi

if [[ -f "$STAGING/data/jobs.db" ]]; then
  log "jobs.db present (not opened, not copied)"
else
  log "note: ${STAGING}/data/jobs.db is not there; deploy still will not create or delete it"
fi

dirty="$(git -C "$SRC" status --porcelain)"
if [[ -n "$dirty" ]]; then
  log "fail: ${SRC} is dirty; not deploying"
  exit 1
fi

log "fetch origin/main"
if ! git -C "$SRC" fetch origin main >>"$LOG" 2>&1; then
  log "fail: git fetch"
  exit 1
fi

old="$(git -C "$SRC" rev-parse HEAD)"
new="$(git -C "$SRC" rev-parse origin/main)"
log "src=${old} origin/main=${new}"

if [[ "$old" == "$new" ]]; then
  log "skip: already at ${new}"
  exit 0
fi

fail_file="${SRC}/.deploy-failed-sha"
if [[ -f "$fail_file" && "$(tr -d '[:space:]' < "$fail_file")" == "$new" ]]; then
  log "skip: ${new} already failed health; waiting for a newer main"
  exit 0
fi

if ! git -C "$SRC" merge --ff-only origin/main >>"$LOG" 2>&1; then
  log "fail: origin/main is not a fast-forward of ${old}; not resetting"
  exit 1
fi

work="$(mktemp -d /tmp/jh-deploy.XXXXXX)"
trap 'rm -rf "$work"' EXIT

git -C "$SRC" diff --name-only "$old" "$new" > "$work/changed.txt"
git -C "$SRC" diff --name-only --diff-filter=D "$old" "$new" > "$work/deleted.txt"
log "changed=$(wc -l < "$work/changed.txt" | tr -d ' ') deleted=$(wc -l < "$work/deleted.txt" | tr -d ' ')"

needs_restart=0
needs_smoke=0
while IFS= read -r rel || [[ -n "${rel:-}" ]]; do
  [[ -z "$rel" ]] && continue
  case "$rel" in
    *.py) needs_smoke=1; needs_restart=1 ;;
    *.service|deploy/systemd/*) needs_restart=1 ;;
  esac
done < "$work/changed.txt"

if [[ "$needs_smoke" -eq 1 ]]; then
  if [[ -x "$STAGING/.venv/bin/python" ]]; then
    export JOBHUNTER_TEST_PYTHON="$STAGING/.venv/bin/python"
  else
    export JOBHUNTER_TEST_PYTHON="/usr/bin/python3"
  fi
  smoke_db="$(mktemp -d /tmp/jh-deploy-smoke.XXXXXX)"
  export JOBHUNTER_JOBS_DB="${smoke_db}/jobs.db"
  export JOBS_STORE=json
  export JOBHUNTER_LISTING_CONDITIONAL=0
  log "smoke: py_compile + scripts.test_critical_regression"
  if ! (cd "$SRC" && bash "$SRC/scripts/pi_deploy_smoke.sh" "$work/changed.txt") >>"$LOG" 2>&1; then
    log "fail: smoke check failed; moving clone back to ${old} without touching staging"
    git -C "$SRC" reset --hard "$old" >>"$LOG" 2>&1 || true
    printf '%s\n' "$new" > "$fail_file"
    rm -rf "$smoke_db"
    exit 1
  fi
  rm -rf "$smoke_db"
  log "smoke: ok"
fi

pre="${BACKUP_ROOT}/${old}"
mkdir -p "$pre"
: > "$work/added.txt"
while IFS= read -r rel || [[ -n "${rel:-}" ]]; do
  [[ -z "$rel" ]] && continue
  case "$rel" in
    /*|*..*) log "fail: refusing path ${rel}"; exit 1 ;;
  esac
  if [[ -e "$STAGING/$rel" ]]; then
    mkdir -p "$pre/$(dirname "$rel")"
    cp -a "$STAGING/$rel" "$pre/$rel"
  else
    printf '%s\n' "$rel" >> "$work/added.txt"
  fi
done < "$work/changed.txt"
log "preimage ${pre}"

python3 - "$SRC" "$work/tracked.txt" << 'PY'
import subprocess, sys
src, out = sys.argv[1], sys.argv[2]
deny_exact = {"scripts/fastfill/alias_state.json"}
deny_names = {".env", "credentials.json", "profile.json", "web_keys.json", "option_mappings.json"}
raw = subprocess.check_output(["git", "-C", src, "ls-files", "-z"])
kept = []
for item in raw.split(b"\0"):
    if not item:
        continue
    path = item.decode()
    base = path.rsplit("/", 1)[-1]
    if path in deny_exact or base in deny_names or base.startswith(".env"):
        continue
    if path.endswith((".db", ".db-wal", ".db-shm")):
        continue
    if path.startswith(("logs/", "listings/", "resumes/", "data/", "memory/")):
        continue
    kept.append(path)
with open(out, "w", encoding="utf-8") as fh:
    fh.write("\n".join(kept))
    if kept:
        fh.write("\n")
PY

log "rsync tracked files ($(wc -l < "$work/tracked.txt" | tr -d ' ')) into staging"
if ! rsync -a --files-from="$work/tracked.txt" "$SRC/" "$STAGING/" >>"$LOG" 2>&1; then
  log "fail: rsync"
  # fall through to rollback below by setting a flag
  rsync_ok=0
else
  rsync_ok=1
fi

install_units() {
  local changed=0
  mkdir -p "$UNIT_DIR/jobhunter-prod.service.d"
  if [[ -f "$SRC/deploy/systemd/jobhunter-prod.service" ]]; then
    if ! cmp -s "$SRC/deploy/systemd/jobhunter-prod.service" "$UNIT_DIR/jobhunter-prod.service"; then
      cp -a "$UNIT_DIR/jobhunter-prod.service" "$BACKUP_ROOT/jobhunter-prod.service.${old}" 2>/dev/null || true
      cp -a "$SRC/deploy/systemd/jobhunter-prod.service" "$UNIT_DIR/jobhunter-prod.service"
      changed=1
    fi
  fi
  local drop_src="$SRC/deploy/systemd/jobhunter-prod.service.d/linkedin-desktop-chrome.conf"
  local drop_dst="$UNIT_DIR/jobhunter-prod.service.d/linkedin-desktop-chrome.conf"
  if [[ -f "$drop_src" ]] && ! cmp -s "$drop_src" "$drop_dst"; then
    cp -a "$drop_src" "$drop_dst"
    changed=1
  fi
  local deploy_unit="$SRC/deploy/systemd/jobhunter-deploy.service"
  local deploy_timer="$SRC/deploy/systemd/jobhunter-deploy.timer"
  if [[ -f "$deploy_unit" ]] && ! cmp -s "$deploy_unit" "$UNIT_DIR/jobhunter-deploy.service"; then
    cp -a "$deploy_unit" "$UNIT_DIR/jobhunter-deploy.service"
    changed=1
  fi
  if [[ -f "$deploy_timer" ]] && ! cmp -s "$deploy_timer" "$UNIT_DIR/jobhunter-deploy.timer"; then
    cp -a "$deploy_timer" "$UNIT_DIR/jobhunter-deploy.timer"
    changed=1
  fi
  if [[ "$changed" -eq 1 ]]; then
    systemctl --user daemon-reload || true
    log "updated unit files and reloaded user systemd"
  fi
}

if [[ "$rsync_ok" -eq 1 ]]; then
  install_units
fi

restarted=0
if [[ "$rsync_ok" -eq 1 && "$needs_restart" -eq 1 ]]; then
  log "restart jobhunter-prod.service"
  if systemctl --user restart jobhunter-prod.service >>"$LOG" 2>&1; then
    restarted=1
  else
    log "fail: systemctl restart"
    rsync_ok=0
  fi
fi

health_ok() {
  local i code_b code_h
  for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30; do
    code_b="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 5 http://127.0.0.1:8788/api/build || true)"
    code_h="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 8 http://127.0.0.1:8788/api/system-health || true)"
    if [[ "$code_b" == "200" && "$code_h" == "200" ]]; then
      log "health build=200 system-health=200"
      return 0
    fi
    sleep 1
  done
  log "health failed build=${code_b:-000} system-health=${code_h:-000}"
  return 1
}

rollback() {
  log "rollback: restore preimage ${pre} and return clone to ${old}"
  if [[ -d "$pre" ]]; then
    while IFS= read -r rel || [[ -n "${rel:-}" ]]; do
      [[ -z "$rel" ]] && continue
      if [[ -f "$pre/$rel" ]]; then
        mkdir -p "$STAGING/$(dirname "$rel")"
        cp -a "$pre/$rel" "$STAGING/$rel"
      fi
    done < "$work/changed.txt"
  fi
  local stamp trash
  stamp="$(date -u +%Y%m%dT%H%M%SZ)"
  trash="${TRASH_ROOT}/${stamp}"
  mkdir -p "$trash"
  if [[ -f "$work/added.txt" ]]; then
    while IFS= read -r rel || [[ -n "${rel:-}" ]]; do
      [[ -z "$rel" ]] && continue
      if [[ -e "$STAGING/$rel" ]]; then
        mkdir -p "$trash/$(dirname "$rel")"
        mv "$STAGING/$rel" "$trash/$rel"
      fi
    done < "$work/added.txt"
  fi
  git -C "$SRC" reset --hard "$old" >>"$LOG" 2>&1 || log "warn: git reset --hard ${old} failed"
  printf '%s\n' "$new" > "$fail_file"
  if [[ "$restarted" -eq 1 ]]; then
    systemctl --user restart jobhunter-prod.service >>"$LOG" 2>&1 || true
    health_ok || log "rollback health still failing; prod needs a human"
  fi
}

if [[ "$rsync_ok" -ne 1 ]] || ! health_ok; then
  rollback
  exit 1
fi

# Files removed in this commit. Move them aside; do not delete data paths.
while IFS= read -r rel || [[ -n "${rel:-}" ]]; do
  [[ -z "$rel" ]] && continue
  case "$rel" in
    logs/*|listings/*|resumes/*|data/*|memory/*|*.db) continue ;;
  esac
  if [[ -e "$STAGING/$rel" ]]; then
    stamp="$(date -u +%Y%m%dT%H%M%SZ)"
    mkdir -p "${TRASH_ROOT}/${stamp}/$(dirname "$rel")"
    mv "$STAGING/$rel" "${TRASH_ROOT}/${stamp}/$rel"
    log "moved deleted path aside: ${rel}"
  fi
done < "$work/deleted.txt"

if [[ -f "$SRC/scripts/pi_deploy.sh" ]]; then
  cp -a "$SRC/scripts/pi_deploy.sh" "$BIN_COPY"
  chmod 755 "$BIN_COPY"
fi
printf '%s\n' "$new" > "$STAGING/.deployed-sha"
rm -f "$fail_file"
log "deployed ${new}"
exit 0
