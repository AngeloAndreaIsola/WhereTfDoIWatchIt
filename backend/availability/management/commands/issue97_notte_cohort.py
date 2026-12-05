"""Produce an unsigned #97 Notte review proposal and read-only preflight."""

import json
from importlib.util import find_spec
import os

from django.core.management.base import BaseCommand, CommandError

from availability.services.experiment_runner import ExperimentBlocked, manifest_digest
from availability.services.issue97_notte_cohort import inspect_target, proposal
from availability.sources.justwatch_transport import configured_transport_name


class Command(BaseCommand):
    help = "Print the frozen #97 Notte proposal and optionally inspect the selected PostgreSQL target."

    def add_arguments(self, parser):
        parser.add_argument("--inspect-target", action="store_true", help="Read the configured PostgreSQL target")

    def handle(self, *args, **options):
        try:
            policy = proposal()
            result = {
                "proposal_sha256": manifest_digest(policy),
                "proposal": policy,
                "status": "unapproved",
                "runtime": {
                    "notte_credential_in_process": bool(os.environ.get("NOTTE_API_KEY", "").strip()),
                    "notte_sdk_available": find_spec("notte_sdk") is not None,
                    "notte_route_selected": configured_transport_name() == "notte",
                },
            }
            if options["inspect_target"]:
                result["target"] = inspect_target(policy)
        except (ExperimentBlocked, OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, indent=2, sort_keys=True))
