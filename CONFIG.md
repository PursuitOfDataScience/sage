# Configuration

Two places, and the split is deliberate. **Knobs** (numbers, limits, switches) are
environment variables with defaults in [`sage/config.py`](sage/config.py). **Content**
(what the assistant is about, which documents it reads, where models come from) is
the [profile](profiles/README.md), because those are the things a second deployment
has to change and none of them are settings.

## Knobs

| Variable | Default | Purpose |
|---|---|---|
| `SAGE_PROFILE` | `./profiles/rcc.toml` | The deployment profile |
| `SAGE_DEFAULT_MODEL` | `openrouter:openrouter/free` | Model a fresh session starts on, `provider:model-id` |
| `SAGE_TOOLLESS_MODELS` | *(empty)* | Substrings of models that cannot call tools |
| `SAGE_VISION_MODELS` | `pixtral,claude` | Substrings of models that can be shown an image |
| `SAGE_MAX_TOKENS` | `8000` | Response cap. Generous: 1600 cut answers off mid-sentence |
| `SAGE_TEMPERATURE` | `0.2` | Sampling temperature |
| `SAGE_MAX_TOOL_ROUNDS` | `4` | Search/read rounds before the turn must answer |
| `SAGE_MAX_MODEL_ATTEMPTS` | `0` *(the whole lineup)* | Models one turn may ask before it gives up. A model that fails in a way another model might not (an empty reply, a spent allowance, a 5xx) hands the question to the next one automatically. `1` switches that off; a lineup of eight can cost forty provider calls in the worst case, which is what `SAGE_CALL_BUDGET` is for |
| `SAGE_ROUTER_RETRIES` | `2` | Times a turn may ask a ROUTER again after it produced no answer. Only for the ids a profile lists under `routers`, where the same name resolves to a different model per request: a re-ask there is a different model, which the lineup walk above cannot reach. `0` switches it off, and so does `SAGE_MAX_MODEL_ATTEMPTS=1` |
| `SAGE_PIN_ROUTED_MODEL` | `0` | Keep a turn's later rounds on the model a ROUTER served its first tool round, instead of a new roll per request. Off until `tools/agent_bench.py` shows it helps; a pinned request that fails asks the router again, once, with no backoff |
| `SAGE_OPENROUTER_ROUTERS` | `openrouter/free` | Which of that provider's ids are routers rather than models |
| `SAGE_SEARCH_RESULTS` | `6` | Results per search |
| `SAGE_MAX_PER_PAGE` | `2` | Sections of one page allowed in a result set |
| `SAGE_SYNONYM_WEIGHT` | `0.8` | Weight of expanded synonym terms |
| `SAGE_HISTORY_CHAR_BUDGET` | `48000` | History size before oldest turns are trimmed |
| `SAGE_MAX_PROMPT_CHARS` | `8000` | Longest question accepted |
| *(no variable)* | `openrouter/free` → `enigma` | The name the reader is shown, set by `labels` in the profile. See [Naming a model](#naming-a-model); it has no environment override on purpose |
| `SAGE_OPENROUTER_FREE_MARKS` | `openrouter/free` | Which OpenRouter models enter the lineup. The default is the router's own id, so exactly one does; `:free` would pull in all 18 free models and hand their upkeep back to you |
| `SAGE_OPENROUTER_FREE_ONLY` | `1` | Off, the lineup holds all 387 models OpenRouter fronts, most of which need a balance |
| `SAGE_ZEN_DENY` | *(see profile)* | Model ids never offered, however the provider lists them. For a model that is served and cannot answer. Maintained by `lineup.yml`, and cleared when the model answers again |
| `SAGE_STREAM_REPAINT_MS` | `40` | Shortest gap between repaints of a streaming answer. Deltas arriving inside one interval are drawn together, because `write_stream` redraws the whole answer every time. `0` = one repaint per delta |
| `SAGE_STATUS_ARGUMENT_CHARS` | `160` | How much of a tool's argument the progress block shows: the query searched for, and the *title* of the section read, since a corpus path is this repo's name for a file and not the documentation's. A ceiling on what a model can put in the page, not a layout number: the row ellipses whatever is too wide for the window it is in. Raised from 96, which ellipsed the longest title the shipped docs produce |
| `SAGE_STATUS_TAIL_CHARS` | `30` | How short an argument's last word has to be for the animated ellipsis to be glued to it. The dots ride in the message's own text flow, so a wrapped row would otherwise break between the last word and them and leave the dots alone on a line at the left margin, 740px from the words they belong to, which is the drift this number exists to stop. `white-space: nowrap` does the gluing and cannot be applied blindly: a single unbreakable token the length of `SAGE_STATUS_ARGUMENT_CHARS` has to stay breakable or it overflows the column by up to 127px. 30 is longer than any word a real section title contains and still fits beside the dots at 500px |
| `SAGE_MAX_UPLOAD_BYTES` | `10485760` | Upload size limit, per file |
| `SAGE_PDF_OCR` | *(empty = off)* | A `provider:model` to send a scanned PDF (no text layer) through, using that provider's PDF parser. Every failure keeps the reader's "Scanned PDFs need OCR" message. The file leaves for the provider and its parsing engine, and OpenRouter wants a $0.50 balance for any file. See [`sage/ocr.py`](sage/ocr.py) |
| `SAGE_PDF_OCR_ENGINE` | `cloudflare-ai` | Who parses it: `cloudflare-ai` (free) or `mistral-ocr` ($2 per 1000 pages, better on real scans) |
| `SAGE_MAX_ATTACHED_BYTES` | `20971520` | Upload size limit, across one turn |
| `SAGE_IMAGE_MAX_EDGE` | `1568` | Longest edge an image is downscaled to before it is sent |
| `SAGE_MAX_IMAGE_REQUEST_BYTES` | `4194304` *(4 MiB)* | Ceiling on the assembled base64 image bytes in one request. Base64 inflates by a third, so a legal `SAGE_MAX_ATTACHED_BYTES` of uploads can become a 26 MB request no model accepts, and a data URL is deliberately uncounted against the character budget, so nothing else bounded it. What fits is sent; the rest are named in the text, and the first image always goes |
| `SAGE_FEEDBACK_LOG` | *(unset)* | A JSONL file that gets every [record](#records), and the switch that draws the 👍/👎 row under an answer. Unset = no rating row and no file |
| `SAGE_TELEMETRY` | *(unset)* | Where an operator's copy of every [record](#records) goes: `stdout` (one JSON line each, for Cloud Run's log collector) or a file path. Never draws the rating row. Unset = nowhere |
| `SAGE_DEPLOYMENT` | `local` | Stamped on every record as `deploy`. `deploy/cloudrun.sh` sets `cloudrun` |
| `SAGE_GIT_SHA` | *(empty)* | Stamped on every record as `git_sha`. `deploy/cloudrun.sh` sets it from `git rev-parse --short HEAD` |
| `LOG_LEVEL` | `WARNING` | Python log level. Records do not go through `logging`, so this cannot hide them |

The full set, with the measurements behind each default, is in
[`sage/config.py`](sage/config.py), which is written to be read.

## Records

One JSON object per line, written to every sink that is set (`SAGE_FEEDBACK_LOG`,
`SAGE_TELEMETRY`) and to nothing when neither is. Built in
[`sage/feedback.py`](sage/feedback.py) and written by
[`sage/telemetry.py`](sage/telemetry.py), which never raises into a turn, warns once per
process if a sink fails, and never touches the network. A `stdout` line also carries
`severity` (`WARNING` for a failed turn or call, `INFO` otherwise) and a short `message`,
which Cloud Logging lifts out of the payload.

Every record starts with the same fields:

| Field | Meaning |
| --- | --- |
| `v` | Schema version, `1`. Bumped when a field changes meaning, not when one is added |
| `kind` | `turn`, `call`, `miss` or `rating` |
| `at` | UTC, ISO 8601, to the millisecond |
| `deploy`, `git_sha` | `SAGE_DEPLOYMENT` and `SAGE_GIT_SHA` |
| `session` | A random id per browser session. Never the signed-in account, never the rate limiter's key |
| `turn_id` | One id per question, failovers included. Joins a turn to its calls, its miss and its rating |

| Kind | Its own fields |
| --- | --- |
| `turn` | `question` (first 1000 characters), `outcome` (`answered` or `failed`), `model`, `error_kind`, `rounds`, `searches`, `sections`, `caveats`, `sources`, `redacted`, `seconds`, `corpus` (the docs' upstream commit), `prompt` (12 hex characters of the system prompt's SHA-256), `served_model`, `tried`, `think`, `steer` (`""`, `shorter` or `longer`), `calls`, `tokens_in`, `tokens_out`, `ttft_s`, `attachments` (`{count, kinds}`), `cost_usd` |
| `call` | `n` (counts across the whole turn), `round`, `provider`, `model` (the id asked for), `served_model` (the one that answered), `ok`, `error_kind`, `status`, `finish_reason`, `ttft_s`, `seconds`, `tokens_in`, `tokens_out`, `tool_calls` (names only), `toolless`, `cost_usd`, `tokens_reasoning`, `tokens_cached`, `upstream_attempts`, `route_strategy`, `route_candidates`, `guardrail_flags`, `audit_outcome`, `audit_broken`, `audit_top` |
| `miss` | `queries`, `question` |
| `rating` | `verdict`, `question`, `answer` (first 4000 characters), `sources` |

What the less obvious ones mean:

- **`tried`** lists `{model, error_kind}` for every attempt that failed before the answer,
  or every attempt on a failed turn. A router asked again after an empty answer appears
  once per attempt.
- **`seconds`** and **`ttft_s`** run from the turn's start, so a turn rescued by a failover
  is charged for both models. `ttft_s` ends at the first text of the answer that was kept.
- **`tokens_in`/`tokens_out`** are summed over every call, and `null` when no call
  reported usage. Output counts thinking, which Gemini reports outside `completion_tokens`.
- **`ok`** is `false` for a call the turn could not use, including a stream the app refused
  to ship (`empty`), and `null` with `error_kind: interrupted` for one the reader cut off.
- **`cost_usd`** is what the endpoint said it charged, in dollars: `0` for a free model,
  `null` where nothing was reported (Vertex and the Gemini API do not report a charge). The
  turn's is the sum of its calls. It is the measured cost per call that `SAGE_CALL_BUDGET`
  is meant to be set from.
- **`upstream_attempts`**, **`route_strategy`**, **`route_candidates`** and
  **`guardrail_flags`** come from OpenRouter's router metadata, for an entry that declares
  `route_metadata`. More than one attempt is a failover inside the router that the app never
  saw; `guardrail_flags` names each guardrail stage that detected something, as
  `name:action`.
- **`audit_*`** is the content audit's verdict (`sage/alignment.py`), empty unless an
  entry declares `alignment`.

Never in a record: answer text (only `rating` quotes what was rated), attachment names or
contents, tool arguments, the signed-in identity. A stopped or abandoned turn leaves its
`call` records and no `turn` record.

## Variables the shipped profile declares

These exist because [`profiles/rcc.toml`](profiles/rcc.toml) asks for them by name
(`path_env`, `models_env`, `key_env`, …). Your profile declares its own, or none.

| Variable | Default | Purpose |
|---|---|---|
| `OPENROUTER_API_KEY` | *(one key required)* | OpenRouter key (`sk-or-v1-…`). The free router needs no balance |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | OpenAI-compatible endpoint |
| `SAGE_OPENROUTER_MODELS` | `openrouter/free` | Fallback list if `GET /models` fails |
| `MISTRAL_API_KEY` | *(one key required)* | Mistral API key |
| `OPENCODE_API_KEY` | *(one key required)* | OpenCode Zen key (`sk-zen-…`), free tier |
| `OPENCODE_BASE_URL` | `https://opencode.ai/zen/v1` | OpenAI-compatible endpoint |
| `SAGE_MISTRAL_MODELS` | small/medium/large | Mistral models in the lineup |
| `SAGE_OPENCODE_MODELS` | deepseek-v4-flash-free, … | Fallback list if `GET /models` fails |
| `SAGE_ZEN_FREE_ONLY` | `1` | Offer only Zen's free models. `0` for a paid balance |
| `SAGE_ZEN_FREE_MARKS` | `-free,big-pickle` | How a free Zen model is recognised |
| `RCC_DOCS_PATH` | `./docs` | User Guide markdown source |
| `RCC_WEB_PATH` | `./web` | Scraped website text source |
| `RCC_DOCS_BASE_URL` | `https://docs.rcc.uchicago.edu/` | Where citations point |
| `SAGE_EXCLUDE_HOSTS` | radiology + vislab hosts | Scraped hosts to keep out of the index (`SAGE_EXCLUDE_HOSTS=` indexes everything) |
| `SAGE_EXCLUDE_FILES` | publication lists | Files to keep out of the index |

Any of these keys can go in `.streamlit/secrets.toml` (gitignored) instead of the
environment. On Streamlit Community Cloud that is **Settings → Secrets**, as
`OPENROUTER_API_KEY = "sk-or-v1-..."`. At least one is needed; set several and the
lineup holds all of them, and an automatic failover can cross between them.

## Providers

Both shipped adapters normalise onto the same streaming chunk, so nothing downstream
knows which is in use.

- **Mistral**: the official SDK.
- **OpenRouter**: `https://openrouter.ai/api/v1`, and the entry is one model id:
  `openrouter/free`, OpenRouter's *Free Models Router*, shown as **`enigma`** wherever
  the app names a model at all, because the served id names a billing arrangement rather
  than a model (see [Naming a model](#naming-a-model)). It picks a free model per
  request from whatever is currently up, filtered to the ones supporting the parameters
  the request carries, so a tool-calling turn is never routed to a model that cannot
  call a tool. This is the provider that needs no lineup maintenance (see
  [When the lineup moves](#when-the-lineup-moves)).

  Measured before it was trusted (2026-08-28, six requests, the app's own question and
  tool schema): six tool calls out of six, median 1.4s, routed across five different
  free models, one of which answered `429 … temporarily rate-limited upstream` when
  asked directly in the same minute. It absorbs the upstream failures rather than
  passing them on, which is the point.

  What it costs: the model changes turn to turn, so speed and answer quality vary in a
  way a pinned model's do not, and the reader cannot tell which model wrote what they
  are reading. Availability over consistency, deliberately.
- **OpenCode Zen**: the OpenAI-compatible endpoint at `https://opencode.ai/zen/v1`.
  Its model list comes from `GET /models` at runtime, because a free tier's lineup
  changes without notice; the profile's list is only the fallback. Zen serves its paid
  lineup from the same endpoint, so the app keeps only the free ones, matched by
  naming convention (`-free`, plus stealth codenames) rather than a hardcoded list,
  since the lineup moves. `SAGE_ZEN_FREE_ONLY=0` takes everything, for a deployment
  with a balance. The tier marker is part of the id sent upstream and of the filter
  that reads it, but not of `Model.label`: it is billing plumbing, and no part of what
  the model is.

Models that cannot call tools answer from a **single retrieval pass** instead of the
search/read loop: searched up front, matching sections in the prompt, still cited.
Set `SAGE_TOOLLESS_MODELS`, or let the app detect it: a provider that rejects tools is
retried that way.

The **Think** pill in the corner of the input box sends OpenRouter's `reasoning`
parameter, which a provider entry turns on with `reasoning = true`, declared per
provider rather than read off `kind`, because `kind = "openai"` covers both OpenRouter
and Zen and only one of them has heard of the field; an unknown key is a 400 from any
endpoint entitled to be strict about its own wire format. Of the three shipped providers
only OpenRouter has it, and the same flag decides whether the pill is drawn at all: it
is read off the model answering *now*, so a failover onto Mistral or Zen takes the pill
off the page for that turn rather than leaving a control that does nothing, and a new
question (which resets the session to `SAGE_DEFAULT_MODEL`) is what brings it back.
What it costs is output tokens, since reasoning tokens are billed as output, and the
request asks for the transcript to be *excluded*: the model still thinks, and nothing in
this app can display a transcript anyway. There is no environment override and no effort
dial, because `reasoning_effort` is supported by only a minority of the models the router
picks from: a low/medium/high setting would be honoured on some turns and ignored on
others, with nothing on screen able to say which.

OFF sends nothing, and on most models nothing is not off: the paid stand-in reasons at
its default `high` effort either way. A provider entry may name what OFF sends instead
(`think_off = "none"`, or `SAGE_OPENROUTER_THINK_OFF=none` for the shipped one), and it is
sent only to a model whose catalogue entry says reasoning is optional and takes that
value, never to a router. The shipped profile leaves it empty until its effect on answers
is measured.

### Naming a model

A model's name (`Model.label`) is normally its served id with the tier marker taken
off, because billing plumbing is not part of a name. That is not enough for an id that is
not a name at all: `openrouter/free` says which free tier the request draws on, and the
model behind it is a different one every turn, so no specific model name would be right
either.

So a provider entry may carry `labels`, a mapping of served id to the word the reader
sees:

```toml
labels = { "openrouter/free" = "enigma" }
```

The name reaches fewer places than it did. The model picker was where a reader read it
every turn, and `#84` removed it, so nothing on the page names the model answering as a
matter of course: what is left is the error card's "→ Use <model>" button, and the line
saying an attached image will not be looked at, which renders only once a failover has
landed on a model that cannot see one. `labels` still earns its keep on both.

The id is untouched everywhere it counts (upstream, in `Model.key`, in the feedback
log, in `tools/agent_bench.py`, and in the error card's technical-details panel), so
nothing that measures a model ends up measuring a nickname. There is deliberately no
`SAGE_*` override: a mapping cannot be spelled in an environment variable without
inventing a syntax to get wrong, and a deployment that wants different names has a
profile of its own.

### A note on the free tier

OpenCode Zen meters free models per **IP address**, per model, per UTC day, before
authentication: your key is not what is counted, and on a shared network neither is
your traffic. It also gives its own CLI a larger daily allowance than other clients,
chosen by `User-Agent`. `profiles/README.md` has the measurements and the
`user_agent` setting that exists because of them.

The practical consequence: treat the free models as a fallback. A funded key (Zen's
paid models are metered per key, per minute) or a provider that meters per account is
what makes a shared deployment dependable.

### When the lineup moves

**On OpenRouter, nothing at all, including by this repository.** Its entry is the
router, and `free_marks` is the router's own id, so `free_only` narrows the 387 models
OpenRouter fronts to exactly that one and discovery cannot widen it. There is no
fallback list to go stale, no retirement clock (a free model going dark is the router's
problem, and demonstrably its behaviour), and no stealth codename to hunt, because
OpenRouter publishes exact per-model pricing and every zero-priced model it serves says
so in its id. `lineup.yml` therefore runs with `--provider opencode`: unscoped, the 386
models the rule does not match would land in the stealth-codename queue and every run
would spend its whole probe budget asking paid models whether they are secretly free.

Widening that rule to `:free` would offer all 18 of OpenRouter's free models (the
suffix is exact in both directions) and would put them back under the maintenance
below, which is the arrangement the router was chosen to avoid. On the sweep it was
measured against, nine of those eighteen were rate-limited or dead.

The rest of this section is about Zen. Nothing has to be done there either for a model
that appears or disappears. The lineup is built from
`GET /models` and filtered by `free_marks`, so a model Zen starts serving free under a
`-free` name is in it the moment it exists (`muse-spark-1.2-contributor-free` was in the
lineup before the profile named it), and `SAGE_DEFAULT_MODEL` naming something no
longer served falls through to the first discovered option rather than failing.

`tools/lineup_check.py` covers the four things that rule cannot do on its own, and
`.github/workflows/lineup.yml` runs it daily:

| It catches | Because |
| --- | --- |
| A free model published under a **stealth codename** | The rule cannot invent the next `big-pickle`. Reported for a human; the tool never edits `free_marks` |
| A model that is **served but cannot answer** | `north-mini-code-free` was in the list and answering 401 from Zen's upstream. A list-only check calls that healthy |
| **How long** a model has been gone | The profile keeps a model that broke today, on the grounds that outages end. The ledger makes that a date instead of a hunch |
| The repo's **own record going false** | The fallback list matters only on the day discovery fails, which is the worst day to find out it is stale |

```bash
python tools/lineup_check.py                    # drift only: no key, no requests
python tools/lineup_check.py --probe            # + one completion per unclassified name
python tools/lineup_check.py --probe --update   # + append served free models
```

`GET /models` needs no key, so the drift half costs nothing and needs no secret. Probes
run only against names the ledger has not classified before (the one-time sweep of
Zen's 55 paid models took 6.5s and spent no allowance, since a paid model on a free key
is refused before it generates), so a day the lineup does not move costs nothing.

Two things it will not do. It **never reorders or removes**: the first entry of the
profile's list is what a fresh session starts on and what an automatic failover lands
on, which is a judgement no catalogue listing can make. And it is **never a CI gate**,
for the reason [`EVAL.md`](EVAL.md) gives about Axis B: a free tier rotating its lineup
is not this repository's fault, and a check that is red most weeks gets loosened until
it is quiet. It opens a pull request when there is an edit to make and updates one issue
when there is not.

One trap worth knowing if you write your own probe: it must ask for `SAGE_MAX_TOKENS`,
not a small number. A reasoning model spends the budget on thinking it does not emit:
`muse-spark-1.2-contributor-free` at `max_tokens=200` returns `completion_tokens: 200`
and an empty completion, three times out of three, and reads as a dead endpoint.

## Server settings

[`.streamlit/config.toml`](.streamlit/config.toml). The theme is stated **twice**,
under `[theme.light]` and `[theme.dark]`, so Streamlit keeps following the browser's
colour scheme: setting any `[theme]` value at all makes the theme a custom one, whose
`base` defaults to light, and `static/app.css` would then go dark on a dark-mode
device while Streamlit painted a white page underneath it. `server.maxUploadSize` is
deliberately larger than `SAGE_MAX_UPLOAD_BYTES` for a related reason: Streamlit
renders its own "file is too large" inside the uploader widget, which this app hides,
so the app has to be the one that refuses.

The typeface is stated there too, and it has to be: `[theme] font` and
`[theme] codeFont` are the only things that reach Streamlit's own widgets, while
`--font-sans` / `--font-mono` in `static/app.css` are the only things that reach the
markup this app writes itself. Both name IBM Plex, and `tests/test_streamlit_config.py`
holds the two files to the same families. The faces are five OFL woff2 files in
[`static/fonts/`](static/fonts) rather than a Google Fonts URL, so an offline
deployment renders correctly and no third party sees the reader, which is why
`server.enableStaticServing` must stay `true`: the `app/static/…` urls under
`[[theme.fontFaces]]` 404 without it, and a 404 there is not an error anywhere. The
page simply renders in the browser's default sans.

## Sharing a deployment

One key, one public URL, and a turn that costs up to `SAGE_MAX_TOOL_ROUNDS + 1`
provider calls. A spent key does not make the app slower, it ends it for everyone
until a human notices, so there are two limits, protecting two different things.

| Variable | Default | Meaning |
| --- | --- | --- |
| `SAGE_RATE_BURST` | `5` | Questions one person may ask back-to-back before the sustained rate applies |
| `SAGE_RATE_REFILL_SECONDS` | `15` | One question back per this many seconds (≈4/min sustained, ≈20 per 5 min) |
| `SAGE_DAILY_TURNS` | `100` | Questions per person per day. A backstop against a loop, not a quota |
| `SAGE_CALL_BUDGET` | `0` (off) | **Provider calls for the whole deployment** per window. See below |
| `SAGE_BUDGET_WINDOW_SECONDS` | `86400` | The window the budget resets over |
| `SAGE_TOOL_RESULT_CHAR_BUDGET` | `60000` | Total tool output one turn may accumulate across all rounds |

Set any of them to `0` to switch that limit off.

**The per-person limits are a token bucket, not a fixed window**, because a window is
worse at both ends: it lets someone spend a whole allowance at 11:59 and another at
12:00, and it refuses a legitimate quick follow-up that lands just inside a boundary.
The defaults are invisible to normal use: an answer takes 20–60s to read, so
sustained demand is well under the refill rate.

**`SAGE_CALL_BUDGET` is the one that protects the key, and it is off by default** only
because the right number depends on a plan this repo cannot see. Set it from real
spend: `daily budget ÷ measured cost per call`. Note it counts *calls*, not questions:
one question is one to `MAX_TOOL_ROUNDS + 1` requests, so a limit counted in messages
says nothing about what the key is charged. Until it is set, nothing bounds a day's
spend.

Counters live in memory, shared across sessions in the one process Streamlit runs.
They reset when the app restarts, which on a platform that hibernates idle apps is
roughly daily. A deployment that needs the budget to survive a restart needs external
storage.

**Or a cap the provider keeps.** OpenRouter's own limits are shared by every instance and
survive a restart: a credit limit on the deployment's key with a daily reset (every plan),
and a workspace budget. A request past either is refused with a `403` before it reaches a
model, which the app reads as `quota` and fails over from. An entry that declares
`status_path` has those counters read hourly, off the page's thread, and a WARNING logged
once a tenth or less is left of the key's limit or of the account's free-model requests
(`SAGE_LIMIT_WARNING_FRACTION`, default `0.1`, `0` = off). `python tools/provider_status.py`
prints the same numbers on demand.

| Variable | Default | Meaning |
| --- | --- | --- |
| `SAGE_LIMIT_WARNING_FRACTION` | `0.1` | Share of a provider-side limit left at which a WARNING is logged |

### Requiring a login

Off unless configured, and the highest-leverage control here by some distance: it
turns "anyone with the URL" into "people with an account you named".

| Variable | Default | Meaning |
| --- | --- | --- |
| `SAGE_REQUIRE_LOGIN` | `0` | Require a signed-in account |
| `SAGE_ALLOWED_EMAIL_DOMAINS` | *(empty = any)* | Comma-separated domains allowed past the gate |

Needs an OIDC provider in `.streamlit/secrets.toml`
([Streamlit's guide](https://docs.streamlit.io/develop/concepts/connections/authentication)):

```toml
[auth]
redirect_uri = "https://your-app.example/oauth2callback"
cookie_secret = "a long random string"
client_id = "…"
client_secret = "…"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
```

Then `SAGE_REQUIRE_LOGIN=1` and `SAGE_ALLOWED_EMAIL_DOMAINS=your-org.edu`. **Leave the
domain list empty and a Google client authenticates the entire internet**, so set it.
Setting the flag *without* an `[auth]` block does not lock the app: it runs open and
logs an error, because the alternative is a sign-in button that cannot work, locking
out whoever set the flag.

Signing in also makes the limits enforceable rather than advisory: anonymous readers
are keyed by session, and a new private window is a new session. Identity is never
keyed on IP address: campus NAT and a VPN put hundreds of people behind one, so a
per-IP cap either does nothing or locks out a whole building.

One consequence worth deciding on deliberately: with a login, the feedback log becomes
attributable to named people, and readers paste job scripts into this app. The records
themselves never carry the account (their `session` is a random id), but the questions
in them are still the readers' own words.

## Keeping the bundled corpus fresh

`docs/` is a snapshot of the upstream
[`user-guide`](https://github.com/rcc-uchicago/user-guide) repo, and `web/` of the RCC
websites. [`.github/workflows/refresh-corpus.yml`](.github/workflows/refresh-corpus.yml)
refreshes both every Saturday morning (Chicago time), runs the checks CI would, and
merges and deploys the result when every check passes and golden-set recall holds.
Otherwise it leaves the pull request open, labelled `corpus-refresh-needs-review`. By
hand, from an internet-connected host:

```bash
./refresh-docs.sh            # pull the User Guide, sync docs/, stamp docs_snapshot.json
./refresh-docs.sh --scrape   # and refresh web/ from the website
```

The website half is [`tools/rcc-web-scrape.py`](tools/rcc-web-scrape.py). It fetches only
the pages [`web_pages.toml`](web_pages.toml) lists, and of those only the ones the sitemap
says changed or that have no sitemap date; it obeys robots.txt and its 10-second crawl
delay, and keeps per-page state in `web_manifest.json`. A page is removed after two failed
runs in a row, or once it leaves the sitemap. If more than 10% of a run's fetches fail, or
`web/` would lose more than a fifth of its text, it writes nothing and exits 3, and
`refresh-docs.sh` still syncs `docs/` and then exits 3 itself: the website never holds
back the User Guide. A host that does not answer (its robots.txt or sitemap, or two of
its pages in a row) is down rather than failing: its pages are kept exactly as they
were, the run carries on with the other hosts, and the manifest records since when.
The weekly run warns about a host that is down and fails once it has been down for
two weeks, which is the point to decide whether its pages leave `web_pages.toml`. A
sitemap page that is not listed is reported on every run as "available, not included":
add it under `[allow]` to fetch it, or under `[deny]` to stop the report.

Paths are repo-relative and overridable with `RCC_USER_GUIDE_REPO`, `RCC_WEB_SCRAPER`,
`RCC_WEB_PAGES`, `RCC_WEB_MANIFEST` and, for the run summary, `RCC_WEB_SUMMARY`. Without
`--scrape`, `RCC_WEB_MIRROR` names a `web/` built elsewhere to mirror in. The sync date,
the upstream commit and the page counts land in `docs_snapshot.json`, which is rewritten
only when something changed.

This script is specific to that corpus. Another deployment keeps its documents fresh
however it likes: the app only ever reads the trees the profile names.
