"""LAN photo receiver. Run `python app.py --help` for options."""
import argparse
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import sys
import time
import threading
import webbrowser
import unicodedata
from datetime import datetime
from pathlib import Path

import qrcode
import qrcode.image.svg
from flask import Flask, abort, jsonify, render_template, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge

ALLOWED = {'.jpg', '.jpeg', '.png', '.heic'}


def safe_name(raw):
    # Remove both Windows and POSIX directory components; keep Chinese names.
    name = unicodedata.normalize('NFC', raw.replace('\\', '/').split('/')[-1])
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', '_', name).strip(' .')
    path = Path(name)
    stem = path.stem[:120].rstrip(' .') or 'photo'
    if stem.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *{f'COM{i}' for i in range(1, 10)}, *{f'LPT{i}' for i in range(1, 10)}}:
        stem = '_' + stem
    return stem + path.suffix


def reserve_unique_file(folder, filename):
    """Atomically create name.ext, name (1).ext, ... without overwriting."""
    original = Path(filename)
    number = 0
    while True:
        name = filename if number == 0 else f'{original.stem} ({number}){original.suffix}'
        destination = folder / name
        try:
            return destination, destination.open('xb')
        except FileExistsError:
            number += 1


def matches_format(header, suffix):
    if suffix in {'.jpg', '.jpeg'}:
        return header.startswith(b'\xff\xd8\xff')
    if suffix == '.png':
        return header.startswith(b'\x89PNG\r\n\x1a\n')
    # ISO BMFF: inspect major / compatible brands, not a full image decoder.
    if len(header) < 16 or header[4:8] != b'ftyp':
        return False
    box_size = int.from_bytes(header[:4], 'big')
    brands = [header[8:12]] + [header[i:i+4] for i in range(16, min(box_size, len(header)), 4)]
    return bool(set(brands) & {b'heic', b'heix', b'hevc', b'hevx', b'heim', b'heis', b'hevm', b'hevs'})


