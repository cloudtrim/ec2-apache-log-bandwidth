#!/bin/bash
set -euo pipefail
shopt -s nullglob
export TZ=UTC

declare -A last24_bytes mtd_bytes
now=$(date -u +%s)

for f in /var/log/virtualmin/*_access_log*; do
  [ -e "$f" ] || continue
  base=$(basename "$f")
  domain="${base%%_access_log*}"

  if [[ "$f" == *.gz ]]; then
    reader="zcat -f"
  else
    reader="cat"
  fi

  read l24 mtd < <($reader -- "$f" | awk -v now="$now" '
    BEGIN {
      split(strftime("%Y %m", now), t, " ");
      year=t[1]; mon=t[2];
      month_start = mktime(year " " mon " 1 0 0 0");
      last24_start = now - 86400;
      l24=0; mtd=0;
    }
    {
      match($0, /\[[^]]+\]/);
      if (!RSTART) next;
      ts = substr($0, RSTART+1, RLENGTH-2);
      sub(/ [+-][0-9]{4}$/, "", ts);

      split(ts, a, /[\/:]/);
      day=a[1]; monname=a[2]; year=a[3]; hour=a[4]; min=a[5]; sec=a[6];
      monnum = monthnum(monname);
      if (monnum==0) next;
      epoch = mktime(year " " monnum " " day " " hour " " min " " sec);

      if (match($0, /" [0-9]{3} [0-9-]+ /)) {
        token = substr($0, RSTART, RLENGTH);
        split(token, b, " ");
        bytes = b[3];
      } else {
        next;
      }

      if (bytes == "-") next;
      bytes = bytes + 0;

      if (epoch >= last24_start && epoch <= now) l24 += bytes;
      if (epoch >= month_start && epoch <= now) mtd += bytes;
    }
    function monthnum(m) {
      if (m=="Jan") return 1;
      if (m=="Feb") return 2;
      if (m=="Mar") return 3;
      if (m=="Apr") return 4;
      if (m=="May") return 5;
      if (m=="Jun") return 6;
      if (m=="Jul") return 7;
      if (m=="Aug") return 8;
      if (m=="Sep") return 9;
      if (m=="Oct") return 10;
      if (m=="Nov") return 11;
      if (m=="Dec") return 12;
      return 0;
    }
    END { printf("%d %d\n", l24, mtd); }
  ')

  last24_bytes["$domain"]=$(( ${last24_bytes["$domain"]:-0} + l24 ))
  mtd_bytes["$domain"]=$(( ${mtd_bytes["$domain"]:-0} + mtd ))
done

for domain in "${!last24_bytes[@]}"; do
  l24=${last24_bytes[$domain]:-0}
  mtd=${mtd_bytes[$domain]:-0}
  l24_mb=$(awk -v b="$l24" 'BEGIN { printf("%.2f", b/1048576) }')
  mtd_mb=$(awk -v b="$mtd" 'BEGIN { printf("%.2f", b/1048576) }')
  printf "%s|%s|%s\n" "$domain" "$l24_mb" "$mtd_mb"
done | sort
