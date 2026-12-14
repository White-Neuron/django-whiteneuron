"""Regression tests for the hardening / performance changes."""
import asyncio
import re
from pathlib import Path
from unittest import mock

from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import translation

from whiteneuron.base.middleware import get_client_ip
from whiteneuron.base.testing import package_test_settings
from whiteneuron.base.modeladmin import ModelAdmin
from whiteneuron.base.models import App
from whiteneuron.notification.models import Notification

User = get_user_model()


class ClientIpTests(TestCase):
    rf = RequestFactory()

    def ip(self, xff=None, remote="10.0.0.2"):
        extra = {"REMOTE_ADDR": remote}
        if xff is not None:
            extra["HTTP_X_FORWARDED_FOR"] = xff
        return get_client_ip(self.rf.get("/", **extra))[0]

    def test_auto_uses_rightmost_public_hop(self):
        self.assertEqual(self.ip("6.6.6.6, 8.8.8.8"), "8.8.8.8")          # spoofed left entry ignored
        self.assertEqual(self.ip("8.8.8.8", remote="34.1.2.3"), "8.8.8.8")  # public load balancer

    @override_settings(TRUSTED_PROXY_COUNT=1)
    def test_proxy_count_keeps_positions(self):
        # the proxy's own entry has a port: it must not be dropped (that would shift the index)
        self.assertEqual(self.ip("6.6.6.6, 203.0.113.9:51234"), "203.0.113.9")
        self.assertEqual(self.ip("[2001:db8::1]:443"), "2001:db8::1")

    @override_settings(IGNORE_X_FORWARDED_FOR=True)
    def test_ignore_flag(self):
        self.assertEqual(self.ip("8.8.8.8", remote="1.1.1.1"), "1.1.1.1")


class NewUserPasswordTests(TestCase):
    @mock.patch("whiteneuron.base.utils.send_email_login")
    def test_user_without_password_gets_one(self, send):
        with self.captureOnCommitCallbacks(execute=True):
            user = User.objects.create(username="bob", email="bob@example.com")
        user.refresh_from_db()
        self.assertTrue(user.password and user.has_usable_password())
        send.assert_called_once()

    @mock.patch("whiteneuron.base.utils.send_email_login")
    def test_password_set_by_create_user_is_kept(self, send):
        with self.captureOnCommitCallbacks(execute=True):
            user = User.objects.create_user("amy", "amy@example.com", "S3cret!pw")
        user.refresh_from_db()
        self.assertTrue(user.check_password("S3cret!pw"))
        send.assert_not_called()


class ReadonlyFieldsTests(TestCase):
    def test_declared_list_type_is_kept_and_not_mutated(self):
        class AppAdmin(ModelAdmin):
            readonly_fields = ["name"]

        admin = AppAdmin(App, AdminSite())
        request = RequestFactory().get("/")
        request.user = User(is_superuser=True)
        first = admin.get_readonly_fields(request)
        admin.get_readonly_fields(request)
        self.assertIsInstance(first, list)
        self.assertEqual(AppAdmin.readonly_fields, ["name"])  # class attribute untouched
        self.assertEqual(first.count("id"), 1)


@package_test_settings()
class SoftDeleteHistoryTests(TestCase):
    def test_bulk_soft_delete_is_in_object_history(self):
        root = User.objects.create_superuser("root", "r@example.com", "pw")
        app = App.objects.create(name="probe")  # App doesn't override delete()
        Notification.objects.all().delete()
        admin = ModelAdmin(App, AdminSite())
        request = RequestFactory().post("/")
        request.user = root
        admin.delete_queryset(request, App.objects.filter(pk=app.pk))
        app = App.objects_all.get(pk=app.pk)
        self.assertTrue(app.is_deleted)
        note = Notification.objects.get(user=root)  # one entry, linked to the object
        self.assertEqual(note.obj_link, app.path())
        self.assertEqual(note.action, "delete")


class NotificationRoutingTests(TestCase):
    def test_staff_only_joins_own_group(self):
        from whiteneuron.notification.consumers import ADMIN_GROUP, NotificationConsumer, user_group

        staff = User.objects.create_user("staff", password="pw", is_staff=True)
        root = User.objects.create_superuser("root2", "r2@example.com", "pw")

        async def groups_for(user):
            consumer = NotificationConsumer()
            consumer.scope = {"user": user}
            consumer.channel_name = "c"
            consumer.channel_layer = mock.AsyncMock()
            consumer.accept = mock.AsyncMock()
            await consumer.connect()
            return consumer.joined

        self.assertEqual(asyncio.run(groups_for(staff)), [user_group(staff.pk)])
        self.assertEqual(asyncio.run(groups_for(root)), [user_group(root.pk), ADMIN_GROUP])


