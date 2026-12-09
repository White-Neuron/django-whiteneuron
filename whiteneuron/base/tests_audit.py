"""#35: the change history is its own append-only table (AuditEvent), one row per event,
not the notifications of one superuser."""
import importlib
import json
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.apps import apps as global_apps
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.cache import caches
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from whiteneuron.notification.models import Notification

from .audit import acting_as
from .models import App, AuditEvent, Mail
from .testing import package_test_settings

User = get_user_model()


def _wnmeta(**options):
    """Patch App.WNMeta for one test."""
    return mock.patch.object(App, "WNMeta", type("WNMeta", (), options), create=True)


def _events(obj):
    return AuditEvent.objects.filter(content_type=ContentType.objects.get_for_model(obj),
                                     object_id=str(obj.pk)).order_by("timestamp", "pk")


class CacheClearMixin:
    def setUp(self):
        super().setUp()
        caches["default"].clear()
        self.addCleanup(caches["default"].clear)


@package_test_settings()
class HistoryPanelTests(CacheClearMixin, TestCase):
    def _mail(self, **fields):
        return Mail.objects.create(**{"subject": "probe", "content": "c", "receiver": "a@example.com", **fields})

    def _history(self, user, obj):
        self.client.force_login(user)
        response = self.client.get(reverse("admin:base_mail_change", args=[obj.pk]))
        return response.context["history_events"]

    def test_history_is_the_same_whatever_the_superusers(self):
        editor = User.objects.create_user("editor", "e@example.com", "pw")
        with acting_as(editor):               # no superuser exists yet: nobody gets a notification
            mail = self._mail()
            mail.subject = "renamed"
            mail.save()
        self.assertFalse(Notification.objects.exists())
        early = User.objects.create_superuser("early", "e1@example.com", "pw")
        late = User.objects.create_superuser("late", "e2@example.com", "pw")
        with acting_as(editor), self.captureOnCommitCallbacks(execute=False):
            mail.note = "sent by hand"
            mail.save()
        self.assertEqual(Notification.objects.count(), 2)        # one copy per superuser...
        self.assertEqual(_events(mail).count(), 3)               # ...one audit row per event
        first = [(e.pk, e.action) for e in self._history(early, mail)]
        early.is_active = False
        early.save()
        self.assertEqual([(e.pk, e.action) for e in self._history(late, mail)], first)
        self.assertEqual([a for _pk, a in first], ["update", "update", "create"])

    def test_deleting_notifications_does_not_change_the_history(self):
        root = User.objects.create_superuser("root", "r@example.com", "pw")
        with acting_as(root), self.captureOnCommitCallbacks(execute=False):
            mail = self._mail()
            mail.subject = "renamed"
            mail.save()
        before = [e.pk for e in self._history(root, mail)]
        Notification.objects.all().delete()
        call_command("cleanup_old_activities", "--days", "0", stdout=StringIO())
        self.assertEqual([e.pk for e in self._history(root, mail)], before)
        self.assertEqual(len(before), 2)

    def test_change_outside_a_request_is_shown_as_the_system(self):
        root = User.objects.create_superuser("root", "r@example.com", "pw")
        with self.captureOnCommitCallbacks(execute=False):
            mail = self._mail()                              # no request, no acting_as
        mail.refresh_from_db()
        self.assertIsNone(mail.created_by)                   # not the first superuser any more
        event = _events(mail).get()
        self.assertIsNone(event.actor)
        self.assertEqual(event.actor_label, "system")
        self.assertIn('by user "System"', Notification.objects.get().title)   # not "None"
        self.client.force_login(root)
        self.client.cookies["django_language"] = "vi"
        html = self.client.get(reverse("admin:base_mail_change", args=[mail.pk])).content.decode()
        self.assertIn("Hệ thống", html.split('id="wn-history-modal"')[1])

    def test_history_shows_the_field_label(self):
        root = User.objects.create_superuser("root", "r@example.com", "pw")
        with self.captureOnCommitCallbacks(execute=False):
            mail = self._mail()
            mail.note = "n"
            mail.save()
        history = self._history(root, mail)
        self.assertEqual(history[0].changes[0]["label"], str(Mail._meta.get_field("note").verbose_name))


