#!/bin/sh
# Run as a non-root Docker operator. One camera/year and one private state directory.
set -eu
umask 077
PATH=/usr/local/bin:/usr/bin:/bin:$PATH
export PATH
here=$(CDPATH='' cd "$(dirname "$0")" && pwd -P)
image=chronocam-nas:1.1
action=${1:-help}
uid=$(id -u)
gid=$(id -g)
[ "$uid" != 0 ] || { echo "请用非 root 的 Docker 用户执行" >&2; exit 1; }
case "$action" in
  load)
    cd "$here"
    sha256sum -c SHA256SUMS
    docker load -i chronocam-nas.tar
    action=check;;
  run|check|pause|resume|status|demo) ;;
  *) echo "sh chronocam.sh load | check | demo | {run|pause|resume|status} 录像目录 私有工作目录 [--limit 6] [--no-preview]"; exit 1;;
esac
if [ "$action" = demo ]; then
    set -- demo "$here/demo-clips" "$here/demo-state" --min-free-gib 1
    action=run
fi
if [ "$action" != check ]; then
    src=${2:?missing input}
    out=${3:?missing state}
    shift 3
    # Docker sees only /input and /state, so validate the original paths here.
    for dir in "$src" "$out"; do
        case "$dir" in /*/*) ;; *) exit 1;; esac
        case "$dir" in *,*|*'"'*|*'
'*) exit 1;; esac
        case "$(printf '%s/' "$dir" | tr '[:upper:]' '[:lower:]')" in
            */../*|*/./*|*/'#recycle'/*|*/'@eadir'/*|*/'.nas-video-cleanup-trash'/*|*/'$recycle.bin'/*|*/'.trashes'/*) exit 1;;
        esac
    done
    [ -d "$src" ] && [ "$src" = "$(cd "$src" && pwd -P)" ] || exit 1
    if command -v mountpoint >/dev/null && mountpoint -q "$src"; then exit 1; fi
    [ "$out" = "$(cd "$(dirname "$out")" && pwd -P)/$(basename "$out")" ] || exit 1
    case "$out" in "$src"|"$src"/*|*/..|*/.) exit 1;; esac
    case "$src" in "$out"/*|/) exit 1;; esac
    [ ! -L "$out" ] || exit 1
    if [ ! -e "$out" ] && [ "$action" = run ]; then
        mkdir -m 700 "$out"
        : > "$out/.chronocam"
    fi
    for file in .chronocam PAUSE RESUMED progress.json; do
        path="$out/$file"
        [ ! -L "$path" ] || exit 1
        if [ -e "$path" ]; then
            [ -f "$path" ] || exit 1
            links=$(stat -c '%h' "$path" 2>/dev/null) || links=$(stat -f '%l' "$path")
            [ "$links" = 1 ] || exit 1
        fi
    done
    [ -f "$out/.chronocam" ] || { echo "请指定工具专用工作目录"; exit 1; }
    case "$action" in
        pause) if [ ! -e "$out/PAUSE" ]; then (set -C; : > "$out/PAUSE"); fi; exit;;
        status) cat "$out/progress.json"; echo; exit;;
        resume) if [ -e "$out/PAUSE" ]; then mv "$out/PAUSE" "$out/RESUMED"; fi;;
        run) if [ -e "$out/PAUSE" ]; then echo '已暂停'; exit 0; fi;;
    esac
    set -- --mount "type=bind,src=$src,dst=/input,readonly" --mount "type=bind,src=$out,dst=/state" "$image" run "$@"
else
    set -- "$image" check
fi
docker image inspect "$image" >/dev/null
exec docker run --rm --network none --read-only --user "$uid:$gid" --cap-drop ALL \
    --security-opt no-new-privileges --cpuset-cpus 0 --memory 1g --pids-limit 64 \
    --log-driver none --tmpfs /tmp:rw,noexec,nosuid,size=64m "$@"
