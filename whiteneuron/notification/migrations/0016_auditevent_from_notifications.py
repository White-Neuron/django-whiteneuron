"""#35: the history used to be the notifications, one copy per recipient. Copy each event once
into AuditEvent. The notifications themselves are left as they are."""
import ast
import json
import re
from datetime import timedelta

from django.contrib.admin.utils import unquote
from django.db import migrations

# /<admin prefix>/<app_label>/<model_name>/<object_id>/change/
CHANGE_URL = re.compile(r"/(?P<app_label>[^/]+)/(?P<model>[^/]+)/(?P<object_id>[^/]+)/change/?$")
BATCH = 1000
# copies of one event were stamped one by one before #108: they can be up to a second apart
SAME_EVENT = timedelta(seconds=1)
ACTIONS = {"create", "update", "delete", "restore"}


def _changed_data(raw):
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        try:  # rows saved before changed_data was JSON: [(field, old, new), ...]
            data = ast.literal_eval(raw)
        except Exception:
            return []
    if not isinstance(data, (list, tuple)):
        return []
    changes = []
    for item in data:
        if isinstance(item, dict):
            changes.append(item)
        elif isinstance(item, (list, tuple)) and len(item) == 3:
            changes.append({"field_name": item[0], "old_value": item[1], "new_value": item[2]})
    return json.loads(json.dumps(changes, default=str, ensure_ascii=False))


def copy_history(apps, schema_editor):
    Notification = apps.get_model("notification", "Notification")
    AuditEvent = apps.get_model("base", "AuditEvent")
    ContentType = apps.get_model("contenttypes", "ContentType")
    User = apps.get_model("base", "User")

    content_types, usernames = {}, {}

    def find_content_type(app_label, model):
        return ContentType.objects.filter(app_label=app_label, model=model).values_list("pk", flat=True).first()

    def content_type_id(app_label, model):
        # The URL names the admin's model, maybe a proxy; history is read and written under
        # the concrete model's content type (get_for_model), so store it there.
        key = (app_label, model)
        if key not in content_types:
            ct_id = None
            try:
                concrete = apps.get_model(app_label, model)._meta.concrete_model._meta
            except LookupError:   # model removed since: keep the URL's content type, if any
                concrete = None
            if concrete is not None:
                ct_id = find_content_type(concrete.app_label, concrete.model_name)
            content_types[key] = ct_id or find_content_type(app_label, model)
        return content_types[key]

    def username(user_id):
        if user_id not in usernames:
            usernames[user_id] = User.objects.filter(pk=user_id).values_list("username", flat=True).first() or ""
        return usernames[user_id]

    done = set(AuditEvent.objects.values_list("content_type_id", "object_id", "action", "timestamp"))
    rows = (
        Notification.objects.filter(obj_link__contains="/change")
        .order_by("obj_link", "title", "action", "action_by_id", "changed_data", "created_at", "pk")
        .values_list("obj_link", "title", "action", "action_by_id", "changed_data", "created_at", "user_id")
        .iterator(chunk_size=2000)
    )
    batch, group = [], None   # group: (key, first created_at, recipients seen)
    for obj_link, title, action, action_by_id, changed_data, created_at, user_id in rows:
        key = (obj_link, title, action, action_by_id, changed_data)
        if (group is not None and group[0] == key and created_at - group[1] <= SAME_EVENT
                and user_id not in group[2]):
            group[2].add(user_id)     # another recipient's copy of the same event
            continue
        group = (key, created_at, {user_id})
        match = CHANGE_URL.search(obj_link.split("?")[0])
        if not match:
            continue
        ct_id = content_type_id(match["app_label"], match["model"])
        if ct_id is None:
            continue
        object_id = unquote(match["object_id"])
        action = action if action in ACTIONS else "update"
        if (ct_id, object_id, action, created_at) in done:
            continue
        done.add((ct_id, object_id, action, created_at))
        batch.append(AuditEvent(
            content_type_id=ct_id, object_id=object_id, action=action, actor_id=action_by_id,
            actor_label=username(action_by_id) if action_by_id else "system",
            changed_data=_changed_data(changed_data), timestamp=created_at,
        ))
        if len(batch) >= BATCH:
            AuditEvent.objects.bulk_create(batch)
            batch = []
    if batch:
        AuditEvent.objects.bulk_create(batch)


class Migration(migrations.Migration):

    # here, not in base: base must not depend on the notification migrations (base 0004 drops
    # the old "notifications" table that notification 0003 creates again)
    dependencies = [
        ("notification", "0015_created_at_default"),
        ("base", "0031_auditevent"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [
        # reversing base 0031 drops the table, so there is nothing to undo here
        migrations.RunPython(copy_history, migrations.RunPython.noop),
    ]
