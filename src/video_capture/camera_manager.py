# module1/src/video_capture/camera_manager.py
import cv2
import threading
import time
from yt_dlp import YoutubeDL
import os
import re
from pathlib import Path

class CameraManager:
    """Manages discovery and connection of YouTube-based camera streams."""

    def __init__(self, camera_sources: dict):
        self.camera_sources = dict(camera_sources)
        self.connections = {}
        self.locks = {str(cam_id): threading.Lock() for cam_id in self.camera_sources}
        self._fail_cache = {}  # Cache failed URLs to prevent hammering yt-dlp

    def discover_cameras(self):
        """List all available cameras."""
        return list(self.camera_sources.keys())

    def _resolve_youtube_url(self, youtube_url):
        """Return a direct video stream URL for OpenCV."""
        now = time.time()
        # Transient failure cooldown (5 seconds only)
        if (now - self._fail_cache.get(youtube_url, 0)) < 5.0:
            return ""

        cookie_path = None
        
        # 1. Check for secure Hugging Face Space Secret injection
        env_cookies = os.getenv("YOUTUBE_COOKIES")
        if env_cookies and env_cookies.strip():
            try:
                import tempfile
                tmp_dir = Path(tempfile.gettempdir())
                tmp_path = str(tmp_dir / "youtube_hidden_cookies.txt")
                with open(tmp_path, "w", encoding="utf-8") as f:
                    f.write(env_cookies)
                cookie_path = tmp_path
            except Exception:
                pass

        # 2. Physical repository cookie files
        if not cookie_path:
            for p in ["cookies.txt", "yt cookies.txt", "config/cookies.txt"]:
                if os.path.exists(p):
                    cookie_path = p
                    break

        base_opts = {
            "quiet": True, 
            "noplaylist": True, 
            "no_warnings": True,
            "ignoreerrors": True,
            "nocheckcertificate": True,
            "socket_timeout": 15,
        }

        # Try with cookies first (if present), then fallback to unauthenticated extraction
        cookie_options = [cookie_path, None] if cookie_path else [None]

        for c_file in cookie_options:
            opts = dict(base_opts)
            if c_file:
                opts["cookiefile"] = c_file

            for attempt in range(2):
                try:
                    with YoutubeDL(opts) as ydl:
                        info = ydl.extract_info(youtube_url, download=False)
                        if not info:
                            continue
                        
                        fmts = info.get("formats") or []
                        best_direct_mp4 = None
                        best_hls_mp4 = None
                        best_any = None
                        
                        for f in fmts:
                            v = (f.get("vcodec") or "none").lower()
                            ext = (f.get("ext") or "").lower()
                            proto = (f.get("protocol") or "").lower()
                            url = f.get("url") or ""
                            
                            if v == "none" or not url.startswith("http"):
                                continue
                            
                            w = f.get("width") or 0
                            h = f.get("height") or 0
                            tbr = f.get("tbr") or 0
                            metric = (h, w, tbr)
                            
                            # Priority 1: Direct HTTPS/HTTP MP4 (Instant open, reliable continuous read, no HLS buffer drops)
                            if proto in ("https", "http") and ext in ("mp4", "m4v"):
                                if best_direct_mp4 is None or metric > (best_direct_mp4.get("height") or 0, best_direct_mp4.get("width") or 0, best_direct_mp4.get("tbr") or 0):
                                    best_direct_mp4 = f
                            # Priority 2: HLS / m3u8 streams
                            elif "m3u8" in proto or ext == "mp4":
                                if best_hls_mp4 is None or metric > (best_hls_mp4.get("height") or 0, best_hls_mp4.get("width") or 0, best_hls_mp4.get("tbr") or 0):
                                    best_hls_mp4 = f
                            # Priority 3: Any other valid video stream
                            else:
                                if best_any is None or metric > (best_any.get("height") or 0, best_any.get("width") or 0, best_any.get("tbr") or 0):
                                    best_any = f

                        selected = best_direct_mp4 or best_hls_mp4 or best_any
                        if selected and selected.get("url"):
                            return selected["url"]
                        
                        if info.get("url"):
                            return info["url"]
                except Exception:
                    time.sleep(0.3)
                    continue

        self._fail_cache[youtube_url] = time.time()
        print(f"[CameraManager] YouTube stream resolution failed for {youtube_url}")
        return ""

    def _is_youtube(self, url: str) -> bool:
        u = (url or '').lower()
        return ('youtube.com' in u) or ('youtu.be' in u)

    def _is_device(self, src: str) -> bool:
        return isinstance(src, str) and src.lower().startswith('device://') and re.match(r'^device://\d+$', src)

    def _is_file(self, src: str) -> bool:
        if not isinstance(src, str):
            return False
        if src.lower().startswith('file://'):
            return True
        # Treat absolute or existing paths as file
        try:
            return os.path.isabs(src) or os.path.exists(src)
        except Exception:
            return False

    def get_source(self, camera_id):
        return self.camera_sources.get(str(camera_id))

    def resolve_target(self, camera_id):
        """Return an OpenCV target based on source type.
        - device://N  -> returns int(N)
        - file path   -> returns path string
        - URL         -> returns direct URL (resolve YouTube)
        """
        camera_id = str(camera_id)
        if camera_id not in self.camera_sources:
            raise ValueError(f"Unknown camera ID: {camera_id}")
        src = self.camera_sources[camera_id]
        if self._is_device(src):
            try:
                return int(src.split('://', 1)[1])
            except Exception:
                return 0
        if self._is_file(src):
            # Normalize file://
            if src.lower().startswith('file://'):
                return src[7:]
            return src
        # URL
        # Check cache first to avoid slow YoutubeDL resolution on loop restarts
        import time
        now = time.time()
        if not hasattr(self, 'resolved_urls_cache'):
            self.resolved_urls_cache = {}
            
        if camera_id in self.resolved_urls_cache:
            cached_src, url_val, exp_time = self.resolved_urls_cache[camera_id]
            if cached_src == src and exp_time > now:
                return url_val

        resolved = self._resolve_youtube_url(src) if self._is_youtube(src) else src
        
        # Cache non-empty valid stream URLs for 2 hours
        if resolved:
            self.resolved_urls_cache[camera_id] = (src, resolved, now + 7200.0)
        else:
            self.resolved_urls_cache.pop(camera_id, None)
        return resolved

    def get_video_capture_args(self, camera_id):
        """Return (target, apiPreference) for cv2.VideoCapture."""
        camera_id = str(camera_id)
        target = self.resolve_target(camera_id)
        src = self.get_source(camera_id) or ""
        
        if isinstance(target, int):
            # Device: return target and use auto/preferred in VideoCapture
            return target, None
        
        if isinstance(target, str):
            src_lower = src.lower()
            if src_lower.startswith(('http', 'rtsp', 'https')):
                return target, getattr(cv2, 'CAP_FFMPEG', None)
            
        return target, None

    def connect_camera(self, camera_id):
        """Resolve and register stream URL for a camera."""
        camera_id = str(camera_id)
        url = self.resolve_target(camera_id)
        if camera_id not in self.locks:
            self.locks[camera_id] = threading.Lock()
        with self.locks[camera_id]:
            self.connections[camera_id] = {"url": str(url), "status": "connected"}
        print(f"[CameraManager] Connected {camera_id} -> {str(url)[:60]}...")
        return url

    def disconnect_camera(self, camera_id):
        """Mark camera as disconnected."""
        camera_id = str(camera_id)
        if camera_id not in self.locks:
            self.locks[camera_id] = threading.Lock()
        with self.locks[camera_id]:
            if camera_id in self.connections:
                self.connections[camera_id]["status"] = "disconnected"
        print(f"[CameraManager] Disconnected {camera_id}")

    def get_camera_status(self, camera_id):
        """Return connection status."""
        camera_id = str(camera_id)
        if camera_id not in self.locks:
            self.locks[camera_id] = threading.Lock()
        with self.locks[camera_id]:
            return self.connections.get(camera_id, {"status": "not connected"})

    # ---- Dynamic source management ----
    def update_sources(self, sources: dict):
        """Replace all sources with provided mapping of {str(id): url}."""
        self.camera_sources = {str(k): v for k, v in (sources or {}).items()}
        for k in list(self.locks.keys()):
            if k not in self.camera_sources:
                # keep lock but it may be cleaned up later
                pass
        for cam_id in self.camera_sources:
            if cam_id not in self.locks:
                self.locks[cam_id] = threading.Lock()

    def set_source(self, camera_id, url: str):
        camera_id = str(camera_id)
        self.camera_sources[camera_id] = url
        if camera_id not in self.locks:
            self.locks[camera_id] = threading.Lock()

    def remove_source(self, camera_id):
        camera_id = str(camera_id)
        self.camera_sources.pop(camera_id, None)
