# Deploying Sage to Cloud Run

`cloudrun.sh` does everything that can be scripted. What is left here is the part
that needs a browser and a human.

## One-time, in a browser

1. **Create the account** at <https://cloud.google.com/free>. A credit card is
   required for identity verification. The trial does **not** auto-charge: when the
   $300 or the 90 days run out, resources stop and the account waits for you to
   manually upgrade.
2. **Create a project** and note its ID (not its display name).

## One-time, in a shell

**Already done on this cluster.** The SDK (584.0.0) is installed at
`/project/rcc/youzhi/google-cloud-sdk`, outside the repo and in project space rather
than a home directory. All it needs is the PATH:

```bash
export PATH="/project/rcc/youzhi/google-cloud-sdk/bin:$PATH"
```

Worth adding to `~/.bashrc`. It needs no root and no conda env: 584 bundles its own
Python 3.14, so `gcloud` works from a bare shell.

<details><summary>How it was installed, and the one thing that goes wrong</summary>

The documented one-liner half-fails here. The tarball extracts, then the bootstrap
step raises `SyntaxError: invalid syntax` on a walrus operator, because it runs under
whatever `python` is first on PATH, and on these login nodes that is 3.6. The fix is to
point the installer at a modern interpreter and re-run the post-install step, which
is idempotent:

```bash
cd /project/rcc/youzhi
curl -sSL https://sdk.cloud.google.com -o /tmp/gcloud-install.sh
bash /tmp/gcloud-install.sh --install-dir=/project/rcc/youzhi --disable-prompts   # SyntaxError here is expected
source /software/python-miniforge-25.3.0-el8-x86_64/bin/activate AI
CLOUDSDK_PYTHON="$(command -v python)" /project/rcc/youzhi/google-cloud-sdk/install.sh \
  --quiet --usage-reporting=false --path-update=false --command-completion=false
```

`CLOUDSDK_PYTHON` is only needed for that one command; the installed `gcloud` uses
its bundled interpreter afterwards.

</details>

Then authenticate. `gcloud auth login` wants a browser; on a headless node use the
no-browser flow, which prints a URL to open anywhere and a code to paste back:

```bash
gcloud auth login --no-launch-browser
gcloud config set project <PROJECT_ID>
```

## Every deploy

```bash
cd /project/rcc/youzhi/sage
./deploy/cloudrun.sh
```

First run enables five APIs, prompts once for the OpenRouter key (which it puts in
Secret Manager, so the key never enters the repo, the image, or a shell history file),
and creates `sage-run@<project>.iam.gserviceaccount.com` for the service to run as.
That takes a couple of minutes. Later runs are build-and-deploy only, about 90 seconds.

The service account is worth understanding rather than skipping past, because the
default is a trap: Cloud Run otherwise runs as the project's compute service account,
which carries **roles/editor on the entire project**. Sage is a public URL that feeds
reader-supplied text to a model and runs a tool loop on the result, so an identity
that can delete the project's buckets is the wrong one to hand it. `sage-run` holds
one permission, read one secret, and that is the whole of what the app needs.

## Staying inside the free tier

The Always Free grant has three axes, and the one that binds is not the one you would
watch. Compute is 180,000 vCPU-seconds and 360,000 GiB-seconds a month; at
`--cpu=1 --memory=512Mi` that is 180,000 instance-seconds, about **50 hours a month**,
against 200 hours of the memory grant. But egress is **1 GB from North America**, and
measured against the deployed service one cold visit plus one question moves **3.64 MB**:
3.29 MB of it Streamlit's own JS bundle over 104 requests, and 0.03 MB the question and
the answer. That is **~295 first-time visitors a month**, against roughly 600 five-minute
visits' worth of compute, so egress runs out about twice as fast as the thing everyone
sizes for.

The caveat cuts the other way and is larger: those 3.29 MB are static assets the browser
caches, so a reader who comes back costs ~0.03 MB a question. 295 is the all-strangers
worst case, not the steady state. And egress past the grant is about $0.12/GB, so ten
times over the line is roughly a dollar.

Two things decide how far that goes, and they pull opposite ways. Streamlit holds a
WebSocket open for as long as the browser tab is, and Cloud Run counts an instance as
billable for as long as it is handling at least one request, so an idle tab someone
forgot to close bills exactly like one being read. But billing is per INSTANCE, not
per request, and `--concurrency=80` puts up to eighty of those tabs on one instance:
ten readers for an hour costs an hour, not ten. So the budget is ~50 hours a month of
*somebody* having it open (around 1.6 hours a day), however many somebodies there are.

That is comfortable for a demo link and tight for a service people leave open all day:
one reader with a tab open during work hours is ~56 hours and over the line on their
own. Going over is not a cliff (the overage rate works out near **$4–5 for another 50
hours**), but it is the number to watch, and the way to watch it is a budget alert.

