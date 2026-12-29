"""Local-only contract tests. Never open connections to a real reader."""

import ipaddress
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

from core.bookshelf import reader_url, remember, send


class Reader(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, body):
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.server.requests.append(("GET", self.path))
        self.answer(self.server.page)

    def do_POST(self):
        self.server.requests.append(("POST", self.path))
        self.server.content = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.headers = self.headers
        self.answer(self.server.reply)


class Address(unittest.TestCase):
    def test_local_address_and_history(self):
        nets = [("test", ipaddress.ip_interface("192.168.43.10/24"))]
        host = "192.168.43.100:17889"
        url = f"http://{host}/"
        self.assertEqual(reader_url(host, nets), url)
        self.assertEqual(reader_url("  " + url, nets), url)
        for invalid in (
            "",
            "127.0.0.1:80",
            "192.168.43.10:90",
            "192.168.43.255:80",
            "1.1.1.1:17889",
            "example.com:80",
            host + "/a",
            "user@" + host,
            "https://" + host,
            host + "?a=1",
            "192.168.43.12",
            "192.168.43.9:65536",
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                reader_url(invalid, nets)
        self.assertEqual(remember(["other", url], url), [url, "other"])
        self.assertEqual(len(remember([str(i) for i in range(10)], url)), 8)


class ManualTransfer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.path = self.base / "传书 测试+1.pdf"
        self.path.write_bytes(b"%PDF-1.7\nabc\0def" * 4000)
        server = self.server = HTTPServer(("127.0.0.1", 0), Reader)
        server.page = b"/uploadRaw X-File-Name application/octet-stream .pdf"
        server.reply = "上传成功".encode()
        server.requests = []
        self.url = f"http://127.0.0.1:{server.server_port}/"
        worker = threading.Thread(
            target=server.serve_forever, args=(0.01,), daemon=True
        )
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.shutdown)
        self.enterContext(
            patch(
                "core.bookshelf.networks",
                return_value=[("test", ipaddress.ip_interface("127.0.0.2/8"))],
            )
        )

    def test_send_only_selected_file(self):
        (self.base / "other.pdf").write_bytes(b"%PDF-other document")
        send(self.url, self.path, self.base)
        self.assertEqual(self.server.requests, [("GET", "/"), ("POST", "/uploadRaw")])
        self.assertEqual(self.server.content, self.path.read_bytes())
        self.assertEqual(
            self.server.headers["X-File-Name"], quote(self.path.name, safe="")
        )
        self.assertEqual(
            self.server.headers["Content-Type"], "application/octet-stream"
        )

    def test_wrong_service_receives_no_file(self):
        self.server.page = b"not a reader"
        with self.assertRaisesRegex(ValueError, "Readio"):
            send(self.url, self.path, self.base)
        self.assertEqual(self.server.requests, [("GET", "/")])

    def test_rejects_invalid_pdf_and_reader_failure(self):
        self.server.reply = "失败".encode()
        with self.assertRaisesRegex(ValueError, "没有收到"):
            send(self.url, self.path, self.base)
        self.path.write_bytes(b"bad data")
        with self.assertRaisesRegex(ValueError, "无法识别"):
            send(self.url, self.path, self.base)
        self.assertEqual(self.server.requests.count(("POST", "/uploadRaw")), 1)