@package_test_settings()
class FeedbackPermissionTests(TestCase):
    def test_change_permission_is_enough(self):
        from django.contrib.auth.models import Permission

        user = User.objects.create_user("editor", password="pw", is_staff=True)
        user.user_permissions.add(Permission.objects.get(codename="change_app"))
        app = App.objects.create(name="x")
        self.client.force_login(user)
        response = self.client.post(
            reverse("feedback_endpoint"),
            data={"object_id": str(app.pk), "feedback_message": "hi", "model_name": "app", "app_label": "base"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)


class ExportChunkTests(TestCase):
    def test_export_reads_ids_in_chunks(self):
        from whiteneuron.contrib.wn_import_export import tasks
        from whiteneuron.file_management.models import ExcelFile

        users = [User.objects.create_user(f"u{i}") for i in range(5)]
        excel = ExcelFile.objects.create(title="t", status="pending", method="auto", is_public=False)
        with mock.patch.object(tasks, "EXPORT_CHUNK", 2):
            tasks.export(excel.pk, "base", "user", [u.pk for u in users], file_name="u.xlsx")
        excel.refresh_from_db()
        self.assertEqual(excel.status, "done", excel.description)
        import openpyxl
        sheet = openpyxl.load_workbook(excel.file.path).active
        self.assertEqual(sheet.max_row - 1, 5)
        excel.file.delete(save=False)


@package_test_settings()
class FieldSelectionRestrictionTests(TestCase):
    """The column picker must only offer fields the admin itself exposes."""

    def setUp(self):
        from django.contrib.sessions.backends.signed_cookies import SessionStore

        self.request = RequestFactory().get("/")
        self.request.session = SessionStore()
        self.request.user = User.objects.create_superuser("picker", "p@example.com", "pw")

    def columns(self, admin, *selected):
        self.request.GET = self.request.GET.copy()
        self.request.GET.setlist("display_fields", list(selected))
        return list(admin.get_list_display(self.request))

    def test_all_respects_admin_fields(self):
        class RestrictedAppAdmin(ModelAdmin):
            fields = ["name", "category"]
            action_buttons = False

        admin = RestrictedAppAdmin(App, AdminSite())
        shown = self.columns(admin, "All")
        self.assertIn("name", shown)
        for hidden in ("url", "permission", "thumbnail_url", "icon"):
            self.assertNotIn(hidden, shown)
        # asking for a hidden field explicitly is refused too
        self.assertNotIn("url", self.columns(admin, "url"))

    def test_all_respects_exclude_and_fieldsets(self):
        class ExcludeAdmin(ModelAdmin):
            exclude = ["url"]
            action_buttons = False

        class FieldsetAdmin(ModelAdmin):
            fieldsets = ((None, {"fields": ("name", ("icon", "category"))}),)
            action_buttons = False

        self.assertNotIn("url", self.columns(ExcludeAdmin(App, AdminSite()), "All"))
        shown = self.columns(FieldsetAdmin(App, AdminSite()), "All")
        self.assertEqual({"name", "icon", "category"} & set(shown), {"name", "icon", "category"})
        self.assertNotIn("url", shown)

    def test_user_admin_uses_change_form_not_add_form(self):
        from whiteneuron.base.sites import base_admin_site

        from whiteneuron.base.filters import FieldSelectionFilter

        offered = {k for k, _ in FieldSelectionFilter.lookups(None, self.request, base_admin_site._registry[User])}
        self.assertTrue({"date_joined", "last_login", "uuid"} <= offered)  # change form only, not add_fieldsets

    def test_admin_whose_fieldsets_need_an_object_falls_back(self):
        class Fragile(ModelAdmin):
            action_buttons = False
            list_display = ["name"]

            def get_fieldsets(self, request, obj=None):
                raise AttributeError("needs a saved object")

        self.assertEqual(self.columns(Fragile(App, AdminSite()), "All"), ["name"])

    def test_password_never_offered(self):
        from whiteneuron.base.sites import base_admin_site

        user_admin = base_admin_site._registry[User]
        self.assertNotIn("password", self.columns(user_admin, "All"))
        self.assertNotIn("password", self.columns(user_admin, "password"))

    def test_every_registered_admin_offers_only_form_fields(self):
        from django.contrib.admin.utils import flatten_fieldsets

        from whiteneuron.base.filters import FieldSelectionFilter
        from whiteneuron.base.sites import base_admin_site

        for model, model_admin in base_admin_site._registry.items():
            if not hasattr(model_admin, "enable_field_selection_filter"):
                continue
            with self.subTest(admin=type(model_admin).__name__):
                # the change form of an (unsaved) object: what an editor sees for a row
                form_fields = set(flatten_fieldsets(model_admin.get_fieldsets(self.request, model())))
                offered = {k for k, _ in FieldSelectionFilter.lookups(None, self.request, model_admin)} - {"default"}
                self.assertLessEqual(offered, form_fields)
                self.assertNotIn("password", offered)


@package_test_settings()
class SecondReviewRegressionTests(TestCase):
    def setUp(self):
        from django.contrib.sessions.backends.signed_cookies import SessionStore

        self.root = User.objects.create_superuser("rev2", "rev2@example.com", "pw")
        self.request = RequestFactory().get("/")
        self.request.session = SessionStore()
        self.request.user = self.root

    def test_buttons_escape_primary_key(self):
        from whiteneuron.base.modeladmin import _current_request

        admin = ModelAdmin(App, AdminSite())
        app = App(pk=1, name="x")
        app.pk = '1"><img src=x onerror=alert(1)>'
        _current_request.set(self.request)
        with mock.patch("whiteneuron.base.modeladmin.reverse", return_value="/admin/x/"):
            html = str(admin.buttons(app))
        self.assertNotIn("<img src=x", html)
        self.assertIn("&quot;&gt;&lt;img", html)

    def test_list_display_links_none(self):
        class NoLinks(ModelAdmin):
            list_display_links = None

        admin = NoLinks(App, AdminSite())
        self.assertIsNone(admin.get_list_display_links(self.request, ["name", "buttons"]))

    def test_request_property_backward_compatible(self):
        admin = ModelAdmin(App, AdminSite())
        admin.get_changelist(self.request)
        self.assertIs(admin.request, self.request)

    def test_translation_without_api_key_is_a_failure(self):
        from whiteneuron.contrib.wn_modeltranslation import utils

        with mock.patch.object(utils, "client", None):
            result = utils.translate_object(App(pk=1, name="x"))
        self.assertFalse(result["success"])

    def test_safe_href_rejects_whitespace_tricks(self):
        from whiteneuron.base.html_sanitize import is_safe_href, sanitize_html

        for href in ("/\t/evil.com", "/\n/evil.com", "//evil.com", "/\\evil.com", "javascript:alert(1)"):
            self.assertFalse(is_safe_href(href), repr(href))
        self.assertTrue(is_safe_href("/admin/base/app/1/change/"))
        self.assertNotIn("evil", sanitize_html('<a href="/&#9;/evil.com">x</a>'))

    @override_settings(WN_ADMIN_THEMES=[])
    def test_empty_theme_list_disables_picker(self):
        from whiteneuron.base.templatetags.wn_theme import wn_admin_themes

        self.assertEqual(wn_admin_themes(), [])

    def test_collector_survives_cache_outage(self):
        from whiteneuron.monitoring import collector
        from whiteneuron.monitoring.models import MetricSample

        data = collector.snapshot()
        with mock.patch.object(collector.cache, "set", side_effect=ConnectionError), \
                mock.patch.object(collector.cache, "add", side_effect=ConnectionError):
            self.assertIsNotNone(collector.record(data, force=True))
            collector.beat()  # must not raise
        self.assertEqual(MetricSample.objects.count(), 1)

    def test_websocket_rejection_uses_4401(self):
        from whiteneuron.notification.consumers import NotificationConsumer
        from django.contrib.auth.models import AnonymousUser

        consumer = NotificationConsumer()
        consumer.scope = {"user": AnonymousUser()}
        consumer.accept = mock.AsyncMock()
        consumer.close = mock.AsyncMock()
        asyncio.run(consumer.connect())
        consumer.accept.assert_awaited_once()
        consumer.close.assert_awaited_once_with(code=4401)


@package_test_settings()
class AdminTemplateRegressionTests(TestCase):
    def setUp(self):
        self.root = User.objects.create_superuser("tpl", "tpl@example.com", "pw")
        self.client.force_login(self.root)

    def test_toolbar_controls_render_without_search_fields(self):
        # IntervalScheduleAdmin has list_filter but no search_fields: the filter button, grid
        # toggle and page-size picker used to disappear with the search box
        page = self.client.get(reverse("admin:django_celery_beat_intervalschedule_changelist"))
        self.assertEqual(page.status_code, 200)
        self.assertFalse(page.context["cl"].search_fields)
        self.assertContains(page, 'class="filter-open-button')
        self.assertContains(page, 'name="grid_view"')
        self.assertContains(page, 'name="per_page"')
        self.assertNotContains(page, 'id="changelist-search"')

    def test_next_disabled_on_last_full_page(self):
        # a full last page used to keep "Next" active, linking to a page that doesn't exist
        url = reverse("admin:base_user_changelist")
        cl = self.client.get(url).context["cl"]
        per_page = cl.list_per_page
        missing = -cl.result_count % per_page + per_page  # at least two full pages
        User.objects.bulk_create(User(username=f"pad{i}") for i in range(missing))
        cl = self.client.get(url).context["cl"]
        self.assertEqual(cl.result_count % per_page, 0)
        last = cl.paginator.num_pages
        self.assertGreater(last, 1)
        page = self.client.get(url, {"p": last})
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, f"?p={last + 1}")
        # the Previous button itself (not just the page-number link) is enabled
        self.assertContains(page, f'href="?p={last - 1}" class="ui-btn')

    def test_show_all_ignored_by_django_keeps_pagination(self):
        # ?all is kept by search/filter links; with more rows than list_max_show_all
        # Django ignores it and still paginates, so Next must stay usable
        url = reverse("admin:base_user_changelist")
        User.objects.bulk_create(User(username=f"many{i}") for i in range(210))
        page = self.client.get(url, {"all": ""})
        cl = page.context["cl"]
        self.assertTrue(cl.show_all)
        self.assertFalse(cl.can_show_all)
        self.assertGreater(cl.paginator.num_pages, 1)
        self.assertContains(page, 'p=2" class="ui-btn')

    def test_show_all_disables_both_buttons(self):
        url = reverse("admin:base_user_changelist")
        User.objects.bulk_create(User(username=f"few{i}") for i in range(60))
        page = self.client.get(url, {"all": ""})
        cl = page.context["cl"]
        self.assertTrue(cl.show_all and cl.can_show_all)
        self.assertEqual(page.content.decode().count('aria-disabled="true"'), 2)

    def test_previous_disabled_on_first_page(self):
        url = reverse("admin:base_user_changelist")
        User.objects.bulk_create(User(username=f"one{i}") for i in range(60))
        page = self.client.get(url)
        self.assertEqual(page.context["cl"].page_num, 1)
        self.assertContains(page, 'aria-disabled="true">Previous', count=1)
        self.assertContains(page, 'p=2" class="ui-btn')