class ActorTests(CacheClearMixin, TestCase):
    def test_acting_as_names_the_user_for_a_task(self):
        worker = User.objects.create_user("worker", "w@example.com", "pw")
        with acting_as(worker, label="system:celery"):
            app = App.objects.create(name="probe")
        app.refresh_from_db()
        self.assertEqual(app.created_by, worker)
        event = _events(app).get()
        self.assertEqual(event.actor, worker)
        self.assertEqual(event.actor_label, "system:celery")

    def test_acting_as_without_user_keeps_the_label(self):
        User.objects.create_superuser("root", "r@example.com", "pw")
        with acting_as(None, label="system:celery"):
            app = App.objects.create(name="probe")
        event = _events(app).get()
        self.assertIsNone(event.actor)
        self.assertEqual(event.actor_label, "system:celery")
        with acting_as(None, label="system:celery"):
            pass
        app = App.objects.create(name="after")               # the context is gone afterwards
        self.assertEqual(_events(app).get().actor_label, "system")

    def test_a_celery_task_is_named_in_the_history(self):
        from types import SimpleNamespace

        from . import audit

        audit._celery_task_started(task_id="t1", task=SimpleNamespace(name="shop.tasks.sync"))
        try:
            app = App.objects.create(name="from a task")
        finally:
            audit._celery_task_finished(task_id="t1")
        event = _events(app).get()
        self.assertIsNone(event.actor)
        self.assertEqual(event.actor_label, "system:celery:shop.tasks.sync")
        self.assertTrue(event.is_system)
        self.assertEqual(_events(App.objects.create(name="after")).get().actor_label, "system")

    def test_a_request_stores_its_user_and_an_id(self):
        from django.test import RequestFactory

        from .middleware import ThreadLocalMiddleware

        root = User.objects.create_superuser("root", "r@example.com", "pw")
        request = RequestFactory().post("/")
        request.user = root

        def view(request):
            return App.objects.create(name="from a view")

        with self.captureOnCommitCallbacks(execute=False):
            app = ThreadLocalMiddleware(view)(request)
        event = _events(app).get()
        self.assertEqual(event.actor, root)
        self.assertEqual(event.actor_label, "root")          # kept if the user is deleted
        self.assertEqual(len(event.request_id), 32)


class DiffTests(CacheClearMixin, TestCase):
    def test_an_update_runs_no_extra_select(self):
        app = App.objects.create(name="probe")
        ContentType.objects.get_for_model(App)               # warm the content type cache
        app = App.objects.get(pk=app.pk)
        app.name = "renamed"
        with _wnmeta(notify=False), self.assertNumQueries(2):   # UPDATE app + INSERT audit
            app.save()
        self.assertEqual(_events(app).last().changed_data,
                         [{"field_name": "name", "old_value": "probe", "new_value": "renamed"}])

    def test_bulk_loop_runs_no_select_per_row(self):
        for i in range(3):
            App.objects.create(name=f"a{i}")
        ContentType.objects.get_for_model(App)
        apps = list(App.objects.all())
        with _wnmeta(notify=False), self.assertNumQueries(6):
            for app in apps:
                app.category = "x"
                app.save()

    def test_a_second_save_diffs_against_the_first(self):
        app = App.objects.create(name="probe")
        app.name = "one"
        app.save()
        app.name = "two"
        app.save()
        self.assertEqual([e.changed_data for e in _events(app)][1:], [
            [{"field_name": "name", "old_value": "probe", "new_value": "one"}],
            [{"field_name": "name", "old_value": "one", "new_value": "two"}],
        ])

    def test_saving_without_a_change_records_nothing(self):
        app = App.objects.create(name="probe")
        app = App.objects.get(pk=app.pk)
        app.save()
        self.assertEqual(_events(app).count(), 1)

    def test_an_instance_not_loaded_from_the_database_is_still_diffed(self):
        app = App.objects.create(name="probe", category="old")
        App(pk=app.pk, name="probe", category="new", created_at=app.created_at).save()
        self.assertEqual(_events(app).last().changed_data,
                         [{"field_name": "category", "old_value": "old", "new_value": "new"}])

    def test_deferred_field_loaded_later_is_diffed(self):
        app = App.objects.create(name="probe", category="old")
        app = App.objects.defer("category").get(pk=app.pk)
        app.category = "new"        # set without ever reading it
        app.save()
        self.assertEqual(_events(app).last().changed_data,
                         [{"field_name": "category", "old_value": "old", "new_value": "new"}])

    def test_soft_delete_and_restore_are_their_own_actions(self):
        app = App.objects.create(name="probe")
        app.delete()
        app.restore()
        self.assertEqual([e.action for e in _events(app)], ["create", "delete", "restore"])


