"""Tests for the superuser panel: backup all tenants, restore a tenant, GitHub push logbook."""
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounting import platform_ops
from accounting.models import (
    Customer, GitHubPushLog, PlatformBackupBatch, Tenant, TenantBackupLog, TenantRestoreLog,
)


_RealThread = threading.Thread


class _SyncThread(_RealThread):
    """Run the app's 'background' jobs immediately so tests can assert on the result.

    threading.Thread is patched process-wide, so threads started by anything else
    (e.g. subprocess reader threads) must keep behaving like real threads.
    """

    def start(self):
        target = getattr(self, '_target', None)
        if target is not None and getattr(target, '__module__', '').startswith('accounting.'):
            target(*self._args, **self._kwargs)
        else:
            super().start()

class PlatformOpsTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp(prefix='bf_media_')
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        for target in (
            'accounting.platform_ops.threading.Thread',
            'accounting.tenant_backup_pack.threading.Thread',
        ):
            patcher = mock.patch(target, _SyncThread)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target in ('accounting.platform_ops.close_old_connections', 'accounting.tenant_backup_pack.close_old_connections'):
            patcher = mock.patch(target, lambda: None)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.root = User.objects.create_superuser('root', 'root@example.com', 'pw')
        self.alpha = Tenant.objects.create(slug='alpha', name='Alpha Co')
        self.beta = Tenant.objects.create(slug='beta', name='Beta Co')
        Customer.objects.create(tenant=self.alpha, code='A1', name='Alpha Customer 1')
        Customer.objects.create(tenant=self.alpha, code='A2', name='Alpha Customer 2')
        Customer.objects.create(tenant=self.beta, code='B1', name='Beta Customer')

    # ---- backup all ---------------------------------------------------
    def test_backup_all_tenants_creates_one_pack_per_tenant(self):
        batch = platform_ops.start_platform_backup(user=self.root, include_media=False)
        batch.refresh_from_db()
        self.assertEqual(batch.status, PlatformBackupBatch.Status.SUCCESS)
        self.assertEqual((batch.total_tenants, batch.done_count, batch.failed_count), (2, 2, 0))
        logs = TenantBackupLog.objects.filter(batch=batch)
        self.assertEqual(logs.count(), 2)
        for log in logs:
            self.assertEqual(log.status, TenantBackupLog.Status.SUCCESS)
            self.assertEqual(log.trigger, TenantBackupLog.Trigger.PLATFORM)
            path = Path(self.media) / log.relative_path
            self.assertTrue(path.is_file())
            with zipfile.ZipFile(path) as zf:
                self.assertIn('MANIFEST.json', zf.namelist())
                self.assertTrue(any(n.startswith('data/') and n.endswith('.sql') for n in zf.namelist()))

    # ---- restore ------------------------------------------------------
    def _backup_alpha(self):
        batch = platform_ops.start_platform_backup(user=self.root, include_media=False)
        return TenantBackupLog.objects.get(batch=batch, tenant=self.alpha)

    def test_restore_from_server_backup_replaces_current_data_and_keeps_safety_backup(self):
        src = self._backup_alpha()
        Customer.objects.filter(tenant=self.alpha).delete()
        Customer.objects.create(tenant=self.alpha, code='A9', name='Created after backup')
        beta_before = list(Customer.objects.filter(tenant=self.beta).values_list('name', flat=True))

        log = platform_ops.start_tenant_restore(
            tenant=self.alpha, user=self.root, source_backup_log=src, restore_media=False,
        )
        log.refresh_from_db()
        self.assertEqual(log.status, TenantRestoreLog.Status.SUCCESS, log.error_message)
        self.assertGreater(log.inserted_rows, 0)
        names = sorted(Customer.objects.filter(tenant=self.alpha).values_list('name', flat=True))
        self.assertEqual(names, ['Alpha Customer 1', 'Alpha Customer 2'])
        # other tenants are untouched
        self.assertEqual(list(Customer.objects.filter(tenant=self.beta).values_list('name', flat=True)), beta_before)
        # automatic safety backup of the pre-restore state exists and contains the post-backup customer
        pre = log.pre_restore_backup
        self.assertIsNotNone(pre)
        self.assertEqual(pre.trigger, TenantBackupLog.Trigger.PRE_RESTORE)
        self.assertEqual(pre.status, TenantBackupLog.Status.SUCCESS)
        with zipfile.ZipFile(Path(self.media) / pre.relative_path) as zf:
            sql = zf.read([n for n in zf.namelist() if n.endswith('.sql')][0]).decode('utf-8')
        self.assertIn('Created after backup', sql)

    def test_restore_from_uploaded_zip(self):
        src = self._backup_alpha()
        data = (Path(self.media) / src.relative_path).read_bytes()
        Customer.objects.filter(tenant=self.alpha).delete()
        path = platform_ops.save_restore_upload(SimpleUploadedFile('alpha.zip', data))
        log = platform_ops.start_tenant_restore(
            tenant=self.alpha, user=self.root, upload_path=path, upload_name='alpha.zip', restore_media=False,
        )
        log.refresh_from_db()
        self.assertEqual(log.status, TenantRestoreLog.Status.SUCCESS, log.error_message)
        self.assertEqual(Customer.objects.filter(tenant=self.alpha).count(), 2)
        self.assertFalse(path.exists(), 'uploaded temp file must be removed')

    def test_invalid_upload_fails_without_touching_data(self):
        path = platform_ops.save_restore_upload(SimpleUploadedFile('bad.zip', b'this is not a zip'))
        log = platform_ops.start_tenant_restore(
            tenant=self.alpha, user=self.root, upload_path=path, upload_name='bad.zip',
        )
        log.refresh_from_db()
        self.assertEqual(log.status, TenantRestoreLog.Status.FAILED)
        self.assertEqual(Customer.objects.filter(tenant=self.alpha).count(), 2)
        self.assertIsNone(log.pre_restore_backup)

    def test_upload_rejects_other_extensions(self):
        with self.assertRaises(platform_ops.RestoreSourceError):
            platform_ops.save_restore_upload(SimpleUploadedFile('x.exe', b'data'))

    def test_media_restore_blocks_path_traversal(self):
        zpath = Path(self.media) / 'evil.zip'
        with zipfile.ZipFile(zpath, 'w') as zf:
            zf.writestr('media/../outside.txt', 'x')
            zf.writestr('media/ok/inside.txt', 'y')
        with zipfile.ZipFile(zpath) as zf:
            restored = platform_ops._restore_media(zf)
        self.assertEqual(restored, 1)
        self.assertTrue((Path(self.media) / 'ok' / 'inside.txt').is_file())
        self.assertFalse((Path(self.media).parent / 'outside.txt').exists())

    # ---- views --------------------------------------------------------
    def test_panel_is_superuser_only(self):
        url = reverse('platform_panel')
        self.assertEqual(self.client.get(url).status_code, 302)  # anonymous → login
        User.objects.create_user('plain', 'p@example.com', 'pw')
        self.client.login(username='plain', password='pw')
        self.assertEqual(self.client.get(url).status_code, 403)
        src = self._backup_alpha()
        self.assertEqual(self.client.get(reverse('platform_backup_download', args=[src.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('platform_status')).status_code, 403)

    def test_panel_renders_and_download_works_for_superuser(self):
        src = self._backup_alpha()
        self.client.login(username='root', password='pw')
        resp = self.client.get(reverse('platform_panel'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Backup ข้อมูลทุก Tenant')
        self.assertContains(resp, 'alpha')
        dl = self.client.get(reverse('platform_backup_download', args=[src.pk]))
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl['Content-Type'], 'application/zip')

    def test_restore_requires_slug_confirmation(self):
        src = self._backup_alpha()
        Customer.objects.filter(tenant=self.alpha).delete()
        self.client.login(username='root', password='pw')
        self.client.post(reverse('platform_panel'), {
            'action': 'restore', 'tenant_id': self.alpha.pk, 'source': 'backup_log',
            'backup_log_id': src.pk, 'confirm_slug': 'wrong',
        })
        self.assertEqual(TenantRestoreLog.objects.count(), 0)
        self.assertEqual(Customer.objects.filter(tenant=self.alpha).count(), 0)
        self.client.post(reverse('platform_panel'), {
            'action': 'restore', 'tenant_id': self.alpha.pk, 'source': 'backup_log',
            'backup_log_id': src.pk, 'confirm_slug': 'alpha',
        })
        self.assertEqual(TenantRestoreLog.objects.filter(status='success').count(), 1)
        self.assertEqual(Customer.objects.filter(tenant=self.alpha).count(), 2)

    def test_backup_all_via_view(self):
        self.client.login(username='root', password='pw')
        self.client.post(reverse('platform_panel'), {'action': 'backup_all'})
        batch = PlatformBackupBatch.objects.get()
        self.assertEqual(batch.status, PlatformBackupBatch.Status.SUCCESS)
        self.assertFalse(batch.include_media)

    # ---- backup delivery: server / download ZIP / both ----------------
    def _download_batch(self, batch, *, read_all=True):
        self.client.force_login(self.root)
        response = self.client.get(reverse('platform_batch_download', args=[batch.pk]))
        self.assertEqual(response.status_code, 200)
        if read_all:
            # the test client closes the response itself once the stream is exhausted
            body = b''.join(response.streaming_content)
        else:
            from django.db import connection
            iterator = iter(response.streaming_content)
            body = next(iterator)
            # a client that disconnects: close without reading the rest
            # (request_finished must not close the shared test DB connection)
            with mock.patch.object(connection, 'close_if_unusable_or_obsolete'):
                response.close()
        return response, body

    def _packs_on_disk(self, batch):
        from accounting.tenant_backup_pack import resolve_backup_file
        return [bool(resolve_backup_file(log)) for log in TenantBackupLog.objects.filter(batch=batch)]

    def test_delivery_defaults_to_server_and_rejects_unknown_values(self):
        batch = platform_ops.start_platform_backup(user=self.root, include_media=False, delivery='bogus')
        self.assertEqual(batch.delivery, PlatformBackupBatch.Delivery.SERVER)

    def test_download_delivery_zips_all_tenants_then_removes_server_copies(self):
        import io, json
        batch = platform_ops.start_platform_backup(user=self.root, include_media=False, delivery='download')
        self.assertEqual(self._packs_on_disk(batch), [True, True])
        response, body = self._download_batch(batch)
        self.assertEqual(response['Content-Type'], 'application/zip')
        self.assertIn('attachment', response['Content-Disposition'])
        with zipfile.ZipFile(io.BytesIO(body)) as zf:
            names = zf.namelist()
            self.assertIn('BATCH_MANIFEST.json', names)
            self.assertTrue(any(n.startswith('alpha/') and n.endswith('.zip') for n in names))
            self.assertTrue(any(n.startswith('beta/') and n.endswith('.zip') for n in names))
            manifest = json.loads(zf.read('BATCH_MANIFEST.json'))
            self.assertEqual(sorted(t['slug'] for t in manifest['tenants']), ['alpha', 'beta'])
            inner = next(n for n in names if n.startswith('alpha/'))
            with zipfile.ZipFile(io.BytesIO(zf.read(inner))) as pack:   # the pack itself is a valid backup
                self.assertTrue(any(n.startswith('data/') for n in pack.namelist()))
        batch.refresh_from_db()
        self.assertTrue(batch.server_copies_removed)
        self.assertIsNotNone(batch.downloaded_at)
        self.assertEqual(self._packs_on_disk(batch), [False, False])
        self.assertEqual(list(platform_ops.batch_tmp_dir().glob('*.zip')), [])   # temp ZIP cleaned
        # a second download has nothing left and is refused politely
        again = self.client.get(reverse('platform_batch_download', args=[batch.pk]))
        self.assertEqual(again.status_code, 302)

    def test_aborted_download_keeps_server_copies(self):
        batch = platform_ops.start_platform_backup(user=self.root, include_media=False, delivery='download')
        self._download_batch(batch, read_all=False)   # client stopped after the first chunk
        batch.refresh_from_db()
        self.assertFalse(batch.server_copies_removed)
        self.assertIsNone(batch.downloaded_at)
        self.assertEqual(self._packs_on_disk(batch), [True, True])
        self.assertEqual(list(platform_ops.batch_tmp_dir().glob('*.zip')), [])

    def test_both_delivery_downloads_zip_and_keeps_server_copies(self):
        batch = platform_ops.start_platform_backup(user=self.root, include_media=False, delivery='both')
        self._download_batch(batch)
        batch.refresh_from_db()
        self.assertFalse(batch.server_copies_removed)
        self.assertIsNotNone(batch.downloaded_at)
        self.assertEqual(self._packs_on_disk(batch), [True, True])

    def test_unwritable_tmp_dir_falls_back_instead_of_failing(self):
        batch = platform_ops.start_platform_backup(user=self.root, include_media=False, delivery='download')
        with mock.patch('os.access', return_value=False):
            tmp = platform_ops.batch_tmp_dir()
        self.assertNotIn('tenant_backups', str(tmp))   # system temp dir, not the media folder
        with mock.patch('accounting.platform_ops.batch_tmp_dir', return_value=tmp):
            self._download_batch(batch)
        self.assertEqual(self._packs_on_disk(batch), [False, False])

    def test_zip_build_failure_shows_message_not_500_and_keeps_backups(self):
        batch = platform_ops.start_platform_backup(user=self.root, include_media=False, delivery='download')
        self.client.force_login(self.root)
        with mock.patch('accounting.platform_ops.zipfile.ZipFile', side_effect=PermissionError('denied')):
            resp = self.client.get(reverse('platform_batch_download', args=[batch.pk]))
        self.assertEqual(resp.status_code, 302)
        batch.refresh_from_db()
        self.assertFalse(batch.server_copies_removed)
        self.assertIsNone(batch.downloaded_at)
        self.assertEqual(self._packs_on_disk(batch), [True, True])

    def test_server_delivery_never_deletes_even_after_zip_download(self):
        batch = platform_ops.start_platform_backup(user=self.root, include_media=False, delivery='server')
        self._download_batch(batch)
        self.assertEqual(self._packs_on_disk(batch), [True, True])

    def test_batch_download_requires_superuser_and_finished_batch(self):
        batch = platform_ops.start_platform_backup(user=self.root, include_media=False, delivery='both')
        url = reverse('platform_batch_download', args=[batch.pk])
        self.assertEqual(self.client.get(url).status_code, 403)   # anonymous: same as the single-pack download
        self.client.force_login(User.objects.create_user('plain', 'p@example.com', 'pw'))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.root)
        PlatformBackupBatch.objects.filter(pk=batch.pk).update(status=PlatformBackupBatch.Status.RUNNING)
        self.assertEqual(self.client.get(url).status_code, 302)   # still running -> refused

    def test_panel_backup_form_passes_delivery_and_shows_pending_download(self):
        self.client.force_login(self.root)
        resp = self.client.post(reverse('platform_panel'), {'action': 'backup_all', 'delivery': 'download'})
        self.assertEqual(resp.status_code, 302)
        batch = PlatformBackupBatch.objects.get()
        self.assertEqual(batch.delivery, 'download')
        page = self.client.get(reverse('platform_panel'))
        self.assertContains(page, 'id="pendingDownload"')
        self.assertContains(page, reverse('platform_batch_download', args=[batch.pk]))
        self.assertContains(page, 'name="delivery"')

    def test_github_push_without_token_is_logged_and_does_not_leak(self):
        self.client.login(username='root', password='pw')
        with override_settings(GITHUB_TOKEN=''):
            self.client.post(reverse('platform_panel'), {'action': 'push_github'})
        log = GitHubPushLog.objects.get()
        self.assertEqual(log.status, GitHubPushLog.STATUS_FAILED)
        self.assertEqual(log.username, 'root')

    def test_sanitize_output_hides_token(self):
        from accounting.github_repo import sanitize_output
        text = 'fatal: https://x-access-token:ghp_SECRET123@github.com/o/r.git failed ghp_SECRET123'
        out = sanitize_output(text, 'ghp_SECRET123')
        self.assertNotIn('ghp_SECRET123', out)


def _git(cwd, *args):
    import subprocess
    return subprocess.run(
        ['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args],
        cwd=str(cwd), capture_output=True, text=True, check=True,
    ).stdout.strip()


class CodeVersionTests(TestCase):
    """Versioning against a real throwaway git repo + local bare 'GitHub' remote."""

    def setUp(self):
        base = Path(tempfile.mkdtemp(prefix='bf_git_'))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        self.remote = base / 'remote.git'
        self.work = base / 'work'
        self.remote.mkdir()
        self.work.mkdir()
        _git(self.remote, 'init', '--bare', '-b', 'main')
        _git(self.work, 'init', '-b', 'main')
        (self.work / 'app.py').write_text('print(1)\n')
        _git(self.work, 'add', '-A')
        _git(self.work, 'commit', '-m', 'initial')
        override = override_settings(
            GITHUB_REPO_PATH=str(self.work), GITHUB_REPO_URL=str(self.remote),
            GITHUB_TOKEN='ghp_TESTTOKEN', GITHUB_BRANCH='main',
        )
        override.enable()
        self.addCleanup(override.disable)
        self.root = User.objects.create_superuser('root', 'root@example.com', 'pw')

    def _remote_tags(self):
        return _git(self.remote, 'tag', '--list').split()

    def test_normalize_and_suggest(self):
        from accounting.github_repo import normalize_version, suggest_next_version
        self.assertEqual(normalize_version('1.4.0'), 'v1.4.0')
        self.assertEqual(normalize_version('V2.0'), 'v2.0')
        self.assertEqual(normalize_version('v1.0.0-beta1'), 'v1.0.0-beta1')
        for bad in ('', 'abc', 'v1', 'v1.x', 'v1.0 .0', 'v1.0.0; rm -rf /', '../v1.0'):
            self.assertEqual(normalize_version(bad), '', bad)
        self.assertEqual(suggest_next_version([]), 'v1.0.0')
        self.assertEqual(suggest_next_version([{'version': 'v1.2.3'}, {'version': 'v1.10.0'}, {'version': 'x'}]), 'v1.10.1')

    def test_create_version_tags_and_pushes_and_logs(self):
        from accounting.github_repo import create_code_version, list_versions
        from accounting.models import CodeVersion
        (self.work / 'app.py').write_text('print(2)\n')
        result = create_code_version(version='1.0.0', notes='First release', triggered_by=self.root)
        self.assertTrue(result.ok, result.detail)
        self.assertEqual(result.version, 'v1.0.0')
        self.assertIn('v1.0.0', self._remote_tags())
        log = CodeVersion.objects.get()
        self.assertEqual((log.status, log.version, log.pushed_to_github, log.username), ('success', 'v1.0.0', True, 'root'))
        self.assertEqual(log.notes, 'First release')
        # uncommitted change was committed first, so the tag contains it
        self.assertEqual(_git(self.work, 'show', 'v1.0.0:app.py'), 'print(2)')
        versions = list_versions()
        self.assertEqual(versions[0]['version'], 'v1.0.0')
        self.assertTrue(versions[0]['is_head'])
        self.assertEqual(versions[0]['notes'], 'v1.0.0')

    def test_duplicate_invalid_and_no_token_are_rejected_and_logged(self):
        from accounting.github_repo import create_code_version
        from accounting.models import CodeVersion
        self.assertTrue(create_code_version(version='v1.0.0', push_code_first=False, triggered_by=self.root).ok)
        dup = create_code_version(version='v1.0.0', push_code_first=False, triggered_by=self.root)
        self.assertFalse(dup.ok)
        self.assertIn('มีอยู่แล้ว', dup.summary)
        bad = create_code_version(version='nonsense', push_code_first=False, triggered_by=self.root)
        self.assertFalse(bad.ok)
        with override_settings(GITHUB_TOKEN=''):
            notoken = create_code_version(version='v9.9.9', push_code_first=False, triggered_by=self.root)
        self.assertFalse(notoken.ok)
        self.assertEqual(self._remote_tags(), ['v1.0.0'])
        self.assertEqual(CodeVersion.objects.filter(status='failed').count(), 3)
        self.assertEqual(_git(self.work, 'tag', '--list').split(), ['v1.0.0'])

    def test_failed_tag_push_removes_local_tag_so_retry_works(self):
        from accounting.github_repo import create_code_version
        with override_settings(GITHUB_REPO_URL=str(self.remote.parent / 'does-not-exist.git')):
            result = create_code_version(version='v1.1.0', push_code_first=False, triggered_by=self.root)
        self.assertFalse(result.ok)
        self.assertEqual(_git(self.work, 'tag', '--list'), '')
        retry = create_code_version(version='v1.1.0', push_code_first=False, triggered_by=self.root)
        self.assertTrue(retry.ok, retry.detail)

    def test_panel_create_version_is_superuser_only_and_works(self):
        from accounting.models import CodeVersion
        url = reverse('platform_panel')
        data = {'action': 'create_version', 'version': '2.0.0', 'notes': 'Big one', 'push_code_first': '1'}
        self.client.force_login(User.objects.create_user('plain', 'p@example.com', 'pw'))
        self.assertEqual(self.client.post(url, data).status_code, 403)
        self.assertEqual(CodeVersion.objects.count(), 0)
        self.client.force_login(self.root)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertIn('v2.0.0', self._remote_tags())
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'v2.0.0')
        self.assertContains(page, 'v2.0.1')  # suggested next version

    def _publish_baseline_and_clone(self):
        """Publish the work repo, then clone the remote as 'another machine'."""
        _git(self.work, 'push', str(self.remote), 'HEAD:refs/heads/main')
        other = self.work.parent / 'other'
        _git(self.work.parent, 'clone', str(self.remote), 'other')
        return other

    def test_push_merges_when_github_has_newer_commits(self):
        from accounting.github_repo import push_code_to_github
        other = self._publish_baseline_and_clone()
        (other / 'README.md').write_text('from another machine\n')
        _git(other, 'add', '-A')
        _git(other, 'commit', '-m', 'remote change')
        _git(other, 'push', 'origin', 'HEAD:refs/heads/main')
        (self.work / 'app.py').write_text('print(3)\n')  # local, uncommitted work
        result = push_code_to_github(commit_message='server work', triggered_by=self.root)
        self.assertTrue(result.ok, result.detail)
        self.assertEqual(_git(self.remote, 'show', 'main:README.md'), 'from another machine')
        self.assertEqual(_git(self.remote, 'show', 'main:app.py'), 'print(3)')

    def test_push_with_conflict_aborts_and_never_overwrites_github(self):
        from accounting.github_repo import push_code_to_github
        other = self._publish_baseline_and_clone()
        (other / 'app.py').write_text('print("remote")\n')
        _git(other, 'add', '-A')
        _git(other, 'commit', '-m', 'remote edit of app.py')
        _git(other, 'push', 'origin', 'HEAD:refs/heads/main')
        remote_head = _git(self.remote, 'rev-parse', 'main')
        (self.work / 'app.py').write_text('print("local")\n')
        result = push_code_to_github(commit_message='conflicting', triggered_by=self.root)
        self.assertFalse(result.ok)
        self.assertEqual(_git(self.remote, 'rev-parse', 'main'), remote_head)  # untouched
        self.assertIn('app.py', result.detail)
        self.assertEqual(_git(self.work, 'status', '--porcelain'), '')  # merge aborted, tree clean
