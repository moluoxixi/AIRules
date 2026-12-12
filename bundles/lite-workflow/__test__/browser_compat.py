"""Chromium acceptance against the real local reader, with external requests denied.

Install the test harness during CI preparation, before offline execution:
  python -m pip install playwright==1.62.0
  python -m playwright install chromium
Then: python -B bundles/lite-workflow/__test__/browser_compat.py -v

RF_COMPAT_CHROMIUM may select an already installed Chromium for local review.
The shipped reader needs neither Playwright nor a project npm installation.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
from runpy import run_path
import unittest
from urllib.parse import parse_qs, quote, urljoin, urlsplit

from playwright.sync_api import expect, sync_playwright

from reader_compat_support import ReaderSession, tree_snapshot


class ChromiumEnvironment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        launch = {"headless": True, "args": ["--disable-background-networking"]}
        if os.environ.get("RF_COMPAT_CHROMIUM"):
            launch["executable_path"] = os.environ["RF_COMPAT_CHROMIUM"]
        cls.browser = cls.playwright.chromium.launch(**launch)
        cls.addClassCleanup(cls.browser.close)
        print(json.dumps({"browser": "chromium", "version": cls.browser.version}))



class ReaderBrowserCompatibility(ChromiumEnvironment):
    def setUp(self):
        self.session = ReaderSession().fixture()
        self.addCleanup(self.session.close)
        html, self.model = self.session.task_pair()
        self.task_directory = html.parent.relative_to(self.session.project).as_posix()
        entry = self.session.project / self.session.entry
        entry.write_bytes(entry.read_bytes() + (
            "\n[旧任务](../../" + quote(html.relative_to(self.session.project).as_posix(), safe="/") + ")\n"
        ).encode("utf-8"))
        self.expected_project = tree_snapshot(self.session.project)
        self.expected_skill = tree_snapshot(self.session.skill)
        self.session.start()
        # Playwright's built-in SW blocker reads navigator.serviceWorker in
        # sandboxed opaque-origin frames, producing a harness SecurityError.
        # Block registration before scripts instead, leaving iframe isolation
        # intact and recording every attempted registration as a failure.
        self.context = self.browser.new_context(service_workers="allow", viewport={"width": 1280, "height": 800})
        self.addCleanup(self.context.close)
        self.context.set_default_timeout(5000)
        self.context.set_default_navigation_timeout(10000)
        self.external = []
        self.page_errors = []
        self.failed_assets = []
        self.context.expose_binding("__rfOfflineWorkerDenied", lambda _source, url: self.external.append("service-worker:" + url))
        self.context.add_init_script("""(() => {
          let container;
          try { container = navigator.serviceWorker; } catch { return; }
          if (!container) return;
          Object.defineProperty(Object.getPrototypeOf(container), 'register', {
            configurable: false,
            writable: false,
            value: async function(url) {
              await window.__rfOfflineWorkerDenied(String(url));
              throw new Error('RF_COMPAT_SERVICE_WORKER_DENIED');
            }
          });
        })();""")
        self.context.on("serviceworker", lambda worker: self.external.append("unexpected-worker:" + worker.url))

        def route(request):
            url = request.request.url
            parsed = urlsplit(url)
            if parsed.scheme == "http" and parsed.netloc == urlsplit(self.session.url).netloc:
                request.continue_()
            else:
                self.external.append(url)
                request.abort("internetdisconnected")

        def socket_route(socket):
            self.external.append(socket.url)
            socket.close(code=1008, reason="offline compatibility test")

        self.context.route("**/*", route)
        self.context.route_web_socket("**/*", socket_route)
        # Prove the guard is active before any application page exists. Reset
        # only this deliberately induced violation, never application failures.
        probe = self.context.new_page()
        probe_url = self.session.url + "/__compat_guard_probe"
        self.context.route(probe_url, lambda request: request.fulfill(
            status=200, content_type="text/html", body="<!doctype html><title>Guard self-test</title>"))
        probe.goto(probe_url)
        result = probe.evaluate("async () => { try { await fetch('https://reader-offline.invalid/probe'); return false; } catch { return true; } }")
        self.assertTrue(result)
        self.assertEqual(self.external, ["https://reader-offline.invalid/probe"])
        denied = probe.evaluate("async () => { try { await navigator.serviceWorker.register('/guard-probe-sw.js'); return ''; } catch(e) { return e.message; } }")
        self.assertEqual(denied, "RF_COMPAT_SERVICE_WORKER_DENIED")
        self.assertEqual(self.external[-1], "service-worker:/guard-probe-sw.js")
        self.external.clear()
        probe.close()
        self.context.unroute(probe_url)

        def watch(page):
            page.on("pageerror", lambda error: self.page_errors.append(str(error)))
            page.on("response", lambda response: self.failed_assets.append(
                (response.status, response.url)) if "/assets/" in response.url and response.status >= 400 else None)
            page.on("requestfailed", lambda request: self.failed_assets.append(
                (request.failure, request.url)) if "/assets/" in request.url else None)

        self.context.on("page", watch)
        self.page = self.context.new_page()
        self.page.goto(self.session.url, wait_until="domcontentloaded")
        expect(self.page.locator("#page-title")).to_have_text("门店业务入口")

    def tearDown(self):
        # Every test intentionally mutating its fixture refreshes the expected
        # snapshot itself; all reader/browser activity must be read-only.
        self.context.close()
        self.session.stop()
        self.assertEqual(tree_snapshot(self.session.project), self.expected_project)
        self.assertEqual(tree_snapshot(self.session.skill), self.expected_skill)
        self.session.assert_offline()
        self.assertEqual(self.external, [], "Reader or embedded task attempted a non-local request")
        self.assertEqual(self.page_errors, [])
        self.assertEqual(self.failed_assets, [])

    def search(self, value):
        self.page.locator("#search-input").fill(value)
        expect(self.page.locator("#page-title")).to_have_text("查找“" + value + "”")

    def refresh(self):
        # The product exposes aria-busy, not a disabled button. Waiting only
        # for enabled would race the catalog/render update and lose a query.
        with self.page.expect_response(lambda response: response.url == self.session.url + "/api/catalog") as result:
            self.page.locator("#refresh-button").click()
        self.assertEqual(result.value.status, 200)
        expect(self.page.locator("#refresh-button")).not_to_have_attribute("aria-busy", "true")

    def test_unicode_navigation_mermaid_sources_search_theme_and_narrow_viewport(self):
        page = self.page
        page.locator("#navigation").get_by_role("link", name="库存规则", exact=True).click()
        expect(page.locator("#page-title")).to_contain_text("库存 回读")
        expect(page.locator("#article")).to_contain_text("七天内重新读取库存")
        expect(page.locator("#article figure.diagram svg")).to_be_visible()
        expect(page.locator("#article figure.diagram svg")).to_contain_text("回读")
        self.assertIn("%23", page.url)
        self.assertIn("%25", page.url)

        # Source bytes and hashes must correspond to BOM+CRLF input, not a
        # normalized substitute produced by a renderer or test fixture.
        page.locator("#source-button").click()
        expect(page.locator("#source-dialog")).to_be_visible()
        expect(page.locator("#source-content")).to_contain_text("# [现状] 库存 `回读`")
        raw = (self.session.project / self.session.document_path).read_bytes()
        href = page.locator("#source-original").get_attribute("href")
        self.assertEqual(parse_qs(urlsplit(href).query)["sha256"], [hashlib.sha256(raw).hexdigest()])
        route = urlsplit(urljoin(self.session.url, href))
        self.assertEqual(self.session.get(route.path + "?" + route.query)[:2], (200, raw))
        page.locator("#close-source").click()
        page.locator("#article").get_by_role("link", name="回读证据", exact=True).click()
        expect(page.locator("#source-content")).to_contain_text("回读证据：库存为七")
        href = page.locator("#source-original").get_attribute("href")
        raw_source = (self.session.project / self.session.source_path).read_bytes()
        route = urlsplit(urljoin(self.session.url, href))
        self.assertEqual(self.session.get(route.path + "?" + route.query)[:2], (200, raw_source))
        page.locator("#close-source").click()

        before = page.locator("html").get_attribute("data-theme")
        page.locator("#theme-button").click()
        expect(page.locator("html")).to_have_attribute("data-theme", "light" if before == "dark" else "dark")
        expect(page.locator("#article figure.diagram svg")).to_be_visible()

        self.search("七天")
        expect(page.locator("#article .search-card")).to_have_count(1)
        expect(page.locator("#article .search-card")).to_contain_text("库存 回读")
        page.set_viewport_size({"width": 450, "height": 930})
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
        page.locator("#mobile-menu").click()
        expect(page.locator("#mobile-menu")).to_have_attribute("aria-expanded", "true")
        page.get_by_role("button", name="收起目录", exact=True).click()
        expect(page.locator("#mobile-menu")).to_have_attribute("aria-expanded", "false")

    def test_search_revalidates_changed_bytes_and_refreshes_explicitly(self):
        self.search("七天")
        expect(self.page.locator("#article .search-card")).to_have_count(1)
        target = self.session.project / self.session.document_path
        target.write_bytes(target.read_bytes().replace("七天".encode(), "十四天".encode()))
        self.expected_project = tree_snapshot(self.session.project)
        self.search("七天库存")
        expect(self.page.locator("#article .search-card")).to_have_count(0)
        expect(self.page.locator("#article")).to_contain_text("没有找到匹配内容")
        expect(self.page.locator("#notice")).to_be_visible()
        expect(self.page.locator("#notice")).to_contain_text("查询结果可能不完整")
        self.page.locator("#article .reading-details summary").click()
        expect(self.page.locator("#article .reading-details")).to_contain_text(self.session.document_path)
        expect(self.page.locator("#article .reading-details")).to_contain_text("刷新")
        self.refresh()
        self.search("十四天")
        expect(self.page.locator("#article .search-card")).to_have_count(1)
        expect(self.page.locator("#article .search-card")).to_contain_text("十四天")

    def test_legacy_task_frame_raw_model_and_versioned_permalink(self):
        page = self.page
        page.locator("#task-view").click()
        expect(page.locator("#page-title")).to_have_text("需求全景图与变更记录")
        page.locator("#article").get_by_role("link", name="旧库存任务", exact=True).click()
        frame = page.locator("iframe.original-task-frame")
        expect(frame).to_have_attribute("sandbox", "allow-scripts")
        expect(page.frame_locator("iframe.original-task-frame").locator("h1")).to_have_text("旧库存任务")
        original = page.locator("#page-links").get_by_role("link", name=re.compile("原网页"))
        old_href = original.get_attribute("href")
        old_route = urlsplit(urljoin(self.session.url, old_href))
        self.assertRegex(old_route.path, r"^/task-page/[0-9a-f]{64}/[0-9a-f]{64}/")
        page.locator("#page-links").get_by_role("link", name="AI 记录", exact=True).click()
        expect(page.locator("#source-dialog")).to_be_visible()
        expect(page.locator("#source-content")).to_contain_text('"revision": 7')
        model_href = page.locator("#source-original").get_attribute("href")
        model_route = urlsplit(urljoin(self.session.url, model_href))
        self.assertRegex(model_route.path, r"^/task-page/[0-9a-f]{64}/[0-9a-f]{64}/")
        self.assertEqual(self.session.get(model_route.path)[:2], (200, self.model.read_bytes()))
        page.locator("#close-source").click()

        # Test fixture writes a new pair. The old copy/open-in-new-tab address
        # must refuse mixing generations, while an explicit refresh recovers.
        self.session.task_pair(self.task_directory, revision=8)
        self.expected_project = tree_snapshot(self.session.project)
        self.assertEqual(self.session.get(old_route.path)[0], 409)
        self.assertEqual(self.session.get(model_route.path)[0], 409)
        self.refresh()
        expect(page.frame_locator("iframe.original-task-frame").locator("h1")).to_have_text("旧库存任务")
        expect(original).not_to_have_attribute("href", old_href)
        new_href = original.get_attribute("href")
        self.assertEqual(self.session.get(urlsplit(new_href).path)[0], 200)
        page.locator("#page-links").get_by_role("link", name="AI 记录", exact=True).click()
        expect(page.locator("#source-content")).to_contain_text('"revision": 8')

    def test_linked_archive_is_distinguished_from_the_active_card_with_the_same_id(self):
        tools = run_path(str(self.session.skill / 'scripts/panorama.py'))
        reference = '../../archive/previous/handbook.html'
        active, archived = '现行折扣规则', '前版折扣规则'
        for folder, title, source in [('active/current', active, reference), ('archive/previous', archived, '旧回执')]:
            card = '.requirements/' + folder + '/'
            model = tools['make_model']({'id': 'discount', 'title': title, 'goal': title,
                                         'raw_request': title, 'source': source})
            self.session.write(card + 'model.json', json.dumps(model, ensure_ascii=False))
            self.session.write(card + 'handbook.html', tools['render'](model))
        self.expected_project = tree_snapshot(self.session.project)
        self.refresh()
        page = self.page
        page.locator('#task-view').click()
        for region in ('#article', '#navigation'):
            expect(page.locator(region).get_by_role('link', name=active, exact=True)).to_be_visible()
            expect(page.locator(region).get_by_role('link', name='已归档 · ' + archived, exact=True)).to_be_visible()
        expect(page.locator('body')).not_to_contain_text('多个入口')
        # Match the frame's own document. The parent title can appear before
        # the versioned card has been fetched, especially on a busy host.
        with page.expect_response(lambda r: r.request.resource_type == 'document'
                                  and urlsplit(r.url).path.endswith('/active/current/handbook.html')) as opening:
            page.locator('#article').get_by_role('link', name=active, exact=True).click()
        self.assertEqual(opening.value.status, 200)
        frame = page.frame_locator('iframe.original-task-frame')
        expect(frame.locator('h1')).to_have_text(active)
        expect(page.locator('#document-kind')).to_be_hidden()
        frame.locator('#overview').get_by_role('link', name=reference, exact=True).click()
        expect(frame.locator('h1')).to_have_text(archived)
        page.locator('#context').get_by_text('来源与证据', exact=True).click()
        page.locator('#context').get_by_role('link', name='已归档 · ' + reference, exact=True).click()
        expect(page.locator('#page-title')).to_have_text(archived)
        expect(page.locator('#document-kind')).to_be_visible()
        expect(page.locator('#document-kind')).to_have_text('已归档')
        page.locator('#page-links').get_by_role('link', name='AI 记录', exact=True).click()
        expect(page.locator('#source-content')).to_contain_text(archived)

    def test_older_card_shows_current_source_from_both_identical_references(self):
        tools = run_path(str(self.session.skill / 'scripts/panorama.py'))
        reference = '../../../evidence/receipt.txt'
        model = tools['make_model']({'id': 'archived-proof', 'title': '历史核验', 'goal': '核对回执',
            'raw_request': '检查回读', 'source': reference,
            'records': [{'id': 'check', 'kind': 'verification', 'title': '保存回读', 'detail': '当时已回读',
                         'sources': [reference]}]})
        model['work']['records'][0].pop('sourceBindings', None)
        card = '.requirements/active/archived-proof/'
        self.session.write(card + 'model.json', json.dumps(model))
        self.session.write(card + 'handbook.html', tools['render'](model))
        self.session.write('evidence/receipt.txt', '最近一次回执')
        self.expected_project = tree_snapshot(self.session.project)
        self.refresh()
        self.page.locator('#task-view').click()
        self.page.locator('#article').get_by_role('link', name='历史核验', exact=True).click()
        frame = self.page.frame_locator('iframe.original-task-frame')
        for section in ('#overview', '#record-check'):
            with self.subTest(section=section):
                if section == '#record-check':
                    self.refresh()
                    frame.locator('#record-check summary').click()
                frame.locator(section).get_by_role('link', name=reference, exact=True).click()
                expect(frame.locator('main')).to_contain_text('历史观察未保存原件摘要')
                frame.get_by_role('link', name='查看当前文件', exact=True).click()
                expect(frame.locator('body')).to_contain_text('最近一次回执')

    def test_pdf_downloads_and_patch_text_from_markdown_and_panorama(self):
        page = self.page
        pdf = (b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n'
               b'2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n'
               b'3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] >>\nendobj\n'
               b'xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n'
               b'0000000115 00000 n \ntrailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n186\n%%EOF\n')
        path = 'evidence/回读凭据.pdf'
        delta = '--- old.txt\n+++ new.txt\n@@ -1 +1 @@\n-old\n+<sample>\n'
        self.session.write(path, pdf)
        self.session.write('evidence/change.patch', delta)
        entry = self.session.project / self.session.entry
        entry.write_bytes(entry.read_bytes() + ('\n[PDF 回执](../../' + quote(path) + ')\n'
                          '[差异](../../evidence/change.patch)\n').encode())
        ref = '../../../' + path
        draft = {'id': 'receipt', 'title': '交付回执', 'goal': '回读', 'raw_request': '回读',
                 'source': '../../../evidence/change.patch', 'records': [{'id': 'result', 'kind': 'verification',
                 'title': '回读 PDF', 'detail': '合成回执', 'sources': [ref]}]}
        draft_file = self.session.base / 'pdf.json'
        draft_file.write_text(json.dumps(draft))
        run_path(str(self.session.skill / 'scripts/panorama.py'))['publish'](
            'create', self.session.project / '.requirements/active/receipt', draft_file, project=self.session.project)
        self.expected_project = tree_snapshot(self.session.project)
        self.refresh()

        def download(host, link):
            with host.expect_download() as result:
                link.click()
            self.assertEqual(result.value.suggested_filename, '回读凭据.pdf')
            self.assertEqual(Path(result.value.path()).read_bytes(), pdf)

        page.locator('#article').get_by_role('link', name='差异', exact=True).click()
        expect(page.locator('#source-content')).to_have_text(delta)
        page.locator('#close-source').click()
        page.locator('#article').get_by_role('link', name='PDF 回执', exact=True).click()
        expect(page.locator('#source-content iframe, #source-content embed, #source-content object')).to_have_count(0)
        download(page, page.get_by_role('link', name='下载 PDF 原件'))
        page.locator('#close-source').click()
        page.locator('#task-view').click()
        page.locator('#article').get_by_role('link', name='交付回执', exact=True).click()
        frame = page.frame_locator('iframe.original-task-frame')
        frame.locator('#record-result summary').click()
        frame.get_by_role('link', name=ref, exact=True).click()
        expect(page.locator('#source-dialog')).to_be_visible()
        expect(page.locator('#source-hash')).to_have_attribute('title', hashlib.sha256(pdf).hexdigest())
        download(page, page.get_by_role('link', name='下载 PDF 原件'))
        page.locator('#close-source').click()
        original = self.context.new_page()
        original.goto(urljoin(self.session.url, page.locator('#page-links a').first.get_attribute('href')))
        original.locator('#record-result summary').click()
        original.get_by_role('link', name=ref, exact=True).click()
        download(original, original.get_by_role('link', name='下载此版本的 PDF'))
        original.close()
        page.locator('#context').get_by_text('来源与证据', exact=True).click()
        citation = page.locator('#context').get_by_role('link', name=ref, exact=True)
        citation.click()
        download(page, page.get_by_role('link', name='下载 PDF 原件'))
        page.locator('#close-source').click()
        self.session.write(path, pdf + b'changed')
        self.expected_project = tree_snapshot(self.session.project)
        for link in (frame.get_by_role('link', name=ref, exact=True), citation):
            link.click()
            expect(page.locator('#source-content')).to_contain_text('原件已变更')
            expect(page.locator('#source-original')).to_be_hidden()
            page.locator('#close-source').click()
            expect(frame.locator('#record-result[open]')).to_be_visible()

    def test_mouse_opens_the_same_versioned_image_from_markdown_and_panorama_evidence(self):
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAAD0lEQVR4nGNYxTAzdD8DAAjkAljSjNb3AAAAAElFTkSuQmCC")
        evidence = 'evidence/审核图.png'
        self.session.write(evidence, png)
        self.session.write('evidence/readback.txt', '回读证据：库存为七')
        entry = self.session.project / self.session.entry
        entry.write_bytes(entry.read_bytes() + ('\n![审核图片](../../' + quote(evidence) + ')\n'
                          '![外站图片](https://evidence.invalid/remote.png)\n'
                          '<img src="https://evidence.invalid/raw.png" alt="原始图片">\n').encode())
        tools = run_path(str(self.session.skill / 'scripts/panorama.py'))
        reference = '../../../' + evidence
        draft = {'id': 'review', 'title': '门店审核', 'goal': '读回审核结论',
            'raw_request': '确认审核结果', 'source': '../../../evidence/readback.txt',
            'records': [{'id': 'readback', 'kind': 'verification', 'title': '审核回读', 'detail': '本机观察',
                         'sources': [reference]}]}
        draft_file = self.session.base / 'review.json'
        draft_file.write_text(json.dumps(draft))
        model = tools['publish']('create', self.session.project / '.requirements/active/review', draft_file,
                                 project=self.session.project)
        self.expected_project = tree_snapshot(self.session.project)
        page = self.page
        image_requests = []
        page.on('request', lambda request: image_requests.append(request.url)
                if '/content/' + quote(evidence) in request.url else None)
        self.refresh()

        def open_image(link, expected_key):
            link.click()
            expect(page.locator('#source-dialog')).to_be_visible()
            image = page.locator('#source-content img')
            expect(image).to_have_attribute('alt', evidence)
            expect(image).to_have_js_property('naturalWidth', 2)
            expect(image).to_have_js_property('naturalHeight', 1)
            raw_url = urlsplit(urljoin(self.session.url, page.locator('#source-original').get_attribute('href')))
            self.assertEqual(parse_qs(raw_url.query)[expected_key], [hashlib.sha256(png).hexdigest()])
            self.assertEqual(self.session.get(raw_url.path + '?' + raw_url.query)[:2], (200, png))
            page.locator('#close-source').click()

        image_link = page.locator('#article').get_by_role('link', name='图片：审核图片', exact=True)
        expect(image_link).to_be_visible()
        expect(page.locator('#article img')).to_have_count(0)
        self.assertEqual(image_requests, [])
        open_image(image_link, 'sha256')
        self.assertTrue(image_requests)
        page.locator('#task-view').click()
        page.locator('#article').get_by_role('link', name='门店审核', exact=True).click()
        page.locator('#context').get_by_text('来源与证据', exact=True).click()
        citation = page.locator('#context').get_by_role('link', name=reference, exact=True)
        open_image(citation, 'rf_sha256')
        frame = page.frame_locator('iframe.original-task-frame')
        frame.locator('#record-readback summary').click()
        inner = frame.get_by_role('link', name=reference, exact=True)
        inner_url = inner.evaluate('(a) => a.href')
        self.assertEqual(self.session.get(inner_url.removeprefix(self.session.url))[:2], (200, png))
        open_image(inner, 'rf_sha256')
        self.session.write(evidence, png + b'changed')
        self.expected_project = tree_snapshot(self.session.project)
        citation.click()
        expect(page.locator('#source-content')).to_contain_text('原件已变更')
        expect(page.locator('#source-content img')).to_have_count(0)
        expect(page.locator('#source-original')).to_be_hidden()
        page.locator('#close-source').click()
        with page.expect_response(lambda response: response.url == inner_url) as replaced:
            inner.click()
        self.assertEqual(replaced.value.status, 409)
        expect(page.locator('#source-content')).to_contain_text('原件已变更')
        expect(page.locator('#source-original')).to_be_hidden()
        page.locator('#close-source').click()
        expect(frame.locator('#record-readback[open]')).to_be_visible()
        self.refresh()
        page.locator('#context').get_by_text('来源与证据', exact=True).click()
        expect(page.locator('#context')).to_contain_text('原件已变更')
        expect(citation).to_have_count(0)
        page.locator('#context').get_by_role('link', name=model['work']['source'], exact=True).click()
        expect(page.locator('#source-content')).to_contain_text('回读证据：库存为七')


if __name__ == "__main__":
    unittest.main()
