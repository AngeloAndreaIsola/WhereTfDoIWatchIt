"""P02: default runtime must boot without notte-sdk/httpx installed.

Blocks the optional packages via sys.modules + a meta_path finder so the
test passes regardless of what happens to be in the local venv, then
asserts every default-runtime import path either succeeds or raises the
disabled-adapter SourceFetchStopped (never a raw ImportError).
"""

import importlib
import os
import sys
from importlib.metadata import PackageNotFoundError
from unittest.mock import patch

from django.test import SimpleTestCase

from availability.sources.base import SourceFetchStopped

BLOCKED = ("notte_sdk", "notte_core", "httpx")


class _Blocker:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in BLOCKED:
            raise ImportError(f"blocked in test: {fullname}")
        return None


def _fresh_module(name):
    for key in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
        del sys.modules[key]
    return importlib.import_module(name)


class NotteSdkFreeRuntimeTests(SimpleTestCase):
    def _with_blocked(self):
        blocker = _Blocker()
        sys.meta_path.insert(0, blocker)
        self.addCleanup(lambda: sys.meta_path.remove(blocker))
        for name in BLOCKED:
            for key in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
                saved = sys.modules.pop(key)
                self.addCleanup(sys.modules.__setitem__, key, saved)

    def _fresh_restoring(self, name):
        # Save the already-imported module (if any) and restore that exact
        # object afterwards; re-importing would leave the httpx-less module
        # bound in sys.modules and pollute later tests in this process.
        parent_name, _, attr = name.rpartition(".")
        saved_mod = sys.modules.get(name)
        saved_attr = getattr(sys.modules[parent_name], attr, None) if parent_name in sys.modules else None
        module = _fresh_module(name)

        def restore():
            sys.modules.pop(name, None)
            if saved_mod is not None:
                sys.modules[name] = saved_mod
            if parent_name in sys.modules:
                if saved_mod is not None:
                    setattr(sys.modules[parent_name], attr, saved_mod)
                elif saved_attr is None and hasattr(sys.modules[parent_name], attr):
                    delattr(sys.modules[parent_name], attr)

        self.addCleanup(restore)
        return module

    def test_cohort_sdk_module_imports_without_httpx(self):
        self._with_blocked()
        module = self._fresh_restoring("availability.sources.notte_cohort_sdk")
        self.assertIsNone(module.httpx)

    def test_checked_runtime_disabled_without_sdk(self):
        self._with_blocked()
        module = self._fresh_restoring("availability.sources.notte_cohort_sdk")

        def _missing_version(package):
            raise PackageNotFoundError(package)

        with patch.dict(os.environ, {"NOTTE_API_KEY": "test-key-not-real"}, clear=False):
            with patch.object(module, "version", _missing_version):
                with self.assertRaisesMessage(SourceFetchStopped, "pinned Notte SDK"):
                    module.check_runtime()

    def test_reviewed_client_disabled_without_sdk(self):
        self._with_blocked()
        module = self._fresh_restoring("availability.sources.notte_cohort_sdk")

        def _missing_version(package):
            raise PackageNotFoundError(package)
        with patch.dict(os.environ, {"NOTTE_API_KEY": "test-key-not-real"}, clear=False):
            with patch.object(module, "version", _missing_version):
                with self.assertRaises(SourceFetchStopped):
                    with module.reviewed_sdk_client(object(), {}):
                        pass

    def test_notte_client_construction_disabled_without_sdk(self):
        self._with_blocked()
        from availability.sources import justwatch_transport

        with patch.dict(os.environ, {"NOTTE_API_KEY": "test-key-not-real"}, clear=False):
            with self.assertRaisesMessage(SourceFetchStopped, "Notte adapter disabled"):
                justwatch_transport._construct_notte_client()

    def test_runner_module_imports_without_sdk(self):
        self._with_blocked()
        self._fresh_restoring("availability.services.issue97_notte_runner")

    def test_default_transport_still_selectable(self):
        self._with_blocked()
        from availability.sources.justwatch_transport import configured_transport_name

        with patch.dict(os.environ, {"AVAILABILITY_EGRESS": "direct"}, clear=False):
            self.assertEqual(configured_transport_name(), "direct")
