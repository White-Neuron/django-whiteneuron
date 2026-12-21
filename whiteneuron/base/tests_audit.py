"""#35: the change history is its own append-only table (AuditEvent), one row per event,
not the notifications of one superuser."""
import importlib
import json
from datetime import datetime, timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.cache import caches
from django.core.management import call_command
from django.db import connection, models
from django.test import TestCase, override_settings
from django.test.utils import isolate_apps
from django.urls import reverse
from django.utils import timezone

from whiteneuron.notification.models import Notification

from .audit import acting_as
from .models import App, AuditEvent, BaseModel, Mail
from .testing import package_test_settings

User = get_user_model()

with isolate_apps("whiteneuron.base"):
    class JSONProbe(BaseModel):
        """Test-only model (own app registry, table made by the test class): a JSONField."""
        data = models.JSONField(default=dict)
        api_token = models.CharField(max_length=50, blank=True)

        class Meta:
            app_label = "base"
            db_table = "test_audit_json_probe"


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

    def _modal(self, user, obj, language="en"):
        self.client.force_login(user)
        self.client.cookies["django_language"] = language
        html = self.client.get(reverse("admin:base_mail_change", args=[obj.pk])).content.decode()
        return html.split('id="wn-history-modal"')[1]

    def test_delete_and_restore_show_only_their_badge(self):
        root = User.objects.create_superuser("root", "r@example.com", "pw")
        with self.captureOnCommitCallbacks(execute=False):
            mail = self._mail()
            mail.delete()
            mail.restore()
        history = self._history(root, mail)
        self.assertEqual([(e.action, e.changes) for e in history], [("restore", []), ("delete", []), ("create", [])])
        stored = [c["field_name"] for c in _events(mail).get(action="delete").changed_data]
        self.assertEqual(sorted(stored), ["deleted_at", "is_deleted"])      # still kept in the data

    def test_values_read_as_values(self):
        from django.utils import translation

        root = User.objects.create_superuser("root", "r@example.com", "pw")
        with self.captureOnCommitCallbacks(execute=False):
            mail = self._mail()
        stamp = "2026-12-12 02:52:40.767705+00:00"
        audit_record(mail, "update", [
            {"field_name": "is_hidden", "old_value": False, "new_value": True},
            {"field_name": "note", "old_value": 0, "new_value": ""},
            {"field_name": "status", "old_value": "pending", "new_value": "sent"},
            {"field_name": "deleted_at", "old_value": None, "new_value": stamp},
            {"field_name": "is_deleted", "old_value": "True", "new_value": "False"},   # migrated rows: text
        ])
        changes = self._history(root, mail)[0].changes
        local = timezone.localtime(datetime.fromisoformat(stamp)).strftime("%d/%m/%Y %H:%M")
        with translation.override("en"):
            self.assertEqual([(str(c["old_display"]) if c["old_display"] is not None else None,
                               str(c["new_display"]) if c["new_display"] is not None else None) for c in changes],
                             [("No", "Yes"), ("0", None), ("Pending", "Sent"), (None, local), ("Yes", "No")])
        modal = self._modal(root, mail)
        self.assertEqual(modal.count("—"), 2)                  # only the two empty values
        self.assertIn(local, modal)
        self.assertNotIn(".767705", modal)

    def test_the_actor_label_is_shown_when_it_says_more_than_the_name(self):
        root = User.objects.create_superuser("root", "r@example.com", "pw")
        worker = User.objects.create_user("worker", "w@example.com", "pw")
        with self.captureOnCommitCallbacks(execute=False):
            mail = self._mail()                                              # "system": nothing more
            with acting_as(None, label="system:celery:shop.sync_orders"):
                mail.note = "a"
                mail.save()
            with acting_as(worker, label="system:import"):
                mail.note = "b"
                mail.save()
            with acting_as(root):
                mail.note = "c"
                mail.save()
        history = self._history(root, mail)
        self.assertEqual([e.actor_detail for e in history],
                         ["", "system:import", "system:celery:shop.sync_orders", ""])
        modal = self._modal(root, mail)
        self.assertIn("system:celery:shop.sync_orders", modal)
        self.assertIn("system:import", modal)

    def test_anonymous_is_translated(self):
        from django.utils import translation

        with translation.override("vi"):
            self.assertEqual(str(AuditEvent(actor_label="anonymous").actor_display), "Ẩn danh")
        self.assertEqual(AuditEvent(actor_label="anonymous").actor_detail, "")

    def test_a_deleted_user_named_system_something_is_not_the_system(self):
        # actor is SET_NULL once the user is gone; only the label still says who it was
        gone = AuditEvent(actor_label="systemadmin")
        self.assertFalse(gone.is_system)
        self.assertEqual(gone.actor_display, "systemadmin")
        self.assertEqual(gone.actor_detail, "")
        for label in ("", "system", "system:celery:shop.sync", "system:import"):
            self.assertTrue(AuditEvent(actor_label=label).is_system, label)


