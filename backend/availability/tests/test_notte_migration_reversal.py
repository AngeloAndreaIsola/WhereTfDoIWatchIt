"""Reverse of 0021 deletes only the row that forward created."""

import importlib
from types import SimpleNamespace
from unittest.mock import MagicMock

from django.test import SimpleTestCase

migration = importlib.import_module(
    "availability.migrations.0021_seed_notte_intermediary_source"
)


class NotteMigrationReversalTests(SimpleTestCase):
    def test_forward_marks_only_created_row(self):
        manager = MagicMock()
        manager.get_or_create.return_value = (MagicMock(), True)
        apps = SimpleNamespace(get_model=MagicMock(return_value=SimpleNamespace(objects=manager)))
        migration.seed_notte_source(apps, None)
        defaults = manager.get_or_create.call_args.kwargs["defaults"]
        self.assertEqual(
            defaults["configuration"][migration.SEED_MARKER], migration.SEED_VALUE
        )

    def test_forward_does_not_touch_preexisting_row(self):
        manager = MagicMock()
        manager.get_or_create.return_value = (MagicMock(), False)
        apps = SimpleNamespace(get_model=MagicMock(return_value=SimpleNamespace(objects=manager)))
        migration.seed_notte_source(apps, None)
        manager.get_or_create.assert_called_once()

    def test_reverse_deletes_only_marked_row(self):
        manager = MagicMock()
        apps = SimpleNamespace(get_model=MagicMock(return_value=SimpleNamespace(objects=manager)))
        migration.remove_notte_source(apps, None)
        kwargs = manager.filter.call_args.kwargs
        self.assertEqual(kwargs["slug"], "notte")
        self.assertEqual(
            kwargs["configuration__contains"],
            {migration.SEED_MARKER: migration.SEED_VALUE},
        )
        manager.filter.return_value.delete.assert_called_once()
