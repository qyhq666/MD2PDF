"""Manual, one-way uploads to the Readio WiFi transfer page."""

import ipaddress
import os
from http.client import HTTPConnection
from urllib.parse import quote, urlsplit

from .lan import networks
from .library import LIBRARY, safe_file


def reader_url(value, interfaces=None):
    value = value.strip()
    if "://" not in value:
        value = "http://" + value
    try:
        parts = urlsplit(value)
        address = ipaddress.IPv4Address(parts.hostname)
        port = parts.port
    except (ValueError, TypeError):
        raise ValueError("请填写 WiFi 传书页显示的 IP 地址和端口") from None
    if (
        parts.scheme != "http"
        or parts.username is not None
        or parts.password is not None
        or parts.fragment
        or parts.path not in ("", "/")
        or parts.query
        or not port
    ):
        raise ValueError("请输入完整传书地址，例如 192.168.1.20:17889")
    if not any(
        address in item.network
        and address
        not in (item.ip, item.network.broadcast_address, item.network.network_address)
        for _, item in (networks() if interfaces is None else interfaces)
    ):
        raise ValueError("请连接同一 Wi-Fi 或手机热点，并核对手机传书地址")
    return f"http://{address}:{port}/"


def remember(addresses, url):
    return [url] + [old for old in addresses if old != url][:7]


def send(address, path, base=LIBRARY):
    """Check Readio's upload form before sending only the selected local file."""
    p = urlsplit(reader_url(address))
    conn = HTTPConnection(p.hostname, p.port, timeout=4)
    try:
        conn.request("GET", "/")
        response = conn.getresponse()
        page = response.read(128 * 1024)
        if response.status != 200 or not all(
            x in page
            for x in (
                b"/uploadRaw",
                b"X-File-Name",
                b"application/octet-stream",
                b".pdf",
            )
        ):
            raise ValueError("未找到 Readio 的 WiFi 传书页面，请核对地址")
    finally:
        conn.close()

    conn = HTTPConnection(p.hostname, p.port, timeout=25)
    try:
        with safe_file(path, base).open("rb") as book:
            if b"%PDF-" not in book.read(1024):
                raise ValueError("无法识别 PDF 文件")
            book.seek(0)
            conn.request(
                "POST",
                "/uploadRaw",
                body=book,
                headers={
                    "Content-Type": "application/octet-stream",
                    "Content-Length": str(os.fstat(book.fileno()).st_size),
                    "X-File-Name": quote(path.name, safe=""),
                },
            )
            result = conn.getresponse()
            msg = result.read(65536).decode("utf-8", errors="replace")
            if not 200 <= result.status < 300 or "上传成功" not in msg:
                raise ValueError("没有收到上传成功提示，请先检查手机书架")
    finally:
        conn.close()