def audit_record(obj, action, changed_data):
    from .audit import record_event

    return record_event(obj, action, changed_data)


class PermissionTests(TestCase):
    def test_audit_events_can_only_be_viewed(self):
        from django.contrib.auth.models import Permission

        codenames = Permission.objects.filter(content_type=ContentType.objects.get_for_model(AuditEvent))
        self.assertEqual(set(codenames.values_list("codename", flat=True)), {"view_auditevent"})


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

    def test_a_stale_instance_records_only_what_it_changed(self):
        """Pinned, as documented in docs/GUIDE.md: the diff is against the values this instance
        loaded, not the row now. A change made meanwhile by someone else and overwritten by a
        full save() leaves no event; save(update_fields=...) writes only what it changed."""
        app = App.objects.create(name="A", category="c")
        stale = App.objects.get(pk=app.pk)
        App.objects.filter(pk=app.pk).update(name="B")      # another process
        updated_at = stale.updated_at
        stale.save()
        app.refresh_from_db()
        self.assertEqual(app.name, "A")                     # overwritten back...
        self.assertEqual(_events(app).count(), 1)           # ...without an event
        self.assertEqual(app.updated_at, updated_at)

        stale = App.objects.get(pk=app.pk)
        App.objects.filter(pk=app.pk).update(name="B")
        stale.category = "d"
        stale.save(update_fields=["category"])
        app.refresh_from_db()
        self.assertEqual((app.name, app.category), ("B", "d"))
        self.assertEqual(_events(app).last().changed_data,
                         [{"field_name": "category", "old_value": "c", "new_value": "d"}])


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
        """Run 0016 as ``migrate`` does: with the historical models of the state it depends on
        (proxies, managers and all), not the current ones."""
        from django.db.migrations.loader import MigrationLoader

        name = "0016_auditevent_from_notifications"
        module = importlib.import_module(f"whiteneuron.notification.migrations.{name}")
        loader = MigrationLoader(connection)
        parents = [p.key for p in loader.graph.node_map[("notification", name)].parents]
        module.copy_history(loader.project_state(parents).apps, None)   # schema_editor unused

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

    def test_history_edited_through_a_proxy_goes_to_its_concrete_model(self):
        root = User.objects.create_superuser("root", "r@example.com", "pw")
        member = User.objects.create_user("member", "m@example.com", "pw")
        AuditEvent.objects.all().delete()
        Notification.objects.all().delete()
        Notification.objects.create(user=root, title="t", content="", flag="info", action="update",
                                    obj_link=f"/admin/base/userprofile/{member.pk}/change/", action_by=root)
        self._migrate()
        event = AuditEvent.objects.get()
        self.assertEqual(event.content_type, ContentType.objects.get_for_model(User))   # what the panel reads
        self.assertEqual(event.object_id, str(member.pk))