class I18nCatalogRegressionTests(TestCase):
    """makemessages can't read _() inside f-strings: such strings silently dropped out of
    the Vietnamese catalog in 0.4.0.0 (marked obsolete, so missing from django.mo)."""

    GETTEXT_FUNCS = {"_", "gettext", "gettext_lazy", "pgettext", "pgettext_lazy", "ngettext", "ngettext_lazy"}

    @staticmethod
    def _python_files():
        import pathlib
        root = pathlib.Path(__file__).resolve().parents[1]
        for path in root.rglob("*.py"):
            if "migrations" in path.parts or path.name.startswith("tests"):
                continue
            yield root, path

    def _func_name(self, call):
        return getattr(call.func, "id", None) or getattr(call.func, "attr", None)

    def test_no_gettext_inside_fstrings(self):
        import ast
        found = []
        for root, path in self._python_files():
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.JoinedStr):
                    for call in ast.walk(node):
                        if isinstance(call, ast.Call) and self._func_name(call) in self.GETTEXT_FUNCS:
                            found.append(f"{path.relative_to(root)}:{call.lineno}")
        self.assertEqual(found, [], "move these _() calls out of the f-strings so makemessages sees them")

    def test_python_msgids_are_in_the_vietnamese_catalog(self):
        import ast
        import gettext
        import pathlib

        mo = pathlib.Path(__file__).resolve().parents[1] / "locale" / "vi" / "LC_MESSAGES" / "django.mo"
        with mo.open("rb") as fh:
            catalog = gettext.GNUTranslations(fh)._catalog
        missing = {}
        for root, path in self._python_files():
            for call in ast.walk(ast.parse(path.read_text())):
                if (isinstance(call, ast.Call) and self._func_name(call) in {"_", "gettext", "gettext_lazy"}
                        and call.args and isinstance(call.args[0], ast.Constant)
                        and isinstance(call.args[0].value, str) and call.args[0].value):
                    msgid = call.args[0].value
                    if msgid not in catalog:
                        with translation.override("vi"):
                            if str(translation.gettext(msgid)) == msgid:  # not covered by Django/Unfold either
                                missing.setdefault(msgid, f"{path.relative_to(root)}:{call.lineno}")
        self.assertEqual(missing, {}, "run scripts/makemessages.sh, translate, then scripts/compilemessages.sh")

    def test_dashboard_kpi_is_fully_translated(self):
        from whiteneuron.dashboard.views import dashboard_callback

        request = RequestFactory().get("/admin/", {"time": "today"})
        with translation.override("vi"):
            kpi = dashboard_callback(request, {})["kpi"][0]
        self.assertIn("trong", kpi["title"])
        self.assertIn("so với hôm qua", str(kpi["footer"]))

    def test_dashboard_chart_is_labelled_with_dates(self):
        import json
        from django.utils import timezone
        from whiteneuron.dashboard.views import dashboard_callback

        request = RequestFactory().get("/admin/", {"time": "week"})
        labels = json.loads(dashboard_callback(request, {})["chart"])["labels"]
        self.assertEqual(len(labels), 28)
        self.assertEqual(labels[-1], timezone.localdate().strftime("%d/%m"))

    def test_login_password_label_is_translated(self):
        from whiteneuron.base.forms import LoginForm

        with translation.override("vi"):
            self.assertEqual(str(LoginForm().fields["password"].label), "Mật khẩu")


