"""Change history (#35): who changed what, one ``AuditEvent`` row per event.

The history panel reads these rows; notifications are only how an event is sent to people,
so deleting notifications, or having no superuser, leaves the history as it was.

Who acted:
- in a request, the logged-in user (``"anonymous"`` when nobody is logged in);
- inside ``with acting_as(user, label=...)``, that user and/or label;
- in a celery task, ``"system:celery:<task name>"``;
- anywhere else (management command, shell): nobody, ``"system"`` - shown as "System".

Per model, in the model class::

    class WNMeta:
        audit_exclude = {"last_seen"}   # changes to these fields are neither recorded nor notified
        notify = "all"                  # False: no notification, "create": only for creations

Fields whose changes are recorded with ``***`` instead of the values:
- by default, by the words of the name (split on ``_`` and camelCase, any case): every field whose
  name contains ``password``, or ends in ``token``, ``secret``, ``api_key``, ``secret_key`` or
  ``private_key`` (``access_token``, ``ClientSecret``, ``stripe_api_key``); not ``extra_tokens``,
  ``monthly_token_limit`` or ``order_token_pct``;
- plus those of the ``WN_AUDIT_REDACT_FIELDS`` setting: field names (``"iban"``) or
  ``"app_label.model_name.field"``.
"""
import contextvars
import json
import re
from contextlib import contextmanager

from django.conf import settings

from .thread_local import thread_local

REDACTED = "***"
SYSTEM = "system"
ANONYMOUS = "anonymous"

_acting = contextvars.ContextVar("wn_audit_acting", default=None)
_UNSET = object()


@contextmanager
def acting_as(user, label=None):
    """Attribute the changes made inside the block to ``user`` (``None``: the system).

    ``label`` says what acted, e.g. ``"system:celery"`` or ``"system:import"``; it is kept with
    the event, also when ``user`` is given. For tasks and commands that act for someone.
    """
    token = _acting.set((user, label))
    try:
        yield
    finally:
        _acting.reset(token)


def _request():
    return getattr(thread_local, "request", None)


def current_user():
    """The user who acts now: ``acting_as``, else the request's logged-in user, else ``None``."""
    acting = _acting.get()
    if acting is not None:
        user = acting[0]
        return user if getattr(user, "pk", None) is not None else None
    user = getattr(_request(), "user", None)
    if user is not None and user.is_authenticated:
        return user
    return None


def _label_for(user):
    acting = _acting.get()
    if acting is not None and acting[1]:
        return str(acting[1])[:100]
    if user is not None:
        return str(user.get_username())[:100]   # still says who after the user is deleted
    request = _request()
    if acting is None and request is not None:
        return ANONYMOUS
    return SYSTEM


def current_request_id():
    return getattr(_request(), "wn_request_id", "") or ""


def _options(model):
    return getattr(model, "WNMeta", None)


def excluded_fields(model):
    return set(getattr(_options(model), "audit_exclude", None) or ())


def should_notify(model, action):
    notify = getattr(_options(model), "notify", "all")
    if notify is False or notify is None:
        return False
    if notify == "create":
        return action == "create"
    return True


# Always redacted, by the words of the field name (split on "_" and camelCase, any case): a name containing
# "password", or ending in "token" / "secret" / "api_key" / "secret_key" / "private_key". Words, not substrings:
# quota fields such as extra_tokens, monthly_token_limit or order_token_pct are what an audit must show.
_REDACT_LAST_WORDS = {"token", "secret", "apikey"}
_REDACT_LAST_PAIRS = {("api", "key"), ("secret", "key"), ("private", "key")}


def _name_words(field_name):
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", field_name)
    return [w for w in spaced.lower().split("_") if w]


def is_default_redacted(field_name):
    words = _name_words(field_name)
    if not words:
        return False
    return ("password" in field_name.lower() or words[-1] in _REDACT_LAST_WORDS
            or tuple(words[-2:]) in _REDACT_LAST_PAIRS)


def is_redacted(model, field_name):
    if is_default_redacted(field_name):
        return True
    names = getattr(settings, "WN_AUDIT_REDACT_FIELDS", None) or ()
    meta = model._meta
    return field_name in names or f"{meta.app_label}.{meta.model_name}.{field_name}" in names


def change(model, field_name, old_value, new_value):
    """One entry of ``changed_data``, with the values hidden when the field is redacted."""
    if is_redacted(model, field_name):
        old_value = new_value = REDACTED
    return {"field_name": field_name, "old_value": old_value, "new_value": new_value}


def record_event(obj, action, changed_data=None, *, actor=_UNSET):
    """Append one event about ``obj`` to the history. ``actor`` defaults to whoever acts now."""
    from django.contrib.contenttypes.models import ContentType

    from .models import AuditEvent

    user = current_user() if actor is _UNSET else actor
    if user is not None and getattr(user, "pk", None) is None:
        user = None
    try:
        object_repr = str(obj)[:200]
    except Exception:
        object_repr = ""
    data = json.loads(json.dumps(changed_data or [], default=str, ensure_ascii=False))
    return AuditEvent.objects.create(
        content_type=ContentType.objects.get_for_model(obj), object_id=str(obj.pk),
        object_repr=object_repr, action=action, actor=user, actor_label=_label_for(user),
        changed_data=data, request_id=current_request_id(),
    )


# ── Celery: a task's changes are the system's, named after the task ───────────────
_celery_tokens = {}


def _celery_task_started(task_id=None, task=None, **kwargs):
    if getattr(getattr(task, "request", None), "is_eager", False):
        return  # run inline (CELERY_TASK_ALWAYS_EAGER, .apply()): the caller still acts
    name = getattr(task, "name", None) or "task"
    _celery_tokens[task_id] = _acting.set((None, f"system:celery:{name}"[:100]))


def _celery_task_finished(task_id=None, **kwargs):
    token = _celery_tokens.pop(task_id, None)
    if token is not None:
        try:
            _acting.reset(token)
        except ValueError:  # finished in another context: nothing of ours is left set there
            pass


def connect_celery():
    try:
        from celery.signals import task_postrun, task_prerun
    except ImportError:
        return
    task_prerun.connect(_celery_task_started, dispatch_uid="wn_audit_celery_prerun", weak=False)
    task_postrun.connect(_celery_task_finished, dispatch_uid="wn_audit_celery_postrun", weak=False)