class InPlaceMutationTests(CacheClearMixin, TestCase):
    """A dict / list changed in place is still a change: the loaded value is kept as a copy."""

    @classmethod
    def setUpClass(cls):
        with connection.schema_editor() as editor:   # before the class transaction (SQLite)
            editor.create_model(JSONProbe)
        cls.addClassCleanup(cls._drop_table)
        super().setUpClass()

    @classmethod
    def _drop_table(cls):
        with connection.schema_editor() as editor:
            editor.delete_model(JSONProbe)

    def setUp(self):
        super().setUp()
        ContentType.objects.clear_cache()            # the probe's content type is rolled back
        self.addCleanup(ContentType.objects.clear_cache)

    def test_a_json_field_changed_in_place_is_recorded(self):
        editor = User.objects.create_user("editor", "e@example.com", "pw")
        probe = JSONProbe.objects.create(data={"k": 0, "items": [1]})
        long_ago = timezone.now() - timedelta(days=1)
        JSONProbe.objects.filter(pk=probe.pk).update(updated_at=long_ago)
        probe = JSONProbe.objects.get(pk=probe.pk)   # the values to diff against come from from_db()
        with acting_as(editor):
            probe.data["k"] = 1
            probe.data["items"].append(2)
            probe.save()
        event = _events(probe).last()
        self.assertEqual(event.action, "update")
        self.assertEqual(event.actor, editor)
        self.assertEqual(event.changed_data, [{"field_name": "data", "old_value": {"k": 0, "items": [1]},
                                               "new_value": {"k": 1, "items": [1, 2]}}])
        probe.refresh_from_db()
        self.assertEqual(probe.data, {"k": 1, "items": [1, 2]})
        self.assertEqual(probe.updated_by, editor)
        self.assertGreater(probe.updated_at, long_ago)

    def test_a_change_in_place_after_a_save_is_recorded(self):
        probe = JSONProbe.objects.create(data={"k": 0})  # the values to diff against come from the save
        probe.data["k"] = 1
        probe.save()
        probe.data["k"] = 2
        probe.save()
        self.assertEqual([e.changed_data for e in _events(probe)][1:], [
            [{"field_name": "data", "old_value": {"k": 0}, "new_value": {"k": 1}}],
            [{"field_name": "data", "old_value": {"k": 1}, "new_value": {"k": 2}}],
        ])

    def test_saving_an_untouched_json_field_records_nothing(self):
        probe = JSONProbe.objects.create(data={"k": 0})
        probe = JSONProbe.objects.get(pk=probe.pk)
        probe.save()
        self.assertEqual(_events(probe).count(), 1)

    @override_settings(WN_AUDIT_REDACT_FIELDS=["data"])
    def test_secret_looking_fields_are_redacted_without_any_setting(self):
        probe = JSONProbe.objects.create(data={"k": 0}, api_token="old-token-value")
        probe.api_token = "new-token-value"
        probe.data = {"k": 1}
        probe.save()
        self.assertEqual(_events(probe).last().changed_data, [   # the setting adds to the defaults
            {"field_name": "data", "old_value": "***", "new_value": "***"},
            {"field_name": "api_token", "old_value": "***", "new_value": "***"},
        ])


class DefaultRedactionTests(TestCase):
    def test_names_containing_a_secret_word_are_redacted_in_any_case(self):
        from .audit import is_redacted

        for name in ("password", "password_hash", "access_token", "refresh_token", "token", "api_token",
                     "ClientSecret", "client_secret", "API_KEY", "stripe_api_key", "apiKey", "secret_key",
                     "private_key"):
            self.assertTrue(is_redacted(App, name), name)
        for name in ("name", "permission", "url", "category", "sort_key", "token_count"):
            self.assertFalse(is_redacted(App, name), name)

    def test_quota_fields_with_token_in_their_name_keep_their_values(self):
        # WN-Sense quota fields (BaseModel): who granted how many tokens is what the history is for
        from .audit import is_redacted

        for name in ("monthly_token_limit", "quota_tokens_used", "project_tokens_used", "extra_tokens",
                     "promo_tokens", "promo_base_tokens", "exempt_monthly_tokens", "order_token_pct",
                     "gift_token_pct"):
            self.assertFalse(is_redacted(App, name), name)


class EagerCeleryTests(CacheClearMixin, TestCase):
    def test_a_task_run_inline_keeps_the_caller_as_the_actor(self):
        from types import SimpleNamespace

        from . import audit

        editor = User.objects.create_user("editor", "e@example.com", "pw")
        task = SimpleNamespace(name="shop.tasks.sync", request=SimpleNamespace(is_eager=True))
        with acting_as(editor):
            audit._celery_task_started(task_id="t-eager", task=task)
            try:
                app = App.objects.create(name="from an eager task")
            finally:
                audit._celery_task_finished(task_id="t-eager")
        event = _events(app).get()
        self.assertEqual(event.actor, editor)
        self.assertEqual(event.actor_label, "editor")
