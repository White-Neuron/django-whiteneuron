from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from whiteneuron.base.models import AuditEvent


class Command(BaseCommand):
    help = (
        'Xóa lịch sử thay đổi (AuditEvent) cũ hơn --days ngày. Thời hạn lưu này tách riêng '
        'khỏi notification (cleanup_old_activities không đụng tới lịch sử).'
    )

    def add_arguments(self, parser):
        # no default: how long the audit trail is kept is a decision of each project
        parser.add_argument('--days', type=int, required=True, help='Số ngày giữ lại lịch sử')
        parser.add_argument('--dry-run', action='store_true', help='Chỉ đếm, không xóa')

    def handle(self, *args, **options):
        days = options['days']
        if days < 0:
            raise CommandError('--days phải >= 0')
        cutoff = timezone.now() - timedelta(days=days)
        old = AuditEvent.objects.filter(timestamp__lt=cutoff)
        count = old.count()
        if options['dry_run']:
            self.stdout.write(f'[DRY RUN] AuditEvent: {count} bản ghi trước {cutoff.date()} sẽ bị xóa')
            return
        deleted = old.delete()[0] if count else 0
        self.stdout.write(self.style.SUCCESS(f'AuditEvent: đã xóa {deleted} bản ghi trước {cutoff.date()}'))