@package_test_settings()
class LoginFormRegressionTests(TestCase):
    def test_a_failed_sign_in_does_not_echo_the_password(self):
        response = self.client.post(reverse("admin:login"), {"username": "nobody", "password": "Typed-S3cret"})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Typed-S3cret")
        self.assertContains(response, 'autocomplete="current-password"')


class UiModalCssRegressionTests(TestCase):
    def test_ui_modal_overrides_unfold_dialog_rule(self):
        # Unfold's unlayered `dialog {...}` beat daisyUI's layered .ui-modal (narrow white
        # column, no overlay); styles.css must carry the dialog.ui-modal override.
        import pathlib

        css = (pathlib.Path(__file__).resolve().parents[1] / "static" / "base" / "css" / "styles.css").read_text()
        rule = css[css.index("dialog.ui-modal{"):]
        rule = rule[: rule.index("}")]
        for decl in ("position:fixed", "inset:0", "translate:none", "width:100%", "padding:0"):
            self.assertIn(decl, rule)


class ThemeColorRegressionTests(SimpleTestCase):
    """daisyUI themes re-color Unfold (scripts/gen-themes.mjs). Unfold draws text-white on bg-primary-600 (its
    primary buttons), var(--color-white), whatever the theme."""

    CSS = Path(__file__).resolve().parents[1] / "static" / "base" / "css" / "styles.css"

    @staticmethod
    def _unfold_css():
        import unfold

        return (Path(unfold.__file__).parent / "static" / "unfold" / "css" / "styles.css").read_text()

    @classmethod
    def _themes(cls):
        from whiteneuron.base.themes import DAISYUI_THEMES

        css = cls.CSS.read_text()
        for name, scheme in DAISYUI_THEMES.items():
            if name in ("light", "dark"):  # these keep the project's UNFOLD["COLORS"]
                continue
            block = re.search(r"html\[data-theme=%s\]\{([^}]*)\}" % re.escape(name), css)
            assert block, f"no Unfold colors for theme {name}"
            yield name, scheme, dict(re.findall(r"(--[\w-]+):([^;]+)", block.group(1)))

    @staticmethod
    def _luminance(color):
        import math

        color = color.strip()
        if color.startswith("#"):
            h = color[1:]
            h = "".join(c * 2 for c in h) if len(h) == 3 else h
            srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
            rgb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
        else:
            L, C, hue = re.fullmatch(r"oklch\(([\d.]+)%\s+([\d.]+)\s+([\d.]+)\)", color).groups()
            L, C, hue = float(L) / 100, float(C), math.radians(float(hue))
            a, b = C * math.cos(hue), C * math.sin(hue)
            l_ = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
            m_ = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
            s_ = (L - 0.0894841775 * a - 1.291485548 * b) ** 3
            rgb = (
                4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
                -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
                -0.0041960863 * l_ - 0.7034186147 * m_ + 1.707614701 * s_,
            )
        r, g, bl = (min(1, max(0, c)) for c in rgb)
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl

    @classmethod
    def _contrast(cls, one, other):
        hi, lo = sorted((cls._luminance(one), cls._luminance(other)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    def test_white_text_on_a_themes_primary_buttons_is_readable(self):
        # retro, coffee, cupcake... gave about 2:1 before: their primary is light. The text is what text-white
        # draws in that theme: var(--color-white), the theme's own if it sets one, else Unfold's
        unfold_white = re.search(r"--color-white:([^;}]+)", self._unfold_css()).group(1)
        for name, _, colors in self._themes():
            text = colors.get("--color-white", unfold_white)
            for weight in (600, 700, 800, 900, 950):
                with self.subTest(theme=name, weight=weight):
                    self.assertGreaterEqual(self._contrast(text, colors[f"--color-primary-{weight}"]), 4.5)

    def test_text_on_a_light_themes_surface_is_readable(self):
        # on the theme's own surface, base-100 (daisyUI's components, --wn-surface), links (text-primary-600) and
        # ordinary text (font-default-light, base-600) must read too. retro gave about 2.2 and 3.4 in 0.4.1.2
        for name, scheme, colors in self._themes():
            if scheme != "light":
                continue
            surface = colors["--wn-surface"]
            for token in ("--color-primary-600", "--color-base-600"):
                with self.subTest(theme=name, token=token):
                    self.assertGreaterEqual(self._contrast(colors[token], surface), 4.5)
            lightness = [float(re.match(r"oklch\(([\d.]+)%", colors[f"--color-base-{w}"]).group(1))
                         for w in (600, 700, 800, 900, 950)]
            with self.subTest(theme=name, base=lightness):
                self.assertEqual(lightness, sorted(lightness, reverse=True))  # important text stays darker

    def test_darker_weights_stay_darker(self):
        # darkened for white text, 600 must not end up as dark as 700 (hover = 700): each weight at least 0.04
        # lighter than the next, down to black
        for name, _, colors in self._themes():
            lightness = [float(re.match(r"oklch\(([\d.]+)%", colors[f"--color-primary-{w}"]).group(1)) / 100
                         for w in (600, 700, 800, 900, 950)]
            for upper, lower in zip(lightness, lightness[1:]):
                with self.subTest(theme=name, lightness=lightness):
                    self.assertTrue(lower == 0 or upper - lower >= 0.04 - 0.0005)

    def test_a_light_theme_names_its_own_surface(self):
        # --wn-surface is a light theme's base-100: Unfold's own cards take it (LightThemeSurfaceTests), and projects
        # that draw their own cards use it too
        css = self.CSS.read_text()
        self.assertNotIn("var(--wn-surface)", css)
        for name, scheme, colors in self._themes():
            with self.subTest(theme=name):
                self.assertNotIn("--color-white", colors)  # text-white is white text on the primary buttons
                if scheme == "light":
                    daisy = re.search(r"\[data-theme=%s\]\{([^}]*)\}" % re.escape(name), css).group(1)
                    base_100 = re.search(r"--ui-color-base-100:([^;]+)", daisy).group(1)
                    self.assertEqual(colors.get("--wn-surface"), base_100)
                else:
                    self.assertNotIn("--wn-surface", colors)


def _css_rules(css):
    """(selector, declarations, layers, media) of every style rule of a stylesheet, minified or not."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    rules, stack, start = [], [], 0
    for i, ch in enumerate(css):
        if ch == "{":
            stack.append(css[start:i].strip())
            start = i + 1
        elif ch == "}":
            body = css[start:i].strip()
            if stack and not stack[-1].startswith("@") and ":" in body:
                rules.append((
                    stack[-1],
                    body,
                    tuple(s.split()[1] for s in stack[:-1] if s.startswith("@layer ")),
                    tuple(s[len("@media"):].strip() for s in stack[:-1] if s.startswith("@media")),
                ))
            if stack:
                stack.pop()
            start = i + 1
        elif ch == ";" and stack and stack[-1].startswith("@") and css[start:i].lstrip().startswith("@"):
            start = i + 1  # a statement such as @layer a, b; or @import
    return rules


def _split_selectors(rules):
    """The same rules, one per selector of a selector list (commas inside parentheses do not split)."""
    out = []
    for selector, body, layers, media in rules:
        depth, start = 0, 0
        for i, ch in enumerate(selector + ","):
            depth += {"(": 1, ")": -1}.get(ch, 0)
            if ch == "," and depth == 0:
                out.append((selector[start:i].strip(), body, layers, media))
                start = i + 1
    return out


def _specificity(selector):
    """(ids, classes, types) of one complex selector: :where() counts nothing, :not()/:is() count their
    argument (a single one here), attribute selectors and pseudo-classes count as classes."""
    s = selector
    while (m := re.search(r":where\(", s)):
        depth, j = 1, m.end()
        while depth:
            depth += {"(": 1, ")": -1}.get(s[j], 0)
            j += 1
        s = s[:m.start()] + s[j:]
    s = re.sub(r":(not|is)\(", " ", s).replace(")", " ")
    s = re.sub(r"\[[^\]]*\]", ".x", s)
    s = re.sub(r"::[\w-]+", " t", s)
    s = re.sub(r"\\.", "_", s)  # escaped characters in class names (.hover\:bg-x)
    ids = len(re.findall(r"#[\w-]", s))
    classes = len(re.findall(r"[.:][\w-]", s))
    types = len(re.findall(r"(?:^|[\s>+~(])([a-z][\w-]*)", s))
    return ids, classes, types


class LightThemeSurfaceTests(SimpleTestCase):
    """Unfold's bg-white cards, fields and tabs, and its <dialog>, take a derived light theme's surface,
    --wn-surface (#115). Unfold's stylesheet loads after the base's, so the rules must win by specificity:
    one step above .bg-white, never above what Unfold paints over bg-white on the same element."""

    CSS = ThemeColorRegressionTests.CSS
    # Unfold's breakpoints (Tailwind's), as the base's rules name them
    BREAKPOINTS = {"sm": "40rem", "md": "48rem", "lg": "64rem", "xl": "80rem", "2xl": "96rem"}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ours = _split_selectors(_css_rules(cls.CSS.read_text()))
        cls.unfold = _split_selectors(_css_rules(ThemeColorRegressionTests._unfold_css()))
        cls.surface = [r for r in cls.ours if "var(--wn-surface" in r[1] and ".bg-white.bg-white" in r[0]]

    @staticmethod
    def _one(rules, selector):
        found = [r for r in rules if r[0] == selector]
        assert len(found) == 1, (selector, found)
        return found[0]

    def test_unfold_loads_after_the_base_stylesheet(self):
        # why specificity, not order, has to decide: skeleton.html links UNFOLD["STYLES"] before its own CSS
        # the template Django really uses: a project or this package overriding it would change the order
        from django.template.loader import get_template

        skeleton = Path(get_template("unfold/layouts/skeleton.html").origin.name).read_text()
        self.assertLess(skeleton.index("{% for style in styles %}"), skeleton.index("unfold/css/styles.css"))

    def test_the_rules_beat_bg_white_and_nothing_painted_over_it(self):
        self.assertEqual(len(self.surface), 1 + len(self.BREAKPOINTS))
        white = self._one(self.unfold, ".bg-white")
        over = [r for r in self.unfold
                if re.fullmatch(r"\.(?:checked|hover|focus|active|group-hover|peer-checked)\\:bg-[^\s,]+", r[0])]
        self.assertTrue(any(r[0].startswith(".checked\\:bg-primary-600") for r in over))
        for selector, body, layers, media in self.surface:
            with self.subTest(selector=selector):
                self.assertEqual(layers, white[2])  # the same layer as Unfold's utilities: never unlayered
                self.assertTrue(selector.startswith(":where(html:not(.dark)) "))  # Unfold's dark mode keeps its own
                self.assertIn("background-color:var(--wn-surface,var(--color-white))", body.replace(" ", ""))
                self.assertGreater(_specificity(selector), _specificity(white[0]))
                for variant in over:  # a tie goes to Unfold, which loads later
                    self.assertLessEqual(_specificity(selector), _specificity(variant[0]), variant[0])

    def test_responsive_backgrounds_keep_unfolds_colour_from_their_breakpoint_up(self):
        # lg:bg-transparent is (0,1,0): left to the plain rule it would lose. Below the breakpoint Unfold paints
        # bg-white, so the surface goes there and only there
        widths = {}
        for selector, _, _, media in self.unfold:
            m = re.match(r"\.(sm|md|lg|xl|\\32 xl)\\:", selector)
            if m and media and media[-1].startswith("(min-width:"):  # also `not print` (md:print variants)
                widths.setdefault(m.group(1).replace("\\32 ", "2"), set()).add(media[-1])
        for name, width in self.BREAKPOINTS.items():
            self.assertEqual(widths[name], {"(min-width:%s)" % width}, name)
        plain = [r for r in self.surface if not r[3]]
        self.assertEqual(len(plain), 1)
        bare = lambda s: re.sub(r'["\\\\]', "", s)  # the minifier drops quotes it does not need, escapes ':'
        for name in self.BREAKPOINTS:
            for token in ("[class^=%s:bg-]" % name, "[class*= %s:bg-]" % name):
                self.assertIn(token, bare(plain[0][0]))  # left out of the plain rule, first token or after a space
        below = {r[3][-1]: r[0] for r in self.surface if r[3]}
        for name, width in self.BREAKPOINTS.items():
            with self.subTest(breakpoint=name):
                selector = bare(below["not all and (min-width:%s)" % width].split(":where(:not(")[0])
                self.assertIn("[class^=%s:bg-]" % name, selector)
                self.assertIn("[class*= %s:bg-]" % name, selector)

    def _beats(self, theirs, ours, layer):
        """Every Unfold rule `theirs` that paints white (.clockbox has two) loses to our `ours`."""
        unfold = [r for r in self.unfold if r[0] == theirs and "background-color:var(--color-white)" in r[1]]
        self.assertTrue(unfold, theirs)
        mine = self._one(self.ours, ":where(html:not(.dark)) " + ours)
        self.assertEqual(mine[2], layer, ours)  # Unfold's layer, or none when Unfold's has none
        self.assertIn("background-color:var(--wn-surface,var(--color-white))", mine[1].replace(" ", ""))
        for rule in unfold:
            self.assertEqual(rule[2], layer, theirs)
            self.assertEqual(mine[3], rule[3], ours)  # the same media (hover:hover for the hover variant)
            self.assertGreater(_specificity(mine[0]), _specificity(rule[0]), ours)
        return unfold[0], mine

    def test_selected_tabs_take_the_surface(self):
        # the selected tab's white (a variant on the tabs' <nav>), its line over the border (fieldsets_tabs.html)
        # and the hover that keeps it white (tab_items.html), in Unfold's utilities layer. No class names in
        # comments here: tailwind scans this package and would build them
        layer = self._one(self.unfold, ".bg-white")[2]
        active = r".\[\&\>\.active\]\:"
        for theirs, ours in (
            (active + "bg-white>.active", active + "bg-white" + active + "bg-white>.active"),
            (active + "after\\:bg-white>.active:after", active + "after\\:bg-white" + active + "after\\:bg-white>.active:after"),
            (active + "hover\\:bg-white>.active:hover", active + "hover\\:bg-white" + active + "hover\\:bg-white>.active:hover"),
        ):
            with self.subTest(selector=theirs):
                unfold, mine = self._beats(theirs, ours, layer)
                self.assertEqual(_specificity(mine[0])[1], _specificity(unfold[0])[1] + 1)  # one step, no more

    def test_select2_and_the_date_and_time_pickers_take_the_surface(self):
        for theirs, ours in (
            (".select2.select2-container", ".select2.select2-container.select2-container"),
            (".select2-container.select2-container--open .select2-dropdown",
             ".select2-container.select2-container--open.select2-container--open .select2-dropdown"),
            (".calendarbox", ".calendarbox.calendarbox"),
            (".clockbox", ".clockbox.clockbox"),
        ):
            with self.subTest(selector=theirs):
                self._beats(theirs, ours, ())

    def test_dialogs_take_the_surface_and_daisyui_modals_keep_theirs(self):
        self._beats("dialog", "dialog:not(.ui-modal)", ())
        modal = self._one(self.ours, "dialog.ui-modal")
        self.assertRegex(modal[1].replace(" ", ""), r"background-color:(transparent|#0000)(;|$)")

    def test_the_projects_light_theme_keeps_white(self):
        # --wn-surface is set by derived light themes only: on `light` the rules fall back to Unfold's white
        css = self.CSS.read_text()
        light = re.findall(r"(?:^|\})([^{}]*\[data-theme=light\][^{}]*)\{([^}]*)\}", css)
        self.assertTrue(light)
        for _, body in light:
            self.assertNotIn("--wn-surface", body)


class AnnouncementContentTests(TestCase):
    def _get(self):
        from whiteneuron.base.views import get_announcement_content
        return get_announcement_content(RequestFactory().get("/announcement/"))

    @override_settings(ANNOUNCEMENT_CONTENT_HTML_FILE="does-not-exist/announcement.html")
    def test_missing_template_returns_empty_content(self):
        with self.assertLogs("whiteneuron.base.views", level="WARNING"):
            response = self._get()
        self.assertEqual((response.status_code, response.content), (200, b""))

    @override_settings(ANNOUNCEMENT_CONTENT_HTML_FILE=None)
    def test_unset_setting_returns_empty_content(self):
        response = self._get()  # used to return None (500)
        self.assertEqual((response.status_code, response.content), (200, b""))


@package_test_settings()
class GuestLoginButtonTests(TestCase):
    FORM = 'id="guest-login-form"'

    def setUp(self):
        self.ACTION = f'action="{reverse("guest_login")}"'
        # AutoGuestLoginMiddleware (if enabled) would log the guest in instead of showing the form
        self.client.cookies["skip_auto_guest"] = "1"

    def _login_page(self, **params):
        page = self.client.get(reverse("admin:login"), params)
        self.assertEqual(page.status_code, 200)
        return page

    def _guest_form(self, page):
        html = page.content.decode()
        start = html.index(self.FORM)
        return html[start:html.index("</form>", start)]

    def test_shown_as_styled_button_with_guest_user(self):
        User.objects.create(username="guest", is_staff=True)
        form = self._guest_form(self._login_page(next="/admin/"))
        self.assertIn('name="next" value="/admin/"', form)
        # the raw <button> used bg-secondary-600, which is not compiled: no background at all
        self.assertIn("bg-base-100", form)
        self.assertNotIn("bg-secondary-600", form)

    def test_hidden_when_guest_cannot_log_in(self):
        # the button used to show regardless; clicking it then did nothing
        self.assertNotContains(self._login_page(), self.ACTION)
        for fields in ({"is_staff": False}, {"is_staff": True, "is_active": False}):
            User.objects.filter(username="guest").delete()
            User.objects.create(username="guest", **fields)
            self.assertNotContains(self._login_page(), self.ACTION)

    def test_guest_login_view(self):
        url = reverse("guest_login")
        response = self.client.post(url, {"next": "/admin/base/user/"}, follow=True)
        # the failure keeps ?next so a password login still lands where the user was going
        self.assertRedirects(response, f"{reverse('admin:login')}?next=/admin/base/user/")
        self.assertContains(response, "Guest login is not available.")

        guest = User.objects.create(username="guest", is_staff=True)
        response = self.client.post(url, {"next": "/admin/"})
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), guest.pk)

    def test_guest_login_view_rejects_unsafe_next(self):
        User.objects.create(username="guest", is_staff=True)
        for next_url in ("https://evil.example/", "http://testserver/admin/"):
            self.client.logout()
            response = self.client.post(reverse("guest_login"), {"next": next_url}, secure=True)
            self.assertRedirects(response, reverse("admin:index"), fetch_redirect_response=False)

    def test_guest_login_view_with_login_required_middleware(self):
        from django.conf import settings
        guest = User.objects.create(username="guest", is_staff=True)
        middleware = [*settings.MIDDLEWARE, "django.contrib.auth.middleware.LoginRequiredMiddleware"]
        with self.settings(MIDDLEWARE=middleware):
            response = self.client.post(reverse("guest_login"), {"next": "/admin/"})
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), guest.pk)

    def test_logged_in_user_can_switch_to_guest(self):
        # the login page renders for any logged-in user without admin access (and for staff after a
        # failed password POST); the button must not just bounce them back
        guest = User.objects.create(username="guest", is_staff=True)
        for user in (User.objects.create_user("plain", password="pw"), User.objects.create_user("staff", is_staff=True)):
            self.client.force_login(user)
            response = self.client.post(reverse("guest_login"), {"next": "/admin/"})
            self.assertRedirects(response, "/admin/", fetch_redirect_response=False)
            self.assertEqual(int(self.client.session["_auth_user_id"]), guest.pk)
        self.client.force_login(User.objects.get(username="plain"))
        self.assertContains(self._login_page(), self.FORM)

    def test_session_write_error_shows_message(self):
        # database-backed sessions on a read-only database fail inside login(), before request.user is set
        from django.db import OperationalError

        User.objects.create(username="guest", is_staff=True)
        with mock.patch("whiteneuron.base.utils.login", side_effect=OperationalError("readonly")):
            with self.assertLogs("whiteneuron.base.views", level="ERROR"):
                response = self.client.post(reverse("guest_login"), {"next": "/admin/"}, follow=True)
        self.assertRedirects(response, f"{reverse('admin:login')}?next=/admin/")
        self.assertContains(response, "Guest login is not available.")

    def test_lookup_error_does_not_break_login_page(self):
        from django.db import DatabaseError

        with mock.patch("whiteneuron.base.utils.User.objects.filter", side_effect=DatabaseError):
            with self.assertLogs("whiteneuron.base.utils", level="ERROR"):
                page = self._login_page()
        self.assertNotContains(page, self.ACTION)
        self.assertContains(page, 'id="login-form"')

    def test_guest_login_with_read_only_database(self):
        # demo mode: saving last_login fails after the session is set; the guest is still logged in
        from django.contrib.auth.models import update_last_login
        from django.contrib.auth.signals import user_logged_in
        from django.db import OperationalError

        def readonly(**kwargs):
            raise OperationalError("attempt to write a readonly database")

        guest = User.objects.create(username="guest", is_staff=True)
        # Django connects update_last_login with this dispatch_uid; swap it for a failing save
        self.assertTrue(user_logged_in.disconnect(dispatch_uid="update_last_login"))
        user_logged_in.connect(readonly, dispatch_uid="update_last_login")
        try:
            with self.assertLogs("whiteneuron.base.utils", level="WARNING"):
                response = self.client.post(reverse("guest_login"), {"next": "/admin/base/user/"})
        finally:
            user_logged_in.disconnect(dispatch_uid="update_last_login")
            user_logged_in.connect(update_last_login, dispatch_uid="update_last_login")
        self.assertRedirects(response, "/admin/base/user/", fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), guest.pk)


    def _with_logged_in_receiver(self, receiver):
        from django.contrib.auth.signals import user_logged_in

        user_logged_in.connect(receiver, dispatch_uid="test_guest_receiver")
        self.addCleanup(user_logged_in.disconnect, dispatch_uid="test_guest_receiver")

    def test_other_database_errors_are_not_swallowed(self):
        # only the read-only last_login failure is tolerated; e.g. an IntegrityError from a
        # user_logged_in receiver used to be logged as "read-only database?" and the login kept
        from django.db import IntegrityError

        def broken(**kwargs):
            raise IntegrityError("duplicate key")

        User.objects.create(username="guest", is_staff=True)
        self._with_logged_in_receiver(broken)
        with self.assertLogs("whiteneuron.base.views", level="ERROR"):
            response = self.client.post(reverse("guest_login"), {"next": "/admin/"}, follow=True)
        self.assertRedirects(response, f"{reverse('admin:login')}?next=/admin/")
        self.assertContains(response, "Guest login is not available.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_failed_switch_keeps_current_session(self):
        # DB-backed sessions on a read-only DB: login() flushes, then the delete fails. The user
        # must stay logged in (no 500 from SessionMiddleware saving the emptied session)
        from django.db import OperationalError
        from whiteneuron.base import utils

        User.objects.create(username="guest", is_staff=True)
        plain = User.objects.create_user("plain", password="pw")
        self.client.force_login(plain)

        def flush_then_fail(request, *args, **kwargs):
            request.session.clear()
            raise OperationalError("attempt to write a readonly database")

        with mock.patch.object(utils, "login", flush_then_fail), self.assertLogs("whiteneuron.base.views", level="ERROR"):
            response = self.client.post(reverse("guest_login"), {"next": "/admin/"})
        self.assertRedirects(response, f"{reverse('admin:login')}?next=/admin/", fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), plain.pk)


    @override_settings(SESSION_ENGINE="django.contrib.sessions.backends.db")
    def test_failed_switch_with_db_sessions_keeps_user_logged_in(self):
        # flush() deletes the old session row: the restored data must be saved under a new key
        from django.db import IntegrityError

        def broken(**kwargs):
            raise IntegrityError("duplicate key")

        User.objects.create(username="guest", is_staff=True)
        plain = User.objects.create_user("plain", password="pw")
        self.client.force_login(plain)
        self._with_logged_in_receiver(broken)
        with self.assertLogs("whiteneuron.base.views", level="ERROR"):
            self.client.post(reverse("guest_login"), {"next": "/admin/"})
        self.assertEqual(int(self.client.session["_auth_user_id"]), plain.pk)


    @override_settings(SESSION_ENGINE="django.contrib.sessions.backends.db")
    def test_failed_login_keeps_anonymous_session_data(self):
        # cycle_key() moves the data to a new key and deletes the old row; the new key must be saved
        from django.db import IntegrityError

        def broken(**kwargs):
            raise IntegrityError("duplicate key")

        User.objects.create(username="guest", is_staff=True)
        session = self.client.session
        session["cart"] = [1, 2]
        session.save()
        self.client.cookies["sessionid"] = session.session_key
        self._with_logged_in_receiver(broken)
        with self.assertLogs("whiteneuron.base.views", level="ERROR"):
            self.client.post(reverse("guest_login"))
        self.assertEqual(self.client.session.get("cart"), [1, 2])
        self.assertNotIn("_auth_user_id", self.client.session)


@package_test_settings()
class AutoGuestLoginMiddlewareTests(TestCase):
    def _call(self, path):
        from django.contrib.auth.models import AnonymousUser
        from django.contrib.sessions.backends.signed_cookies import SessionStore
        from django.http import HttpResponse
        from whiteneuron.base.middleware import AutoGuestLoginMiddleware

        request = RequestFactory().get(path)
        request.user, request.session = AnonymousUser(), SessionStore()
        return request, AutoGuestLoginMiddleware(lambda r: HttpResponse("page"))(request)

    def test_next_is_a_url_not_a_route_name(self):
        # redirect() used to reverse() ?next as a URL name: NoReverseMatch on ?next=foo
        guest = User.objects.create(username="guest", is_staff=True)
        request, response = self._call("/admin/login/?next=foo")
        self.assertEqual((response.status_code, response["Location"]), (302, "foo"))
        self.assertEqual(request.user, guest)

    def test_unsafe_next_is_ignored(self):
        User.objects.create(username="guest", is_staff=True)
        request, response = self._call("/admin/login/?next=https://evil.example/")
        self.assertEqual(response.content, b"page")

    def test_failed_auto_login_does_not_loop(self):
        # request.user stayed the guest after a failed login: the admin login view redirected to
        # /admin/, which sent the anonymous user back to the login page, forever
        from django.contrib.auth.signals import user_logged_in
        from django.db import IntegrityError

        def broken(**kwargs):
            raise IntegrityError("duplicate key")

        User.objects.create(username="guest", is_staff=True)
        user_logged_in.connect(broken, dispatch_uid="test_auto_guest_receiver")
        self.addCleanup(user_logged_in.disconnect, dispatch_uid="test_auto_guest_receiver")
        with self.assertLogs("whiteneuron.base.middleware", level="ERROR"):
            request, response = self._call("/admin/login/?next=/admin/")
        self.assertEqual(response.content, b"page")
        self.assertFalse(request.user.is_authenticated)

        # end to end, with the middleware where settings put it: the login page renders
        from django.conf import settings

        middleware = [m for m in settings.MIDDLEWARE if not m.endswith("AutoGuestLoginMiddleware")]
        middleware.insert(
            middleware.index("django.contrib.auth.middleware.AuthenticationMiddleware") + 1,
            "whiteneuron.base.middleware.AutoGuestLoginMiddleware",
        )
        with self.settings(MIDDLEWARE=middleware), self.assertLogs("whiteneuron.base.middleware", level="ERROR"):
            page = self.client.get(reverse("admin:login"), {"next": "/admin/"})
        self.assertEqual(page.status_code, 200)


class CKEditorCustomCssTests(SimpleTestCase):
    # CKEditor's fixed light colors that stay readable in dark mode: accents, translucent overlays,
    # self-contained badges and tooltips; <mark> highlights get dark text from the browser (MarkText)
    READABLE_IN_DARK = {
        "--ck-color-base-action", "--ck-color-base-active", "--ck-color-base-active-focus",
        "--ck-color-base-error", "--ck-color-base-focus", "--ck-color-button-action-active-background",
        "--ck-color-button-action-disabled-background", "--ck-color-button-action-hover-background",
        "--ck-color-button-cancel", "--ck-color-button-save", "--ck-color-color-grid-check-icon",
        "--ck-color-image-upload-icon", "--ck-color-image-upload-icon-background", "--ck-color-light-red",
        "--ck-color-switch-button-off-background", "--ck-color-switch-button-off-hover-background",
        "--ck-color-switch-button-on-hover-background", "--ck-color-upload-bar-background",
        "--ck-color-upload-placeholder-loader", "--ck-color-widget-hover-border",
        "--ck-html-embed-source-disabled-color", "--ck-show-blocks-border-color",
        # translucent
        "--ck-color-focus-disabled-shadow", "--ck-color-focus-error-shadow", "--ck-color-link-fake-selection",
        "--ck-color-switch-button-inner-shadow", "--ck-color-table-focused-cell-background",
        "--ck-content-color-mention-background", "--ck-dialog-overlay-background-color",
        "--ck-table-selected-cell-background",
        # badges and tooltips with their own background
        "--ck-color-resizer-tooltip-background", "--ck-color-resizer-tooltip-text",
        "--ck-evaluation-badge-background", "--ck-evaluation-badge-text-color",
        "--ck-powered-by-background", "--ck-powered-by-text-color",
        # highlights: find results get dark text from a rule, markers from the browser
        "--ck-color-highlight-background", "--ck-content-highlight-marker-blue",
        "--ck-content-highlight-marker-green", "--ck-content-highlight-marker-pink",
        "--ck-content-highlight-marker-yellow", "--ck-content-highlight-pen-green",
        "--ck-content-highlight-pen-red",
    }

    @staticmethod
    def _read(package, path):
        return (Path(package.__file__).parent / path).read_text(encoding="utf-8")

    def setUp(self):
        import whiteneuron

        # the packaged file itself: staticfiles finders may return a project's file of the same name
        self.css = self._read(whiteneuron, "static/base/css/ckeditor5.css")

    def test_packaged_css_is_plain_css(self):
        # django-ckeditor-5 links CKEDITOR_5_CUSTOM_CSS as-is: the file used to be Tailwind source, so
        # browsers dropped every @apply rule and theme() left the editor transparent (unreadable in dark mode)
        source_only = (
            "@apply", "theme(", "@custom-variant", "@tailwind", "@theme", "@utility", "@variant",
            "@source", "@plugin", "@reference", "--alpha(", "--spacing(",
        )
        for token in source_only:
            self.assertNotIn(token, self.css)
        self.assertIn("--ck-color-base-background", self.css)

    def test_dark_mode_covers_ckeditor_light_colors(self):
        # CKEditor's fixed light colors (not derived from --ck-color-base-*) must be overridden for dark
        # mode or reviewed above, so a django-ckeditor-5 upgrade that adds one fails here
        import django_ckeditor_5

        ckeditor_css = self._read(django_ckeditor_5, "static/django_ckeditor_5/dist/styles.css")
        fixed = {
            name
            for block in re.findall(r":root\{([^}]*)\}", ckeditor_css)
            for name, value in re.findall(r"(--ck-[\w-]+):([^;]+)", block)
            if re.match(r"\s*(#[0-9a-f]{3,8}\b|rgba?\(|hsla?\()", value, re.I) and "var(" not in value
        }
        self.assertGreater(len(fixed), 50)  # the parse still finds CKEditor's variables
        dark = re.search(r"html\.dark \{([^}]*)\}", self.css).group(1)
        overridden = set(re.findall(r"(--ck-[\w-]+):", dark))
        self.assertEqual(sorted(fixed - overridden - self.READABLE_IN_DARK), [])
