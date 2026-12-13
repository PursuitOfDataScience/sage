#!/usr/bin/env python3
"""Write the commit message and pull request body for one corpus refresh.

    python tools/refresh_report.py DIR [--stamp docs_snapshot.json] [--date 2026-10-10]

`.github/workflows/refresh-corpus.yml` collects what the run produced into DIR and calls
this once the guards have run. It reads, all optional except the first:

    web-summary.json   the scraper's run summary (tools/rcc-web-scrape.py --summary)
    stamp-before.json  docs_snapshot.json as it was on main before the run
    docs-changes.txt   `git diff --cached --name-status --no-renames -- docs`
    ug-commits.txt     how many upstream User Guide commits the range covers
    guards.txt         one "name outcome" line per guard, outcome as GitHub reports it
    metrics.txt        tools/metrics.py --against output
    corpus.txt         tools/corpus_check.py output
    baseline.json      what it moved in evals/corpus_baseline.json (its --changes file)

and writes title.txt, message.txt (the commit message) and body.md into the same DIR.
A guard is anything that has to pass for the refresh to merge itself, and the body says
which did not, so the pull request a person is asked to review explains why.

    python tools/refresh_report.py DIR --website

is the workflow's last step, run after anything has merged: from web-summary.json alone
it says what the website refresh could not do, as GitHub annotations and in the step
summary, and exits 1 when a person has to act on it. A host that is down is a warning
until the scraper calls it overdue; a scrape the breaker refused is always an error.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone

UPSTREAM = "https://github.com/rcc-uchicago/user-guide"
LIMIT = 15000          # characters of any one pasted output; GitHub caps a body at 65536
GUARD_NAMES = {
    "ruff": "ruff check .",
    "pytest": "pytest -q",
    "assembly": "tools/assembly_check.py",
    "metrics": "tools/metrics.py --against (golden-set recall must not drop)",
    "corpus_check": "tools/corpus_check.py --update",
}
#: The findings `evals/corpus_baseline.json` records, as a reader of the pull request
#: needs them named. They are about the documents, so the refresh re-measures them
#: rather than failing on them, and the pull request is where a person sees them.
FINDINGS = {
    "empty_documents": "Empty documents (nothing in them can be answered)",
    "indexing_nothing": "Pages that were read and indexed nothing",
    "same_page_twice":
        "One page indexed twice (a wasted result slot; the fix is in the scrape)",
    "shared_boilerplate":
        "The same section on different pages (both kept: each cites its own page)",
    "near_duplicates": "Near-duplicate sections",
    "unfindable_by_title": "Pages their own title does not find",
}
OUTCOMES = {"success": "passed", "failure": "**FAILED**", "skipped": "skipped",
            "cancelled": "cancelled", "": "not run"}


def _read(directory: str, name: str) -> str:
    try:
        with open(os.path.join(directory, name), encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def _json(directory: str, name: str) -> dict:
    text = _read(directory, name)
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _plain(text: str) -> str:
    """No em dash goes into a commit or a pull request this repository writes, and pasted
    tool output can carry one (a page title, a report heading). A spaced one reads as a
    colon there, any other as a comma."""
    em = chr(0x2014)
    return text.replace(f" {em} ", ": ").replace(em, ", ")


def _clip(text: str) -> str:
    text = text.strip()
    if len(text) <= LIMIT:
        return text
    return text[:LIMIT] + f"\n... ({len(text) - LIMIT} more characters in the run log)"


def guards(directory: str) -> list[tuple[str, str]]:
    rows = []
    for line in _read(directory, "guards.txt").splitlines():
        name, _space, outcome = line.strip().partition(" ")
        if name:
            rows.append((name, outcome.strip()))
    return rows


def docs_changes(directory: str) -> dict[str, list[str]]:
    changes: dict[str, list[str]] = {"A": [], "M": [], "D": []}
    for line in _read(directory, "docs-changes.txt").splitlines():
        status, _tab, path = line.partition("\t")
        if path:
            changes.setdefault(status[:1], []).append(path)
    return changes


def _finding(value) -> str:
    if isinstance(value, list):
        return ", ".join(f"`{part}`" for part in value)
    return f"`{value}`"


def moved(directory: str) -> tuple[dict, list[str]]:
    """What the refresh re-measured, as it reads in the pull request."""
    changes = _json(directory, "baseline.json")
    lines = ["### What the documents moved", ""]
    if not changes:
        lines.append("Nothing recorded in `evals/corpus_baseline.json` moved.")
        return changes, lines + [""]
    lines += ["Findings about the documents rather than the code, so the refresh "
              "re-measured them into `evals/corpus_baseline.json` instead of failing, and "
              "CI holds the corpus to that file from now on. None of them held up the "
              "merge; they are listed so that a page which went empty or stopped being "
              "findable is seen.", ""]
    for key, row in changes.items():
        lines.append(f"**{FINDINGS.get(key, key)}**")
        lines += [f"- new: {_finding(item)}" for item in row.get("appeared", [])]
        lines += [f"- gone: {_finding(item)}" for item in row.get("went", [])]
        lines.append("")
    return changes, lines


def _hosts(rows: list) -> str:
    return f"{len(rows)} host" + ("s" if len(rows) != 1 else "")


def build(directory: str, stamp_path: str, day: str) -> tuple[str, str, str]:
    """(title, commit message, pull request body)."""
    run = _json(directory, "web-summary.json")
    before = _json(directory, "stamp-before.json")
    after = _json("", stamp_path) if stamp_path else {}
    old, new = before.get("user_guide_commit") or "?", after.get("user_guide_commit") or "?"
    commits = _read(directory, "ug-commits.txt").strip()
    docs = docs_changes(directory)
    checks = guards(directory)
    failed = [name for name, outcome in checks if outcome != "success"]

    added, changed = run.get("added", []), run.get("changed", [])
    removed, failures = run.get("removed", []), run.get("failed", [])
    refused, down = run.get("refused", ""), run.get("hosts_down", [])
    span = f"{old}..{new}" if old != new else f"unchanged at {new}"
    web = (f"web {len(added)} added, {len(changed)} changed, {len(removed)} removed, "
           f"{len(failures)} failed") + (f", {_hosts(down)} down" if down else "")
    if refused:
        web = "web not refreshed"
    title = f"Corpus refresh {day}: User Guide {span}, {web}"

    docs_line = (f"docs/: {len(docs['A'])} added, {len(docs['M'])} changed, "
                 f"{len(docs['D'])} removed")
    range_line = (f"User Guide {old}..{new}" + (f", {commits} upstream commits" if commits else "")
                  + f": {UPSTREAM}/compare/{old}...{new}" if old != new
                  else f"User Guide unchanged at {new}")
    pages_line = (f"Website: {run.get('fetched', 0)} of {run.get('listed', 0)} listed pages "
                  f"fetched; {len(added)} added, {len(changed)} changed, {len(removed)} "
                  f"removed, {len(failures)} failed; "
                  f"{len(run.get('available_not_included', []))} sitemap pages available, "
                  "not included.")
    if down:
        pages_line += (f" {_hosts(down).capitalize()} down, pages kept as they were: "
                       + ", ".join(row["host"] for row in down) + ".")
    if refused:
        pages_line = f"Website: not refreshed, the scraper refused to write: {refused}."
    changes, moved_lines = moved(directory)
    remeasured = (["Re-measured into evals/corpus_baseline.json: " + "; ".join(
        f"{key} +{len(row.get('appeared', []))} -{len(row.get('went', []))}"
        for key, row in changes.items()) + "."] if changes else [])
    message = "\n".join([title, "", range_line + ".", docs_line + ".", pages_line,
                         *remeasured, "",
                         "Opened by .github/workflows/refresh-corpus.yml."])

    if failed:
        verdict = ("**Left open for review**: " + ", ".join(GUARD_NAMES.get(name, name)
                                                           for name in failed)
                   + " did not pass, so this was not merged and Deploy was not run.")
    else:
        verdict = ("**Merging**: every guard passed and golden-set recall did not drop. "
                   "Deploy is dispatched once this lands on main.")

    web_row = (f"{run.get('fetched', 0)} fetched, {len(added)} added, {len(changed)} "
               f"changed, {len(removed)} removed, {len(failures)} failed"
               + (f", {_hosts(down)} down" if down else ""))
    body = [f"## Corpus refresh, {day}", "", verdict, "",
            "| | |", "| :- | :- |",
            f"| User Guide | {range_line.removeprefix('User Guide ')} |",
            f"| docs/ | {docs_line.removeprefix('docs/: ')} |",
            f"| web/ | {'not refreshed' if refused else web_row} |", ""]
    if refused:
        body += ["**web/ was not refreshed.** The scraper refused to write, so the website "
                 "pages are as they were on main, and the run is marked failed after this "
                 f"for a person to look at: {refused}", ""]

    body += ["### Guards", "", "| guard | result |", "| :- | :- |"]
    body += [f"| `{GUARD_NAMES.get(name, name)}` | {OUTCOMES.get(outcome, outcome)} |"
             for name, outcome in checks] or ["| (none recorded) | |"]
    body.append("")
    body += moved_lines

    body += ["### Website pages", ""]

    def listing(label: str, rows: list[str]) -> None:
        body.append(f"**{label}** ({len(rows)})" + (":" if rows else ""))
        body.extend(f"- {row}" for row in rows)
        body.append("")

    listing("Added", added)
    listing("Changed", changed)
    listing("Removed", [f"`{row['file']}`: {row['reason']}" for row in removed])
    listing("Failed", [f"{row['url']}: {row['error']} (failed run {row.get('runs', 1)}, "
                       f"file {row.get('file', 'kept')})" for row in failures])
    if run.get("redirected"):
        listing("Redirected", [f"{row['url']} -> {row['final_url']}"
                               for row in run["redirected"]])
    if run.get("blocked"):
        listing("Blocked by robots.txt", run["blocked"])
    if down:
        listing("Hosts down: nothing on them was fetched, and their pages are kept as they "
                "were until they answer again", [
                    f"{row['host']}: {row['error']}; {row['pages']} pages, down since "
                    f"{row['since']}" + (f", **{row['days']} days: overdue**"
                                         if row.get("overdue") else "")
                    for row in down])
    if run.get("stale_listing"):
        listing("Listed in web_pages.toml with no file any more (drop the line, or leave it "
                "to be fetched again when the sitemap shows a change)", run["stale_listing"])
    available = run.get("available_not_included", [])
    body += [f"<details><summary>Available, not included ({len(available)}): in the "
             "sitemap and not in web_pages.toml. Add a page under [allow] to start fetching "
             "it, or under [deny] to stop it being listed here.</summary>", ""]
    body += [f"- {url}" for url in available] + ["", "</details>", ""]

    body += ["### User Guide files", ""]
    if any(docs.values()):
        body += [f"<details><summary>{docs_line}</summary>", ""]
        for status, label in (("A", "added"), ("M", "changed"), ("D", "removed")):
            body += [f"- {label}: `{path}`" for path in docs.get(status, [])]
        body += ["", "</details>", ""]
    else:
        body += ["No file under docs/ changed.", ""]

    metrics = _read(directory, "metrics.txt")
    body += ["### Retrieval metrics, before and after", "",
             "```text", _clip(metrics) or "(not run)", "```", ""]
    corpus = _read(directory, "corpus.txt")
    body += ["### corpus_check", "", "<details><summary>What the refreshed corpus can and "
             "cannot answer</summary>", "", "```text", _clip(corpus) or "(not run)", "```",
             "", "</details>", ""]
    body.append("Opened by `.github/workflows/refresh-corpus.yml`; CI does not run on pull "
                "requests a workflow opens, so the guards above ran in that workflow.")
    return _plain(title), _plain(message), _plain("\n".join(body) + "\n")


def _command(text: str, *, prop: bool = False) -> str:
    """Text made safe for a workflow command, which reads % as an escape, and in a
    property (`title=`) the : and , that end one too."""
    text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return text.replace(":", "%3A").replace(",", "%2C") if prop else text


def website(directory: str) -> tuple[list[str], list[str], bool]:
    """(workflow commands, step summary lines, whether the run should fail) for what the
    website refresh could not do. Nothing at all when it could do everything."""
    run = _json(directory, "web-summary.json")
    commands: list[str] = []
    summary: list[str] = []
    fail = False
    down = run.get("hosts_down", [])
    if down:
        summary += ["### Hosts the website refresh could not reach", ""]
    for row in down:
        line = (f"{row['host']}: {row['error']}. Its {row['pages']} pages in web/ are kept as "
                f"they were; down since {row['since']}, {row['days']} days.")
        if row.get("overdue"):
            fail = True
            title = _command(f"{row['host']} down for {row['days']} days", prop=True)
            commands.append(f"::error title={title}::" + _command(
                line + " Take its pages out of web_pages.toml if it is gone for good, or "
                "leave them while RCC brings it back."))
        else:
            commands.append(f"::warning title={_command(row['host'] + ' is down', prop=True)}::"
                            + _command(line))
        summary.append(f"- {line}")
    if down:
        summary.append("")
    if run.get("refused"):
        fail = True
        commands.append("::error title=web/ was not refreshed::" + _command(
            f"The scraper refused to write: {run['refused']}. docs/ was refreshed without it."))
        summary += ["### web/ was not refreshed", "",
                    f"The scraper refused to write: {run['refused']}", ""]
    return commands, [_plain(line) for line in summary], fail


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("directory")
    parser.add_argument("--stamp", default="docs_snapshot.json")
    parser.add_argument("--date", default=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    parser.add_argument("--website", action="store_true",
                        help="say what the website refresh could not do, and exit 1 when "
                             "a person has to act on it")
    parsed = parser.parse_args()
    if parsed.website:
        commands, summary, fail = website(parsed.directory)
        print("\n".join(commands) if commands else "The website refresh did everything.")
        step = os.environ.get("GITHUB_STEP_SUMMARY")
        if step and summary:
            with open(step, "a", encoding="utf-8") as handle:
                handle.write("\n".join(summary) + "\n")
        return 1 if fail else 0
    title, message, body = build(parsed.directory, parsed.stamp, parsed.date)
    for name, text in (("title.txt", title + "\n"), ("message.txt", message + "\n"),
                       ("body.md", body)):
        with open(os.path.join(parsed.directory, name), "w", encoding="utf-8") as handle:
            handle.write(text)
    print(title)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