The settings in `cloudrun.sh` that keep it there:

| flag | why |
| --- | --- |
| `--min-instances=0` | An always-warm instance is ~2.6M vCPU-s/month, 14× the grant. Costs a 5–15s cold start. |
| `--max-instances=1` | The default is 100. One instance holds 80 open tabs, and it is the ceiling on compute. |
| no `SAGE_VERTEX` | Vertex bills per token. Every model here is on a free tier: a Gemini key from a project with no billing account, then OpenRouter's free router. |
| `--cpu=1 --memory=512Mi` | The corpus is 341 KB, so memory is Streamlit's baseline, not Sage's index. |
| `SAGE_CALL_BUDGET=500` | Sage's own per-window cap on provider calls: a second, app-level brake. |

**The guard.** Google has no spending cap, and a budget alert only sends an email. So
`free_tier_guard.py` runs every 15 minutes from GitHub Actions, reads the month's compute,
traffic and requests, and at half of any grant makes the service private. The run goes red
when it does, which is the notice. To reopen:

```bash
gcloud run services update sage --region=us-central1 --ingress=all
```

Worth doing once as well: a **budget alert at $1**, and turning off the model APIs in the
deployed project, so nothing in it can be billed for a model:

```bash
gcloud services disable aiplatform.googleapis.com generativelanguage.googleapis.com
```

Artifact Registry's free storage is **0.5 GB**. Measured rather than estimated: the
image is **221 MB**, so exactly two fit and a third does not. A cleanup policy is
applied on the deployed project and should be applied on any new one: `keep` the two
most recent versions, `delete` anything else over a day old, with keep taking
precedence so a fresh deploy is never the thing that gets collected:

```bash
gcloud artifacts repositories set-cleanup-policies cloud-run-source-deploy \
  --location=us-central1 --policy=deploy/cleanup-policy.json
```

Without it every deploy adds 221 MB and the repository is over the free tier on the
third one. This is the only part of the setup that bills while nobody is using the app.

## Observability

