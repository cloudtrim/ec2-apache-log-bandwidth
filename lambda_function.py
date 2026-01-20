import json
import logging
import os
import time
from typing import Dict, Any

import boto3
from botocore.exceptions import ClientError

LOG = logging.getLogger()
LOG.setLevel(logging.INFO)


SSM_SCRIPT = r"""#!/bin/bash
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
"""


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


def _send_ssm_command(ssm, instance_id: str) -> str:
    LOG.info("Sending SSM command to instance %s", instance_id)
    resp = ssm.send_command(
        InstanceIds=[instance_id],
        DocumentName="AWS-RunShellScript",
        Parameters={"commands": [SSM_SCRIPT]},
    )
    command_id = resp["Command"]["CommandId"]
    LOG.info("SSM command sent. CommandId=%s", command_id)
    return command_id


def _poll_ssm_command(ssm, command_id: str, instance_id: str) -> Dict[str, Any]:
    max_wait_seconds = 180
    poll_interval = 3
    deadline = time.time() + max_wait_seconds

    while time.time() < deadline:
        try:
            resp = ssm.get_command_invocation(
                CommandId=command_id,
                InstanceId=instance_id,
            )
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") == "InvocationDoesNotExist":
                LOG.info("SSM invocation not ready yet, retrying...")
                time.sleep(poll_interval)
                continue
            raise

        status = resp.get("Status")
        LOG.info("SSM status: %s", status)

        if status in ("Success", "Failed", "Cancelled", "TimedOut"):
            return resp

        time.sleep(poll_interval)

    raise TimeoutError("SSM command polling timed out")


def _parse_output(output: str) -> Dict[str, Dict[str, float]]:
    report: Dict[str, Dict[str, float]] = {}
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("|")
        if len(parts) != 3:
            LOG.warning("Skipping malformed line: %s", line)
            continue
        domain, last24, mtd = parts
        report[domain] = {
            "last24_mb": float(last24),
            "mtd_mb": float(mtd),
        }
    return report


def _format_email_body_text(report: Dict[str, Dict[str, float]]) -> str:
    lines = ["Website Traffic Report", ""]
    for domain in sorted(report.keys()):
        lines.append(domain)
        lines.append(f"  Last 24 hours: {report[domain]['last24_mb']:.2f} MB")
        lines.append(f"  Month to date : {report[domain]['mtd_mb']:.2f} MB")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def _format_email_body_html(report: Dict[str, Dict[str, float]]) -> str:
    rows = []
    for domain in sorted(report.keys()):
        last24 = f"{report[domain]['last24_mb']:.2f} MB"
        mtd = f"{report[domain]['mtd_mb']:.2f} MB"
        rows.append(
            "<tr>"
            f"<td style=\"padding:10px 12px;border-bottom:1px solid #e5e7eb;\">{domain}</td>"
            f"<td style=\"padding:10px 12px;border-bottom:1px solid #e5e7eb;text-align:right;\">{last24}</td>"
            f"<td style=\"padding:10px 12px;border-bottom:1px solid #e5e7eb;text-align:right;\">{mtd}</td>"
            "</tr>"
        )

    table_rows = "".join(rows)
    return (
        "<div style=\"font-family:Arial,Helvetica,sans-serif;color:#111827;\">"
        "<h2 style=\"margin:0 0 12px 0;font-size:18px;\">Website Traffic Report</h2>"
        "<table style=\"border-collapse:collapse;width:100%;max-width:640px;\">"
        "<thead>"
        "<tr style=\"background:#f3f4f6;\">"
        "<th style=\"text-align:left;padding:10px 12px;border-bottom:1px solid #e5e7eb;\">Domain</th>"
        "<th style=\"text-align:right;padding:10px 12px;border-bottom:1px solid #e5e7eb;\">Last 24 Hours</th>"
        "<th style=\"text-align:right;padding:10px 12px;border-bottom:1px solid #e5e7eb;\">Month to Date</th>"
        "</tr>"
        "</thead>"
        "<tbody>"
        f"{table_rows}"
        "</tbody>"
        "</table>"
        "</div>"
    )


def _send_email(
    ses, from_email: str, to_email: str, body_text: str, body_html: str
) -> None:
    ses.send_email(
        Source=from_email,
        Destination={"ToAddresses": [to_email]},
        Message={
            "Subject": {"Data": "Website Bandwidth Report – Daily + Month to Date"},
            "Body": {
                "Text": {"Data": body_text},
                "Html": {"Data": body_html},
            },
        },
    )


def lambda_handler(event, context):
    region = _require_env("REGION")
    instance_id = _require_env("INSTANCE_ID")
    from_email = _require_env("SES_FROM_EMAIL")
    to_email = _require_env("SES_TO_EMAIL")

    ssm = boto3.client("ssm", region_name=region)
    ses = boto3.client("ses", region_name=region)

    command_id = _send_ssm_command(ssm, instance_id)
    invocation = _poll_ssm_command(ssm, command_id, instance_id)

    if invocation.get("Status") != "Success":
        stderr = invocation.get("StandardErrorContent", "")
        raise RuntimeError(f"SSM command failed: {invocation.get('Status')} {stderr}")

    stdout = invocation.get("StandardOutputContent", "")
    LOG.info("SSM output length: %d", len(stdout))

    report = _parse_output(stdout)
    if not report:
        raise RuntimeError("No valid domain output returned from SSM command")

    body_text = _format_email_body_text(report)
    body_html = _format_email_body_html(report)
    _send_email(ses, from_email, to_email, body_text, body_html)

    return {
        "status": "ok",
        "domains": len(report),
        "report": report,
    }
