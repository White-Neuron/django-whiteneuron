# Changelog

### v0.5.0.0 (2026-12-21) — latest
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
- Locked `django` updated from 6.0.9 to 6.0.11 (11 published vulnerabilities, critical ones among them; #119). The Docker base images `v0.5.0.0` install from `uv.lock`, so they ship 6.0.11; projects installing with pip resolve `django>=6.0.9,<7.0.0` themselves and should make sure they get 6.0.11 or later.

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

### v0.3.8.0 (2026-09-25)
**Bugfixes: Django 6 format_html crash in Image previews, app mosaic thumbnail URLs, SHOW_FILE_MANAGEMENT sidebar flag**
- **Fixed**: `Image.imgThumbnail()` and `Image.imgPreview()` admin methods — replaced f-string interpolation inside `format_html()` with the proper template + args pattern; resolves the rendering crash on Django 6 and ensures interpolated values are HTML-escaped.
- **Fixed**: App changelist mosaic thumbnails (`templates/admin/base/app_change_list.html`) — relative `thumbnail_url` paths are now wrapped in `{% static %}` while absolute/protocol-relative URLs pass through unchanged, fixing broken thumbnail images.
- **Fixed**: `SHOW_FILE_MANAGEMENT=False` is no longer silently ignored — the Unfold sidebar is built conditionally at definition time instead of post-processing by title match (which failed because titles are gettext-lazy proxies); when disabled, File Management items merge into the System section before Notifications config.
- **Validation**: Tailwind build successful, `makemigrations` reports no changes, `uv build` produced wheel + sdist.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. Django 6.0.x only — pinned upper bound `<7.0.0`.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` to apply fixes.
- **Rollback**: Safe to revert to v0.3.7.0; no schema changes introduced.

### v0.3.7.0 (2026-08-23)
**Security: Patch 6 CVEs across django, cryptography, sqlparse, setuptools**
- **Fixed**: Upgraded `django` lower bound from `>=6.0.8` to patch CVE-2026-15830 (GeoDjango DoS, CVSS unspecified).
- **Fixed**: Upgraded `pyopenssl` from `>=26.2.0` to `>=26.4.0` — resolves CVE-2026-69247 (Bleichenbacher oracle attack via cryptography ≤50.0.0, patched in 50.0.0).
- **Fixed**: Added `sqlparse >=0.6.0` as transitive dependency fix — patches CVE-2026-71491, CVE-2026-54284, CVE-2026-59893 (DoS vulnerabilities).
- **Fixed**: Added `setuptools >=75.1.0` to `[build-system]` requires — patches CVE-2025-47273.
- **Cleaned up**: Removed direct `cryptography` dependency from `pyproject.toml` — not used directly in code, only needed as transitive dependency via pyopenssl.
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. Django 6.0.x only — pinned upper bound `<7.0.0`.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` to apply security patches.
- **Rollback**: Safe to revert to v0.3.6.0; no schema changes introduced.

### v0.3.6.0 (2026-08-13)
**Bugfix: UUID regeneration in duplicate_objects to avoid unique constraint violation**
- **Fixed**: `ModelAdmin.duplicate_objects()` — regenerated UUID field on duplicated objects via `uuid4()` before setting `pk=None` — prevents `IntegrityError` when the User model's unique `uuid` constraint is violated during object duplication.
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` to apply changes.
- **Rollback**: Safe to revert to v0.3.5.3; no schema changes introduced.

### v0.3.5.3 (2026-08-02)
**Security: Upgrade Django to 6.0.7+ (CVE-2026-53877, CVE-2026-48588, CVE-2026-53878)**
- **Fixed**: Upgraded `django` lower bound from `>=6.0.6` to `>=6.0.7,<7.0.0` — patches 3 security vulnerabilities: CVE-2026-53877 (CVSS 6.3 Medium), CVE-2026-48588 (CVSS 5.3 Medium), CVE-2026-53878 (CVSS 5.3 Medium).
- **Validation**: Build successful, no migrations required.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. Django 6.0.x only — pinned upper bound `<7.0.0`.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` to apply security patches.
- **Rollback**: Safe to revert to v0.3.5.2; no schema changes introduced.

### v0.3.5.2 (2026-07-31)
**Improvement: EMAIL_ALIAS_USER support, email signature redesign, user creation hardening**
- **Added**: `EMAIL_ALIAS_USER` setting in `.env` and `settings.py` — allows configuring an alias name for the email sender displayed to end users.
- **Improved**: Email signature template (`templates/admin/signature.html`) completely rewritten — removed 230+ lines of inline CSS, simplified structure using DaisyUI utility classes.
- **Added**: New PNG logo file (`static/base/images/logo/LOGO.jpg` → `LOGO.jpg` in PNG format) for email signatures with rounded corners styling.
- **Fixed**: `UserCreationForm.save_model()` — duplicate email validation added; password set after `super().save_model()` to prevent race condition; email sending wrapped in try/except for graceful degradation.
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.

### v0.3.5.1 (2026-07-28)
**Fix: Sandbox email preview in iframe, remove debug print and duplicate import**
- **Fixed**: `MailAdmin.preview_email` now renders email content inside a sandboxed `<iframe>` using base64-encoded data URI instead of inline HTML — prevents CSS conflicts between email content styles and Django admin theme.
- **Fixed**: Removed duplicate `static` import from `django.templatetags.static`.
- **Fixed**: Removed debug `print(fieldsets)` statement from `UserProfileAdmin.get_fieldsets()`.
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.

### v0.3.5 (2026-07-15) — latest
**Feature: Public/private file access control and HTML file support**
- **Added**: `is_public`, `allowed_users`, `allowed_groups` fields to `BaseFile` model — files can now be marked public or restricted to specific users/groups.
- **Added**: `_check_access()` permission logic in download/preview views — enforces access control before serving files; redirects unauthenticated users to login, returns 403 for unauthorized access.
- **Added**: `preview_file` view for inline HTML file preview in browser after permission check.
- **Added**: `HTMLFile` model with migration — new file type support alongside Excel and PDF.
- **Improved**: Admin UI — public/private badge column (`is_public_badge`) on all file changelists; conditional Access Control fieldset shown only for private files.
- **Improved**: UNFOLD admin sidebar — File Management section reordered to bottom, HTML Files link added with `code` icon and badge callback.
- **Migration**: 3 new migrations — `0006` (is_public on Excel/PDF), `0007` (HTMLFile model), `0008` (allowed_users/allowed_groups M2M fields).
- **Validation**: Build successful (Tailwind + migrations), no unexpected schema noise.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. New fields default to public (`is_public=True`) and empty user/group lists.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` then `python manage.py migrate` to apply schema changes.
- **Rollback**: Safe to revert to v0.3.4.14; run `python manage.py migrate` to rollback migrations if needed.

### v0.3.4.14 (2026-07-07) — latest
**Localization: Update Vietnamese translations, fix makemessages.sh Python path for 3.13**
- **Updated**: `scripts/makemessages.sh` — changed symlink target from Python 3.11 to Python 3.13 site-packages path — ensures correct locale extraction with modern Python runtime.
- **Updated**: Vietnamese translations refreshed via `makemessages -l vi` — new entries added for current codebase strings.
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` to apply changes.
- **Rollback**: Safe to revert to v0.3.4.13; no schema changes introduced.

### v0.3.4.13 (2026-07-04)
**Dependency: Migrate md2html-tailwind4 from git to PyPI registry**
- **Updated**: `md2html-tailwind4` dependency changed from git-based `==1.5.1` (`https://github.com/White-Neuron/md2html-tailwind4?rev=v1.5.1`) to PyPI registry `>=1.5.2` — resolves via standard package index with verified hashes.
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` to apply changes.
- **Rollback**: Safe to revert to v0.3.4.12; no schema changes introduced.

### v0.3.4.12.1 (2026-07-01)
**Bugfix: UserAdmin grid view field exclusions and list_display ordering**
- **Fixed**: `UserAdmin.grid_exclude_fields_list_display` — added `is_bot`, `is_active`, `is_staff`, `is_superuser`, `date_joined` to grid view exclusion list, preventing unnecessary fields from appearing in card layout.
- **Fixed**: `UserAdmin.list_display` — reordered fields and removed `display_created`, `display_staff`, `display_superuser`, `uuid`; added `is_bot`, `is_staff`, `is_superuser`, `date_joined` for cleaner admin listing.
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` to apply changes.
- **Rollback**: Safe to revert to v0.3.4.12; no schema changes introduced.

### v0.3.4.12 (2026-06-27) — latest
**Cleanup: Remove .DS_Store from tracking, feedback list in admin, remove md2html-tailwind4 uv source**
- **Removed**: 7 `.DS_Store` files removed from git tracking across the repository — added `*/.DS_Store` to `.gitignore` for future prevention.
- **Added**: `FeedbackBaseAdmin.render_change_form()` now loads and passes `feedback_list` context variable — displays all feedback entries for the current model instance in the admin change form via `change_form_outer_after_template`.
- **Removed**: `[tool.uv.sources]` block for `md2html-tailwind4` from `pyproject.toml` — no longer needed (dependency resolved via PyPI).
- **Updated**: Tailwind CSS regenerated with v4.1.16.
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` to apply changes.
- **Rollback**: Safe to revert to v0.3.4.11; no schema changes introduced.

### v0.3.4.11 (2026-06-18) — latest
**Security: Upgrade cryptography ≥48.0.1, pyopenssl ≥26.2.0**
- **Updated**: `cryptography` minimum version bumped from `>=46.0.7` to `>=48.0.1` — resolves CVE with CVSS 7.5 (affects versions >=0.5.0,<48.0.1). Resolved to cryptography==49.0.0 by uv lock.
- **Updated**: `pyopenssl` pinned version changed from `==26.0.0` to `>=26.2.0` — required for compatibility with cryptography ≥48.0.1 (pyopenssl 26.3.0 resolved).
- **Validation**: Build successful (Tailwind + migrations), no schema changes. All 92 packages scanned via OSV.dev API — zero known CVEs remaining.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. pyopenssl constraint relaxed from exact pin to minimum version.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` to apply security patches.
- **Rollback**: Safe to revert to v0.3.4.10; no schema changes introduced.

### v0.3.4.10 (2026-06-12) — latest
**Security patch: Upgrade Django to 6.0.6+ (CVE-2026-8404, CVE-2026-48587, CVE-2026-6873)**
- **Fixed**: Upgraded `django` lower bound from `>=6.0.6` to `>=6.0.6,<7.0.0` — patches 5 security vulnerabilities: CVE-2026-8404 (CVSS 5.3 Medium), CVE-2026-48587 (CVSS 5.3 Medium), CVE-2026-6873 (CVSS 4.3 Medium), CVE-2026-7666 (CVSS 2.3 Low), CVE-2026-35193 (CVSS 2.3 Low).
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. Django 6.0.x only — pinned upper bound `<7.0.0` to prevent unexpected major upgrades.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` to apply security patches.
- **Rollback**: Safe to revert to v0.3.4.9; no schema changes introduced.

### v0.3.4.9 (2026-05-27)
**Bugfix: `startswith` typo in UserActivityMiddleware broke path exclusion**
- **Fixed**: Typo `'startwith'` → `'startswith'` in two places within `UserActivityMiddleware` (`__init__` validation at line 268, `do_not_track` check at line 283) — restores proper `/health/`, `/ws/` and custom `USER_ACTIVITY_EXCLUDE_PATHS` path exclusion from activity tracking and rate limiting.
- **Fixed**: Documentation updated to use correct condition name `startswith` instead of typo `startwith`.
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` to apply changes.
- **Rollback**: Safe to revert to v0.3.4.8; no schema changes introduced.

### v0.3.4.8 (2026-05-24)
**Feature: Badge callback caching layer for dashboard performance optimization**
- **Added**: Django cache-backed badge callbacks for dashboard model badges (User, UserActivity, AnonymousActivity, VisitProfile) with 60s TTL to reduce database queries.
- **Added**: Per-user cached notification badge with 60s TTL and unauthenticated user guard returning 0.
- **Improved**: Replaced `timezone.now()` with `timezone.localtime()` across all badge queries for accurate timezone-aware counting.
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. Requires Django cache backend configured (default or Redis recommended).
- **Upgrade Guidance**: Ensure your cache backend is properly configured before upgrading. Run `pip install --upgrade django-whiteneuron` to apply changes.
- **Rollback**: Safe to revert to v0.3.4.7; no schema changes introduced.

### v0.3.4.7 (2026-05-20)
**Improvement: Markdown editor modal theming fix and Python 3.13 requirement**
- **Improved**: `requires-python` raised from `>=3.12` to `>=3.13` — aligns with modern Python support requirements.
- **Fixed**: Markdown editor preview modal now uses explicit DaisyUI semantic tokens (`bg-base-100`, `text-base-content`) for reliable theme-aware rendering in both light and dark modes.
- **Improved**: Modal backdrop overlay updated with explicit opacity classes (`bg-black/50` / `dark:bg-black/70`) for consistent appearance across contexts.
- **Fixed**: Removed unused import `UnfoldAdminCheckboxSelectMultiple` from `whiteneuron/base/admin.py`.
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users on Python 3.13+. Note: Python 3.12 is no longer supported starting from this version.
- **Upgrade Guidance**: Ensure your environment uses Python 3.13 or later before upgrading. Run `pip install --upgrade django-whiteneuron` to apply changes.
- **Rollback**: Safe to revert to v0.3.4.6.3; downgrade requires Python 3.12 compatibility.

### v0.3.4.6.3 (2026-05-14)
**Bugfix: HTML typo `action_buttoms` → `action_buttons` in grid view templates**
- **Fixed**: CSS class and JS selector `action_buttoms` corrected to `action_buttons` across 2 template files (`change_list.html`, `grid_view_results.html`) — restores proper hover-reveal action buttons on grid view object cards.
- **Validation**: Build successful (Tailwind + migrations), no schema changes.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.
- **Upgrade Guidance**: Run `pip install --upgrade django-whiteneuron` to apply changes.
- **Rollback**: Safe to revert to v0.3.4.6.2; no schema changes introduced.

### v0.3.4.6.2 (2026-05-14)
**Improvement: Configurable rate-limit exempt paths and user activity exclude paths**
- **Improved**: `RateLimitMiddleware` now reads `RATE_LIMIT_EXEMPT_PATHS` from Django settings — comma-separated list of additional path prefixes to exclude from rate limiting, loaded dynamically at middleware initialization.
- **Improved**: `UserActivityMiddleware` now reads `USER_ACTIVITY_EXCLUDE_PATHS` from Django settings — semicolon-separated list of `path,condition` pairs (conditions: `startwith`, `contains`, `exact`) for excluding paths from activity tracking and rate limiting, parsed at initialization.
- **Validation**: Build successful (Tailwind + migrations), smoke test passed.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. New settings are optional — existing deployments work without any configuration changes.
- **Upgrade Guidance**: Set `RATE_LIMIT_EXEMPT_PATHS` and/or `USER_ACTIVITY_EXCLUDE_PATHS` in Django settings to customize path exclusions. Run `pip install --upgrade django-whiteneuron` to apply changes.
- **Rollback**: Safe to revert to v0.3.4.6.1; no schema changes introduced.

### v0.3.4.6.1 (2026-05-11)
**Dependency: Bump django-unfold to >=0.92.0, requires Python 3.12+**
- **Updated**: `django-unfold` minimum version bumped from `>=0.89.0` to `>=0.92.0` — incorporates improvements from 0.90.0–0.92.0 including compressed fields by default, removal of unbound template blocks, inline before/after templates, and UI component enhancements.
- **Updated**: `requires-python` raised from `>=3.11` to `>=3.12` — aligns with django-unfold 0.92+ requirements and modern Python support.
- **Validation**: Build successful (Tailwind + migrations), smoke test passed.
- **Compatibility**: No breaking changes; safe for all v0.3.x users on Python 3.12+. Note: Python 3.11 is no longer supported starting from this version.
- **Upgrade Guidance**: Ensure your environment uses Python 3.12 or later before upgrading. Run `pip install --upgrade django-whiteneuron` to apply changes.
- **Rollback**: Safe to revert to v0.3.4.6; downgrade requires Python 3.11 compatibility.

### v0.3.4.6 (2026-05-11)
**Bugfixes: Dashboard crash, notification scope, middleware typo, password flow**
- **Fixed**: `dashboard/views.py` month arithmetic crash on December/January — replaced `start.replace(month=start.month+1)` with `(start + timedelta(days=32)).replace(day=1)` idiom.
- **Fixed**: `mark_as_read_all()` / `mark_as_unread_all()` now scoped to user via `cls.objects.filter(user=user).update(...)` instead of updating all notifications globally.
- **Fixed**: `UserActivityMiddleware` WebSocket exclusion typo — `'startwith'` → `'startswith'`, restoring `/ws/` path exclusion from activity logging and rate limiting.
- **Fixed**: `ModelAdmin.get_list_filter()` mutation across requests — added guard to prevent `FieldSelectionFilter` accumulation on repeated calls.
- **Fixed**: User admin password flow — refactored with `is_new` flag so `set_password()` is called after `super().save_model()` without relying on stale `obj.pk`.
- **Fixed**: `NotificationAdmin.view_obj_link()` redirect now uses `reverse()` instead of malformed string URL.
- **Improved**: Badge callback return types unified — always returns string (`f"{c}"`), removed redundant zero checks.
- **Improved**: HTML typo fix — `action_buttoms` → `action_buttons` in action buttons template (ID + CSS class).
- **Improved**: Replaced bare `except:` with `except Exception:` across 6 files (`models.py`, `modeladmin.py`, `notification/admin.py`, `filters.py`).

### v0.3.4.5 (2026-05-10)
**Bugfix: Visit tracking accuracy and dashboard badge improvement**
- **Fixed**: `UserActivityMiddleware` now only tracks visits for non-redirect responses (status codes other than 301, 302), preventing false visit counts from HTTP redirects.
- **Improved**: `visitprofile_badge_callback` now shows today's active visitors count instead of total all-time count, providing more meaningful real-time analytics in the admin sidebar.
- **Removed**: Unused `user_badge_callback` function from `utils.py`.
- **Migration**: New migration `0027` alters `method` fields on `AnonymousActivity` and `UserActivity`; file management models updated with field constraints.
- **Validation**: Build successful (Tailwind + migrations), smoke test passed.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. Minor schema change via migration — no data loss expected.
- **Upgrade Guidance**: Run `python manage.py migrate` after upgrade to apply schema changes.
- **Rollback**: Safe to revert to v0.3.4.4; run `python manage.py migrate` to rollback migrations if needed.

### v0.3.4.4 (2026-05-09)
**Security patch: Upgrade Twisted to 26.4.0rc2 (CVE CVSS 7.5)**
- **Fixed**: Upgraded `twisted` from 25.5.0 to 26.4.0rc2, resolving CVE with CVSS score 7.5 (High) affecting the transitive dependency chain via daphne→twisted.
- **Validation**: Build successful, no migrations required, smoke test passed.
- **Compatibility**: No breaking changes; safe for all v0.3.x users. Note: 26.4.0rc2 is a release candidate — stable 26.x expected soon.
- **Upgrade Guidance**: No manual migration required; upgrade recommended to address security vulnerability.
- **Rollback**: Safe to revert to v0.3.4.3; no schema changes introduced.

### v0.3.4.3 (2026-05-03)
**Improvement: Configurable meta fieldset collapse behavior in ModelAdmin**
- **Improved**: `ModelAdmin.meta_class_in_fieldsets` — added configurable attribute to control whether Meta fieldset is collapsed or always shown; previously hardcoded to `"collapse"`. Now supports `'collapse'` (default) or `'t'` (always show).
- **Validation**: Build, migrations (no changes), and manual validation performed.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.
- **Upgrade Guidance**: No manual migration required; upgrade recommended if you want to customize meta fieldset display behavior.
- **Rollback**: Safe to revert to v0.3.4.2; no schema changes introduced.

### v0.3.4.2 (2026-05-03)
**Bugfix: `duplicate_objects` action now supports models with `title` field in addition to `name`**
- **Fixed**: `ModelAdmin.duplicate_objects()` — previously only copied objects with a `name` field; now also handles objects with a `title` field (e.g. `App.title`). Objects without either field are still duplicated but without renaming.
- **Validation**: Build, migrations (no changes), and manual validation performed.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.
- **Upgrade Guidance**: No manual migration required; upgrade recommended if using `duplicate_objects` on models with `title` field.
- **Rollback**: Safe to revert to v0.3.4.1; no schema changes introduced.

### v0.3.4.1 (2026-05-02) — latest
**Security Enhancement: Improved request payload sanitization and VisitProfile management utility**
- **Improved**: `_sanitize_post()` in `UserActivityMiddleware` now detects and redacts sensitive values via pattern matching (JWT tokens, API keys, session IDs, base64/hex strings), not just field names.
- **Added**: Management command `update_visit_profiles` — updates `first_seen`/`last_seen` for VisitProfile based on timestamps from UserActivity and AnonymousActivity; supports `--dry-run`.
- **Validation**: Build, migrations (no changes), and manual validation performed.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.
- **Upgrade Guidance**: No manual migration required; upgrade recommended for improved security in activity logging.
- **Rollback**: Safe to revert to v0.3.4; no schema changes introduced.

### v0.3.4 (2026-05-01)
**Improvement: Enhanced User Activity tracking and security hardening**
- **Improved**: `UserActivityMiddleware` now captures JSON request payloads (POST/PATCH/PUT/DELETE) with full sensitive-field sanitization, resolving issues where API activity was not being logged.
- **Improved**: Added a 1MB body size limit for JSON requests in middleware to prevent DoS via large payloads.
- **Improved**: `UserActivity` and `AnonymousActivity` now support all standard HTTP methods (GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS) instead of just GET/POST.
- **Added**: `FEEDBACK_COOLDOWN_SECONDS` setting to allow configurable anti-spam cooldown for the feedback system.
- **Improved**: Admin badge callbacks (`useractivity`, `anonymousactivity`, `visitprofile`) now return `0` instead of an empty string when no activity is found, ensuring consistent UI rendering.
- **Fixed**: Feedback cooldown logic now respects the new `FEEDBACK_COOLDOWN_SECONDS` setting from Django settings.
- **Validation**: Build, migrations (no changes), and manual admin UI/UX validation performed.
- **Compatibility**: No breaking changes; safe for all v0.3.x users.
- **Upgrade Guidance**: No manual migration required; upgrade recommended for improved activity logging accuracy.
- **Rollback**: Safe to revert to v0.3.3.4; no schema changes introduced.

### v0.3.3.4 (2026-04-30) — latest
**Patch release: Remove synchronization module, add language switcher template, update Vietnamese i18n**
- **Removed**: `synchronization/` module — cleaned up unused sync models, admin, views, tests, and migrations
- **Added**: Language switcher template for Unfold admin (`language_switch.html`) with multi-language support via `show_languages` context variable
- **Improved**: Vietnamese translations updated — removed stale synchronization references, added new entries for user profile and HTML editor
- **Validation**: Build, migrations (no changes), and manual admin UI/UX validation performed
- **Compatibility**: No breaking changes; safe for all v0.3.3.x users
- **Upgrade Guidance**: No manual migration required; upgrade recommended for all users on v0.3.3.x
- **Rollback**: Safe to revert to v0.3.3.3; no schema changes introduced

### v0.3.3.3 (2026-04-30)
**Patch release: Minor bugfixes and improvements after v0.3.3 series**
- **Fixed**: Minor bugs and regressions reported after v0.3.3.1
- **Improved**: Code quality, admin UX, and file management reliability
- **Validation**: Build, migrations, and manual admin UI/UX validation performed
- **Compatibility**: No breaking changes; safe for all v0.3.3.x users
- **Upgrade Guidance**: No manual migration required; upgrade recommended for all users on v0.3.3.x
- **Rollback**: Safe to revert to v0.3.3.1 or v0.3.3; no schema changes introduced

### v0.3.3 (2026-04-29)
**Feature: Markdown Editor for Admin, File Permissions, and API Preview**
- **Added**: Markdown editor widget for Django Admin (`MarkdownEditorWidget`), with live preview modal and Tailwind-styled HTML rendering using `md2html-tailwind4`.
- **Added**: `/md-preview/` API endpoint for secure, authenticated Markdown-to-HTML preview in admin forms.
- **Added**: JavaScript and template assets for Markdown editing and preview, including modal UX and 1MB content limit.
- **Improved**: File management admin now restricts file visibility—users only see files they created; superusers see all files.
- **Changed**: `BaseFile.delete()` renamed to `hard_delete()` for clarity and safety in file removal logic.
- **Compatibility**: No breaking changes for existing data/models; new widget is opt-in via `text_field_widget = 'mdeditor'`.
- **Validation**: Full build, migrations, and manual admin UI/UX validation performed. Markdown preview tested for XSS safety and large input handling.
- **Upgrade Guidance**: No manual migration required. To enable Markdown editing, set `text_field_widget = 'mdeditor'` in your `ModelAdmin`.
- **Rollback**: Safe to revert to v0.3.2.2; no schema changes introduced

### v0.3.2.2 (2026-04-29)
**Improvement: Superuser-only soft-delete; duplicate action; expanded i18n coverage from django-unfold**
- **Fixed**: `ModelAdmin.get_actions()` — soft-delete (`delete_selected`) is now restricted to superusers only; regular staff no longer see a delete action that could silently soft-delete records they didn't expect to change.
- **Added**: `duplicate_objects` bulk action automatically injected into all `ModelAdmin` subclasses for superusers — creates a copy of selected objects with ` (Copy)` appended to `name`; requires `add` permission.
- **Fixed**: `get_actions()` logic restructured to guard all destructive/restore actions inside the `is_superuser` block, preventing accidental exposure to non-superuser staff.
- **Added**: `scripts/makemessages.sh` — now creates a temporary symlink `_unfold_src → .venv/.../unfold` and runs `makemessages --symlinks` so that translatable strings from the upstream `django-unfold` package are extracted into the project's locale.
- **Improved**: Vietnamese translation (`locale/vi/LC_MESSAGES/django.po`) expanded significantly — now covers unfold core UI strings (filters, actions, submit line, object history, import/export, guardian, simple_history, widgets) in addition to all project-specific strings.

### v0.3.2.1 (2026-04-27)
**Fix: UserActivityMiddleware now captures JSON request payloads in addition to form data**
- **Fixed**: `UserActivityMiddleware._get_request_data()` — previously only captured `request.POST` (form-encoded), missing JSON bodies sent with `Content-Type: application/json`. Now parses `request.body` as JSON when POST is empty, with full sensitive-field sanitization applied.

### v0.3.2 (2026-04-27)
**Feature: VisitProfile-based activity tracking for authenticated + anonymous users, dashboard analytics**
- **Added**: `VisitProfile` model (`whiteneuron/base/models.py`) — deduplicates visits by `(ip_address, user_agent)` combo; tracks `first_seen`, `last_seen`; unique constraint on the pair.
- **Added**: `AnonymousActivity` model — tracks anonymous visitor activity (path, method, status_code, timelapse) linked to `VisitProfile`.
- **Refactored**: `UserActivity` — removed direct `ip_address`/`user_agent` fields; replaced with FK `profile` → `VisitProfile`; data migration backfills existing records.
- **Added**: `UserActivityMiddleware` now creates `VisitProfile` for both authenticated and anonymous requests; handles race conditions via `IntegrityError` retry in `_get_or_create_visit_profile()`.
- **Improved**: `_sanitize_post()` is now recursive — sanitizes nested dicts/lists, not just top-level keys.
- **Added**: Dashboard analytics (`dashboard/views.py`) — new KPI cards for anonymous visits with success rate; 28-day chart expanded from 3 to 6 datasets (user avg/success/error + anonymous avg/success/error).
- **Fixed**: Dashboard `status_code` comparison changed from string `"400"` to int `400`.
- **Added**: Admin — `VisitProfileAdmin`, `AnonymousActivityAdmin`; `BaseActivityInline`/`UserActivityInline` for viewing activities from User detail page; `block_ip` action now handles null profiles gracefully.
- **Added**: Sidebar navigation entries in `settings.py` — "Anonymous activity" and "Visit profiles" links with badge callbacks.
- **Added**: Badge callbacks (`utils.py`) — `anonymousactivity_badge_callback`, `visitprofile_badge_callback`.
- **Added**: Management command `cleanup_old_activities.py` — deletes UserActivity, AnonymousActivity, Notification records older than N days (default 90), plus orphan VisitProfiles; supports `--dry-run`.
- **Updated**: Templates — KPI cards now show `metric_total` + optional `metric_success` subtitle in header/index; account_links.html refactored from modal dialog to dropdown menu items (~60 lines saved); search_form.html per_page select width fixed.
- **Fixed**: `Tag.__str__()` changed from `self.tag` → `self.title`.
- **Fixed**: `BaseModel.notify_superuser()` — uses `values_list('id', flat=True)` + `user_id=` to avoid loading full User queryset into memory.
- **Config**: `.gitignore` — added `.opencode`; `init_admin.py` — sets `_skip_new_user_email = True` to prevent duplicate welcome emails.

### v0.3.1.8 (2026-04-24)
**Feature: Add UUID field to User model with admin display support**
- **Added**: `whiteneuron/base/models.py` — new `uuid` field (`UUIDField`, unique, auto-generated via `uuid.uuid4`) on the custom `User` model.
- **Added**: `whiteneuron/base/admin.py` — `uuid` displayed in User changelist list_display; shown as readonly field in User change form under "Personal info" section; excluded from grid view cards.
- **Migration**: `0018_user_uuid` — safely adds uuid to existing users via data migration (nullable → backfill → unique constraint).

### v0.3.1.7 (2026-04-23)
**Fix: post_save signal sends email to new users; fix format_html compat for Django 6; uncomment uv.sources for md2html-tailwind4**
- **Added**: `whiteneuron/base/models.py` — `post_save` signal `_send_email_to_new_user` now fires for every new `User` creation path (API, management commands, shell), not only admin form. Generates a random password, sets it, and calls `send_email_login`. Users with no email address are silently skipped.
- **Added**: `whiteneuron/base/admin.py` — sets `_skip_new_user_email = True` on the instance inside `save_model` so the new signal does not send a duplicate email when the admin form already handles it.
- **Fixed**: `whiteneuron/base/admin.py` — `preview_email` in `MailAdmin` changed from `format_html(obj.content)` to `mark_safe(obj.content)`. Django 6 raises `TypeError` when `format_html` is called without positional/keyword arguments.
- **Fixed**: `pyproject.toml` — uncommented `[tool.uv.sources]` block so `md2html-tailwind4` is resolved from the GitHub git source (`v1.5.0`) rather than PyPI, which only has `<=1.2.0`. `uv.lock` updated accordingly.

### v0.3.1.6 (2026-04-20)
**Dependency: Bump md2html-tailwind4 to v1.5.0; add Tailwind @source directive for md2html_tailwind4**
- **Updated**: `pyproject.toml` — bumped `[tool.uv.sources]` rev for `md2html-tailwind4` from `v1.4.2` to `v1.5.0`.
- **Updated**: `uv.lock` — lock file refreshed; `pymdown-extensions` v10.21.2 added as new transitive dependency of `md2html-tailwind4`.
- **Updated**: `styles.css` — added `@source` directive pointing to the installed `md2html_tailwind4` package so Tailwind CLI scans its Python templates for utility classes.
- **Updated**: `whiteneuron/static/base/css/styles.css` — rebuilt CSS artifact.

### v0.3.1.5 (2026-04-19)
**Dependency: Bump md2html-tailwind4 source to v1.4.2**
- **Updated**: `pyproject.toml` — updated `[tool.uv.sources]` rev for `md2html-tailwind4` from `v1.2.0` to `v1.4.2`.
- **Updated**: `uv.lock` — lock file refreshed.

### v0.3.1.4 (2026-04-17)
**Dependency: Bump md2html-tailwind4 to >=1.1.0**
- **Updated**: `pyproject.toml` — bumped `md2html-tailwind4` minimum version from `>=1.0.0` to `>=1.1.0`; added `[tool.uv.sources]` pointing to GitHub at rev `1.1.0`.
- **Updated**: `uv.lock` — lock file refreshed.

### v0.3.1.3 (2026-04-17)
**Fix: Announcement modal URL uses Django `{% url %}` tag; bump md2html-tailwind4 to >=1.1.0**
- **Fixed**: `templates/base/announcement.html` — replaced hardcoded `/announcement/` path with `{% url 'announcement' %}` in both `data-content-url` attribute and the JavaScript fallback, ensuring correct URL resolution regardless of URL prefix configuration.
- **Updated**: `pyproject.toml` — bumped `md2html-tailwind4` minimum version from `>=1.0.0` to `>=1.1.0`; added `[tool.uv.sources]` pointing to GitHub at rev `1.1.0`.
- **Updated**: `uv.lock` — lock file refreshed.

### v0.3.1.2 (2026-04-16)
**Dependency: Bump django-unfold floor constraint to >=0.89.0**
- **Updated**: `pyproject.toml` — raised `django-unfold` minimum version from `>=0.85.0` to `>=0.89.0` to align with the installed version; incorporates improvements from 0.86.0–0.89.0 (compressed fields by default, removal of unbound template blocks, inline before/after templates, UI component enhancements).
- **Updated**: `uv.lock` — lock file refreshed to reflect the updated constraint.

### v0.3.1.1 (2026-04-16)
**Fix: permission_viewer_callback missing unauthenticated guard; add md2html-tailwind4 dependency**
- **Fixed**: `base/utils.py` — `permission_viewer_callback` now checks `request.user.is_authenticated` before returning `True`, preventing unauthenticated (anonymous) users from passing the permission check.
- **Fixed**: `base/settings.py` — UNFOLD navigation Feedbacks menu item permission callback changed from `permission_non_guest_callback` to `permission_viewer_callback` for consistency.
- **Added**: `pyproject.toml` — added `md2html-tailwind4>=1.0.0` as a dependency.

### v0.3.1 (2026-04-15)
**Feature: Announcement system — display important notices in the admin header**
- **Added**: `settings.py` — three new settings: `VERSION` (read from env, default `"0.1.0"`), `ANNOUNCEMENT_CALLBACK` (dotted path to a callback that returns the announcement context), `ANNOUNCEMENT_CONTENT_HTML_FILE` (template name or absolute `Path` pointing to the announcement HTML content file).
- **Added**: `sites.py` — overrode `each_context()` in `BaseAdminSite` to automatically call `ANNOUNCEMENT_CALLBACK` and inject `announcement` into every admin page context; errors in the callback are silently suppressed.
- **Added**: `utils.py` — default `announcement_callback()` returning a `{title, version, badge}` dict using `format_lazy` and `gettext_lazy` for full i18n support.
- **Added**: `views.py` — `get_announcement_content` view; renders `ANNOUNCEMENT_CONTENT_HTML_FILE` via `render_to_string` and returns it as an `HttpResponse`.
- **Added**: `urls.py` — `/announcement/` endpoint wired into `get_announcement_content`.
- **Added**: `templates/base/announcement.html` — DaisyUI-style modal dialog with header, scrollable content area, and footer; content is lazy-loaded via `fetch()` on first open.
- **Added**: `templates/unfold/helpers/userlinks.html` — announcement button in the admin header with `wn-glow-pulse` and `wn-flame-icon` animations; rendered only when `announcement` is present in context.
- **Updated**: `locale/vi` — new Vietnamese translations for announcement-related strings.

### v0.3.0.5 (2026-04-14)
**Security: CSRF 403 on production behind reverse proxy (nginx/Cloudflare)**
- **Fixed**: `base/settings.py` — added `SECURE_PROXY_SSL_HEADER` so Django recognizes HTTPS via `X-Forwarded-Proto` header from reverse proxy, resolving CSRF origin mismatch.

### v0.3.0.4 (2026-04-14)
**Fix: Logout GET request returns 403 CSRF on production**
- **Fixed**: `base/sites.py` — overrode `logout()` in `BaseAdminSite` to redirect GET requests to login page instead of failing with 403 CSRF verification error (Django 4.1+ requires POST for logout).

### v0.3.0.3 (2026-04-14)
**Dependency: Upgrade pillow ≥12.2.0, cryptography ≥46.0.7**
- **Updated**: `pillow` minimum version bumped from `12.1.1` to `12.2.0` — latest upstream patch.
- **Updated**: `cryptography` minimum version bumped from `46.0.5` to `46.0.7` — security and bug-fix release.

### v0.3.0.2 (2026-04-13)
**Hotfix: Loading overlay no longer auto-hides after timeout**
- **Fixed**: `loading.js` — removed the auto-hide logic that dismissed the overlay after 45 seconds. The overlay now only hides when the server sends back the `wn_loading_done` cookie, or via `pageshow`/`visibilitychange`/`focus` events.

### v0.3.0.1 (2026-04-13)
**Hotfix: Email signature extracted to standalone file; exclude signature_ceo.html from build**
- **Fixed**: `TEMPLATE` in `base/utils.py` — replaced hardcoded inline HTML signature with a `{signature}` placeholder; content is now read from `templates/admin/signature.html` at the time `send_email_login` is called.
- **Added**: `_load_signature()` helper — reads `signature.html` relative to `utils.py`.
- **Added**: `templates/admin/signature.html` — standalone HTML email signature (CTO).
- **Added**: `templates/admin/signature_ceo.html` — CEO email signature (local-only, excluded from package build).
- **Config**: `pyproject.toml` — added `[tool.setuptools.exclude-package-data]` to exclude `signature_ceo.html` from wheel/sdist.

### v0.3.0 (2026-04-13)
**Feature: File integrity protection — SHA-256 hash verification for ExcelFile & PDFFile**
- **Added**: `compute_file_hash()` function — computes SHA-256 of a `FieldFile` via direct `storage.open()` to avoid Django internal state issues (works for both in-memory uploads and committed storage files).
- **Added**: `BaseFile.save()` override — automatically computes and stores SHA-256 hash on every new upload; resets `status='done'` when file is replaced after an error; backfills hash for existing files with no hash.
- **Added**: `BaseFile.verify_integrity()` — compares live storage hash against stored hash; returns `False` if missing or mismatched.
- **Added**: `download_file` view — `@login_required` endpoint for `/file-management/download/<type>/<pk>/`; enrolls legacy records on first download, blocks tampered files with `403 Forbidden`, marks them `status='error'`.
- **Added**: `file_management/urls.py` — wired into `base/urls.py`.
- **Added**: `FileInputNoDownload` widget — extends `UnfoldAdminFileFieldWidget` with a custom template that removes the direct download button; adds `accepted_file_types` support per admin subclass (`.xlsx,.xls,.csv` for Excel; `.pdf` for PDF).
- **Added**: `BaseFileAdmin` enhancements — `integrity_status`, `hash_display`, `current_hash_display` readonly fields; `verified_download` smart button (primary button when OK, error badge when tampered/missing); `change_view` shows Django error message banner on integrity failure; `get_fieldsets` context-aware layout (auto/upload/new).
- **Fixed**: `status_view` / `method_view` XSS — replaced f-string + `format_html` pattern with proper `format_html(template, *args)` escaping.
- **Fixed**: `file.delete(save=False)` in `BaseFile.delete()` — prevents extra `save()` call after file deletion.
- **Improved**: `accepted_file_types` class attribute on admin subclasses — browser-level file type filtering in upload dialog.

### v0.2.48.4 (2026-04-11)
**Security: Upgrade cbor2 5.9.0 and ujson 5.12.0**
- **Security**: `cbor2` upgraded from `v5.8.0` to `v5.9.0` — patch release with bug fixes and improved CBOR encoding/decoding.
- **Security**: `ujson` upgraded from `v5.11.0` to `v5.12.0` — security patch and improved JSON serialization performance.

### v0.2.48.3 (2026-04-10)
**Improve: Notification list — DaisyUI badge display, search field verbose names**
- **Improved**: `NotificationAdmin.display_title` rewritten — renders `[Model][#ID][Object name][Action] by [Alias][@username]` using `ui-badge ui-badge-xs` badges with correct color mapping (`ui-badge-success/info/error/warning`).
- **Fixed**: `obj_link` parsing regex updated to handle paths without `/admin/` prefix — e.g. `/techniques/technique/58316/change/`.
- **Fixed**: `get_verbose_name_field` now traverses `__`-separated lookup paths (e.g. `user__username`) to resolve proper verbose names for all search fields in `search_help_text`.

### v0.2.48.2 (2026-04-10)
**Security: Upgrade django 5.2.13 and add pyOpenSSL 26.0.0**
- **Security**: `django` lower bound raised from `>=5.2.12` to `>=5.2.13` — latest Django security patch.
- **Security**: `pyopenssl==26.0.0` added as an explicit dependency — ensures the latest version of pyOpenSSL is used, patching potential vulnerabilities in TLS/SSL handling.

### v0.2.48.1 (2026-04-06)
**Fix: Duplicate history entries in change history panel**
- **Fixed**: History panel showed duplicate entries when multiple superusers exist — each save event creates one `Notification` per superuser. Fix: query is now filtered by `request.user` (if superuser) or the first superuser, guaranteeing exactly one row per event with no dedup overhead.

### v0.2.48 (2026-04-06)
**Feature: Change history panel — modal UI, M2M diff, permission gate**
- **Added**: Change history panel shown on every change-form — floating "History" button (bottom-right, `fixed position`) opens a scrollable modal listing the 50 most recent `Notification` records for the object.
- **Added**: Each history entry displays: action badge (Create/Update/Delete/Restore), actor avatar + username, timestamp, and an **old → new diff** for every changed field using `changed_data` from the `Notification` model.
- **Added**: `has_view_history_permission()` on `ModelAdmin` — panel is shown only to superusers or users with `change` permission; read-only staff cannot see history.
- **Added**: `show_history = True` class attribute on `ModelAdmin` — subclasses can opt out per model by setting `show_history = False`.
- **Fixed**: DaisyUI v5 `ui-` prefix applied correctly to `ui-modal`, `ui-modal-box`, `ui-modal-backdrop`, `ui-btn` — resolves invisible/broken modal.
- **Fixed**: Trigger `<button type="button">` — prevents accidental form submission when clicking the History button.
- **Fixed**: Close button and backdrop use `dialog.close()` via JS — avoids nested `<form method="dialog">` inside the admin form (HTML spec violation that caused the button to escape DOM).
- **Fixed**: UNFOLD's built-in "Lịch sử" button hidden via `{% block object-tools-items %}{% endblock %}` — eliminates duplicate history link in the toolbar.
- **Improved**: `import ast` and `reverse` moved to module-level imports in `modeladmin.py`.
- **Improved**: All panel strings wrapped in `{% trans %}` for full i18n support.
- **Improved**: `change_list.html` — pagination state (`p=...`) now preserved in `sessionStorage` alongside filters; navigating back from a change form restores the correct page instead of jumping to page 1.

### v0.2.47 (2026-04-05)
**Feature: M2M change tracking, zero-DB App dashboard, dual-view UI**
- **Added**: `m2m_changed` signal handler for all concrete `BaseModel` subclasses — `.add()`, `.remove()`, `.set()`, `.clear()` on any ManyToMany field now correctly updates `updated_at`/`updated_by` and sends a notification to superusers with the same `changed_data` format as `save()`.
- **Added**: App dashboard — two toggle-able view modes: **grid** (2-level category → app cards) and **list** (flat grouped), persisted via `localStorage`.
- **Removed**: `init_app_db()` DB-write mechanism — App dashboard now reads directly from `settings.UNFOLD['SIDEBAR']` via a new `_parse_sidebar_apps()` helper; zero DB writes on page load.
- **Fixed**: `app_badge_callback()` counted from stale DB; now counts from `settings.UNFOLD['SIDEBAR']` — badge is always in sync with config.
- **Fixed**: `has_permission()` in `AppAdmin` now handles callable UNFOLD permissions (lambdas) in addition to dotted-string imports.
- **Improved**: Pagination and filter bars hidden on App dashboard via `{% block pagination %}` and `{% block filters %}` override.

### v0.2.46 (2026-04-04)
**Fix: Email template — logo URL, company name, and contact details**
- **Fixed**: Logo URL updated from `api.logo.com` to stable Google-hosted URL.
- **Fixed**: Company name updated to `White Neuron Co., Ltd` (official name).
- **Fixed**: Title updated to `Founder & CTO`.
- **Fixed**: Website URL in signature changed to full `https://whiteneuron.ai`.

### v0.2.45 (2026-04-03)
**Security: 11 CVE fixes across django, pillow, cryptography, pyasn1**
- **Security**: `django` lower bound raised from `>=5.1.6` to `>=5.2.12` — patches 7 CVEs including SQL Injection (CVE-2026-1207), DoS ×5, race condition in file-system storage (CVE-2026-25674), and URLField vulnerability (CVE-2026-25673).
- **Security**: `pillow` lower bound raised from `>=11.0.0` to `>=12.1.1` — patches heap buffer overflow (CVE-2026-25990).
- **Security**: `cryptography>=46.0.5` added as an explicit dependency — patches Improper Input Validation (CVE-2026-26007); previously uncontrolled transitive dependency.
- **Security**: `pyasn1>=0.6.2` added as an explicit dependency — patches CVE-2026-23490; `==0.6.1` was the sole affected version.
- **Validation**: `safety` scan confirms 0 known vulnerabilities after upgrade (down from 11).

### v0.2.44 (2026-04-02)
**Fixes & Improvements: Feedback System — Error handling, input limits, i18n lazy evaluation**
- **Fixed**: `changeform_view` now returns `JsonResponse({"success": True})` after a successful resolve instead of falling through to `super()` with a POST request — prevents a spurious HTTP 403 caused by `has_change_permission = False`.
- **Fixed**: `note` is read from `request.POST` instead of `request.GET` — prevents HTTP 414 (URI Too Long) when the note is lengthy.
- **Fixed**: JS `fetch` upgraded to POST + `FormData` with CSRF token; error handling now maps status codes (403/404/500/network) to specific user-facing messages.
- **Added**: Two-sided character limits — `maxlength` attribute + live counter on client; server-side validation: `note ≤ 500`, `feedback_message ≤ 2000`.
- **Added**: `get_short_message()` in `FeedbackDataAdmin.list_display` — truncates to 200 words via Django's `Truncator`.
- **Fixed**: `search_help_text` moved from `__init__` to a `@property` using `format_lazy` — now re-evaluates per request and responds correctly to language switches instead of being frozen at server startup.
- **Improved**: `base_badge_callback()` accepts an optional `filter_kwargs` parameter; `feedback_data_badge_callback()` now scopes the badge count to the current user for non-superusers.

### v0.2.43 (2026-04-01)
**Feature: Feedback System — DaisyUI modals, anti-spam cooldown, i18n, security hardening**
- **Added**: DaisyUI `<dialog>` modals replace native `prompt()`/`alert()` in both `feedback_change_form.html` (Mark as Resolved flow) and `submit_line.html` (Feedback submission) — smooth animations, no browser dialogs.
- **Added**: Server-side anti-spam cooldown — 60s per user globally; HTTP 429 with dynamically calculated remaining seconds (`remaining = 60 - elapsed`).
- **Security**: Replaced `@csrf_exempt` with `@require_POST` in feedback endpoint — CSRF protection fully enforced via `X-CSRFToken` header.
- **Security**: Auth check moved before body parse; removed redundant `User.objects.get()` in favor of `request.user`.
- **Fixed**: `FeedbackDataAdmin.changeform_view()` — null guard added after `get_object()` to prevent `AttributeError` when object does not exist.
- **Fixed**: OK button in result modal now wrapped in `<form method="dialog">` — dialog closes correctly, `close` event fires `location.reload()`.
- **Fixed**: Buttons missing `type="button"` were inadvertently submitting the admin form — fixed across all modals.
- **Fixed**: Modals moved to `document.body` via JS — eliminates content flash at page bottom during closing animation.
- **Fixed**: Import cleanup in `feedbacks/admin.py` — removed unused `display` import, moved `FEEDBACK_COOLDOWN_SECONDS` import to top.
- **Added**: Full i18n (`{% trans %}`, `{% blocktrans %}`, `gettext_lazy`) across feedback templates and `modeladmin.py` (12 strings); Vietnamese translations updated in `locale/vi`.
- **Added**: `feedback_cooldown_ms` passed from server via `FeedbackBaseAdmin.render_change_form()` — no more hardcoded 60000ms in template.

### v0.2.42 (2026-03-31)
**Improve: persist filter/search state in admin changelist + fix Django duplicate filter bug**
- **Added**: Filter/search state is now persisted via `sessionStorage` across navigation — selecting a filter, navigating to a detail page, then returning restores the exact filter state automatically.
- **Fixed**: Django bug — `add_preserved_filters()` uses `dict(parse_qsl())` which drops duplicate filter params (e.g. `?chapter__id__exact=29&chapter__id__exact=31` → only `=31` kept after save). Fixed server-side in `ModelAdmin._fix_preserved_filters()` — rebuilds the redirect URL with `parse_qsl()` (preserves all values) when duplicates are detected.
- **Fixed**: `_changelist_filters` URL param (Django's format for preserved filters when navigating from change form) — decoded to individual params before saving to storage, then the URL is redirected to clean form (no ugly `_changelist_filters=...` in browser bar).
- **Fixed**: README image broken on PyPI — changed from relative `docs/images/main.png` to absolute GitHub raw URL.
- **Improved**: Single redirect point in changelist JS — eliminated multiple chained `window.location.replace()` calls; at most one redirect per page load.

### v0.2.41 (2026-03-31)
**Fix: App dashboard menu not syncing after SIDEBAR changes**
- **Fixed**: `init_app_db()` used `cache.set(..., timeout=None)` (permanent cache) — after deploy/SIDEBAR changes, the App DB was never re-synced, causing dashboard menu to show stale data.
- **Fixed**: Cache TTL changed to 300s (5 minutes) — SIDEBAR changes now propagate automatically within 5 minutes without manual cache clearing.

### v0.2.40 (2026-03-31)
**Improve: App Dashboard — two-level category/app grid, UI polish, i18n fixes**
- **Added**: Two-level App dashboard grid — category cards (level 1) expand to app cards (level 2) via Alpine.js client-side navigation, no page reload.
- **Added**: `app_change_list.html` model-specific template — category mosaic (2×2 icon grid), app card grid, back button, smooth transitions.
- **Improved**: Category mosaic — handles 1 app (single large icon), 2–3 apps (placeholder fill), 4 apps (full 2×2), 5+ apps (3 icons + "+N" counter on 4th cell).
- **Improved**: App card icon — removed incorrect `static()` wrapper on `thumbnail_url` (already a full URL).
- **Improved**: Search bar hidden on App dashboard (not usable in two-level layout).
- **Fixed**: `change_list_view` queryset evaluated once via `list(qs)` to avoid double `get_queryset()` / double `init_app_db()` call.
- **Fixed**: Translation `"Active"` → `"Hoạt động"` (was incorrectly `"Hành động"` = Action).
- **Fixed**: Removed incorrect `{% trans %}` on DB values (`category`, `app.name`) — Django `{% trans %}` only resolves catalog entries, DB values are already stored in the target language.

### v0.2.39 (2026-03-31)
**Fix: `get_client_ip()` — validate IP headers, fix block-all bug with Cloudflare Tunnel**
- **Fixed**: `CF-Connecting-IP` and `True-Client-IP` headers were not validated before use — raw strings could flow directly into Redis cache keys, causing incorrect rate limiting or unintended blocks.
- **Fixed**: `REMOTE_ADDR` was also used without validation — now normalized through `_parse_ip()` before use.
- **Fixed**: Block-all-users bug — when using Cloudflare **Tunnel** (`cloudflared`), `CF-Connecting-IP` is not set; code fell through to XFF which contained the Cloudflare Edge IP as the first entry → all users shared one IP bucket → blocking one user blocked everyone.
- **Added**: `_parse_ip()` helper — normalizes and validates IP strings via `ipaddress.ip_address()`, returns `None` for invalid input; applied to all header sources (CF, XFF, REMOTE_ADDR).
- **Improved**: XFF parsing refactored — uses an explicit loop with `_parse_ip()` per entry instead of a list comprehension calling `is_global_ip()` on raw strings.
- **Fixed**: `env.example` — corrected `BEHIND_CLOUDFLARE` default to `False` and added clear comment distinguishing Cloudflare Proxy vs Cloudflare Tunnel.

### v0.2.38 (2026-03-31)
**Security: UA Blacklist — block bots/crawlers by User-Agent**
- **Added**: `UABlacklist` model (`base/ua_blacklists`) — manage blocked IPs in real-time via Django Admin, supports permanent and temporary blocks (`blocked_until` with Redis TTL auto-expiry).
- **Added**: `UABlacklistAdmin` — UI with Activate/Deactivate actions, `is_regex` toggle, shown in System sidebar under `block` icon, superuser only.
- **Added**: `RateLimitMiddleware._is_ua_blacklisted()` — two-layer check: static keywords from `UA_BLACKLIST` env (loaded at startup) + dynamic patterns from Redis cache (managed via admin, real-time).
- **Added**: `UA_BLACKLIST` setting in `env.example` — comma-separated substring keywords loaded at startup (no Redis required), e.g. `GPTBot,ClaudeBot,https://openai.com`.
- **Added**: Dynamic patterns support `is_regex=True` — executes `re.search(pattern, ua, re.IGNORECASE)`, invalid regex patterns are safely skipped per-entry.
- **Fixed**: Cache miss fallback — when Redis restarts or on first boot, patterns are loaded from DB and cache is warmed automatically (prevents bots from slipping through during cold start).
- **Added**: Migration `base/016_uablacklist.py`.

### v0.2.37 (2026-03-31)
**Security: guest login — remove hardcoded password, passwordless login view**
- **Security**: Removed hardcoded password `'whiteneuron-guest-2024@'` from `init_guest.py` — guest user now created with `set_unusable_password()`, cannot be authenticated via password at all.
- **Security**: Removed JavaScript-based guest login button that exposed the password in plain HTML source — replaced with a server-side `GuestLoginView` (POST-only, CSRF-protected).
- **Added**: `GuestLoginView` at `base/guest-login/` — bypasses password authentication entirely, calls `login()` directly, validates `next` redirect with `url_has_allowed_host_and_scheme()`.
- **Improved**: `init_guest` command now sets `is_staff=True` explicitly on user creation.
- **CI**: Added `FORCE_JAVASCRIPT_ACTIONS_TO_NODE24=true` to GitHub Actions workflow — prevents deprecation warnings for Node.js 20 before June 2026 deadline.

### v0.2.36 (2026-03-30)
**Security: init_admin — remove hardcoded password, random generation, auto email delivery**
- **Security**: Removed hardcoded password `'wnadmin2024&'` from `init_admin.py` — replaced with `secrets.choice()` (CSPRNG) generating a 20-character password (uppercase, lowercase, digits, special chars).
- **Added**: `INIT_ADMIN_PASSWORD` env var support — uses fixed password from `.env` if set, otherwise generates randomly.
- **Added**: `INIT_ADMIN_EMAIL` env var (required) — email recipient for the temporary password; no longer hardcoded.
- **Added**: Automatically sends password via `send_email_login()` using the standard project email template (company signature, login link) when password is random.
- **Added**: `--reset-password` flag for `init_admin` command — resets password for an existing admin without affecting normal CI/CD runs.
- **Fixed**: Double DB write when creating a new user — now a single `save()` call.
- **Fixed**: Email validation happens before writing password to DB — prevents password being changed without email delivery.
- **Improved**: `send_email_login()` accepts `is_reset` param — email subject adapts to context (new account vs reset).
- **Removed**: Unused `templates/admin/base/email_password.html`.

### v0.2.35 (2026-03-29)
**Dynamic IP Blacklist: Redis + Model + Admin**
- **Added**: `IPBlacklist` model (`base/ip_blacklists`) — manage blocked IPs in real-time via Django Admin, supports permanent and temporary blocks (`blocked_until` with Redis TTL auto-expiry).
- **Added**: `IPBlacklistAdmin` — IP blacklist management UI with Activate/Deactivate actions, shown in System sidebar under `block` icon, superuser only.
- **Added**: **"Block IP address"** action in `UserActivityAdmin` — select activity records → block IP immediately in Redis, no Daphne restart required.
- **Improved**: `RateLimitMiddleware._is_blacklisted()` also checks `cache.get('blacklist:dynamic:<ip>')` after static env blacklist — hybrid two-layer static + dynamic blocking.
- **Added**: Migration `base/015_ipblacklist.py`.

### v0.2.34 (2026-03-29)
**IP Blacklist: permanent IP/CIDR blocking via `.env`**
- **Added**: `RateLimitMiddleware._is_blacklisted()` — checks IP/CIDR blacklist before rate limiting, returns 403 immediately for blocked IPs.
- **Added**: Parse `IP_BLACKLIST` from settings (comma-separated IPs and/or CIDRs), supports IPv4 and IPv6 — single IPs use `set` lookup O(1), CIDR ranges use `ip_network` match.
- **Added**: `IP_BLACKLIST` setting in `settings.py` and corresponding variable in `env.example`.

### v0.2.33 (2026-03-29)
**Rate Limiting fix for Docker + Daphne**
- **Fixed**: `_is_rate_limited()` and `_is_user_rate_limited()` now catch `except Exception: return False` — handles `ConnectionError` when Redis is unreachable in Docker (previously unhandled exception caused requests to crash or bypass rate limiting).
- **Fixed**: Default `RATE_LIMIT_REQUESTS` lowered from 300 → 60 req/60 s, `USER_RATE_LIMIT_REQUESTS` from 200 → 60 — appropriate for an admin panel.
- **Fixed**: `User.display_header()` uses `reverse('admin:base_user_change')` instead of hardcoded `/admin/base/user/` — prevents broken links when changing admin prefix.
- **Fixed**: Default `BEHIND_CLOUDFLARE=True` since deployments always use Cloudflare Tunnel.

### v0.2.32 (2026-03-29)
**Security hardening & Gunicorn production readiness**
- **Security**: `get_client_ip()` only trusts `CF-Connecting-IP` / `True-Client-IP` when `BEHIND_CLOUDFLARE=True` — prevents rate limit bypass via spoofed headers.
- **Fixed**: `UserActivityMiddleware.__call__()` caches `do_not_track()` result in `skip` — avoids double invocation per request.
- **Removed**: Unused `import logging` from middleware.py.

### v0.2.31 (2026-03-29)
**Rate Limiting, Security Hardening & Error Pages**
- **Added**: `RateLimitMiddleware` — global IP-based rate limiting (60 req/60 s default) placed immediately after `SecurityMiddleware`, works for both API and browser requests.
- **Improved**: `UserActivityMiddleware` adds per-user rate limiting (60 req/60 s default).
- **Added**: `/ws/` added to `UserActivityMiddleware` `exclude_paths` — WebSocket handshakes are not logged and are not counted toward rate limits.
- **Security**: Sanitizes `POST` data before writing to `UserActivity` — masks sensitive fields (password, token, api_key, etc.).
- **Security**: Switched to `cache.incr()` first pattern (atomic on Redis) to prevent race conditions.
- **Added**: Full error templates: `400.html`, `403.html`, `404.html`, `429.html`, `500.html`.
- **Added**: Minimal `base.html` skeleton for error pages — no dependency on external static files.
- **Added**: Startup warning when running production without Redis (rate limiting inaccurate on multi-worker).

### v0.2.30 (2026-03-29)
- **Improved**: `AppAdmin.get_queryset()` returns only active apps the user actually has access to.
- **Improved**: `superuser` retains visibility over all active apps.

### v0.2.29 (2026-03-28)
- **Fixed**: `NotificationAdmin` no longer returns 403 when clicking `View Linked Object`.
- **Improved**: View linked object action routed via a dedicated detail action, better compatibility with Unfold.
- **Improved**: Safe handling when notification has no `obj_link`.

### v0.2.28 (2026-03-28)
- **Improved**: Grid view of user/app uses more intuitive icons for role and status.
- **Improved**: Standardized `verbose_name` for multiple fields in `Notification` and `NotificationConfig`.
- **Added**: Migration `notification/012` to sync field-level metadata.

### v0.2.27 and earlier
See [releases](https://github.com/White-Neuron/django-whiteneuron/releases) for full history.