`cloudrun.sh` sets `SAGE_TELEMETRY=stdout`, so every turn, model call, miss and rating is
one JSON line on the service's stdout, which Cloud Run ships to Cloud Logging as a
structured entry. The fields are in [`CONFIG.md`](../CONFIG.md#records). No answer text,
no file contents, no account: the `session` is a random id per browser tab.

| To see | Look at |
| --- | --- |
| The last few minutes | Logs Explorer, with the filter below |
| The same, from a shell | The `gcloud logging read` command below |
| History, and SQL over it | BigQuery table `sage_obs.run_googleapis_com_stdout`, once `observability.sh` has run |
| Charts | Metrics `sage_turns`, `sage_failed_calls`, `sage_turn_seconds`, `sage_tokens_in`, `sage_tokens_out`, and their tiles in `dashboard.json` |

```text
resource.type="cloud_run_revision"
resource.labels.service_name="sage"
jsonPayload.kind="turn"
```

```bash
gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="sage" AND jsonPayload.kind="turn"' \
  --freshness=1d --limit=20 --format='value(timestamp, jsonPayload.message)'
```

### Provisioning, once

```bash
./deploy/observability.sh                  # dataset, log sink, its grant, metrics
./deploy/observability.sh --openrouter-sa  # and the account OpenRouter's Broadcast writes as
```

Run it by hand with owner rights; the CI deploy identity has none of them on purpose. It is
idempotent, and a re-run puts the sink filter and every metric back to what the script
says. It creates dataset `sage_obs` (partitions expire after 90 days), a sink that routes
the four record kinds into it as partitioned tables, Data Editor for the sink's writer on
that dataset only, and the `sage_` metrics. Nothing logged before the sink existed is
copied in, and on a first run neither is anything logged in the few minutes before the
new grant takes effect: the sink drops what it cannot write. After that, rows reach
BigQuery within a few minutes.

The script does not touch the dashboard. To apply `dashboard.json` to the live one
(this overwrites it, so make chart changes in the file rather than in the console):

```bash
D="$(gcloud monitoring dashboards list --filter='displayName="Sage: Cloud Run"' --format='value(name)')"
ETAG="$(gcloud monitoring dashboards describe "$D" --format='value(etag)')"   # the API refuses an update without it
CONF="$(mktemp)"
python3 -c 'import json, sys; d = json.load(open("deploy/dashboard.json")); d["etag"] = sys.argv[1]; json.dump(d, open(sys.argv[2], "w"))' "$ETAG" "$CONF"
gcloud monitoring dashboards update "$D" --config-from-file="$CONF" && rm -f "$CONF"
```

### OpenRouter Broadcast, optional

The OpenRouter entry already sends `x-session-id` and `trace`, so in OpenRouter a browser
session is a session and one question is one trace. After `--openrouter-sa`, by hand:

1. Create a JSON key for `sage-openrouter-broadcast`. The script prints the command and
   never runs it.
2. In OpenRouter, **Settings > Observability**, add Google BigQuery and paste the key file.
   Then delete the local copy.
3. Run the destination's setup DDL (**View Setup Instructions**), with your project and
   `sage_obs` in place of its defaults.
4. Turn on **Privacy Mode**, so prompts and completions are stripped before they arrive.
5. Give each deployment its own OpenRouter key, and limit the destination to Cloud Run's.

The `trace` also names the deployment, the commit, the prompt's fingerprint and the corpus
commit, so a Broadcast row joins `sage_obs` on the same values. Broadcast adds router
timing on its own (`provider_ms`, `provider_failed_ms`, `client_wait_ms`, `attempt_count`),
which splits a slow call into time inside OpenRouter and time at the provider.

### OpenRouter limits, alerts and guardrails

The app's `SAGE_CALL_BUDGET` lives in one instance's memory. OpenRouter's limits are kept
by OpenRouter, so every instance shares them and a restart does not reset them. Set them
in the OpenRouter dashboard:

1. **A credit limit on the deployment's key**, with a daily reset (every plan). Past it, a
   request is refused with a `403` the app reads as `quota` and fails over from.
2. **Alerts** (Settings > Notifications): the low-balance alert and the model-deprecation
   alert are on every plan, by email.
3. **Guardrails** on the deployment's key: the Sensitive Info guardrail with the Secrets
   preset in **redact** mode, so a key pasted into a job script never reaches a model, and
   Prompt Injection Detection in **flag** mode, which blocks nothing and shows up in the
   call records as `guardrail_flags`. A guardrail in block mode is a `403` the app reads as
   `blocked`: the turn stops and the reader is asked to take out what was flagged, rather
   than the content being handed to another provider.

`python tools/provider_status.py` prints the key's limit, the account's free-model counter
and the lineup's retirement dates. The app reads the same counters hourly and logs a
WARNING when a tenth or less is left (`SAGE_LIMIT_WARNING_FRACTION`), which a log-based
alert on `severity>=WARNING` and the message `free-model requests used today` or
`spending limit is left` can watch.

### Two queries

Both run as written in the BigQuery console or `bq query --use_legacy_sql=false`, which
default to the current project. A column appears the first time a record carries a value
for it, so `tried` exists only after the first failover.

```sql
-- Failover rate per day: turns that needed more than one attempt. A failed turn lists
-- its own last attempt in `tried`, so it counts only past one.
SELECT DATE(timestamp) AS day,
       COUNT(*) AS turns,
       COUNTIF(attempts_failed > IF(outcome = 'failed', 1, 0)) AS failed_over,
       COUNTIF(outcome = 'failed') AS failed,
       ROUND(COUNTIF(attempts_failed > IF(outcome = 'failed', 1, 0)) / COUNT(*), 3)
         AS failover_rate
FROM (
  SELECT timestamp, jsonPayload.outcome AS outcome,
         ARRAY_LENGTH(jsonPayload.tried) AS attempts_failed
  FROM sage_obs.run_googleapis_com_stdout
  WHERE jsonPayload.kind = 'turn'
)
GROUP BY day
ORDER BY day DESC;
```

```sql
-- Tokens by the model that actually served the call, last 30 days.
SELECT jsonPayload.served_model AS served_model,
       COUNT(*) AS calls,
       SUM(jsonPayload.tokens_in) AS tokens_in,
       SUM(jsonPayload.tokens_out) AS tokens_out
FROM sage_obs.run_googleapis_com_stdout
WHERE jsonPayload.kind = 'call'
  AND timestamp > TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)
GROUP BY served_model
ORDER BY tokens_out DESC;
```

## Teardown

Deleting the service stops the compute, which is the part that bills by the second.
Three other things outlive it, and the Artifact Registry images are the ones that go
on costing (0.5 GB free, ~400 MB an image):

```bash
gcloud run services delete sage --region=us-central1
gcloud artifacts repositories delete cloud-run-source-deploy --location=us-central1
gcloud secrets delete sage-openrouter-key
gcloud iam service-accounts delete sage-run@<PROJECT_ID>.iam.gserviceaccount.com
```

If `observability.sh` ran, it left a sink, five metrics, a dataset and perhaps an account:

```bash
gcloud logging sinks delete sage-obs
for metric in sage_turns sage_failed_calls sage_turn_seconds sage_tokens_in sage_tokens_out; do
  gcloud logging metrics delete "$metric"
done
bq rm --recursive --dataset sage_obs
gcloud iam service-accounts delete \
  "sage-openrouter-broadcast@$(gcloud config get-value project).iam.gserviceaccount.com"
```

Or delete the whole project (`gcloud projects delete <PROJECT_ID>`), which is the only
way to be sure nothing is left running, and the reason to give this deployment a
project of its own rather than sharing one.