def create_app(upload_dir, ttl_minutes=15, max_mb=25, clock=time.monotonic, file_opener=None,
               folder_opener=None, home_key=None):
    app = Flask(__name__)
    folder = Path(upload_dir).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    limit = int(max_mb * 1024 * 1024)
    token = secrets.token_urlsafe(32)
    expires = clock() + ttl_minutes * 60
    lock = threading.RLock()
    control_key = secrets.token_urlsafe(32)
    active = True
    home_key = home_key or secrets.token_urlsafe(32)
    items = []
    app.config.update(MAX_CONTENT_LENGTH=limit + 1024 * 1024,
                      # Must exceed Werkzeug's 64 KiB parser chunks plus any
                      # retained partial boundary. This is not the photo limit.
                      MAX_FORM_PARTS=4, MAX_FORM_MEMORY_SIZE=1024 * 1024)
    app.extensions['receiver'] = dict(token=token, folder=folder,
        home_key=home_key,
        expires_at=datetime.fromtimestamp(time.time() + ttl_minutes * 60).astimezone().strftime('%Y-%m-%d %H:%M:%S %Z'))

    def authorize(value):
        if not secrets.compare_digest(value, token):
            abort(403, description='上傳連結無效，請重新掃描電腦上的 QR Code。')
        if not active or clock() >= expires:
            abort(410, description='接收時間已結束，請在電腦重新啟動接收。')

    def local_only():
        if request.remote_addr not in {'127.0.0.1', '::1'}:
            abort(403, description='電腦控制頁只限本機開啟。')

    def renew_session():
        nonlocal token, expires
        old = token
        token = secrets.token_urlsafe(32)
        expires = clock() + ttl_minutes * 60
        app.extensions['receiver']['token'] = token
        app.extensions['receiver']['expires_at'] = datetime.fromtimestamp(time.time() + ttl_minutes * 60).astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')
        app.config['UPLOAD_URL'] = app.config['UPLOAD_URL'].replace(old, token)

    @app.get('/phone/<key>')
    def home_phone(key):
        if not secrets.compare_digest(key, home_key):
            abort(403, description='手機入口無效，請從電腦重新設定。')
        with lock:
            if not active:
                return render_template('paused.html'), 410
            if clock() >= expires:
                renew_session()
            return render_template('phone.html', token=token, max_mb=max_mb,
                expires=app.extensions['receiver']['expires_at'], home_mode=True,
                manifest_url=f'/phone-manifest/{key}.webmanifest')

    @app.get('/phone-manifest/<key>.webmanifest')
    def manifest(key):
        if not secrets.compare_digest(key, home_key):
            abort(403)
        return app.response_class(json.dumps(dict(name='上傳照片至電腦', short_name='上傳照片至電腦',
            start_url=f'/phone/{key}', scope='/phone/', display='standalone',
            background_color='#f1f5f3', theme_color='#185c4e',
            icons=[dict(src='/static/app-icon.png', sizes='180x180', type='image/png')]), ensure_ascii=False),
            mimetype='application/manifest+json')

    @app.post('/phone-session/<key>')
    def home_session(key):
        if not secrets.compare_digest(key, home_key):
            abort(403)
        with lock:
            if not active:
                abort(410, description='電腦已停止接收，請先在電腦恢復接收。')
            if clock() >= expires:
                renew_session()
            return jsonify(url='/api/upload/' + token)

    @app.post('/api/control/<action>')
    def control(action):
        nonlocal token, expires, active
        local_only()
        if not secrets.compare_digest(request.headers.get('X-Control-Key', ''), control_key):
            abort(403)
        with lock:
            if action == 'stop':
                active = False
            elif action == 'renew':
                active = True
                renew_session()
            elif action == 'folder':
                if folder_opener is None:
                    return jsonify(ok=False, error='目前環境不支援開啟資料夾。'), 400
                try:
                    folder_opener(str(folder))
                except OSError:
                    return jsonify(ok=False, error='無法開啟資料夾，請複製儲存路徑至檔案總管。'), 500
            else:
                abort(400)
        return jsonify(ok=True)

    @app.get('/api/status')
    def status():
        local_only()
        with lock:
            return jsonify(active=active and clock() < expires,
                expires=app.extensions['receiver']['expires_at'],
                url=app.config['UPLOAD_URL'], items=list(items))

    @app.get('/photo/<item_id>')
    def preview(item_id):
        local_only()
        with lock:
            item = next((item for item in items if item['id'] == item_id), None)
        if item is None:
            abort(404)
        path = folder / item['filename']
        if not path.is_file() or path.is_symlink():
            abort(404)
        return send_file(path, as_attachment=request.args.get('download') == '1')

    @app.after_request
    def headers(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return response

    @app.errorhandler(403)
    @app.errorhandler(410)
    @app.errorhandler(400)
    @app.errorhandler(413)
    def error(exc):
        message = f'檔案或請求過大，單張上限為 {max_mb:g} MiB。' if exc.code == 413 else exc.description
        return jsonify(ok=False, error=message), exc.code

    @app.get('/')
    def desktop():
        # Never reveal the bearer token or QR to another LAN client.
        local_only()
        return render_template('desktop.html', url=app.config['UPLOAD_URL'],
            home_url=app.config['UPLOAD_URL'].split('/receive/')[0] + '/phone/' + home_key,
            folder=str(folder), expires=app.extensions['receiver']['expires_at'], max_mb=max_mb,
            control_key=control_key)

    @app.get('/qr.svg')
    def qr():
        if request.remote_addr not in {'127.0.0.1', '::1'}:
            abort(403)
        qr_image = qrcode.make(app.config['UPLOAD_URL'], image_factory=qrcode.image.svg.SvgPathImage)
        output = io.BytesIO()
        qr_image.save(output)
        return app.response_class(output.getvalue(), mimetype='image/svg+xml')

    @app.get('/home-qr.svg')
    def home_qr():
        local_only()
        url = app.config['UPLOAD_URL'].split('/receive/')[0] + '/phone/' + home_key
        picture = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage)
        output = io.BytesIO()
        picture.save(output)
        return app.response_class(output.getvalue(), mimetype='image/svg+xml')

    @app.get('/receive/<value>')
    def phone(value):
        authorize(value)
        return render_template('phone.html', token=value, max_mb=max_mb,
            expires=app.extensions['receiver']['expires_at'])

    @app.post('/api/upload/<value>')
    def upload(value):
        authorize(value)
        files = request.files.getlist('photo')
        if len(files) != 1 or len(request.files) != 1:
            abort(400, description='每個請求請傳送一張照片。')
        photo = files[0]
        filename = safe_name(photo.filename or '')
        suffix = Path(filename).suffix.lower()
        if suffix not in ALLOWED:
            abort(400, description='僅接受 JPG、JPEG、PNG 或 HEIC。')
        header = photo.stream.read(256)
        if not matches_format(header, suffix):
            abort(400, description='檔案內容與副檔名不符，或不是支援的照片格式。')
        destination = None
        try:
            destination, output = reserve_unique_file(folder, filename)
            with output:
                size = len(header)
                if size > limit:
                    raise RequestEntityTooLarge()
                output.write(header)
                while chunk := photo.stream.read(64 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise RequestEntityTooLarge()
                    output.write(chunk)
                # A transfer that finishes after expiry must not be retained.
                authorize(value)
            with lock:
                authorize(value)
                if not any(item['filename'] == destination.name for item in items):
                    items.append(dict(id=secrets.token_hex(16), filename=destination.name,
                                      bytes=size, heic=destination.suffix.lower() == '.heic'))
        except Exception as exc:
            if destination is not None:
                destination.unlink(missing_ok=True)
            if isinstance(exc, OSError):
                app.logger.error('Photo save failed: %s', type(exc).__name__)
                return jsonify(ok=False, error='無法儲存，請檢查電腦的可用空間與資料夾權限。'), 500
            raise

        # The file is closed and saved before launching the viewer. A viewer
        # failure must never delete a successful upload or mark it as failed.
        warning = None
        if file_opener is not None:
            try:
                file_opener(str(destination))
            except OSError:
                app.logger.warning('Saved photo, but Windows could not open the viewer.')
                warning = '照片已儲存，但電腦無法開啟看圖程式，請從儲存資料夾查看。'
        return jsonify(ok=True, filename=destination.name, bytes=size, warning=warning)

    return app


def local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(('192.0.2.1', 80))  # Route lookup only; no packet sent.
            return sock.getsockname()[0]
    except OSError:
        return '127.0.0.1'


def main():
    # Windows redirected output may otherwise use cp950 and reject QR glyphs.
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='同一 Wi-Fi 的照片接收器')
    settings_path = Path(__file__).parent / 'settings.json'
    try:
        saved_settings = json.loads(settings_path.read_text(encoding='utf-8'))
        saved_folder = saved_settings.get('upload_dir')
    except (OSError, ValueError, AttributeError):
        saved_folder = None
    parser.add_argument('--upload-dir', type=Path, default=Path(saved_folder) if isinstance(saved_folder, str) else Path(__file__).parent / 'uploads')
    parser.add_argument('--ip', default=local_ip(), help='電腦 Wi-Fi IPv4 位址（QR Code 使用）')
    parser.add_argument('--port', type=int, default=8001)
    parser.add_argument('--minutes', type=float, default=15)
    parser.add_argument('--max-mb', type=float, default=25, help='單張上限，單位 MiB')
    parser.add_argument('--no-open-after-upload', action='store_true', help='上傳後不自動在電腦開啟照片')
    parser.add_argument('--open-each-photo', action='store_true', help='用預設看圖程式逐張開啟（Windows 預設）')
    parser.add_argument('--gallery-after-upload', action='store_true', help='改為只開啟相簿，不逐張開圖')
    parser.add_argument('--open-browser', action='store_true', help='啟動後開啟電腦控制頁')
    args = parser.parse_args()
    try:
        ipaddress.IPv4Address(args.ip)
    except ValueError:
        parser.error('--ip 必須是 IPv4 位址')
    if not (1 <= args.port <= 65535 and 0 < args.minutes <= 1440 and 0 < args.max_mb <= 1024):
        parser.error('port: 1–65535；minutes: 0–1440；max-mb: 0–1024（後兩者不可為零）')
    desktop_url = f'http://127.0.0.1:{args.port}/'
    gallery_opened = False
    viewer_lock = threading.Lock()
    def open_gallery(_path):
        nonlocal gallery_opened
        with viewer_lock:
            if not gallery_opened:
                webbrowser.open(desktop_url + '#gallery')
                gallery_opened = True
    opener = None if args.no_open_after_upload else (os.startfile if os.name == 'nt' and (args.open_each_photo or not args.gallery_after_upload) else open_gallery)
    pairing_path = Path(__file__).parent / 'pairing.json'
    if pairing_path.exists():
        try:
            home_key = json.loads(pairing_path.read_text(encoding='utf-8'))['home_key']
            if not isinstance(home_key, str) or len(home_key) < 32:
                raise ValueError('invalid pairing key')
        except (OSError, ValueError, KeyError, TypeError) as exc:
            parser.error(f'pairing.json 無法讀取，請修復或移走此檔案後重新配對：{type(exc).__name__}')
    else:
        home_key = secrets.token_urlsafe(32)
        pairing_path.write_text(json.dumps({'home_key':home_key}), encoding='utf-8')
    app = create_app(args.upload_dir, args.minutes, args.max_mb, file_opener=opener,
                     home_key=home_key,
                     folder_opener=os.startfile if os.name == 'nt' else None)
    try:
        settings_path.write_text(json.dumps({'upload_dir': str(args.upload_dir.resolve())}, ensure_ascii=False, indent=2), encoding='utf-8')
    except OSError:
        print('無法儲存資料夾設定，本次仍可接收。')
    url = f"http://{args.ip}:{args.port}/receive/{app.extensions['receiver']['token']}"
    app.config['UPLOAD_URL'] = url
    print(f"\n電腦控制頁：http://127.0.0.1:{args.port}/\n手機上傳網址：{url}\n儲存位置：{app.extensions['receiver']['folder']}\n有效至：{app.extensions['receiver']['expires_at']}\n單張上限：{args.max_mb:g} MiB\n按 Ctrl+C 關閉接收。", flush=True)
    qr_code = qrcode.QRCode(border=2)
    qr_code.add_data(url)
    qr_code.make(fit=True)
    qr_code.print_ascii(invert=True)
    from waitress import create_server
    server = create_server(app, host='0.0.0.0', port=args.port, threads=4,
          max_request_body_size=app.config['MAX_CONTENT_LENGTH'],
          channel_timeout=120, clear_untrusted_proxy_headers=True)
    if args.open_browser:
        webbrowser.open(desktop_url)
        gallery_opened = True
    server.run()


if __name__ == '__main__':
    main()
