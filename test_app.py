import base64
import io
import tempfile
import threading
import unittest
import urllib.request
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

from app import create_app
from waitress import create_server

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a5i8AAAAASUVORK5CYII=')
# Minimal signature fixtures test byte preservation, not full image decoding.
JPG = b'\xff\xd8\xff\xe0' + b'original-jpeg-bytes'
HEIC = b'\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic' + b'original-heic-bytes'


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        # Windows CI may return an 8.3 TEMP alias; match the resolved path
        # used by the receiver when asserting viewer/folder callbacks.
        self.folder = Path(self.temp.name).resolve()
        self.now = [0]
        self.app = create_app(self.folder, ttl_minutes=1, max_mb=.001, clock=lambda: self.now[0])
        self.app.config.update(TESTING=True, UPLOAD_URL='http://192.168.1.2:8001/example')
        self.token = self.app.extensions['receiver']['token']
        self.url = '/api/upload/' + self.token

    def tearDown(self):
        self.temp.cleanup()

    def upload(self, name, content, url=None):
        with self.app.test_client() as client:
            response = client.post(url or self.url, data={'photo': (io.BytesIO(content), name)})
            # Oversized test multipart requests can use a temporary input stream.
            response.request.environ['wsgi.input'].close()
            response.close()
            return response

    def test_formats_preserve_bytes(self):
        for name, data in [('照片.PNG', PNG), ('photo.JPG', JPG), ('photo.HEIC', HEIC)]:
            response = self.upload(name, data)
            self.assertEqual(response.status_code, 200)
            self.assertEqual((self.folder / response.json['filename']).read_bytes(), data)

    def test_open_only_after_success_and_with_actual_numbered_path(self):
        opened = []
        def opener(path):
            self.assertEqual(Path(path).read_bytes(), PNG)
            opened.append(Path(path).name)
        self.app = create_app(self.folder, file_opener=opener)
        self.url = '/api/upload/' + self.app.extensions['receiver']['token']
        self.assertEqual(self.upload('view.png', PNG).status_code, 200)
        self.assertEqual(self.upload('view.png', PNG).status_code, 200)
        self.assertEqual(self.upload('invalid.png', b'invalid').status_code, 400)
        self.assertEqual(opened, ['view.png', 'view (1).png'])

    def test_viewer_failure_keeps_upload(self):
        opener = Mock(side_effect=OSError('no associated application'))
        self.app = create_app(self.folder, file_opener=opener)
        self.url = '/api/upload/' + self.app.extensions['receiver']['token']
        with self.assertLogs(self.app.logger, level='WARNING'):
            result = self.upload('saved.png', PNG)
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json['ok'])
        self.assertTrue(result.json['warning'])
        self.assertEqual((self.folder / 'saved.png').read_bytes(), PNG)

    def test_control_stop_renew_and_local_access(self):
        with self.app.test_client() as client:
            page = client.get('/').data.decode()
            key = re.search(r'data-control-key="([^"]+)"', page).group(1)
            headers = {'X-Control-Key': key}
            self.assertEqual(client.post('/api/control/stop').status_code, 403)
            self.assertEqual(client.post('/api/control/stop', headers=headers,
                environ_base={'REMOTE_ADDR':'192.168.1.3'}).status_code, 403)
            self.assertEqual(client.post('/api/control/stop', headers=headers).status_code, 200)
            self.assertFalse(client.get('/api/status').json['active'])
            self.assertEqual(self.upload('stopped.png', PNG).status_code, 410)
            self.now[0] = 120
            self.assertEqual(client.post('/api/control/renew', headers=headers).status_code, 200)
            self.assertEqual(self.upload('old.png', PNG).status_code, 403)
            self.url = '/api/upload/' + self.app.extensions['receiver']['token']
            self.assertEqual(self.upload('new.png', PNG).status_code, 200)
            self.assertTrue(client.get('/api/status').json['active'])

    def test_direct_receive_parallel_and_gallery(self):
        self.app = create_app(self.folder)
        self.app.config['UPLOAD_URL'] = 'http://192.168.1.2/receive/' + self.app.extensions['receiver']['token']
        self.url = '/api/upload/' + self.app.extensions['receiver']['token']
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda n:self.upload(f'photo{n}.png', PNG), range(8)))
        self.assertTrue(all(r.status_code == 200 for r in results))
        self.assertEqual(len(list(self.folder.iterdir())), 8)
        with self.app.test_client() as client:
            items = client.get('/api/status').json['items']
            self.assertEqual(len(items), 8)
            url = '/photo/' + items[0]['id']
            response = client.get(url)
            self.assertEqual(response.data, PNG)
            response.close()
            self.assertEqual(client.get(url, environ_base={'REMOTE_ADDR':'192.168.1.3'}).status_code, 403)
            self.assertEqual(client.get('/api/status', environ_base={'REMOTE_ADDR':'192.168.1.3'}).status_code, 403)
        # A receiver restart accepts identical bytes as a new upload.
        self.app = create_app(self.folder)
        self.url = '/api/upload/' + self.app.extensions['receiver']['token']
        self.assertEqual(self.upload('different-name.png', PNG).status_code, 200)
        self.assertEqual(len(list(self.folder.iterdir())), 9)

    def test_folder_control(self):
        opened = Mock()
        self.app = create_app(self.folder, folder_opener=opened)
        self.app.config['UPLOAD_URL'] = 'http://example.test/'
        with self.app.test_client() as client:
            key = re.search(r'data-control-key="([^"]+)"', client.get('/').data.decode()).group(1)
            self.assertEqual(client.post('/api/control/folder', headers={'X-Control-Key':key}).status_code, 200)
        opened.assert_called_once_with(str(self.folder))

    def test_home_screen_entry_survives_restart_and_refreshes_expired_session(self):
        key = 'a' * 43
        opened = Mock()
        self.app = create_app(self.folder, ttl_minutes=1, clock=lambda:self.now[0], home_key=key, file_opener=opened)
        self.app.config['UPLOAD_URL'] = 'http://192.168.1.2/receive/' + self.app.extensions['receiver']['token']
        with self.app.test_client() as client:
            self.assertEqual(client.get('/phone/wrong').status_code, 403)
            page = client.get('/phone/' + key)
            self.assertEqual(page.status_code, 200)
            self.assertIn('上傳照片至電腦', page.data.decode())
            manifest = client.get('/phone-manifest/' + key + '.webmanifest').json
            self.assertEqual(manifest['start_url'], '/phone/' + key)
            self.assertEqual(manifest['name'], '上傳照片至電腦')
            icon = client.get('/static/app-icon.png')
            self.assertEqual(icon.status_code, 200)
            icon.close()
            self.now[0] = 61
            result = client.post('/phone-session/' + key)
            self.assertEqual(result.status_code, 200)
            self.url = result.json['url']
            self.assertEqual(self.upload('home.png', PNG).status_code, 200)
            opened.assert_called_once_with(str(self.folder / 'home.png'))
            control_key = re.search(r'data-control-key="([^"]+)"', client.get('/').data.decode()).group(1)
            client.post('/api/control/stop', headers={'X-Control-Key':control_key})
            self.assertEqual(client.get('/phone/' + key).status_code, 410)
            self.assertEqual(client.post('/phone-session/' + key).status_code, 410)
        restarted = create_app(self.folder, home_key=key)
        restarted.config['UPLOAD_URL'] = 'http://192.168.1.2/receive/' + restarted.extensions['receiver']['token']
        with restarted.test_client() as client:
            self.assertEqual(client.get('/phone/' + key).status_code, 200)

    def test_home_qr_is_local_only(self):
        with self.app.test_client() as client:
            self.assertIn(b'<svg', client.get('/home-qr.svg').data)
            self.assertEqual(client.get('/home-qr.svg', environ_base={'REMOTE_ADDR':'192.168.1.3'}).status_code, 403)

    def test_duplicate_and_parallel_uploads(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            responses = list(pool.map(lambda _: self.upload('same.png', PNG), range(12)))
        names = {r.json['filename'] for r in responses}
        self.assertEqual(len(names), 12)
        self.assertIn('same.png', names)
        self.assertIn('same (11).png', names)
        self.assertTrue(all(p.read_bytes() == PNG for p in self.folder.iterdir()))

    def test_expiry_invalid_and_restart(self):
        self.assertEqual(self.upload('x.png', PNG, '/api/upload/wrong').status_code, 403)
        other = create_app(self.folder)
        self.assertNotEqual(self.token, other.extensions['receiver']['token'])
        self.now[0] = 60
        self.assertEqual(self.upload('x.png', PNG).status_code, 410)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_oversize_cleanup_and_request_limit(self):
        self.assertEqual(self.upload('x.png', PNG + b'x' * 2000).status_code, 413)
        self.assertEqual(self.upload('x.png', PNG + b'x' * (2 * 1024 * 1024)).status_code, 413)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_names_and_invalid_format(self):
        self.assertEqual(self.upload('x.exe', PNG).status_code, 400)
        self.assertEqual(self.upload('fake.png', b'not a photo').status_code, 400)
        response = self.upload('../../CON.png', PNG)
        self.assertEqual(response.json['filename'], '_CON.png')
        self.assertEqual(len(list(self.folder.iterdir())), 1)
        with self.app.test_client() as client:
            self.assertEqual(client.post(self.url).status_code, 400)

    def test_pages_qr_and_local_only_dashboard(self):
        with self.app.test_client() as client:
            self.assertEqual(client.get('/').status_code, 200)
            self.assertIn(b'<svg', client.get('/qr.svg').data)
            self.assertEqual(client.get('/receive/' + self.token).status_code, 200)
            self.assertEqual(client.get('/', environ_base={'REMOTE_ADDR': '192.168.1.3'}).status_code, 403)
            self.assertEqual(client.get('/qr.svg', environ_base={'REMOTE_ADDR': '192.168.1.3'}).status_code, 403)

    def test_real_http_upload(self):
        # Separate normal-size receiver, preserving the small-limit tests above.
        self.app = create_app(self.folder, max_mb=25)
        self.url = '/api/upload/' + self.app.extensions['receiver']['token']
        server = create_server(self.app, host='127.0.0.1', port=0)
        worker = threading.Thread(target=server.run, daemon=True)
        worker.start()
        try:
            boundary = 'photo-test-boundary'
            # Newlines force the multipart decoder to retain a partial boundary
            # across 64 KiB chunks. Previously this incorrectly returned 413.
            content = PNG + b'\n' * 1_500_000
            data = (f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="network.png"\r\nContent-Type: image/png\r\n\r\n'.encode() + content + f'\r\n--{boundary}--\r\n'.encode())
            req = urllib.request.Request(f'http://127.0.0.1:{server.effective_port}{self.url}', data=data,
                headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})
            with urllib.request.urlopen(req, timeout=10) as response:
                self.assertEqual(response.status, 200)
            self.assertEqual((self.folder / 'network.png').read_bytes(), content)
        finally:
            server.close()
            worker.join(timeout=3)


if __name__ == '__main__':
    unittest.main(verbosity=2)
