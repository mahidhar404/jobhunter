#!/bin/bash
# Headed Chromium on the Orange Pi for a Jobright sign-in.
# Normal harvest is headless (scripts/scrape_jobright.py) and needs this
# profile free, so leave jobright-vnc.service stopped unless the session
# died or a bot wall appeared. Virtual display :99 + x11vnc on Tailscale.
# Cookies stay in JOBRIGHT_CHROME_PROFILE. Closing the VNC viewer does not
# log out. Never submit an application. Never solve a CAPTCHA from this script.
#
# Run on the Pi (linger is on, so a user systemd unit can keep it up):
#   install -d ~/.jobright ~/.vnc
#   install -m 700 scripts/open_jobright_vnc.sh ~/.jobright/jobright-vnc.sh
#   # one-time: x11vnc -storepasswd 'XXXXXXXX' ~/.vnc/jobright_passwd
#   systemctl --user enable --now jobright-vnc.service
set -u

DISPLAY_NUM=99
export DISPLAY=":${DISPLAY_NUM}"
GEOM="${JOBRIGHT_VNC_GEOM:-1366x768x24}"
PROFILE="${JOBRIGHT_CHROME_PROFILE:-/home/yoges/.jobright/chrome-profile}"
URL="${JOBRIGHT_START_URL:-https://jobright.ai/jobs/recommend}"
PASSFILE="${JOBRIGHT_VNC_PASSFILE:-/home/yoges/.vnc/jobright_passwd}"
BIND="${JOBRIGHT_VNC_BIND:-100.126.51.72}"
PORT="${JOBRIGHT_VNC_PORT:-5900}"
LOG_DIR="${JOBRIGHT_VNC_LOG_DIR:-/home/yoges/.jobright}"

mkdir -p "$PROFILE" "$LOG_DIR" "$(dirname "$PASSFILE")"

if [[ ! -s "$PASSFILE" ]]; then
  echo "jobright-vnc: missing VNC password file $PASSFILE" >&2
  exit 1
fi

if ! command -v Xvfb >/dev/null || ! command -v x11vnc >/dev/null || ! command -v chromium >/dev/null; then
  echo "jobright-vnc: need Xvfb, x11vnc, and chromium" >&2
  exit 1
fi

XVFB_PID=""
CHROME_LOOP_PID=""

cleanup() {
  if [[ -n "$CHROME_LOOP_PID" ]]; then
    kill "$CHROME_LOOP_PID" 2>/dev/null || true
  fi
  if [[ -n "${CHROME_PID:-}" ]]; then
    kill "$CHROME_PID" 2>/dev/null || true
  fi
  if [[ -n "$XVFB_PID" ]]; then
    kill "$XVFB_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

Xvfb ":${DISPLAY_NUM}" -screen 0 "$GEOM" -ac +extension RENDER -noreset \
  >>"${LOG_DIR}/xvfb.log" 2>&1 &
XVFB_PID=$!

ready=0
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 20; do
  if [[ -S "/tmp/.X11-unix/X${DISPLAY_NUM}" ]]; then
    ready=1
    break
  fi
  sleep 0.2
done
if [[ "$ready" != 1 ]]; then
  echo "jobright-vnc: Xvfb :${DISPLAY_NUM} did not come up" >&2
  exit 1
fi

if command -v xsetroot >/dev/null 2>&1; then
  xsetroot -solid "#1c1c1c" || true
fi

chrome_loop() {
  while true; do
    chromium \
      --user-data-dir="$PROFILE" \
      --password-store=basic \
      --no-first-run \
      --no-default-browser-check \
      --disable-sync \
      --disable-gpu \
      --ozone-platform=x11 \
      --window-size=1366,768 \
      --window-position=0,0 \
      --disable-dev-shm-usage \
      "$URL" >>"${LOG_DIR}/chromium.log" 2>&1 &
    CHROME_PID=$!
    wait "$CHROME_PID" || true
    echo "jobright-vnc: chromium exited; restarting in 2s" >>"${LOG_DIR}/chromium.log"
    sleep 2
  done
}

chrome_loop &
CHROME_LOOP_PID=$!

# This x11vnc ignores -noipv6 and still binds [::]:5900, which is the home
# ISP address. LD_PRELOAD makes AF_INET6 sockets fail so only -listen's
# Tailscale IPv4 stays open. Do not export it: Chromium still needs IPv6.
NOIPV6_SO="${LOG_DIR}/noipv6.so"
if [[ ! -f "$NOIPV6_SO" ]]; then
  if ! command -v gcc >/dev/null; then
    echo "jobright-vnc: missing $NOIPV6_SO and gcc" >&2
    exit 1
  fi
  cat > "${LOG_DIR}/noipv6.c" << 'C'
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <sys/socket.h>
int socket(int domain, int type, int protocol) {
    static int (*real_socket)(int, int, int) = 0;
    if (!real_socket)
        real_socket = (int (*)(int, int, int))dlsym(RTLD_NEXT, "socket");
    if (domain == AF_INET6) {
        errno = EAFNOSUPPORT;
        return -1;
    }
    return real_socket(domain, type, protocol);
}
C
  gcc -shared -fPIC -o "$NOIPV6_SO" "${LOG_DIR}/noipv6.c" -ldl
fi

exec env LD_PRELOAD="$NOIPV6_SO" x11vnc \
  -display ":${DISPLAY_NUM}" \
  -forever \
  -shared \
  -rfbauth "$PASSFILE" \
  -listen "$BIND" \
  -rfbport "$PORT" \
  -noxdamage \
  -o "${LOG_DIR}/x11vnc.log"
