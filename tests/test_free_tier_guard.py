"""The public deployment cannot spend money, and closes before its free grant runs out.

Vertex billed real questions in December 2026, after the trial credit ended. The first
class holds the deploy script to free models; the second covers the guard that makes the
service private, with Google's API stubbed.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import pathlib
import re

import pytest

from sage import profile as profile_mod

ROOT = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("guard", ROOT / "deploy" / "free_tier_guard.py")
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)


class TestTheDeploymentIsFree:
    script = (ROOT / "deploy" / "cloudrun.sh").read_text(encoding="utf-8")
    env = dict(
        pair.split("=", 1)
        for pair in re.search(r'--set-env-vars="([^"]*)"', script).group(1).split(",")
    )

    def test_vertex_is_off(self):
        assert "SAGE_VERTEX" not in self.env
        assert not self.env["SAGE_DEFAULT_MODEL"].startswith("vertex:")

    def test_openrouter_offers_only_its_free_router(self, monkeypatch):
        for name, value in self.env.items():
            if name.startswith("SAGE_OPENROUTER"):
                monkeypatch.setenv(name, value)
        entry = profile_mod.load(str(ROOT / self.env["SAGE_PROFILE"])).provider("openrouter")
        assert list(entry.models) == ["openrouter/free"]
        assert list(entry.free_marks) == ["openrouter/free"]

    def test_one_instance_at_most_and_none_when_idle(self):
        assert "--max-instances=1 " in self.script
        assert "--min-instances=0 " in self.script


class TestTheGuard:
    COMPUTE, TRAFFIC, REQUESTS = guard.GRANTS

    def run(self, monkeypatch, usage, ingress="INGRESS_TRAFFIC_ALL", argv=()):
        """Run `main` against a stubbed Google; returns (exit code, PATCH bodies)."""
        patched = []

        def call(url, token, body=None):
            if "monitoring" in url:
                axis = next(a for a, (m, _) in guard.GRANTS.items()
                            if m.replace("/", "%2F") in url)
                points = [{"value": {"doubleValue": usage.get(axis, 0)}}]
                return {"timeSeries": [{"points": points}]}
            if body is not None:
                patched.append((url, body))
            return {"ingress": ingress}

        monkeypatch.setattr(guard, "call", call)
        monkeypatch.setenv("PROJECT_ID", "p")
        monkeypatch.setenv("GOOGLE_TOKEN", "t")
        return guard.main(list(argv)), patched

    def test_ordinary_use_changes_nothing(self, monkeypatch):
        assert self.run(monkeypatch, {self.COMPUTE: 865, self.TRAFFIC: 83e6}) == (0, [])

    @pytest.mark.parametrize("axis", list(guard.GRANTS))
    def test_half_of_any_grant_closes_it_and_says_so(self, monkeypatch, axis):
        code, patched = self.run(monkeypatch, {axis: guard.GRANTS[axis][1] * 0.5})
        assert code == 1
        [(url, body)] = patched
        assert url.endswith("/services/sage?updateMask=ingress")
        assert body == {"ingress": guard.CLOSED}

    def test_an_already_closed_service_is_left_alone(self, monkeypatch):
        assert self.run(monkeypatch, {self.COMPUTE: 1e6}, ingress=guard.CLOSED) == (0, [])

    def test_a_dry_run_changes_nothing(self, monkeypatch):
        assert self.run(monkeypatch, {self.COMPUTE: 1e6}, argv=["--dry-run"]) == (0, [])

    def test_usage_it_cannot_read_is_an_error(self, monkeypatch):
        def refuse(*_args):
            raise OSError("403")

        monkeypatch.setattr(guard, "call", refuse)
        monkeypatch.setenv("PROJECT_ID", "p")
        monkeypatch.setenv("GOOGLE_TOKEN", "t")
        with pytest.raises(OSError):
            guard.main([])

    def test_integer_and_missing_series_both_add_up(self):
        points = [{"value": {"int64Value": "3"}}, {"value": {"doubleValue": 1.5}}]
        assert guard.total({"timeSeries": [{"points": points}, {"points": points}]}) == 9
        assert guard.total({}) == 0

    def test_the_month_starts_at_midnight_pacific(self):
        # 03:00 UTC on 1 January is still 31 December in California.
        start = guard.month_start(dt.datetime(2027, 1, 1, 3, tzinfo=dt.timezone.utc))
        assert (start.year, start.month, start.day, start.hour) == (2026, 12, 1, 0)
