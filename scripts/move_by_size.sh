#!/bin/sh
set -eu

: "${SOURCE_BASE:?SOURCE_BASE is required}"
: "${TRASH_BASE:?TRASH_BASE is required}"

SIZE_THRESHOLD_BYTES="${SIZE_THRESHOLD_BYTES:-734003}"
LABEL="${LABEL:-size_based_move}"
DRY_RUN="${DRY_RUN:-1}"
if [ "$DRY_RUN" != 1 ]; then
  echo 'Preview only. Use python -m surveillance.safety.batch for authorized changes.' >&2
  exit 2
fi

echo "BEGIN	$LABEL	$SOURCE_BASE	$TRASH_BASE	$SIZE_THRESHOLD_BYTES	dry_run=$DRY_RUN"
count=0

find "$SOURCE_BASE" \( -path "*/@eaDir/*" -o -path "*/#recycle/*" \) -prune -o \
  -type f -size -$((SIZE_THRESHOLD_BYTES + 1))c \( \
    -iname "*.3g2" -o -iname "*.3gp" -o -iname "*.264" -o -iname "*.asf" -o \
    -iname "*.avi" -o -iname "*.dav" -o -iname "*.flv" -o -iname "*.h264" -o \
    -iname "*.h265" -o -iname "*.hevc" -o -iname "*.m2ts" -o -iname "*.m4v" -o \
    -iname "*.mjpeg" -o -iname "*.mjpg" -o -iname "*.mkv" -o -iname "*.mov" -o \
    -iname "*.mp4" -o -iname "*.mpeg" -o -iname "*.mpg" -o -iname "*.mts" -o \
    -iname "*.ts" -o -iname "*.vob" -o -iname "*.webm" \
  \) -print |
while IFS="	" read -r src; do
  count=$((count + 1))
  rel=${src#"$SOURCE_BASE"/}
  dst="$TRASH_BASE/$rel"
  [ -f "$src" ] && [ ! -L "$src" ] && [ ! -e "$dst" ] || continue
  actual=$(wc -c < "$src" | tr -d ' ')
  [ "$actual" -le "$SIZE_THRESHOLD_BYTES" ] || continue
  printf "dry_run\t%s\t%s\t%s\t%s\tdry_run=1\n" "$LABEL" "$actual" "$src" "$dst"
  if [ $((count % 1000)) -eq 0 ]; then
    echo "PROGRESS $LABEL $count" >&2
  fi
done

echo "END	$LABEL"
