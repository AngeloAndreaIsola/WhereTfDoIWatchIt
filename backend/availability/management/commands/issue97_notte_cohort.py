"""Inspect or execute the independently authorized first #97 Notte batch."""

import json
from importlib.util import find_spec
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from availability.services.experiment_runner import ExperimentBlocked
from availability.services.issue97_milestone import MILESTONES, normalize_milestone
from availability.services.issue97_notte_admission import proposal_sha256, review
from availability.services.issue97_notte_cohort import inspect_target, proposal
from availability.services.issue97_notte_custody import open_custody
from availability.services.issue97_notte_runner import (
    _confirmed_database,
    _source,
    execute,
    reconcile,
)
from availability.sources.base import SourceFetchStopped, SourceQuotaExceeded
from availability.sources.justwatch_transport import configured_transport_name


class Command(BaseCommand):
    help = "Inspect the frozen #97 Notte proposal or run a signed slot on a disposable target."

    def add_arguments(self, parser):
        parser.add_argument("--milestone", choices=MILESTONES, default="FULL")
        parser.add_argument("--mode")
        operator_mode = parser.add_mutually_exclusive_group()
        operator_mode.add_argument(
            "--inspect-target",
            action="store_true",
            help="Read the configured PostgreSQL target",
        )
        operator_mode.add_argument(
            "--prepare-admission",
            action="store_true",
            help="Print the unsigned batch admission",
        )
        operator_mode.add_argument("--execute-slot", type=int, choices=(1, 2))
        operator_mode.add_argument("--prepare-reconciliation", type=int, choices=(1, 2))
        operator_mode.add_argument("--reconcile-slot", type=int, choices=(1, 2))
        parser.add_argument("--database")
        parser.add_argument("--custody-directory", type=Path)
        parser.add_argument("--terms-file", type=Path)
        parser.add_argument("--admission-file", type=Path)
        parser.add_argument("--reconciliation-file", type=Path)

    def _operator_mode(self, options):
        milestone_arg = {
            "milestone": options.get("milestone", "FULL"),
            "mode": options.get("mode"),
        }
        normalize_milestone(**milestone_arg)
        if not options["terms_file"] or not options["custody_directory"]:
            raise ExperimentBlocked(
                "Operator mode requires terms and a restricted custody directory"
            )
        terms = json.loads(options["terms_file"].read_text(encoding="utf-8"))
        with open_custody(options["custody_directory"]) as custody:
            if options["prepare_admission"]:
                database = _confirmed_database(options["database"])
                _, _, expiry, expected = review(
                    _source(),
                    terms,
                    database,
                    custody.identity,
                    timezone.now(),
                    **milestone_arg,
                )
                return {
                    "unsigned_admission": expected,
                    "latest_expiry": expiry.isoformat(),
                }
            if not options["admission_file"]:
                raise ExperimentBlocked(
                    "Operator mode requires an independently signed admission file"
                )
            token = options["admission_file"].read_text(encoding="ascii")
            if options["execute_slot"]:
                return execute(
                    options["execute_slot"],
                    token,
                    terms,
                    options["database"],
                    custody,
                    **milestone_arg,
                )
            if not options["reconciliation_file"]:
                raise ExperimentBlocked(
                    "Reconciliation requires a counter evidence file"
                )
            packet = json.loads(
                options["reconciliation_file"].read_text(encoding="utf-8")
            )
            preparing = options["prepare_reconciliation"]
            signature = packet.get("signature")
            if not preparing and (not isinstance(signature, str) or not signature):
                raise ExperimentBlocked(
                    "Reconciliation requires independently signed counter evidence"
                )
            return reconcile(
                preparing or options["reconcile_slot"],
                token,
                terms,
                options["database"],
                custody,
                packet["evidence"],
                None if preparing else signature,
                **milestone_arg,
            )

    def handle(self, *args, **options):
        try:
            if any(
                options[key]
                for key in (
                    "prepare_admission",
                    "execute_slot",
                    "prepare_reconciliation",
                    "reconcile_slot",
                )
            ):
                self.stdout.write(
                    json.dumps(self._operator_mode(options), indent=2, sort_keys=True)
                )
                return
            milestone_arg = {
                "milestone": options.get("milestone", "FULL"),
                "mode": options.get("mode"),
            }
            chosen = normalize_milestone(**milestone_arg)
            policy = proposal(chosen)
            digest = proposal_sha256(chosen)
            result = {
                "proposal_sha256": digest,
                "proposal_digest": digest,
                "proposal": policy,
                "status": "unapproved",
                "runtime": {
                    "notte_credential_in_process": bool(
                        os.environ.get("NOTTE_API_KEY", "").strip()
                    ),
                    "notte_sdk_available": find_spec("notte_sdk") is not None,
                    "notte_route_selected": configured_transport_name() == "notte",
                },
            }
            if options["inspect_target"]:
                result["target"] = inspect_target(
                    policy,
                    milestone=chosen,
                    mode=options.get("mode"),
                )
                if options["custody_directory"]:
                    with open_custody(options["custody_directory"]) as custody:
                        result["target"]["custody_sha256"] = custody.identity
        except (
            ExperimentBlocked,
            SourceFetchStopped,
            SourceQuotaExceeded,
            OSError,
            ValueError,
            KeyError,
        ) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, indent=2, sort_keys=True))
