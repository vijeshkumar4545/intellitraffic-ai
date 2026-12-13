"""Django management command to run the single-instance AI worker process."""

from django.core.management.base import BaseCommand

from detection.services.worker_runner import run_worker_loop


class Command(BaseCommand):
    help = "Run the IntelliTraffic AI background video processing worker."

    def add_arguments(self, parser):
        parser.add_argument(
            "--once",
            action="store_true",
            help="Process at most one queued job and exit.",
        )
        parser.add_argument(
            "--idle-exit",
            type=int,
            default=None,
            help="Exit automatically after N seconds with no queued jobs.",
        )

    def handle(self, *args, **options):
        self.stdout.write(
            self.style.SUCCESS("Starting IntelliTraffic AI CPU worker...")
        )
        run_worker_loop(
            once=options["once"],
            idle_exit_seconds=options["idle_exit"],
        )
