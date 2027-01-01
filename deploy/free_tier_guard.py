"""Close the Cloud Run service before it can leave the Always Free grant.

Google has no spending cap: a budget alert sends an email and stops nothing. With every
model on a free tier, what is left to bill is Cloud Run itself, and one browser tab held
open all month is about $60 of it. So this reads the month's usage from Cloud
Monitoring, and once any axis passes `FRACTION` of its grant it sets the service's
ingress to internal, which turns public visitors away before a container starts.

    python deploy/free_tier_guard.py            # check, and close if over
    python deploy/free_tier_guard.py --dry-run  # check and print, change nothing

`.github/workflows/free-tier-guard.yml` runs it every 15 minutes, on GitHub's free
minutes. It never reopens the service by itself. Ingress survives a redeploy, so a
closed service stays closed until a person runs:

    gcloud run services update sage --region=us-central1 --ingress=all

Usage that cannot be read is an error and a red run, never a zero.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

#: Half the grant. Ordinary months measured under 10% of every axis (December 2026: 0.5%
#: of the compute, 8% of the traffic), so this is far from real use, and the other half
#: is the room for metric delay and a late GitHub schedule.
FRACTION = 0.5

#: The monthly grant, per axis: the metric, and how much of it is free. The compute
#: figure is the 180,000 vCPU-seconds at --cpu=1; the memory grant is twice as long at
#: 512Mi, so it never binds first.
GRANTS = {
    "compute (instance-seconds)": ("run.googleapis.com/container/billable_instance_time", 180_000),
    "traffic out (bytes)": ("run.googleapis.com/container/network/sent_bytes_count", 1024**3),
    "requests": ("run.googleapis.com/request_count", 2_000_000),
}

CLOSED = "INGRESS_TRAFFIC_INTERNAL_ONLY"


def month_start(now: dt.datetime) -> dt.datetime:
    """Midnight on the 1st in Pacific time, which is when Google resets the grant."""
    local = now.astimezone(ZoneInfo("America/Los_Angeles"))
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def total(response: dict) -> float:
    """The sum of every point in a Monitoring response. No series means no usage."""
    return sum(
        float(point["value"].get("doubleValue", point["value"].get("int64Value", 0)))
        for series in response.get("timeSeries", [])
        for point in series.get("points", [])
    )


def over(usage: dict[str, float], fraction: float = FRACTION) -> list[str]:
    """The axes at or past `fraction` of their grant."""
    return [axis for axis, used in usage.items() if used >= fraction * GRANTS[axis][1]]


def call(url: str, token: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(
        url,
        data=None if body is None else json.dumps(body).encode(),
        method="GET" if body is None else "PATCH",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.load(reply)


def read_usage(project: str, service: str, token: str, now: dt.datetime) -> dict[str, float]:
    # One aligned hour at a time. A shorter first hour of the month is still a window
    # Monitoring accepts, as long as the interval is not empty.
    usage = {}
    for axis, (metric, _) in GRANTS.items():
        query = urllib.parse.urlencode({
            "filter": f'metric.type="{metric}" AND resource.labels.service_name="{service}"',
            "interval.startTime": month_start(now).astimezone(dt.timezone.utc).isoformat(),
            "interval.endTime": now.isoformat(),
            "aggregation.alignmentPeriod": "3600s",
            "aggregation.perSeriesAligner": "ALIGN_SUM",
            "aggregation.crossSeriesReducer": "REDUCE_SUM",
            "pageSize": 100_000,
        })
        usage[axis] = total(call(
            f"https://monitoring.googleapis.com/v3/projects/{project}/timeSeries?{query}", token
        ))
    return usage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    project = os.environ["PROJECT_ID"]
    region = os.environ.get("REGION", "us-central1")
    service = os.environ.get("SERVICE", "sage")
    token = os.environ["GOOGLE_TOKEN"]

    usage = read_usage(project, service, token, dt.datetime.now(dt.timezone.utc))
    for axis, used in usage.items():
        grant = GRANTS[axis][1]
        print(f"{axis}: {used:,.0f} of {grant:,} free ({used / grant:.1%})")
    spent = over(usage)
    if not spent:
        return 0

    target = f"https://run.googleapis.com/v2/projects/{project}/locations/{region}/services/{service}"
    if call(target, token).get("ingress") == CLOSED:
        print("Over the line, and the service is already closed.")
        return 0
    if args.dry_run:
        print(f"Would close {service}: {', '.join(spent)}")
        return 0
    call(f"{target}?updateMask=ingress", token, {"ingress": CLOSED})
    # Red on purpose: a failed run is the email that says the app is closed.
    print(f"::error title=Sage is closed to the public::{', '.join(spent)} passed "
          f"{FRACTION:.0%} of the free monthly grant. To reopen: gcloud run services "
          f"update {service} --region={region} --ingress=all")
    return 1


if __name__ == "__main__":
    sys.exit(main())
