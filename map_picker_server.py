#!/usr/bin/env python3
"""Small localhost server for the browser-based drag map picker."""

from __future__ import annotations

import json
import queue
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


MAP_DIR = Path(__file__).resolve().parent / "map_picker"


class MapPickerServer:
    def __init__(
        self,
        longitude: float | None,
        latitude: float | None,
        coordinate_system: str,
    ) -> None:
        self.initial = {
            "longitude": longitude,
            "latitude": latitude,
            "coordinateSystem": coordinate_system
            if coordinate_system in {"gcj02", "wgs84"}
            else "gcj02",
        }
        self.results: queue.Queue[dict] = queue.Queue()
        self.httpd: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        if self.httpd is None:
            raise RuntimeError("map picker server is not running")
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}/"

    def start(self) -> str:
        controller = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args) -> None:
                return

            def send_bytes(
                self,
                content: bytes,
                content_type: str,
                status: int = 200,
            ) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(content)

            def send_json(self, payload: dict, status: int = 200) -> None:
                self.send_bytes(
                    json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                    "application/json; charset=utf-8",
                    status,
                )

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path
                if path == "/config":
                    self.send_json(controller.initial)
                    return
                if path == "/search":
                    query = urllib.parse.parse_qs(parsed.query).get("q", [""])[0]
                    try:
                        self.send_json(controller.search(query))
                    except Exception:
                        self.send_json({"error": "search unavailable"}, 502)
                    return
                files = {
                    "/": ("index.html", "text/html; charset=utf-8"),
                    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                    "/style.css": ("style.css", "text/css; charset=utf-8"),
                    "/vendor/leaflet.js": (
                        "vendor/leaflet.js",
                        "text/javascript; charset=utf-8",
                    ),
                    "/vendor/leaflet.css": (
                        "vendor/leaflet.css",
                        "text/css; charset=utf-8",
                    ),
                }
                selected = files.get(path)
                if not selected:
                    self.send_json({"error": "not found"}, 404)
                    return
                try:
                    content = (MAP_DIR / selected[0]).read_bytes()
                except OSError:
                    self.send_json({"error": "asset unavailable"}, 500)
                    return
                self.send_bytes(content, selected[1])

            def do_POST(self) -> None:
                path = urlparse(self.path).path
                if path not in {"/select", "/cancel"}:
                    self.send_json({"error": "not found"}, 404)
                    return
                if path == "/cancel":
                    controller.results.put({"cancelled": True})
                    self.send_json({"ok": True})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = 0
                if length <= 0 or length > 16384:
                    self.send_json({"error": "invalid body size"}, 400)
                    return
                try:
                    payload = json.loads(self.rfile.read(length).decode("utf-8"))
                    longitude = float(payload["longitude"])
                    latitude = float(payload["latitude"])
                    coordinate_system = str(payload["coordinateSystem"])
                except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                    self.send_json({"error": "invalid coordinate"}, 400)
                    return
                if (
                    not -180 <= longitude <= 180
                    or not -90 <= latitude <= 90
                    or coordinate_system not in {"gcj02", "wgs84"}
                ):
                    self.send_json({"error": "coordinate out of range"}, 400)
                    return
                controller.results.put(
                    {
                        "cancelled": False,
                        "longitude": longitude,
                        "latitude": latitude,
                        "coordinateSystem": coordinate_system,
                    }
                )
                self.send_json({"ok": True})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.httpd.serve_forever,
            name="wmpf-map-picker",
            daemon=True,
        )
        self.thread.start()
        return self.url

    def poll_result(self) -> dict | None:
        try:
            return self.results.get_nowait()
        except queue.Empty:
            return None

    def search(self, raw_query: str) -> dict | None:
        query = raw_query.strip()[:160]
        if not query:
            return None
        candidates = [query]
        tail = re.split(r"(?:省|自治区|市|地区|州|区|县|旗)", query)[-1].strip()
        if tail and tail not in candidates:
            candidates.append(tail)
        landmark = re.search(
            r"(.{2,36}?(?:学院|大学|学校|医院|公园|广场|大厦|酒店|中心|小区|村|镇))",
            tail or query,
        )
        if landmark:
            value = re.split(r"(?:大道|路|街|巷|弄|号)", landmark.group(1))[-1]
            city = re.search(r"([^省市]{2,8}市)", query)
            if city:
                candidates.append(f"{city.group(1)} {value}")
            if value not in candidates:
                candidates.append(value)

        for candidate in candidates[:4]:
            endpoint = "https://photon.komoot.io/api/?" + urllib.parse.urlencode(
                {"q": candidate, "limit": "3"}
            )
            request = urllib.request.Request(
                endpoint,
                headers={"User-Agent": "WMPF-Location-Picker/1.0"},
            )
            try:
                with urllib.request.urlopen(request, timeout=7) as response:
                    payload = json.loads(response.read().decode("utf-8"))
            except (OSError, ValueError, urllib.error.URLError):
                continue
            features = payload.get("features") or []
            if not features:
                continue
            feature = features[0]
            properties = feature.get("properties") or {}
            coordinates = feature.get("geometry", {}).get("coordinates") or []
            if len(coordinates) < 2:
                continue
            pieces = [
                properties.get("name"),
                properties.get("street"),
                properties.get("district"),
                properties.get("city"),
                properties.get("state"),
            ]
            display = " · ".join(dict.fromkeys(item for item in pieces if item))
            return {
                "found": True,
                "name": properties.get("name") or candidate,
                "displayName": display or candidate,
                "longitude": float(coordinates[0]),
                "latitude": float(coordinates[1]),
            }
        return {"found": False}

    def close(self) -> None:
        httpd = self.httpd
        self.httpd = None
        if httpd is None:
            return
        shutdown_thread = threading.Thread(target=httpd.shutdown, daemon=True)
        shutdown_thread.start()
        shutdown_thread.join(timeout=1)
        httpd.server_close()
