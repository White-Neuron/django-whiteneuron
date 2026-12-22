# django-whiteneuron

A modern Django Admin extension focused on UI/UX, dashboard, feedback, file management, and advanced admin integrations — built on top of [django-unfold](https://github.com/unfoldadmin/django-unfold).

[![PyPI version](https://img.shields.io/pypi/v/django-whiteneuron)](https://pypi.org/project/django-whiteneuron/)
[![Python](https://img.shields.io/pypi/pyversions/django-whiteneuron)](https://pypi.org/project/django-whiteneuron/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Downloads](https://img.shields.io/pypi/dm/django-whiteneuron)](https://pypi.org/project/django-whiteneuron/)

![django-whiteneuron](https://raw.githubusercontent.com/White-Neuron/django-whiteneuron/main2.0/docs/images/main.png)

## Current Version
v0.5.0.0

## Changelog

### Latest: v0.5.0.0 (2026-12-21)
**Major release: the change history has its own append-only table (`AuditEvent`) instead of the superusers' notifications; light daisyUI themes paint Unfold's surfaces; the Alpine base image checks `appuser`'s ids. Breaks compatibility: read the upgrade notes first.**

**Upgrade notes**
- **Breaking: the History panel's context is `history_events`** (was `history_notifications`), a list of `AuditEvent` rows. Templates or code that read `history_notifications` must change (#35).
- **Breaking: outside a request** (management commands, celery, shell) `created_by` / `updated_by` are `None`, no longer the first superuser. Code that reads `obj.created_by.email` and the like on rows written by a task or command must allow `None`, or attribute the work with `whiteneuron.base.audit.acting_as(user, label=None)` (#35).
- **Breaking: `Notification.notify_superusers(obj_link=...)` no longer writes a record's history.** Projects that called it to add a history line call `whiteneuron.base.audit.record_event(obj, action, changed_data)` as well (#35).
- **`save(notification=False)` still writes history**: one `AuditEvent` row per save that changes a field. Code that saves often for bookkeeping (a worker's status or progress, a counter) adds a row every time: put those fields in `WNMeta.audit_exclude` or write them with `QuerySet.update()` before upgrading, above all on SQLite, where every write waits for the one writer (#35).
- **Migrations** (run `migrate`): `base.0031_auditevent` (new table `audit_events`, view permission only) and `notification.0016_auditevent_from_notifications` (copies the old history from the notifications, one row per event, under the concrete model when the link was a proxy's admin page; the notifications are left as they are). 0016 reads and sorts every notification whose `obj_link` contains `/change` in one transaction: count them on each site first (`Notification.objects.filter(obj_link__contains="/change").count()`) (#35).
- **Schedule `cleanup_audit_events --days N`** (cron, celery beat): the history used to go with the notifications deleted by `cleanup_old_activities` (90 days by default) and now grows until that command runs; it has no default retention (#35).
- **New options** (all optional): `WN_AUDIT_REDACT_FIELDS` (setting), `WNMeta.audit_exclude` and `WNMeta.notify` (per model). Fields named like secrets are recorded as `***` by default (see Added) (#35).
- A long-lived instance (task, command) that saves after another process changed the row writes its old values back with no event: use `save(update_fields=[...])` or `refresh_from_db()` first. The admin reloads on each POST (#35).
- Any admin page added later for `AuditEvent` must be view-only: the model refuses `save()` twice and `delete()` per row and has only the `view_auditevent` permission, but `QuerySet.update()` / `.delete()` still run (#35).
- `collectstatic` (CSS changed, #115). Docker base images `v0.5.0.0` are published by the release workflow.

**Added**
- `class WNMeta: audit_exclude = {...}` and `notify = False | "create" | "all"` on a model; fields whose name contains `password` or ends in `token`, `secret`, `api_key`, `secret_key` or `private_key` (by words of the name, any case; not quota fields like `extra_tokens` or `monthly_token_limit`) are recorded as `***`, in the history and the notifications; setting `WN_AUDIT_REDACT_FIELDS` (field names or `app_label.model_name.field`) adds more. Role changes (Members page) are recorded too (#35).
- `cleanup_audit_events --days N [--dry-run]`, the history's own retention (no default: nothing is deleted unless asked) (#35).

**Changed**
- The History panel of a change form reads the new append-only `AuditEvent` model (one row per event: content type, object id, action, actor, `actor_label`, `changed_data` JSON, timestamp, request id) instead of the notifications of the superusers. The history is the same whatever the number of superusers, whenever they were created; deleting notifications (`cleanup_old_activities`) no longer deletes it. Notifications are only how the event is sent. The panel's context variable is `history_events` (was `history_notifications`) and shows the field labels; values read as values (Yes / No, `0` and `False` as such, dates `d/m/Y H:i`, choice labels; only an empty value is "—"), a soft delete / restore shows its badge without its `is_deleted` / `deleted_at` rows, and the actor's label (`system:celery:<task>`, the `acting_as` label) is shown beside "System" or the user's name ("anonymous" is translated) (#35).
- Outside a request (management commands, celery, shell) `created_by` / `updated_by` and the history actor are `None`, shown as "System", no longer the first superuser. `whiteneuron.base.audit.acting_as(user, label=None)` attributes a block's changes; celery tasks are recorded as `system:celery:<task name>`; a task run inline (eager) keeps the caller as the actor (#35).
- `BaseModel.save()` diffs the concrete fields against the values kept by `from_db()` and the last save: an update runs no extra `SELECT`. Mutable values (a JSONField's dict / list) are kept as a deep copy, so a change made in place (`obj.data["k"] = 1; obj.save()`) is recorded and updates `updated_at` / `updated_by`. Soft delete and restore are recorded as `delete` / `restore` by `save()` itself (with their notification), whether they come from the admin's trash actions or from `obj.delete()` / `obj.restore()`. M2M changes outside a request are recorded too (they were skipped). The diff is what *this instance* changed since it was loaded: an instance kept for long (task, command) that saves after another process changed the row writes its old values back with no event; such code uses `save(update_fields=[...])` or `refresh_from_db()` first (the admin reloads on each POST) (#35).

**Fixed**
- On a derived light daisyUI theme (retro, cupcake, valentine…) Unfold's cards, fields and tables (`bg-white`), selected tabs (`[&>.active]:bg-white`, with its line over the border and its hover), dialogs, select2 boxes and dropdowns, and the date and time pickers take the theme's own surface (`--wn-surface`, its `base-100`) instead of pure white on the tinted page. `light` and dark mode are unchanged; the switch knob stays white. Unfold's stylesheet loads after the base's, so each rule wins by specificity, one step above Unfold's, in Unfold's layer (unlayered where Unfold's is): what Unfold paints over `bg-white` on the same element (`checked:bg-primary-600`, `hover:`, `!` utilities) still wins, and `lg:`/`2xl:bg-transparent` stay transparent from their breakpoint up. Projects that draw their own cards keep using `var(--wn-surface, var(--color-white))` (#115).
- The Alpine Docker base image fails its own build when `appuser` is not exactly `uid=100(appuser) gid=101(appuser)`, instead of handing projects volumes they cannot write later (#113, #120).

**Security**
- `django` 6.0.9 had 11 published vulnerabilities, critical ones among them (#119): the requirement is now `django>=6.0.11,<7.0.0` and the lock is at 6.0.11, so projects installing with pip or uv and the Docker base images `v0.5.0.0` (installed from `uv.lock`) all get 6.0.11 or later.

### v0.4.2.0 (2026-12-14)
**Feature release: JSON API, roles declared in code with a Members and roles page, feedback workflow, background-job heartbeats, sealed actions, notifications that follow their config; daisyUI primary buttons and text readable on every theme; many admin fixes**

**Upgrade notes**
- **Migrations** (run `migrate`; all additive, they work with the code of 0.4.1.2): `base.0029`, `feedbacks.0007`, `file_management.0009` (`created_by`/`updated_by` become `SET_NULL`, no data change), `base.0030` (permission `base.manage_members`), `feedbacks.0008` (`status`, with a `db_default`; rows with `is_resolved=True` become `resolved`), `monitoring.0002_heartbeat`, `notification.0014_announcement_receipt`, `notification.0015_created_at_default`.
- **The project's `.env` is now loaded** (it never was: `load_dotenv()` searched from inside site-packages). A `.env` in the working directory or a parent now sets `DEBUG`, `SECRET_KEY`, `RATE_LIMIT_*`… Projects started from elsewhere, or with the file elsewhere, set `WN_ENV_FILE`. Check what your `.env` holds before upgrading a server (#65).
- **Rate limits** default to 300 requests/min per IP and 600 per user (were 60/60); `RATE_LIMIT_EXEMPT_STAFF` (default `True`) lets an active staff session past the IP limit (#74).
- **`AdminDialogRedirectMiddleware` is in the default `MIDDLEWARE`** (#71). Projects that set their own `MIDDLEWARE` add `whiteneuron.base.middleware.AdminDialogRedirectMiddleware` to get it.
- **Vietnamese dates are day-first** on input and shown as `d/m/Y` (`FORMAT_MODULE_PATH = ["whiteneuron.formats"]`, #63). Projects that set their own `FORMAT_MODULE_PATH` add `"whiteneuron.formats"`.
- **Roles**: with `WN_ROLES` declared, every `migrate` puts the declared roles' groups and permissions back (`post_migrate`); groups made by hand are left alone. `WN_ROLES = []` by default: nothing happens (#105).
- **Notifications** now go to the recipients "Notifications config" names for that model and event; with no row there, to every active superuser as before (#102).
- **JSON API**: add `path("api/v1/", include("whiteneuron.api_urls"))` to the project URLconf to use it (projects already on `api/` need no change) (#31, #89).
- **New settings** (all optional, off or unchanged by default): `SYSTEM_API_TOKEN`, `SYSTEM_API_READY_CHECKS`, `WN_UNTRACKED_URL_NAMES`, `RATE_LIMIT_EXEMPT_STAFF`, `WN_ENV_FILE`, `WN_ENVIRONMENT_LABEL`, `WN_NOTIFICATIONS_WEBSOCKET`, `WN_NOTIFICATIONS_POLL_SECONDS`, `WN_NAME_ORDER` (default `family_first`, the order `full_name` has always used), `WN_ROLES`, `WN_HEARTBEATS`, `WN_ACTION_SEAL_MAX_AGE`, `WN_UPLOAD_MAX_MB`, `CHANNEL_REDIS_URL` (a Redis of its own for the channel layer, #66), `WN_HOME_URL` and `WN_SUPPORT_URL` (the error pages' "Back to home" and "Contact support", #96). `LANGUAGE_COOKIE_AGE` is now one year (the language cookie lasted the browser session).
- `collectstatic` (CSS and JS changed). Docker base images `v0.4.2.0` are published by the release workflow.

**Added**
- JSON API (`whiteneuron.api_urls`): `system/version|health|ready|info`, the user's `notifications/` (list, unread count, detail, mark read), `announcement/` with per-user receipts; every error is `{"detail": …}`; lists have `next`/`previous`; versioning rule in the README (#31, #88, #89).
- Roles declared in code (`whiteneuron.base.roles.Role`, `WN_ROLES`), synced after every `migrate`; `init_groupuser` uses the five default roles (#105).
- "Members and roles" page (`admin/members/`) for superusers and holders of `base.manage_members`, with the limits checked on the server: a manager cannot give or take a role above their own permissions (#106, #107).
- Feedback workflow: `status` (open / in progress / resolved / rejected), In progress / Reject / Reopen on the detail page with a note sent to the person who wrote the feedback, one service for single and bulk changes, a badge for open feedback (#103).
- Heartbeats of background jobs: `whiteneuron.monitoring.beat()`, status on the monitoring page, a warning on the home page for a job that stopped (`WN_HEARTBEATS`) (#101).
- Sealed detail actions (`whiteneuron.base.sealed.sealed`): an action applies to the version of the record the user saw; a public action URL hook; file size checked in the browser before upload (`upload_max_mb`, `WN_UPLOAD_MAX_MB`) (#104).
- Delete actions confirm what they do: soft delete says the records go to the trash; "Hard delete selected records" asks for `DELETE` typed and shows the cascade (#70, #72).
- Users: "Deactivate selected users" action; delete is superuser-only (#62).
- Default `environment_callback` (Development / Production / `WN_ENVIRONMENT_LABEL`) and a short default announcement (site name + version) (#71, #75).
- System check `whiteneuron.W002` for names in `WN_UNTRACKED_URL_NAMES` that do not resolve (#78, #79).
- The unread badge refreshes without a reload when there is no WebSocket (`WN_NOTIFICATIONS_POLL_SECONDS`, default 60) (#85).

**Changed**
- Notifications follow "Notifications config" (#102); one timestamp for every copy of an event (#108, #109).
- Notification inbox: open to every signed-in user (own rows only); the badge counts every unread notification, "Mark all as read", delete own (#83, #84); rows read as one line, unread bold (#99).
- Polling endpoints (monitoring API, announcement, admin autocomplete) are not logged as user activity (#73); they still count toward the per-user limit, only `system/health|ready` are exempt (#74).
- The notification WebSocket opens only when the project serves it (`WN_NOTIFICATIONS_WEBSOCKET`, on when `ASGI_APPLICATION` is set) (#64).
- Name order is a site setting (`WN_NAME_ORDER`), not the viewer's language (#92, #97).
- History is a page action instead of a floating button (#98).

**Fixed**
- daisyUI themes keep Unfold readable: white text on a theme's primary buttons reaches 4.5:1 (it was 2.1–3.5:1 on cupcake, retro, coffee…; `primary-600`–`950` darkened, same hue, each weight at least 0.04 L darker than the one before); on a derived light theme, links (`primary-600`, retro about 2:1 before) and Unfold's ordinary text (`base-600`) also reach 4.5:1 on the theme's own surface `base-100`. Secondary text (`base-500`) is unchanged. `--wn-surface` (a derived light theme's `base-100`; `light` itself has none, so keep the fallback: `var(--wn-surface, var(--color-white))`) for projects that draw their own cards. Unfold's own cards, fields and tabs stay white: repainting them is #115 (#114).
- Deleting a user no longer deletes the records they created or last edited (#62).
- Vietnamese dates typed `05/11/2026` are 5 November, not 11 May (#63).
- Channels get the whole Redis URL (password, DB, no port) (#66).
- Templates and static files were each found twice; the project's `.env` was never read (#65).
- Unfold dialogs that answered with a redirect stayed open and empty (#71).
- The loading overlay no longer sticks on `<form method="dialog">` and hides itself after 30 s (#98).
- Error pages: translated, the project's name, light or dark, no dead links; a CSRF failure page (#96).
- KPI cards: no "0.00 %" without a previous period, no green "+0" (#86, #87); a wrong password shows one error box (#86).
- Home page and change forms fit a 390 px screen (#100).
- The Alpine Docker base image builds again: the upgraded base image holds uid 100 / gid 101 with busybox's unused `klogd` user and group, which are now removed (if they own no files) so `appuser` keeps 100:101 (#117).
- User screens: `AnonymousUser` hidden, Save above Delete on phones (#92).

**Security**
- Locked dependencies updated: certifi, pillow 13.0.0, twisted 26.10.0, autobahn, soupsieve, black, filelock, virtualenv; lower bounds `pillow>=13.0.0`, `twisted[tls]>=26.10.0` (#111).

### v0.4.1.2 (2026-10-30)
**Patch release: admin reads properly in Vietnamese (login password label, KPI comparisons, dated 28-day chart, Markdown editor)**
- **Fixed**: the login page's password field read "Password" in every language: `LoginForm` redefined it without a label. It now has `label=_("Password")` and `strip=False`, like `AuthenticationForm`'s own field.
- **Security**: a failed sign-in no longer writes the password typed back into the page's HTML (`render_value=True` removed from `LoginForm`'s password widget). The field has `autocomplete="current-password"`.
- **Fixed**: home KPI card footers compare with a whole translatable phrase ("+1646 (137.6%) vs. last week", "so với tuần trước") instead of "progress from last - week".
- **Fixed**: KPI card titles keep clear of the label in the card's corner, so "Lượt truy cập trong tuần" no longer runs under "KHÁCH ẨN DANH".
- **Changed**: the 28-day activity chart is labelled with dates (`03/10` … `30/10`) instead of weekday names repeated four times. The dashboard stats cache key moves to `v2`, so entries cached by 0.4.1.1 are not reused.
- **Fixed**: the Markdown editor's header button, placeholder, aria labels and preview dialog title are translated (the script reads them from data attributes on the widget).
- **Tests**: chart labelled with 28 dates ending today; password label translated; a failed sign-in does not echo the password and sets `autocomplete="current-password"`.
- **Upgrade**: `pip install -U django-whiteneuron==0.4.1.2`, `collectstatic` (`mdeditor.js`). No migrations or new settings. Translators: new msgids for the KPI comparisons ("vs. yesterday", "vs. the 7 days before", "vs. last week", "vs. last month", "vs. last year"), "Password" and the Markdown editor labels (Vietnamese included); "progress from last" and the weekday names are no longer used. Docker base images `v0.4.1.2` are published by the release workflow.

### v0.4.1.1 (2026-10-21)
**Patch release: CKEditor readable in light and dark mode, working "Log in as guest" button**
- **Fixed**: CKEditor fields (`text_field_widget = "ckeditor"`, `CKEditor5Widget`) had a transparent editor and toolbar, and in dark mode black text on the dark background. `base/css/ckeditor5.css` was Tailwind source served without a build, so browsers dropped its rules. It is now plain CSS that only overrides CKEditor's `--ck-*` variables with Unfold's colors, in light mode and in Unfold's dark mode (`html.dark`, also set by dark daisyUI themes). This covers the toolbar, dialogs, captions, todo checkboxes, code blocks and find & replace matches. Editor content uses Inter.
- **Fixed**: the login page's "Log in as guest" button had no background (`bg-secondary-600` was never compiled). It now uses Unfold's secondary button and appears only when an active staff `guest` account exists (new `{% guest_login_available %}` tag in the `wn_guest` library).
- **Fixed**: a failed guest login silently returned to the login page. `GuestLoginView` now shows "Guest login is not available." and keeps `?next`. It also works under Django's `LoginRequiredMiddleware` and lets any logged-in user switch to guest. A failed switch restores the previous session instead of returning a 500 (read-only database with DB-backed sessions). `?next` must have the same host and scheme.
- **Fixed**: `AutoGuestLoginMiddleware` raised `NoReverseMatch` for `?next=<path>` (it was resolved as a URL name) and hid errors. It now redirects to the URL and logs failures.
- **Changed**: Tailwind no longer scans its own output (`styles.css`), so rebuilds are reproducible.
- **Docs**: `docs/CKEDITOR5_CUSTOMIZATION.md` rewritten: there is no build step, and a project extends the packaged theme by `@import`ing it from its own `CKEDITOR_5_CUSTOM_CSS`.
- **Tests**: guest login button, view and middleware (13 tests); `ckeditor5.css` contains no Tailwind syntax and overrides every fixed CKEditor light color for dark mode, or lists it as reviewed, so a django-ckeditor-5 upgrade that adds one fails the suite.
- **Upgrade**: `pip install -U django-whiteneuron==0.4.1.1`, `collectstatic`. No migrations or new settings. Projects with their own `CKEDITOR_5_CUSTOM_CSS` are unaffected. Docker base images `v0.4.1.1` are published by the release workflow.

### v0.4.1.0 (2026-10-16)
**Feature release: admin About page (application / base versions and release dates)**
- **Added**: admin **About** page (`/admin/about/`, sidebar *System → About*, URL name `admin:about`). Every staff user sees the application name, version, release date and short build id (`VERSION`, `RELEASE_DATE`, `BUILD_ID` / `GIT_COMMIT`, cut to 12 characters) and the django-whiteneuron version and release date with a changelog link; superusers also see Python/Django/Unfold versions, database engine, debug mode, time zone, server time, process start and uptime.
- **Added**: `APP_INFO_CALLBACK` setting (`"path.to.func"`, `func(request) -> [(label, value), ...]`) for project rows on the About page; a failing callback is logged and skipped.
- **Added**: `whiteneuron.__version__` and `whiteneuron.__release_date__`; a test keeps them in sync with `pyproject.toml` and this changelog.
- **Security**: the About page never shows host name, OS/kernel, IP addresses, paths, database server version, connection settings or a dependency list (fingerprinting / CVE lookup); runtime details are superuser-only.
- **Upgrade**: `pip install -U django-whiteneuron==0.4.1.0`, `collectstatic`. No migrations. Optional settings: `RELEASE_DATE`, `BUILD_ID`, `APP_INFO_CALLBACK`. Projects that define their own `UNFOLD["SIDEBAR"]` add the link themselves (`reverse_lazy("admin:about")`). Docker base images `v0.4.1.0` are published by the release workflow.

### v0.4.0.2 (2026-10-15)
**Patch release: dependency security updates in the locked set (and the Docker base images)**
- **Security (dependencies)**: locked django 6.0.9, gunicorn 26.2.0, cryptography 50.0.2, hiredis 3.4.2, msgpack 1.2.3, Markdown 3.11.1 and ujson 6.0.0 (all patched releases). The Docker base images install exactly this lock, so projects building `FROM django-whiteneuron-*:v0.4.0.2` no longer need to pin these packages above the base. `django>=6.0.9` is now the minimum.
- **Upgrade**: `pip install -U django-whiteneuron==0.4.0.2`. No code, template or migration changes. Docker base images `v0.4.0.2` are published by the release workflow.

### v0.4.0.1 (2026-10-14)
**Patch release: Vietnamese translations lost in 0.4.0.0, daisyUI modals under Unfold, announcement endpoint**
- **Fixed**: translations that 0.4.0.0 dropped from the Vietnamese catalog. Strings translated with `_()` *inside f-strings* are invisible to `makemessages`, so regenerating the catalog for 0.4.0.0 marked them obsolete and left them out of `django.mo`, so 0.4.0.0 showed them in English: user badges (Inactive / Admin / Bot), every "… has been updated by user …" notification, M2M change notes (added / removed) and the dashboard KPI cards ("progress from last", "in"). The `_()` calls are moved out of the f-strings and the translations restored.
- **Fixed**: dashboard KPI cards are whole translatable sentences (`%(object)s in %(period)s`, `%(count)s successful (%(rate)s%%)`); "day" and "successful" were hard-coded English; no change now shows as a green +0 instead of a red -0; the color classes are literal so Tailwind compiles them.
- **Fixed**: notification bodies ("… has been updated by user … with the following changes") were hard-coded English.
- **Fixed**: an open daisyUI `ui-modal` (announcement, feedback resolve, markdown preview) rendered as a narrow white column without overlay: Unfold's unlayered `dialog { … }` rule beats daisyUI's layered `.ui-modal`. `dialog.ui-modal` now restores the full-screen modal.
- **Fixed**: `/announcement/` returned a 500 when the project-provided `ANNOUNCEMENT_CONTENT_HTML_FILE` template is missing or the setting is empty; it now returns empty content and logs a warning.
- **Tests**: no `_()` inside f-strings; every literal msgid in the package's Python code must be in the compiled Vietnamese catalog (catches strings dropped by `makemessages`); dashboard KPI translated; `dialog.ui-modal` override present; announcement endpoint without a template.
- **Upgrade**: `pip install -U django-whiteneuron==0.4.0.1`, `collectstatic`. No migrations. Docker base images `v0.4.0.1` are published by the release workflow.

### v0.4.0.0 (2026-10-13)
**Feature release: daisyUI multi-theme admin, server monitoring dashboard, django-unfold 0.109, security hardening and performance work**
- **Added**: 35 daisyUI themes selectable from the user menu (**Themes**); each theme also re-colors Unfold and drives its dark mode. `WN_ADMIN_THEMES` limits the picker (`[]` hides it); `WN_THEMES="nord,dracula" bash scripts/tailwind.sh` builds a smaller CSS bundle.
- **Added**: `whiteneuron.monitoring` — Grafana-style **Server monitoring** dashboard (CPU, memory, disk, load, network, disk I/O, request throughput, p50/p95/p99 latency, error rate, Apdex, slowest endpoints, DB/cache latency) with time ranges, auto-refresh, host selector and shared crosshair. Collect with `manage.py monitoring_collector` or the Celery task `whiteneuron.monitoring.tasks.collect_metrics`; configure with `WN_MONITORING`. New dependency: `psutil`.
- **Added**: Docker base images `django-whiteneuron-{alpine,debian}:v<version>` built from this repository (`docker/`, moved from WN-Sense); `.github/workflows/docker-base.yml` builds and pushes them on every GitHub Release (secrets `DOCKERHUB_USERNAME` / `DOCKERHUB_TOKEN`).
- **Changed**: `django-unfold>=0.109.0,<0.111` (the cap is raised after each Unfold release is re-tested against the template overrides); template overrides ported; uses the avatar badge (unread notifications), sidebar sub-navigation (Celery "Schedules"), `SITE_VERSION`, theme-aware dashboard charts.
- **Security**: escaped notification/grid HTML (stored XSS), whitelisted `?display_fields` (a GET could call `obj.delete()`) and limited the column picker to fields shown on the change form (never `password`; extra exclusions via `ModelAdmin.field_selection_exclude`), staff-only per-user notification WebSocket with origin check, sandboxed uploaded-HTML preview, private exports scoped to the selected rows, `X-Forwarded-For` read from the right (`TRUSTED_PROXY_COUNT`, `IGNORE_X_FORWARDED_FOR`), open-redirect fix in guest login, new-user signal no longer overwrites passwords, `secrets`-based passwords redacted after sending (never passed to the task broker), POST-only feedback resolve, notification IDOR fix.
- **Security (dependencies)**: locked anyio 4.15.1, urllib3 2.8.0, autobahn 26.7.1, soupsieve 2.10, tablib 3.10.0 (stored XSS in HTML export) and virtualenv 21.14.5 (dev) to patched versions; Tailwind build tooling patched (`npm audit fix`) and the unused `@tailwindcss/typography` removed. `pip-audit` and `npm audit` report no known vulnerabilities.
- **Performance**: activity logging 1 INSERT per request (was 3–4 queries), dashboard 4 queries (was ~16) + 60s cache, one `bulk_create` + one broadcast per notification, new indexes, atomic rate-limit counters, request-scoped admin state (grid view / page size no longer shared between users), thumbnails built at upload (regenerated if the file is missing), N+1 fixes, 14KB logo instead of 187KB.
- **Fixed**: dashboard date ranges overlapped by a day, `App.__str__` crash on create, export action signature, `readonly_fields` growing per request, header horizontal overflow on phones, `_(f"…")` strings that could never be translated, Chart.js crash on oklch theme colors, notification WebSocket reconnect loops, monitoring collector stopping when the cache is down, missing site branding (sidebar logo/title) on the monitoring dashboard and admin index, flash messages shown twice on the admin index, changelist toolbar (filter / grid / page-size) hidden for admins without `search_fields`, "Next" enabled on the last page and Previous/Next stuck disabled when Django ignores `?all`, unreadable monitoring colors under several themes, markdown preview styles (md2html_tailwind4 classes were never compiled); Vietnamese translations updated.
- **Compatibility**: `ModelAdmin.request` still works (now request-scoped, not stored on the shared instance); the *Server monitoring* sidebar link follows the `monitoring.view_metricsample` permission; in the default light/dark modes daisyUI components take their base/primary colors from `UNFOLD["COLORS"]`.
- **Validation**: 42 package tests pass (`manage.py test whiteneuron`, also under the package's own settings via `whiteneuron.base.testing.package_test_settings`, and from a clean wheel install with django-unfold 0.110.0), `check` clean, `makemigrations` reports no changes, no untranslated Vietnamese strings, Tailwind build and `uv build` succeed; 101 admin URLs swept in a README-style project; changelists, add/change forms, the monitoring dashboard under all 35 themes and the theme picker checked in Chromium (desktop + mobile).
- **Breaking / behavior changes**:
  - `SECRET_KEY` is required when `DEBUG=False` (build commands such as `collectstatic` are exempt).
  - `WN_ASYNC_TASKS` (Celery for email, export, GPT translation) is opt-in; without it these run inline.
  - Client IP: auto mode uses the right-most public `X-Forwarded-For` hop — set `TRUSTED_PROXY_COUNT`, or `IGNORE_X_FORWARDED_FOR=True` when the app is not behind a proxy.
  - Whole-page cache middleware only with `USE_CACHE_MIDDLEWARE=True`; `EXTENSIONS.modeltranslation` and `compressed_fields` removed (dropped by Unfold); new notifications store plain-text titles and JSON `changed_data`.
  - Project overrides of `unfold/helpers/navigation_user.html` should be compared with Unfold 0.109.
- **Upgrade Guidance**: `pip install --upgrade django-whiteneuron`, add `"whiteneuron.monitoring"` to `INSTALLED_APPS`, run `migrate` (indexes + monitoring table), `compilemessages`, and start `monitoring_collector` on each host.
- **Rollback**: revert to v0.3.8.0 after `migrate monitoring zero`, `migrate base 0027` and `migrate notification 0012` (index-only migrations; no data loss).

See [CHANGELOG.md](CHANGELOG.md) for the full version history.

### Latest: v0.3.8.0 (2026-09-25)
**Bugfixes: Django 6 format_html crash in Image previews, app mosaic thumbnail URLs, SHOW_FILE_MANAGEMENT sidebar flag**
- **Fixed**: `Image.imgThumbnail()` and `Image.imgPreview()` admin methods — replaced f-string interpolation inside `format_html()` with the proper template + args pattern; resolves the rendering crash on Django 6 and ensures interpolated values are HTML-escaped.
- **Fixed**: App changelist mosaic thumbnails (`templates/admin/base/app_change_list.html`) — relative `thumbnail_url` paths are now wrapped in `{% static %}` while absolute/protocol-relative URLs pass through unchanged, fixing broken thumbnail images.
- **Fixed**: `SHOW_FILE_MANAGEMENT=False` is no longer silently ignored — the Unfold sidebar is built conditionally at definition time instead of post-processing by title match; when disabled, File Management items merge into the System section before Notifications config.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. Django 6.0.x only.

See [CHANGELOG.md](CHANGELOG.md) for the full version history.

### Latest: v0.3.7.0 (2026-08-23)
**Security: Patch 6 CVEs across django, cryptography, sqlparse, setuptools**
- **Fixed**: Upgraded `django` lower bound to patch CVE-2026-15830 (GeoDjango DoS).
- **Fixed**: Upgraded `pyopenssl` to `>=26.4.0` — patches CVE-2026-69247 (Bleichenbacher oracle attack).
- **Fixed**: Added `sqlparse >=0.6.0` via transitive deps — patches 3 DoS CVEs (CVE-2026-71491, CVE-2026-54284, CVE-2026-59893).
- **Fixed**: Added `setuptools >=75.1.0` to build-system — patches CVE-2025-47273.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. Django 6.0.x only.

### Latest: v0.3.5 (2026-07-15)
**Feature: Public/private file access control and HTML file support**
- **Added**: `is_public`, `allowed_users`, `allowed_groups` fields to `BaseFile` model — files can now be marked public or restricted to specific users/groups.
- **Added**: `_check_access()` permission logic in download/preview views — enforces access control before serving files.
- **Added**: `HTMLFile` model with inline preview support.
- **Improved**: Admin UI — public/private badge column, conditional Access Control fieldset for private files.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.

See [CHANGELOG.md](CHANGELOG.md) for the full version history.

### Latest: v0.3.4.12 (2026-06-27)
**Cleanup: Remove .DS_Store from tracking, feedback list in admin, remove md2html-tailwind4 uv source**
- **Removed**: 7 `.DS_Store` files removed from git tracking — added `*/.DS_Store` to `.gitignore`.
- **Added**: `FeedbackBaseAdmin.render_change_form()` loads and passes `feedback_list` context for displaying feedback entries per model instance in admin change form.
- **Removed**: `[tool.uv.sources]` block for `md2html-tailwind4` from `pyproject.toml`.
- **Updated**: Tailwind CSS regenerated with v4.1.16.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.

See [CHANGELOG.md](CHANGELOG.md) for the full version history.

### Latest: v0.3.4.10 (2026-06-12)
**Security patch: Upgrade Django to 6.0.6+ (CVE-2026-8404, CVE-2026-48587, CVE-2026-6873)**
- **Fixed**: Upgraded `django` lower bound from `>=6.0.6` to `>=6.0.6,<7.0.0` — patches 5 security vulnerabilities: CVE-2026-8404 (CVSS 5.3), CVE-2026-48587 (CVSS 5.3), CVE-2026-6873 (CVSS 4.3), CVE-2026-7666 (CVSS 2.3), CVE-2026-35193 (CVSS 2.3).
- **Compatibility**: No breaking changes; safe for all v0.3.x users. Django 6.0.x only — pinned upper bound `<7.0.0`.

See [CHANGELOG.md](CHANGELOG.md) for the full version history.

### Latest: v0.3.4.8 (2026-05-24)
**Feature: Badge callback caching layer for dashboard performance optimization**
- **Added**: Django cache-backed badge callbacks for dashboard model badges with 60s TTL to reduce database queries.
- **Added**: Per-user cached notification badge with 60s TTL and unauthenticated user guard.
- **Improved**: Replaced `timezone.now()` with `timezone.localtime()` across all badge queries.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. Requires Django cache backend configured.

See [CHANGELOG.md](CHANGELOG.md) for the full version history.

### Latest: v0.3.4.6.2 (2026-05-14)
**Improvement: Configurable rate-limit exempt paths and user activity exclude paths**
- **Improved**: `RateLimitMiddleware` now reads `RATE_LIMIT_EXEMPT_PATHS` from Django settings — comma-separated list of additional path prefixes to exclude from rate limiting.
- **Improved**: `UserActivityMiddleware` now reads `USER_ACTIVITY_EXCLUDE_PATHS` from Django settings — semicolon-separated list of `path,condition` pairs for excluding paths from activity tracking and rate limiting.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. New settings are optional.

See [CHANGELOG.md](CHANGELOG.md) for the full version history.

### Latest: v0.3.3.4 (2026-04-30)
**Patch release: Remove synchronization module, add language switcher template, update Vietnamese i18n**
- **Removed**: `synchronization/` module — cleaned up unused sync models, admin, views, tests, and migrations
- **Added**: Language switcher template for Unfold admin (`language_switch.html`) with multi-language support via `show_languages` context variable
- **Improved**: Vietnamese translations updated — removed stale synchronization references, added new entries for user profile and HTML editor
- **Compatibility**: No breaking changes; safe for all v0.3.3.x users
- **Validation**: Build, migrations (no changes), and manual admin UI/UX validation performed
- **Upgrade Guidance**: No manual migration required; upgrade recommended for all users on v0.3.3.x
- **Rollback**: Safe to revert to v0.3.3.3; no schema changes introduced

See [CHANGELOG.md](CHANGELOG.md) for the full version history.

## Table of Contents

- [Changelog](#changelog)
- [Features](#features)
- [Installation](#installation)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [Modules](#modules)
- [JSON API](#json-api)
- [Middleware & Security](#middleware--security)
- [Frontend](#frontend)
- [Environment Variables](#environment-variables)
- [Management Commands](#management-commands)
- [Building & Releasing](#building--releasing)
- [Documentation](#documentation)
- [Contact](#contact)

## Giới thiệu

Xem [docs/INTRODUCTION.md](docs/INTRODUCTION.md) để tìm hiểu chi tiết về django-whiteneuron — tại sao nên dùng, tính năng nổi bật và ai phù hợp.

## Features

| Category | Feature | Description |
|---|---|---|
| **Core** | Custom User Model | UUID-based user model with bot support, avatar, biography |
| **Core** | Soft Delete System | `BaseModel` with soft delete, restore, and audit trail (`created_by`, `updated_by`) |
| **Core** | Auto Notifications | Real-time WebSocket notifications on CRUD operations via `BaseModel.save()` |
| **Dashboard** | Admin Dashboard | Custom dashboard callback with badge system, cache-backed for performance |
| **Security** | Rate Limiting | IP-based and user-based rate limiting with Redis backend (429 responses) |
| **Security** | IP Blacklist | Static (`.env` CIDR) + dynamic (admin-managed, Redis TTL) blocking |
| **Security** | UA Blacklist | User-Agent substring/regex matching via admin panel or `.env` |
| **Tracking** | Activity Logs | `UserActivity`, `AnonymousActivity`, `VisitProfile` — full request audit trail |
| **Files** | File Management | Excel/PDF upload with SHA-256 integrity verification |
| **Feedback** | Feedback System | Per-model feedback collection, viewable in admin change forms |
| **Admin** | Grid View | Card-based user listing with avatar, badges, and role indicators |
| **Admin** | Import/Export | `django-import-export` integration for data portability |
| **Admin** | Simple History | `django-simple-history` tracking on all models |
| **Admin** | Guardian Integration | Object-level permissions via `django-guardian` |
| **Editor** | CKEditor 5 | Rich text editing with Tailwind-styled output |
| **Email** | Login Notifications | Auto-generate password + send login email on user creation |

## Installation

### From PyPI (recommended)

```bash
pip install django-whiteneuron
```

Or with [uv](https://github.com/astral-sh/uv):

```bash
uv add django-whiteneuron
```

### Specific version from PyPI

```bash
uv add "django-whiteneuron==0.3.4.12"
```

### From GitHub tag

```bash
uv add "git+https://github.com/White-Neuron/django-whiteneuron.git@v0.3.4.12"
```

### From local source

```bash
uv pip install -e .
```

## Quick Start

```bash
# 1. Add to INSTALLED_APPS (top of list)
# settings.py
INSTALLED_APPS = [
    "whiteneuron",
    "whiteneuron.base",
    "whiteneuron.feedbacks",
    "whiteneuron.file_management",
    "whiteneuron.contrib",
    "whiteneuron.dashboard",
    # ... your other apps
]

# 2. Set custom user model
AUTH_USER_MODEL = "base.User"

# 3. Add middleware (order matters)
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whiteneuron.base.middleware.RateLimitMiddleware",   # ← immediately after SecurityMiddleware
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "whiteneuron.base.middleware.ReadonlyExceptionHandlerMiddleware",
    "whiteneuron.base.middleware.UserActivityMiddleware",  # ← after AuthenticationMiddleware
    "whiteneuron.base.middleware.ThreadLocalMiddleware",
]

# 4. Run migrations
python manage.py migrate

# 5. Create superuser and start
python manage.py createsuperuser
python manage.py runserver
```

Access the admin at: `http://127.0.0.1:8000/admin/`

## Configuration

### UNFOLD Settings Example

```python
from django.templatetags.static import static
from django.utils.translation import gettext_lazy as _

UNFOLD = {
    "SITE_HEADER": _("White Neuron"),
    "SITE_TITLE": _("White Neuron Admin"),
    "SITE_SUBHEADER": _("Admin panel"),
    "SITE_ICON": {
        "light": lambda request: static("base/images/logo/WhiteNeuron-128.png"),
        "dark": lambda request: static("base/images/logo/WhiteNeuron-128.png"),
    },
    "SITE_FAVICONS": [
        {
            "rel": "icon",
            "sizes": "32x32",
            "type": "image/png",
            "href": lambda request: static("base/images/logo/WhiteNeuron-32.png"),
        },
    ],
    "SHOW_HISTORY": False,
    "SHOW_LANGUAGES": True,
    "SHOW_VIEW_ON_SITE": True,
    "SHOW_BACK_BUTTON": True,
    "DASHBOARD_CALLBACK": "whiteneuron.dashboard.views.dashboard_callback",
    "LOGIN": {
        "image": lambda request: static("base/images/login-bg.jpg"),
    },
    "STYLES": [
        lambda request: static("base/css/styles.css"),
        lambda request: static("base/css/btn-styles.css"),
        lambda request: static("base/css/loading.css"),
    ],
    "SCRIPTS": [
        lambda request: static("base/js/loading.js"),
        lambda request: static("base/js/whiteneuron.js"),
    ],
    "BORDER_RADIUS": "6px",
}
```

### Server monitoring dashboard

`whiteneuron.monitoring` adds a Grafana-style dashboard at **System → Server monitoring**
(superusers, or staff with the `view_metricsample` permission):

- **Overview**: uptime, CPU, memory, disk, load, throughput, 5xx error rate and p95 latency,
  with sparklines and green / orange / red thresholds.
- **System**: CPU / memory / disk gauges, per-core heatmap, CPU, load, memory, disk I/O,
  network and disk space time series.
- **Application** (from the request logs `UserActivityMiddleware` already writes): requests
  per minute by outcome, p50 / p95 / p99 latency, status-code breakdown, Apdex score, and the
  slowest endpoints (IDs are grouped, e.g. `/user/:id/change/`).
- **Process & dependencies**: database and cache round-trip time, app memory and threads.
- Time range 5m–7d, auto-refresh (off–5m), host selector, shared crosshair across charts,
  shareable URLs (`?range=6h&refresh=30s&host=web-1`), follows the selected admin theme.

Add `"whiteneuron.monitoring"` to `INSTALLED_APPS`, run `migrate`, then collect samples on
each host (the dashboard also stores a sample while it is open, at most once per interval):

```bash
python manage.py monitoring_collector              # long-running, e.g. a systemd service
python manage.py monitoring_collector --once       # single sample (cron)
```

or schedule the Celery task `whiteneuron.monitoring.tasks.collect_metrics` with celery beat.

```python
WN_MONITORING = {
    "INTERVAL": 15,          # seconds between samples
    "RETENTION_DAYS": 7,     # older samples are pruned automatically
    "DISK_PATH": "/",        # filesystem shown in the disk panels
    # "HOST": "web-1",       # defaults to the machine hostname
}
```

### Admin themes (daisyUI)

All 35 daisyUI themes are compiled into `base/css/styles.css` and selectable from the user menu (**Themes**). The selected theme also re-colors Unfold (primary/base palettes), and its light/dark scheme drives Unfold's dark mode. The choice is stored per browser.

```python
# Optional: limit the themes offered in the picker (Light/Dark/System are always available)
WN_ADMIN_THEMES = ["corporate", "nord", "dracula", "forest"]  # [] hides the picker
```

To ship a smaller CSS bundle, compile only some themes: `WN_THEMES="nord,dracula" bash scripts/tailwind.sh`.

## Modules

| Module | Description | Key Models |
|---|---|---|
| `whiteneuron.base` | Core models, admin, middleware, utilities | `User`, `BaseModel`, `Image`, `Mail`, `App`, `IPBlacklist`, `UABlacklist` |
| `whiteneuron.dashboard` | Dashboard callback and badge system | — |
| `whiteneuron.notification` | WebSocket real-time notifications, notification & announcement API | `Notification`, `NotificationConfig`, `AnnouncementReceipt` |
| `whiteneuron.file_management` | File upload with integrity verification | `ExcelFile`, `PDFFile` |
| `whiteneuron.feedbacks` | Per-model feedback collection | — |

## JSON API

Small JSON endpoints to check a deployment quickly and to read the logged-in user's notifications and release notes from a frontend or mobile app. Mount them once in the project `urls.py` (they are not part of `whiteneuron.base.urls`, which projects often mount under `/admin/`):

```python
path("api/v1/", include("whiteneuron.api_urls")),
```

Each group can also be mounted on its own: `whiteneuron.base.system_urls`, `whiteneuron.notification.api_urls`, `whiteneuron.notification.announcement_urls`.

### System

| Endpoint | Access | Response |
|---|---|---|
| `GET /api/system/version/` | public | `name`, `version`, `release_date` (`NAME`, `VERSION`, `RELEASE_DATE`); `build` (`BUILD_ID` cut to 12 chars) only for superusers / `SYSTEM_API_TOKEN` |
| `GET /api/system/health/` | public | liveness, `{"status": "ok"}`; touches neither the database nor the cache |
| `GET /api/system/ready/` | public | readiness: `database`, `cache` (and optionally `celery`) checks with latency; `200`, or `503` when one fails. Public calls reuse the process's last results for 2 seconds; error messages and fresh results only for superusers / token |
| `GET /api/system/info/` | superuser or `SYSTEM_API_TOKEN` | package version, Python / Django / Unfold versions, database engine, debug, time zone, uptime, pending migrations, checks |

Like the About page, nothing exposes host names, OS, IP addresses, paths or connection settings, and package / runtime versions are not public. `health/` and `ready/` skip the IP rate limit (the IP / user agent blacklist still applies), and the probes, `version/` and `notifications/unread-count/` are not written to User Activity (`info/`, a privileged call, is). Readiness errors give the exception class only; the details are in the log. Both follow the URL names, so they hold wherever the URLs are mounted.

```bash
curl https://example.com/api/v1/system/ready/
curl -H "Authorization: Bearer $SYSTEM_API_TOKEN" https://example.com/api/v1/system/info/
```

With `DEBUG=False` the package settings set `SECURE_REDIRECT_EXEMPT = [r"^api/(v\d+/)?system/(health|ready)/$"]`, so internal probes can use plain HTTP under `api/` or `api/v1/`; change it if you mount the API under another prefix.

### Notifications (logged-in user)

| Endpoint | Description |
|---|---|
| `GET /api/notifications/` | own notifications, newest first: `?page`, `?page_size` (≤ 100), `?unread=1`, `?flag=info\|success\|warning\|error\|danger`; includes `unread_count` |
| `GET /api/notifications/unread-count/` | `{"unread_count": n}` (all unread, not only today's) — for polling; not logged in User Activity |
| `GET /api/notifications/<id>/` | detail, with `changed_data` parsed into an object |
| `POST /api/notifications/<id>/read/` · `<id>/unread/` · `read-all/` | mark as read / unread / all read; the sidebar badge cache is cleared |

`content` is HTML sanitized as in the admin, and `obj_link` is `null` unless it points to this site.

Lists are paginated: `count`, `page`, `page_size`, `num_pages`, `results`, plus `next` and `previous`, the absolute URLs of the neighbouring pages (other query parameters kept), or `null` at either end. Follow them rather than building page URLs.

### Announcement (release notes)

The same announcement as the admin header button (`ANNOUNCEMENT_CALLBACK` + `ANNOUNCEMENT_CONTENT_HTML_FILE`), plus whether the user has already seen this version, so a client shows "what's new" once per user and version, on every device.

| Endpoint | Description |
|---|---|
| `GET /api/announcement/` | `{"announcement": {"title", "version", "badge", "html", "is_seen"}}`, or `{"announcement": null}` |
| `POST /api/announcement/seen/` | record that the user has seen the current version |

```js
const { announcement } = await (await fetch("/api/announcement/")).json();
if (announcement && !announcement.is_seen) {
  showWhatsNew(announcement.html);  // your UI
  await fetch("/api/announcement/seen/", { method: "POST", headers: { "X-CSRFToken": getCookie("csrftoken") } });
}
```

Notifications and announcement need a logged-in user (`401` otherwise); a user only reaches their own notifications (`404` for others); `POST` needs the CSRF token.

### Versioning

The version is the prefix the project mounts the API under: mount it at `api/v1/` (above), and `/api/v1/…` is version 1 for as long as this package keeps it compatible. Within v1, fields may be added but none is removed or changes meaning; a breaking change would come as a separate URLconf for `api/v2/`, mounted next to v1 for a transition period. Projects that already mount it at `api/` can keep doing so (the URL names, used by the package itself, are the same), and move to `api/v1/` before their first external client. Move rather than mount both: the same URLconf mounted twice makes Django warn `urls.W005` (non-unique namespaces) and `reverse()` returns only one of the two addresses.

### Errors

Every error under the API is JSON, `{"detail": "..."}`, with the matching status:

| Status | When |
|---|---|
| `401` | not logged in |
| `403` | CSRF check failed on a `POST` by a logged-in user (`"CSRF failed: <reason>"`) |
| `404` | no such object, or a path that matches no endpoint (e.g. a non-numeric id) |
| `405` | wrong method; the body adds `"allowed": [...]` and the `Allow` header lists the same methods (`GET` endpoints also answer `HEAD`) |
| `429` | rate limited; `Retry-After` says how many seconds to wait |

A path under `system/`, `notifications/` or `announcement/` that matches no endpoint, or lacks its trailing slash, is a JSON `404` too (no redirect), so call the URLs exactly as listed. Other paths under the mount prefix are left to the project's own URLs.

## Roles declared in code

A role is a group with a fixed set of permissions, declared once in code and put back exactly as declared after every `migrate`, in every environment:

```python
# settings.py
from whiteneuron.base.roles import Role

WN_ROLES = [
    Role(key="editor", name=_("Editor"), summary=_("Writes and edits; cannot approve."),
         permissions=("blog.add_post", "blog.change_post", "blog.view_*")),
    Role(key="reader", name=_("Reader"), permissions=("*.view_*",), exclude=("auth.permission",)),
]
```

- Patterns are `app_label.codename` with `*` / `?` on either side (`blog.view_*`, `*.view_*`, `*`); without a dot they match the codename in any app. `exclude` takes models (`user` or `base.user`).
- The group is named by `group_name` (default: `key`), so it does not change with the language.
- Only declared roles' groups are touched; groups made by hand are left alone. Without `WN_ROLES` nothing happens after `migrate`.
- A role's group is set to **exactly** its declaration: permissions ticked by hand on it are removed at the next `migrate`, including the first time `WN_ROLES` names a group that already exists. A role taken out of `WN_ROLES` keeps its group and permissions; delete the group yourself if it is no longer used.
- A pattern that matches no permission (a typo) is logged as a warning.
- `manage.py init_groupuser` creates the package's five default groups through the same mechanism (same names and rules as before) and can be run again at any time to undo drift.

## Background job heartbeats

Jobs nobody watches (a scheduler, a Celery worker, a backup command, a bot) report in at the end of each round, and the operator sees which one has stopped and what that means:

```python
from whiteneuron.monitoring import beat

beat("backup", info="42 files")   # one upsert; never raises, so it cannot break the job
```

```python
# settings.py - only the jobs listed here are recorded and shown
WN_HEARTBEATS = {
    "backup": {"label": _("Daily backup"), "max_age": 26 * 3600,
               "consequence": _("No new backup since then."), "critical": True},
    "celery": {"label": _("Background tasks"), "max_age": 300,
               "consequence": _("E-mails and exports are not sent.")},
    "night_sync": {"label": _("Night sync"), "max_age": 86400, "enabled": False},
}
```

- **Server monitoring** gets a *Background jobs* block: running, late, not run yet (a fresh install is not an alarm, until `max_age` has passed since the web process started), or turned off, with the last run and, when there is a problem, the project's own "consequence" sentence.
- A late `critical` job shows a banner at the top of the admin home, to users who may view monitoring.
- `api/…/system/ready/` lists `late_jobs` for privileged callers (superuser or `SYSTEM_API_TOKEN`); a late job does not fail the probe.
- The core reports `"monitoring_collector"` (collector task and command) and, if you schedule `whiteneuron.monitoring.tasks.worker_heartbeat` with celery beat, `"celery"`.

Without `WN_HEARTBEATS` nothing is written or shown.

## Middleware & Security

### Rate Limiting

```python
RATE_LIMIT_REQUESTS = 300  # max requests per window (by IP)
RATE_LIMIT_WINDOW     = 60  # in seconds
USER_RATE_LIMIT_REQUESTS = 600  # by authenticated user
RATE_LIMIT_EXEMPT_STAFF = True  # logged-in staff over the IP limit are let through
USER_RATE_LIMIT_WINDOW   = 60
```

- `RATE_LIMIT_EXEMPT_STAFF`: a whole office behind one NAT address shares the IP limit. Signed-in staff over it are let through and stay under the per-user limit, which covers every URL except the health/ready probes (the untracked URLs of `WN_UNTRACKED_URL_NAMES` are only kept out of the activity log). Guest accounts are never exempt. With `False`, open pages that poll (the monitoring dashboard, the unread badge) count toward the IP limit like any request.

When limit exceeded:
- API (`/api/` or `Accept: application/json`) → JSON `{"detail": "Too many requests."}` (429)
- Browser → renders `429.html` with `Retry-After` header

### IP Blacklist

**Static** — `.env` (CIDR ranges, loaded at startup):
```env
IP_BLACKLIST=185.220.101.5,194.165.16.0/22,2001:db8::/32
```

**Dynamic** — Admin panel + Redis (real-time):
- Permanent block: leave `blocked_until` empty
- Temporary block: set `blocked_until` → Redis TTL auto-expires

### UA Blacklist

Static via `.env`:
```env
UA_BLACKLIST=GPTBot,ClaudeBot,https://openai.com
```

Dynamic via admin — supports regex patterns with real-time cache rebuild.

## Frontend (Tailwind 4 + daisyUI 5)

```bash
npm install -D @tailwindcss/cli@next daisyui@latest
bash scripts/tailwind.sh
```

Or directly:
```bash
npx @tailwindcss/cli -i styles.css -o whiteneuron/static/base/css/styles.css --minify
```

## Environment Variables

Copy `env.example` to `.env` and configure. Key variables:

| Variable | Description | Default |
|---|---|---|
| `SECRET_KEY` | Django secret key | — |
| `DEBUG` | Debug mode | `True` |
| `DATABASE` | Database type (`sqlite`/`postgres`) | `sqlite` |
| `REDIS` / `CACHE_REDIS_LOCATION` | Redis connection | `redis://127.0.0.1:6379` |
| `CELERY_BROKER_URL` | Celery broker URL | `redis://localhost:6379/0` |
| `RATE_LIMIT_REQUESTS` | IP rate limit count | `300` |
| `IP_BLACKLIST` | Static IP blocks (CIDR) | — |
| `UA_BLACKLIST` | Static UA blocks | — |
| `SYSTEM_API_TOKEN` | Token for `/api/system/info/`, the build id in `version/` and readiness error classes | — |
| `SYSTEM_API_READY_CHECKS` | Readiness checks (`database`, `cache`, `celery`) | `database,cache` |

See `env.example` for the full list.

## Management Commands

| Command | Description |
|---|---|
| `init_admin` | Create initial admin user |
| `init_guest` | Create guest user account |
| `init_groupuser` | Initialize group users |
| `cleanup_old_activities` | Remove old activity records |
| `cleanup_audit_events` | Remove change history older than `--days` |
| `update_visit_profiles` | Update visit profile data |

## Building & Releasing

```bash
bash scripts/build.sh
```

This builds Tailwind CSS assets, runs the checks and tests of CI and creates the Python package via
`uv build`. It never commits, tags or pushes.

To release a version, follow [docs/RELEASING.md](docs/RELEASING.md). Publishing a **GitHub Release** (tag
`v<version>`, equal to `version` in `pyproject.toml`) runs two workflows: `python-publish.yml` checks the
tag (version, merged into `main2.0`), runs CI on it and uploads the package to PyPI, and `docker-base.yml` builds and pushes the Docker
base images.

### Docker base images

`anhneuron/django-whiteneuron-alpine:v<version>` and `anhneuron/django-whiteneuron-debian:v<version>`
contain Python 3.13 with this package installed. Its dependencies are pinned from `uv.lock`, the
same set CI tests. The images run as `appuser` (uid 100, gid 101, home `/app`). Projects build
`FROM` them, for example WN-Sense's web (Alpine) and core (Debian) images.

Every build goes through `docker/build-base.sh`:
- The source is a `git archive` of the chosen ref, never local files.
- Dependencies come from that ref's `uv.lock` (`uv export`).
- The Dockerfiles come from the current checkout, so older tags can be built too.
- Pushing is only allowed for the release tag `v<version>`, which must match `pyproject.toml`.
  A published tag is never rebuilt from other code.
- Each image fails to build if the installed version differs from its tag.

**CI/CD**: `.github/workflows/docker-base.yml` builds and pushes both images when a GitHub
Release is published.
- Required repository secrets: `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` (a Docker Hub access
  token with write access).
- Optional repository variable: `DOCKERHUB_NAMESPACE` (default `anhneuron`).
- *Actions → Docker base images → Run workflow* builds any ref. Pushing from there also needs a
  release tag.
- Pull requests that touch `docker/`, `pyproject.toml` or `uv.lock` only build the images.

**By hand** (needs git, uv and docker buildx):

```bash
bash docker/build-base.sh                     # HEAD, load into local docker
GIT_REF=v0.3.8.0 bash docker/build-base.sh    # a tag / branch / commit
GIT_REF=v0.4.1.0 bash docker/push-base.sh     # push a release, with provenance and SBOM
VARIANTS=alpine IMAGE_NAMESPACE=myorg WN_PYTHON_VERSION=3.13 bash docker/build-base.sh
```

## Error Pages

Templates in `whiteneuron/templates/` are used automatically when `DEBUG=False`:

| Template | Error |
|---|---|
| `400.html` | Bad Request |
| `403.html` | Forbidden |
| `404.html` | Not Found |
| `429.html` | Too Many Requests |
| `500.html` | Server Error |

## Documentation

- **Giới thiệu**: Xem [docs/INTRODUCTION.md](docs/INTRODUCTION.md) — tài liệu giới thiệu dự án, tính năng nổi bật và ai nên dùng.
- **Hướng dẫn chi tiết**: Xem [docs/GUIDE.md](docs/GUIDE.md) cho tài liệu module, model, middleware và cấu hình đầy đủ.
- **Changelog**: See [CHANGELOG.md](CHANGELOG.md) for full version history.
- **CKEditor 5 Customization**: See [docs/CKEDITOR5_CUSTOMIZATION.md](docs/CKEDITOR5_CUSTOMIZATION.md).

## Contact

- Email: [anhnt@whiteneuron.com](mailto:anhnt@whiteneuron.com)
- Website: [https://whiteneuron.ai](https://whiteneuron.ai)
- GitHub: [https://github.com/White-Neuron/django-whiteneuron](https://github.com/White-Neuron/django-whiteneuron)

## License

MIT License.
