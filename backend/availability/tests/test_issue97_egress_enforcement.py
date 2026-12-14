"""P04 — trusted-runner network enforcement (OS/container level).

Container-level enforcement lives in ``docker-compose.test.yml`` (profile
``egress-test``, network ``egress-isolated`` with ``internal: true``) and is
exercised live by ``scripts/test-issue97-egress-isolated.sh``. These unit
tests cover the parts that must hold without Docker:

* the probe's pure policy helpers (allowlist parsing, credential-env
  assertion, output capping) behave correctly, and
* the committed compose test config really declares an internal network,
  an egress-test worker with no usable prod/paid credentials, and no
  interference with the existing ``test`` profile services.

No test here opens a socket to any external destination.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

_SCRIPTS_DIR = Path("/app/scripts")
if not _SCRIPTS_DIR.is_dir():  # local (non-container) fallback
    _SCRIPTS_DIR = Path(__file__).resolve().parents[3] / "scripts"


def _load_module(name: str):
    path = _SCRIPTS_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader, f"cannot load {path}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


probe = _load_module("issue97_egress_probe")
marker = _load_module("issue97_egress_marker")


class ProbePolicyTests(SimpleTestCase):
    def test_parse_allowlist_trims_and_lowercases(self):
        self.assertEqual(
            probe.parse_allowlist(" Egress-Marker , db-test "),
            {"egress-marker", "db-test"},
        )
        self.assertEqual(probe.parse_allowlist(""), set())

    def test_is_allowlisted_is_case_insensitive(self):
        allowlist = {"egress-marker"}
        self.assertTrue(probe.is_allowlisted("EGRESS-MARKER", allowlist))
        self.assertFalse(probe.is_allowlisted("external.invalid", allowlist))
        self.assertFalse(probe.is_allowlisted("db-test", allowlist))

    def test_credential_env_clean_flags_nonempty_secrets(self):
        clean = {name: "" for name in probe.SECRET_ENV_VARS}
        self.assertEqual(probe.credential_env_clean(clean), [])
        dirty = dict(clean, RAPIDAPI_KEY="real-looking-value")
        self.assertEqual(probe.credential_env_clean(dirty), ["RAPIDAPI_KEY"])

    def test_credential_env_clean_treats_missing_as_clean(self):
        self.assertEqual(probe.credential_env_clean({}), [])

    def test_cap_bytes_truncates_only_above_limit(self):
        capped, truncated = probe.cap_bytes(b"x" * 100, 10)
        self.assertEqual(capped, b"x" * 10)
        self.assertTrue(truncated)
        untouched, truncated = probe.cap_bytes(b"xy", 10)
        self.assertEqual(untouched, b"xy")
        self.assertFalse(truncated)

    def test_probe_targets_are_synthetic_only(self):
        # The hard-coded destinations must stay synthetic/internal:
        # RFC 5737 TEST-NET-1 + .invalid hosts only.
        self.assertEqual(probe.EXTERNAL_IP, "192.0.2.1")
        self.assertEqual(probe.EXTERNAL_HOST, "external.invalid")
        self.assertTrue(probe.NON_ALLOWLISTED_HOST.endswith(".invalid"))
        for name in ("JUSTWATCH_API_KEY", "NOTTE_API_KEY"):
            self.assertIn(name, probe.SECRET_ENV_VARS)


class ProbeMainTests(SimpleTestCase):
    def test_main_without_selftest_exits_2(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(probe.main([]), 2)


class ComposeConfigTests(SimpleTestCase):
    """The committed test compose must really declare the isolation layer."""

    def _compose_path(self) -> Path:
        for candidate in (
            Path("/app/docker-compose.test.yml"),
            Path(__file__).resolve().parents[3] / "docker-compose.test.yml",
        ):
            if candidate.exists():
                return candidate
        self.skipTest("docker-compose.test.yml not mounted in this run")

    def test_internal_network_and_worker_declared(self):
        text = self._compose_path().read_text()
        self.assertIn("egress-isolated:", text)
        self.assertIn("internal: true", text)
        self.assertIn("future-egress-test:", text)
        self.assertIn("egress-marker:", text)
        self.assertIn('profiles: ["egress-test"]', text)
        # The worker's secret env vars are present-but-empty (no usable
        # credential material), never real values.
        for name in probe.SECRET_ENV_VARS:
            self.assertIn(f'{name}: ""', text)

    def test_existing_test_profile_untouched(self):
        text = self._compose_path().read_text()
        self.assertIn("db-test:", text)
        self.assertIn("backend-test:", text)
        self.assertIn('profiles: ["test"]', text)
        self.assertNotIn("network_mode: host", text)
        self.assertNotIn("privileged: true", text)

    def test_compose_config_parses_when_docker_available(self):
        if not _SCRIPTS_DIR.parent.joinpath("docker-compose.test.yml").exists():
            self.skipTest("repo root not reachable from this environment")
        import shutil

        if shutil.which("docker") is None:
            self.skipTest("docker CLI not available in this environment")
        result = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                "docker-compose.yml",
                "-f",
                "docker-compose.test.yml",
                "--profile",
                "egress-test",
                "config",
                "--format",
                "json",
            ],
            cwd=str(_SCRIPTS_DIR.parent),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if result.returncode != 0:
            self.skipTest(f"docker compose unavailable: {result.stderr[:200]}")
        config = json.loads(result.stdout)
        services = config["services"]
        self.assertIn("future-egress-test", services)
        self.assertIn("egress-marker", services)
        networks = config.get("networks", {})
        self.assertTrue(
            networks.get("egress-isolated", {}).get("internal"),
            f"egress-isolated must be internal: {networks}",
        )
        worker_env = services["future-egress-test"].get("environment", {})
        for name in probe.SECRET_ENV_VARS:
            self.assertFalse(
                worker_env.get(name), f"{name} must be empty/unset in worker env"
            )


class MarkerFixtureTests(SimpleTestCase):
    def test_marker_bodies_match_probe_expectations(self):
        self.assertIn(b"synthetic", marker.FIXTURE_BODY)
        self.assertGreater(len(marker.OVERSIZED_BODY), 65536)
        capped, truncated = probe.cap_bytes(marker.OVERSIZED_BODY, 65536)
        self.assertTrue(truncated)
        self.assertEqual(len(capped), 65536)
