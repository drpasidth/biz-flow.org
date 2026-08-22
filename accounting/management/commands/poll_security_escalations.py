"""Poll Pending Review security incidents and escalate when <12h to PDPA deadline."""

from django.core.management.base import BaseCommand

from accounting.security_monitor import (
    ESCALATION_HOURS_BEFORE_DEADLINE,
    poll_pending_review_escalations,
)


class Command(BaseCommand):
    help = (
        'Poll SecurityIncident status=Pending Review/open; '
        'if hours until PDPA deadline <= 12, send escalation alert to DPO/IR again'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--hours',
            type=float,
            default=ESCALATION_HOURS_BEFORE_DEADLINE,
            help='Escalate when hours remaining <= this (default 12)',
        )
        parser.add_argument(
            '--dedup-hours',
            type=float,
            default=6,
            help='Do not re-escalate the same incident within N hours (default 6)',
        )
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **options):
        result = poll_pending_review_escalations(
            hours_threshold=options['hours'],
            dedup_hours=options['dedup_hours'],
            dry_run=options['dry_run'],
        )
        self.stdout.write(
            f"scanned={result['scanned']} candidates={result['candidates']} "
            f"sent={result['sent']} skipped_dedup={result['skipped_dedup']}"
        )
        self.stdout.write(f"สคส.: {result['pdpc_home_url']} · ร้องเรียน: {result['pdpc_complaint_url']}")
        for row in result.get('details') or []:
            self.stdout.write(f"  - {row}")