class ExclusionTests(CacheClearMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.root = User.objects.create_superuser("root", "r@example.com", "pw")

    def test_excluded_field_is_in_neither_the_audit_nor_the_notification(self):
        app = App.objects.create(name="probe", permission="old-secret")
        with _wnmeta(audit_exclude={"permission"}), self.captureOnCommitCallbacks(execute=False):
            app.name = "renamed"
            app.permission = "new-secret"
            app.save()
        event = _events(app).last()
        self.assertEqual([c["field_name"] for c in event.changed_data], ["name"])
        note = Notification.objects.filter(action="update").get()
        self.assertNotIn("permission", note.changed_data)
        self.assertNotIn("secret", note.content + note.title + note.changed_data)

    def test_a_change_of_only_excluded_fields_records_nothing(self):
        app = App.objects.create(name="probe")
        with _wnmeta(audit_exclude={"permission"}):
            app.permission = "x"
            app.save()
        self.assertEqual(_events(app).count(), 1)
        self.assertFalse(Notification.objects.filter(action="update").exists())

    @override_settings(WN_AUDIT_REDACT_FIELDS=["permission", "base.app.url"])
    def test_redacted_fields_are_recorded_without_their_values(self):
        app = App.objects.create(name="probe", permission="old-secret", url="https://a.example")
        with self.captureOnCommitCallbacks(execute=False):
            app.permission = "new-secret"
            app.url = "https://b.example"
            app.save()
        self.assertEqual(_events(app).last().changed_data, [
            {"field_name": "url", "old_value": "***", "new_value": "***"},
            {"field_name": "permission", "old_value": "***", "new_value": "***"},
        ])
        note = Notification.objects.filter(action="update").get()
        for text in (note.content, note.title, note.changed_data):
            self.assertNotIn("secret", text)
            self.assertNotIn("example", text)

    def test_notify_create_only(self):
        with _wnmeta(notify="create"), self.captureOnCommitCallbacks(execute=False):
            app = App.objects.create(name="probe")
            app.name = "renamed"
            app.save()
        self.assertEqual(list(Notification.objects.values_list("action", flat=True)), ["create"])
        self.assertEqual(_events(app).count(), 2)            # the audit keeps everything

    def test_notify_false(self):
        with _wnmeta(notify=False):
            app = App.objects.create(name="probe")
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(_events(app).count(), 1)


class AppendOnlyTests(TestCase):
    def test_an_event_cannot_be_changed_or_deleted_one_by_one(self):
        event = _events(App.objects.create(name="probe")).get()
        event.action = "delete"
        with self.assertRaises(ValueError):
            event.save()
        with self.assertRaises(ValueError):
            event.delete()


class RetentionTests(TestCase):
    def test_audit_has_its_own_retention_command(self):
        app = App.objects.create(name="probe")
        AuditEvent.objects.filter(pk=_events(app).get().pk).update(timestamp=timezone.now() - timedelta(days=400))
        App.objects.create(name="recent")
        call_command("cleanup_old_activities", "--days", "1", stdout=StringIO())
        self.assertEqual(AuditEvent.objects.count(), 2)      # notifications' cleanup leaves it
        out = StringIO()
        call_command("cleanup_audit_events", "--days", "365", "--dry-run", stdout=out)
        self.assertEqual(AuditEvent.objects.count(), 2)
        call_command("cleanup_audit_events", "--days", "365", stdout=out)
        self.assertEqual(AuditEvent.objects.count(), 1)

    def test_retention_needs_an_explicit_number_of_days(self):
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command("cleanup_audit_events", stdout=StringIO())


class M2MTests(CacheClearMixin, TestCase):
    def test_m2m_change_outside_a_request_is_recorded_for_the_system(self):
        from whiteneuron.file_management.models import HTMLFile

        user = User.objects.create_user("alice", "a@example.com", "pw")
        doc = HTMLFile.objects.create(title="doc")
        doc.allowed_users.add(user)
        event = _events(doc).last()
        self.assertEqual(event.action, "update")
        self.assertIsNone(event.actor)
        self.assertEqual(event.changed_data[0]["field_name"], "allowed_users")


@package_test_settings()
class LegacyHistoryMigrationTests(TestCase):
    def _migrate(self):
        module = importlib.import_module("whiteneuron.notification.migrations.0016_auditevent_from_notifications")
        module.copy_history(global_apps, None)

    def test_copies_of_one_event_become_one_audit_row(self):
        roots = [User.objects.create_superuser(f"r{i}", f"r{i}@example.com", "pw") for i in range(3)]
        app = App.objects.create(name="probe")
        AuditEvent.objects.all().delete()                   # as before the upgrade
        Notification.objects.all().delete()
        url = reverse("admin:base_app_change", args=[app.pk])
        stamp = timezone.now().replace(microsecond=100)
        changes = json.dumps([{"field_name": "name", "old_value": "a", "new_value": "b"}])
        for i, root in enumerate(roots):                    # one event, a copy per superuser
            Notification.objects.create(user=root, title="t1", content="", flag="info", action="update",
                                        obj_link=url, changed_data=changes, action_by=roots[0],
                                        created_at=stamp.replace(microsecond=100 + i))
        Notification.objects.create(user=roots[0], title="t0", content="", flag="info", action="create",
                                    obj_link=url, action_by=None, created_at=stamp - timedelta(minutes=1))
        Notification.objects.create(user=roots[0], title="bulk", content="", flag="info", action="delete")
        Notification.objects.create(user=roots[0], title="legacy", content="", flag="info", action="update",
                                    obj_link="/admin/nope/missing/1/change/", changed_data="[('a', 1, 2)]")
        self._migrate()
        events = list(_events(app))
        self.assertEqual([e.action for e in events], ["create", "update"])
        self.assertEqual(events[0].actor_label, "system")
        self.assertEqual(events[1].actor, roots[0])
        self.assertEqual(events[1].changed_data, [{"field_name": "name", "old_value": "a", "new_value": "b"}])
        self.assertEqual(events[1].timestamp, stamp)
        self.assertEqual(AuditEvent.objects.count(), 2)
        self._migrate()                                      # running it again adds nothing
        self.assertEqual(AuditEvent.objects.count(), 2)
