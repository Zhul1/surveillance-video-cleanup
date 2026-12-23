#!/bin/sh
set -eu

: "${SOURCE_BASE:?SOURCE_BASE is required}"
DRY_RUN="${DRY_RUN:-1}"
if [ "$DRY_RUN" != 1 ]; then
  echo 'Preview only. Use python -m surveillance.safety.batch for authorized changes.' >&2
  exit 2
fi

echo "BEGIN_SORT	$SOURCE_BASE	dry_run=$DRY_RUN"

for year_dir in "$SOURCE_BASE"/20[0-9][0-9]; do
  [ -d "$year_dir" ] || continue

  for hour_dir in "$year_dir"/20[0-9][0-9][01][0-9][0-3][0-9][0-2][0-9]; do
    [ -d "$hour_dir" ] || continue

    name=${hour_dir##*/}
    month=$(printf "%s" "$name" | cut -c1-6)
    month_dir="$year_dir/$month"
    dst="$month_dir/$name"

    [ ! -e "$dst" ] || continue
    printf "dry_run\t%s\t%s\n" "$hour_dir" "$dst"
  done
done

echo "END_SORT"
