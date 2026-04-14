import os
import sys
import re
import threading
import time
import io
from urllib.request import urlopen
from concurrent.futures import ThreadPoolExecutor

import customtkinter as ctk
from tkinter import filedialog
from PIL import Image

import yt_dlp

# ==============================================================================
# CONFIG
# ==============================================================================

APP_NAME = "BTN Video Downloader"
APP_VERSION = "1.0.0"
DEFAULT_OUTPUT_DIR = os.path.join(os.path.expanduser("~"), "Downloads", "BTN_Videos")
MAX_CONCURRENT = 2

# Determine base path for bundled assets
if getattr(sys, 'frozen', False):
    # If running as EXE, files are in _MEIPASS (for OneFile) or EXE dir (for OneDir)
    if hasattr(sys, '_MEIPASS'):
        BASE_DIR = sys._MEIPASS
    else:
        BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# For ffmpeg/ffprobe, we might want them next to the EXE if not bundled
EXE_DIR = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else BASE_DIR

FFMPEG_PATH = os.path.join(BASE_DIR, "ffmpeg.exe")
if not os.path.exists(FFMPEG_PATH):
    FFMPEG_PATH = os.path.join(EXE_DIR, "ffmpeg.exe")

ICON_PATH = os.path.join(BASE_DIR, "logo.ico")

# Colors
C = {
    "bg":           "#0d0d1a",
    "card":         "#181830",
    "card_h":       "#1f1f3a",
    "input":        "#12122a",
    "accent":       "#7c6cf0",
    "accent_h":     "#8f80ff",
    "accent_glow":  "#b0a4ff",
    "accent_dim":   "#3d3670",
    "success":      "#2dd4a8",
    "success_d":    "#1db88e",
    "error":        "#ff6b6b",
    "error_d":      "#ee5a5a",
    "warning":      "#fbbf24",
    "live":         "#ff4444",
    "live_dim":     "#4a1a1a",
    "txt":          "#f0f0ff",
    "txt2":         "#9898c0",
    "txt3":         "#5c5c80",
    "border":       "#28284a",
    "border_l":     "#3a3a60",
    "youtube":      "#ff4444",
    "facebook":     "#4a90d9",
    "tiktok":       "#25f4ee",
    "instagram":    "#e1306c",
    "twitter":      "#1da1f2",
    "generic":      "#7c6cf0",
    "prog_bg":      "#28284a",
}

QUALITY_OPTIONS = {
    "Tốt nhất (Auto)": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best",
    "1080p": "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio/best[height<=1080]",
    "720p": "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio/best[height<=720]",
    "480p": "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=480]+bestaudio/best[height<=480]",
    "360p": "bestvideo[height<=360][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=360]+bestaudio/best[height<=360]",
}

FORMAT_OPTIONS = {
    "MP4 (Video)": {"type": "video", "pp": []},
    "MP3 (Chỉ âm thanh)": {
        "type": "audio", "format": "bestaudio/best",
        "pp": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}],
    },
}

PLATFORM_PATTERNS = {
    "youtube":   [r"youtube\.com", r"youtu\.be"],
    "facebook":  [r"facebook\.com", r"fb\.watch", r"fb\.com"],
    "tiktok":    [r"tiktok\.com"],
    "instagram": [r"instagram\.com"],
    "twitter":   [r"twitter\.com", r"x\.com"],
}


# ==============================================================================
# UTILS
# ==============================================================================

def detect_platform(url):
    low = url.lower()
    for plat, pats in PLATFORM_PATTERNS.items():
        for p in pats:
            if re.search(p, low):
                return plat
    return "generic"

def fmt_size(b):
    if not b or b == 0: return "N/A"
    for u in ["B", "KB", "MB", "GB"]:
        if abs(b) < 1024: return f"{b:.1f} {u}"
        b /= 1024
    return f"{b:.1f} TB"

def fmt_dur(s):
    if s is None: return "N/A"
    s = int(s)
    h, r = divmod(s, 3600)
    m, sc = divmod(r, 60)
    return f"{h}:{m:02d}:{sc:02d}" if h else f"{m}:{sc:02d}"

def fmt_speed(sp):
    if not sp: return ""
    return f"{fmt_size(sp)}/s"

def plat_color(p): return C.get(p, C["generic"])

def plat_label(p):
    return {"youtube": "▶ YouTube", "facebook": "📘 Facebook", "tiktok": "♪ TikTok",
            "instagram": "📷 Instagram", "twitter": "𝕏 Twitter/X", "generic": "🌐 Khác"}.get(p, "🌐 Khác")

def extract_qualities(info):
    fmts = info.get("formats", [])
    seen = {}
    for f in fmts:
        h = f.get("height")
        if not h or f.get("vcodec", "none") == "none": continue
        tbr = f.get("tbr") or 0
        if h not in seen or tbr > seen[h].get("tbr", 0):
            seen[h] = {"height": h, "label": f"{h}p", "fps": int(f.get("fps") or 0),
                        "filesize": f.get("filesize") or f.get("filesize_approx") or 0, "tbr": tbr}
    return sorted(seen.values(), key=lambda x: x["height"], reverse=True)


# ==============================================================================
# DOWNLOAD ITEM DATA
# ==============================================================================

class DLItem:
    WAITING = "waiting"
    DOWNLOADING = "downloading"
    MERGING = "merging"
    DONE = "done"
    ERROR = "error"
    CANCELLED = "cancelled"
    LIVE_RECORDING = "live_recording"

    def __init__(self, url, output_dir, quality, format_key, is_live=False):
        self.url = url
        self.output_dir = output_dir
        self.quality = quality
        self.format_key = format_key
        self.is_live = is_live

        self.title = "Đang lấy thông tin..."
        self.duration = None
        self.platform = detect_platform(url)
        self.filesize = None
        self.total_filesize = None
        self.uploader = None

        self.status = self.WAITING
        self.progress = 0.0
        self.speed = None
        self.eta = None
        self.error_msg = None
        self.output_path = None
        self.resolution = None
        self.live_duration = 0  # seconds recorded for livestream
        self.live_start_time = None

        self.cancel_event = threading.Event()
        self.widget = None


# ==============================================================================
# DOWNLOAD MANAGER
# ==============================================================================

class DLManager:
    def __init__(self, app, max_c=MAX_CONCURRENT):
        self.app = app
        self.max_c = max_c
        self.pool = ThreadPoolExecutor(max_workers=max_c)
        self.active = 0
        self.lock = threading.Lock()
        self.queue = []

    def fetch_info(self, url, callback):
        def _f():
            try:
                opts = {"quiet": True, "no_warnings": True, "skip_download": True, "no_color": True}
                if os.path.exists(FFMPEG_PATH):
                    opts["ffmpeg_location"] = BASE_DIR
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(url, download=False)
                    callback(info, None)
            except Exception as e:
                callback(None, str(e))
        threading.Thread(target=_f, daemon=True).start()

    def add(self, item):
        self.queue.append(item)
        self._next()

    def _next(self):
        with self.lock:
            if self.active >= self.max_c: return
            for it in self.queue:
                if it.status == DLItem.WAITING:
                    self.active += 1
                    it.status = DLItem.LIVE_RECORDING if it.is_live else DLItem.DOWNLOADING
                    self.pool.submit(self._run, it)
                    self.app.after(0, lambda i=it: self.app._update_widget(i))
                    if self.active >= self.max_c: break

    def _run(self, item):
        try:
            fc = FORMAT_OPTIONS[item.format_key]
            is_audio = fc["type"] == "audio"

            opts = {
                "outtmpl": os.path.join(item.output_dir, "%(title)s.%(ext)s"),
                "quiet": True, "no_warnings": True, "no_color": True,
                "progress_hooks": [lambda d, it=item: self._prog(it, d)],
                "postprocessor_hooks": [lambda d, it=item: self._pp(it, d)],
                "merge_output_format": "mp4" if not is_audio else None,
            }
            if os.path.exists(FFMPEG_PATH):
                opts["ffmpeg_location"] = BASE_DIR

            if is_audio:
                opts["format"] = fc["format"]
                opts["postprocessors"] = fc["pp"]
            else:
                opts["format"] = QUALITY_OPTIONS[item.quality]
                opts["postprocessors"] = []

            # === LIVESTREAM OPTIONS ===
            if item.is_live:
                opts["live_from_start"] = True
                opts["wait_for_video"] = (5, 300)  # retry every 5s, up to 300s

                item.live_start_time = time.time()
                item.status = DLItem.LIVE_RECORDING
                self.app.after(0, lambda i=item: self.app._update_widget(i))

                # Start a timer thread to update live duration
                def _live_timer():
                    while not item.cancel_event.is_set() and item.status == DLItem.LIVE_RECORDING:
                        item.live_duration = int(time.time() - item.live_start_time)
                        self.app.after(0, lambda i=item: self.app._update_widget(i))
                        time.sleep(1)
                threading.Thread(target=_live_timer, daemon=True).start()

            if item.cancel_event.is_set():
                item.status = DLItem.CANCELLED
                self.app.after(0, lambda i=item: self.app._update_widget(i))
                return

            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(item.url, download=True)
                if info:
                    item.title = info.get("title", item.title)
                    rf = info.get("requested_formats", [])
                    if rf:
                        for r in rf:
                            h = r.get("height")
                            if h:
                                fps = r.get("fps", 0) or 0
                                fps_s = f" {int(fps)}fps" if fps > 30 else ""
                                item.resolution = f"{h}p{fps_s}"
                                break
                    elif info.get("height"):
                        h = info["height"]
                        fps = info.get("fps", 0) or 0
                        fps_s = f" {int(fps)}fps" if fps > 30 else ""
                        item.resolution = f"{h}p{fps_s}"

                    fs = info.get("filesize") or info.get("filesize_approx")
                    if not fs and rf:
                        fs = sum(r.get("filesize", 0) or r.get("filesize_approx", 0) or 0 for r in rf)
                    if fs: item.total_filesize = fs

            if not item.cancel_event.is_set():
                item.status = DLItem.DONE
                item.progress = 100.0
                self.app.after(0, lambda i=item: self.app._update_widget(i))

        except yt_dlp.utils.DownloadCancelled:
            item.status = DLItem.CANCELLED
            self.app.after(0, lambda i=item: self.app._update_widget(i))
        except Exception as e:
            item.status = DLItem.ERROR
            item.error_msg = str(e)
            self.app.after(0, lambda i=item: self.app._update_widget(i))
        finally:
            with self.lock:
                self.active -= 1
            self.app.after(0, self.app._update_statusbar)
            self._next()

    def _prog(self, item, d):
        if item.cancel_event.is_set():
            raise yt_dlp.utils.DownloadCancelled("Đã hủy")
        if d["status"] == "downloading":
            if not item.is_live:
                item.status = DLItem.DOWNLOADING
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            dl = d.get("downloaded_bytes", 0)
            if total > 0:
                item.progress = (dl / total) * 100
                item.filesize = dl
                item.total_filesize = total
            elif dl > 0:
                item.filesize = dl
            item.speed = d.get("speed")
            item.eta = d.get("eta")
            idict = d.get("info_dict", {})
            if idict and not item.resolution:
                h = idict.get("height")
                if h:
                    fps = idict.get("fps", 0) or 0
                    fps_s = f" {int(fps)}fps" if fps > 30 else ""
                    item.resolution = f"{h}p{fps_s}"
            self.app.after(0, lambda i=item: self.app._update_widget(i))
        elif d["status"] == "finished":
            item.output_path = d.get("filename")
            if not item.is_live:
                item.status = DLItem.MERGING
                item.progress = 100.0
            self.app.after(0, lambda i=item: self.app._update_widget(i))

    def _pp(self, item, d):
        if d["status"] == "started":
            item.status = DLItem.MERGING
            self.app.after(0, lambda i=item: self.app._update_widget(i))
        elif d["status"] == "finished":
            item.output_path = d.get("filename", item.output_path)

    def cancel(self, item):
        item.cancel_event.set()
        if item.status == DLItem.WAITING:
            item.status = DLItem.CANCELLED
            self.app.after(0, lambda i=item: self.app._update_widget(i))

    def cancel_all(self):
        for it in self.queue:
            if it.status in (DLItem.WAITING, DLItem.DOWNLOADING, DLItem.LIVE_RECORDING):
                self.cancel(it)

    def clear_done(self):
        done = {DLItem.DONE, DLItem.ERROR, DLItem.CANCELLED}
        self.queue = [i for i in self.queue if i.status not in done]

    def stats(self):
        return {
            "total": len(self.queue),
            "done": sum(1 for i in self.queue if i.status == DLItem.DONE),
            "dl": sum(1 for i in self.queue if i.status in (DLItem.DOWNLOADING, DLItem.LIVE_RECORDING)),
            "wait": sum(1 for i in self.queue if i.status == DLItem.WAITING),
            "err": sum(1 for i in self.queue if i.status == DLItem.ERROR),
        }


# ==============================================================================
# DOWNLOAD ITEM WIDGET
# ==============================================================================

class DLWidget(ctk.CTkFrame):
    def __init__(self, parent, item, mgr, **kw):
        super().__init__(parent, fg_color=C["card"], corner_radius=12,
                         border_width=1, border_color=C["border"], **kw)
        self.item = item
        self.mgr = mgr
        item.widget = self
        self._build()

    def _build(self):
        self.configure(height=130)
        self.grid_propagate(False)

        pc = plat_color(self.item.platform)
        self.accent = ctk.CTkFrame(self, width=5, fg_color=pc, corner_radius=3)
        self.accent.pack(side="left", fill="y", padx=(10, 0), pady=10)

        self.cancel_btn = ctk.CTkButton(
            self, text="✕", width=34, height=34,
            fg_color=C["card_h"], hover_color=C["error"],
            text_color=C["txt2"], font=ctk.CTkFont(size=13, weight="bold"),
            corner_radius=8, command=lambda: self.mgr.cancel(self.item),
        )
        self.cancel_btn.pack(side="right", padx=12, pady=10)

        ct = ctk.CTkFrame(self, fg_color="transparent")
        ct.pack(side="left", fill="both", expand=True, padx=(12, 8), pady=10)

        # Line 1: Title + badges
        l1 = ctk.CTkFrame(ct, fg_color="transparent")
        l1.pack(fill="x")

        self.title_lbl = ctk.CTkLabel(l1, text=self.item.title,
            font=ctk.CTkFont(size=13, weight="bold"), text_color=C["txt"], anchor="w")
        self.title_lbl.pack(side="left", fill="x", expand=True)

        # Live badge
        self.live_badge = ctk.CTkLabel(l1, text="🔴 LIVE", font=ctk.CTkFont(size=9, weight="bold"),
            text_color=C["live"], fg_color=C["live_dim"], corner_radius=4, padx=6, pady=1)
        if self.item.is_live:
            self.live_badge.pack(side="right", padx=(4, 0))
        
        self.plat_lbl = ctk.CTkLabel(l1, text=plat_label(self.item.platform),
            font=ctk.CTkFont(size=10), text_color=pc, anchor="e")
        self.plat_lbl.pack(side="right", padx=(4, 0))

        # Line 2: Quality + Speed
        l2 = ctk.CTkFrame(ct, fg_color="transparent", height=18)
        l2.pack(fill="x", pady=(3, 0))

        self.qual_badge = ctk.CTkLabel(l2, text="", font=ctk.CTkFont(size=10, weight="bold"),
            text_color=C["accent_glow"], fg_color=C["accent_dim"], corner_radius=4, padx=6, pady=1)

        self.speed_lbl = ctk.CTkLabel(l2, text="", font=ctk.CTkFont(size=11),
            text_color=C["txt3"], anchor="e")
        self.speed_lbl.pack(side="right")

        # Line 3: Progress + %
        l3 = ctk.CTkFrame(ct, fg_color="transparent")
        l3.pack(fill="x", pady=(5, 0))
        l3.grid_columnconfigure(0, weight=1)

        self.prog = ctk.CTkProgressBar(l3, height=16, fg_color=C["prog_bg"],
            progress_color=C["accent"], corner_radius=8)
        self.prog.grid(row=0, column=0, sticky="ew")
        self.prog.set(0)

        self.pct_lbl = ctk.CTkLabel(l3, text="0%", font=ctk.CTkFont(size=14, weight="bold"),
            text_color=C["accent_glow"], width=58, anchor="e")
        self.pct_lbl.grid(row=0, column=1, padx=(10, 0))

        # Line 4: Status + Size
        l4 = ctk.CTkFrame(ct, fg_color="transparent")
        l4.pack(fill="x", pady=(4, 0))

        self.stat_lbl = ctk.CTkLabel(l4, text="⏳ Đang chờ...",
            font=ctk.CTkFont(size=11), text_color=C["txt2"], anchor="w")
        self.stat_lbl.pack(side="left")

        self.size_lbl = ctk.CTkLabel(l4, text="", font=ctk.CTkFont(size=11),
            text_color=C["txt3"], anchor="e")
        self.size_lbl.pack(side="right")

    def update(self):
        it = self.item
        t = it.title
        self.title_lbl.configure(text=t if len(t) <= 52 else t[:49] + "...")

        # Progress bar
        self.prog.set(max(0, min(it.progress / 100, 1.0)))

        # Quality badge
        if it.resolution:
            self.qual_badge.configure(text=f"📺 {it.resolution}")
            self.qual_badge.pack(side="left")

        # ── WAITING ──
        if it.status == DLItem.WAITING:
            self.pct_lbl.configure(text="—", text_color=C["txt3"])
            self.stat_lbl.configure(text="⏳ Đang chờ...", text_color=C["txt2"])
            self.speed_lbl.configure(text=it.quality)
            self.size_lbl.configure(text="")

        # ── DOWNLOADING (normal video) ──
        elif it.status == DLItem.DOWNLOADING:
            self.pct_lbl.configure(text=f"{it.progress:.1f}%", text_color=C["accent_glow"])
            self.speed_lbl.configure(text=fmt_speed(it.speed), text_color=C["accent_glow"])
            eta = f"  Còn {fmt_dur(it.eta)}" if it.eta and it.eta > 0 else ""
            self.stat_lbl.configure(text=f"⬇  Đang tải...{eta}", text_color=C["accent_glow"])
            if it.total_filesize and it.total_filesize > 0:
                dl_s = fmt_size(it.filesize) if it.filesize else "0 B"
                self.size_lbl.configure(text=f"{dl_s} / {fmt_size(it.total_filesize)}")
            self.prog.configure(progress_color=C["accent"])

        # ── LIVE RECORDING ──
        elif it.status == DLItem.LIVE_RECORDING:
            self.pct_lbl.configure(text="🔴", text_color=C["live"])
            self.prog.configure(progress_color=C["live"])
            # Pulse the progress bar for live
            pulse = (time.time() % 2) / 2  # 0..1 cycle every 2s
            self.prog.set(0.3 + pulse * 0.4)

            dur_str = fmt_dur(it.live_duration)
            self.stat_lbl.configure(text=f"🔴  Đang ghi livestream...  ⏱ {dur_str}", text_color=C["live"])
            self.speed_lbl.configure(text=fmt_speed(it.speed), text_color=C["live"])
            if it.filesize and it.filesize > 0:
                self.size_lbl.configure(text=f"Đã ghi: {fmt_size(it.filesize)}", text_color=C["txt3"])
            else:
                self.size_lbl.configure(text="Đang chờ dữ liệu...", text_color=C["txt3"])

        # ── MERGING ──
        elif it.status == DLItem.MERGING:
            self.pct_lbl.configure(text="⏳", text_color=C["warning"])
            self.stat_lbl.configure(text="🔄  Đang ghép video + audio...", text_color=C["warning"])
            self.speed_lbl.configure(text="")
            self.size_lbl.configure(text="Vui lòng chờ")
            self.prog.configure(progress_color=C["warning"])
            self.prog.set(1.0)

        # ── DONE ──
        elif it.status == DLItem.DONE:
            self.pct_lbl.configure(text="✅", text_color=C["success"])
            self.prog.configure(progress_color=C["success"])
            self.prog.set(1.0)
            self.speed_lbl.configure(text="")

            if it.is_live:
                self.stat_lbl.configure(text=f"✅  Ghi xong!  ⏱ {fmt_dur(it.live_duration)}", text_color=C["success"])
            else:
                self.stat_lbl.configure(text="✅  Tải xong!", text_color=C["success"])

            parts = []
            if it.resolution: parts.append(f"📺 {it.resolution}")
            sz = it.total_filesize or it.filesize
            if sz: parts.append(fmt_size(sz))
            self.size_lbl.configure(text="  •  ".join(parts), text_color=C["success_d"])

            self.cancel_btn.configure(text="📂", fg_color=C["success_d"],
                hover_color=C["success"], text_color="#fff",
                command=lambda: os.startfile(it.output_dir) if os.path.isdir(it.output_dir) else None)

        # ── ERROR ──
        elif it.status == DLItem.ERROR:
            err = it.error_msg or "Lỗi không rõ"
            self.pct_lbl.configure(text="❌", text_color=C["error"])
            self.stat_lbl.configure(text="❌  Lỗi", text_color=C["error"])
            self.size_lbl.configure(text=err[:55] + "..." if len(err) > 55 else err, text_color=C["error_d"])
            self.speed_lbl.configure(text="")
            self.prog.configure(progress_color=C["error"])
            self.cancel_btn.configure(state="disabled")

        # ── CANCELLED ──
        elif it.status == DLItem.CANCELLED:
            self.pct_lbl.configure(text="—", text_color=C["txt3"])
            self.stat_lbl.configure(text="🚫  Đã hủy", text_color=C["txt3"])
            self.size_lbl.configure(text="")
            self.speed_lbl.configure(text="")
            self.prog.configure(progress_color=C["txt3"])
            self.cancel_btn.configure(state="disabled")


# ==============================================================================
# MAIN APP
# ==============================================================================

class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title(APP_NAME)
        self.geometry("860x860")
        self.minsize(700, 650)
        self.configure(fg_color=C["bg"])
        
        # Set icon
        if os.path.exists(ICON_PATH):
            try:
                self.iconbitmap(ICON_PATH)
            except Exception:
                pass
        self.grid_columnconfigure(0, weight=1)

        self.output_dir = DEFAULT_OUTPUT_DIR
        os.makedirs(self.output_dir, exist_ok=True)
        self.mgr = DLManager(self)
        self.cur_info = None
        self.is_fetching = False
        self.widgets = []

        self._header()
        self._url_sec()
        self._info_sec()
        self._opts_sec()
        self._dl_btn()
        self._queue_sec()
        self._statusbar()

        self.grid_rowconfigure(6, weight=1)
        self.bind("<Control-v>", lambda e: self._paste())
        self.bind("<Return>", lambda e: self._fetch())

    # ── HEADER ──
    def _header(self):
        h = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=0, height=56)
        h.grid(row=0, column=0, sticky="ew")
        h.grid_columnconfigure(1, weight=1)
        h.grid_propagate(False)
        ctk.CTkLabel(h, text="🎬", font=ctk.CTkFont(size=26)).grid(row=0, column=0, padx=(20, 8), pady=14)
        ctk.CTkLabel(h, text=APP_NAME, font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
                     text_color=C["txt"]).grid(row=0, column=1, sticky="w", pady=14)
        ctk.CTkLabel(h, text=f"v{APP_VERSION}", font=ctk.CTkFont(size=10), text_color=C["txt3"],
                     fg_color=C["bg"], corner_radius=6, padx=8, pady=2).grid(row=0, column=2, padx=(0,20), pady=14)

    # ── URL ──
    def _url_sec(self):
        f = ctk.CTkFrame(self, fg_color="transparent")
        f.grid(row=1, column=0, sticky="ew", padx=20, pady=(14, 6))
        f.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(f, text="🔗  Dán đường link video", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color=C["txt2"], anchor="w").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0,5))

        self.url_e = ctk.CTkEntry(f, height=42,
            placeholder_text="https://youtube.com/watch?v=...  hoặc link Facebook, TikTok...",
            font=ctk.CTkFont(size=13), fg_color=C["input"], border_color=C["border"],
            text_color=C["txt"], corner_radius=10)
        self.url_e.grid(row=1, column=0, sticky="ew", padx=(0, 8))

        ctk.CTkButton(f, text="📋 Dán", width=75, height=42, font=ctk.CTkFont(size=12),
            fg_color=C["card"], hover_color=C["card_h"], text_color=C["txt"],
            corner_radius=10, command=self._paste).grid(row=1, column=1, padx=(0, 6))

        self.fetch_btn = ctk.CTkButton(f, text="🔍 Lấy thông tin", width=130, height=42,
            font=ctk.CTkFont(size=12, weight="bold"), fg_color=C["accent"], hover_color=C["accent_h"],
            text_color="#fff", corner_radius=10, command=self._fetch)
        self.fetch_btn.grid(row=1, column=2)

    # ── VIDEO INFO ──
    def _info_sec(self):
        self.info_f = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=12,
                                    border_width=1, border_color=C["border"])
        self.info_f.grid(row=2, column=0, sticky="ew", padx=20, pady=(6, 6))
        self.info_f.grid_columnconfigure(1, weight=1)

        self.thumb = ctk.CTkLabel(self.info_f, text="🎥", font=ctk.CTkFont(size=36),
            width=140, height=80, fg_color=C["input"], corner_radius=8)
        self.thumb.grid(row=0, column=0, rowspan=4, padx=12, pady=12)

        self.v_title = ctk.CTkLabel(self.info_f, text="Chưa có video — Dán link và nhấn 'Lấy thông tin'",
            font=ctk.CTkFont(size=13, weight="bold"), text_color=C["txt"], anchor="w", wraplength=500)
        self.v_title.grid(row=0, column=1, sticky="w", padx=(0,12), pady=(12,1))

        self.v_detail = ctk.CTkLabel(self.info_f, text="", font=ctk.CTkFont(size=11),
            text_color=C["txt2"], anchor="w")
        self.v_detail.grid(row=1, column=1, sticky="w", padx=(0,12))

        self.v_qual = ctk.CTkLabel(self.info_f, text="", font=ctk.CTkFont(size=11),
            text_color=C["accent_glow"], anchor="w")
        self.v_qual.grid(row=2, column=1, sticky="w", padx=(0,12))
        self.v_qual.grid_remove()

        self.v_plat = ctk.CTkLabel(self.info_f, text="", font=ctk.CTkFont(size=10, weight="bold"),
            text_color=C["accent"], fg_color=C["accent_dim"], corner_radius=6, padx=8, pady=2)
        self.v_plat.grid(row=3, column=1, sticky="w", padx=(0,12), pady=(1,12))
        self.v_plat.grid_remove()

        # Live indicator
        self.v_live = ctk.CTkLabel(self.info_f, text="🔴 ĐANG PHÁT TRỰC TIẾP",
            font=ctk.CTkFont(size=11, weight="bold"), text_color=C["live"],
            fg_color=C["live_dim"], corner_radius=6, padx=8, pady=2)
        self.v_live.grid(row=3, column=1, sticky="w", padx=(0,12), pady=(1,12))
        self.v_live.grid_remove()

    # ── OPTIONS — each on its own row ──
    def _opts_sec(self):
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.grid(row=3, column=0, sticky="ew", padx=20, pady=(4, 4))

        # Row 1: Chất lượng (full width)
        r1 = ctk.CTkFrame(wrap, fg_color="transparent")
        r1.pack(fill="x", pady=(0, 5))
        r1.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(r1, text="📺  Chất lượng", font=ctk.CTkFont(size=11, weight="bold"),
                     text_color=C["txt2"], width=110, anchor="w").grid(row=0, column=0, sticky="w")

        self.q_var = ctk.StringVar(value="Tốt nhất (Auto)")
        self.q_menu = ctk.CTkOptionMenu(r1, variable=self.q_var,
            values=list(QUALITY_OPTIONS.keys()), font=ctk.CTkFont(size=12),
            fg_color=C["input"], button_color=C["accent"], button_hover_color=C["accent_h"],
            dropdown_fg_color=C["card"], corner_radius=8, height=36)
        self.q_menu.grid(row=0, column=1, sticky="ew", padx=(8, 0))

        self.q_hint = ctk.CTkLabel(r1, text="", font=ctk.CTkFont(size=10), text_color=C["txt3"], anchor="w")
        self.q_hint.grid(row=0, column=2, padx=(10, 0))

        # Row 2: Định dạng (full width)
        r2 = ctk.CTkFrame(wrap, fg_color="transparent")
        r2.pack(fill="x", pady=(0, 5))
        r2.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(r2, text="📁  Định dạng", font=ctk.CTkFont(size=11, weight="bold"),
                     text_color=C["txt2"], width=110, anchor="w").grid(row=0, column=0, sticky="w")

        self.fmt_var = ctk.StringVar(value="MP4 (Video)")
        ctk.CTkOptionMenu(r2, variable=self.fmt_var, values=list(FORMAT_OPTIONS.keys()),
            font=ctk.CTkFont(size=12), fg_color=C["input"],
            button_color=C["accent"], button_hover_color=C["accent_h"],
            dropdown_fg_color=C["card"], corner_radius=8, height=36).grid(
            row=0, column=1, sticky="ew", padx=(8, 0))

        # Row 3: Livestream toggle
        r3 = ctk.CTkFrame(wrap, fg_color="transparent")
        r3.pack(fill="x", pady=(0, 5))
        r3.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(r3, text="🔴  Livestream", font=ctk.CTkFont(size=11, weight="bold"),
                     text_color=C["txt2"], width=110, anchor="w").grid(row=0, column=0, sticky="w")

        self.live_var = ctk.BooleanVar(value=False)
        self.live_sw = ctk.CTkSwitch(r3, text="Ghi livestream (chờ đến khi kết thúc)",
            variable=self.live_var, font=ctk.CTkFont(size=11),
            text_color=C["txt2"], fg_color=C["prog_bg"],
            progress_color=C["live"], button_color=C["txt"],
            button_hover_color=C["live"])
        self.live_sw.grid(row=0, column=1, sticky="w", padx=(8, 0))

        # Row 4: Thư mục lưu (full width)
        r4 = ctk.CTkFrame(wrap, fg_color="transparent")
        r4.pack(fill="x")
        r4.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(r4, text="💾  Thư mục lưu", font=ctk.CTkFont(size=11, weight="bold"),
                     text_color=C["txt2"], width=110, anchor="w").grid(row=0, column=0, sticky="w")

        self.out_e = ctk.CTkEntry(r4, height=36, font=ctk.CTkFont(size=11),
            fg_color=C["input"], border_color=C["border"], text_color=C["txt2"], corner_radius=8)
        self.out_e.grid(row=0, column=1, sticky="ew", padx=(8, 6))
        self.out_e.insert(0, self.output_dir)

        ctk.CTkButton(r4, text="📂", width=36, height=36, font=ctk.CTkFont(size=13),
            fg_color=C["card"], hover_color=C["card_h"], corner_radius=8,
            command=self._browse).grid(row=0, column=2)

    # ── DOWNLOAD BUTTON ──
    def _dl_btn(self):
        f = ctk.CTkFrame(self, fg_color="transparent")
        f.grid(row=4, column=0, sticky="ew", padx=20, pady=(6, 4))
        self.dl_btn = ctk.CTkButton(f, text="⬇   TẢI VIDEO", height=48,
            font=ctk.CTkFont(size=15, weight="bold"), fg_color=C["accent"],
            hover_color=C["accent_h"], text_color="#fff", corner_radius=10,
            command=self._download)
        self.dl_btn.pack(fill="x")

    # ── QUEUE ──
    def _queue_sec(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=5, column=0, sticky="ew", padx=20, pady=(8, 4))
        hdr.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(hdr, text="📋  Danh sách tải xuống", font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=C["txt"]).grid(row=0, column=0, sticky="w")

        acts = ctk.CTkFrame(hdr, fg_color="transparent")
        acts.grid(row=0, column=1, sticky="e")
        ctk.CTkButton(acts, text="🗑 Xóa xong", width=95, height=28, font=ctk.CTkFont(size=10),
            fg_color=C["card"], hover_color=C["card_h"], text_color=C["txt2"],
            corner_radius=6, command=self._clear).pack(side="left", padx=(0,4))
        ctk.CTkButton(acts, text="⛔ Hủy hết", width=95, height=28, font=ctk.CTkFont(size=10),
            fg_color=C["card"], hover_color=C["error"], text_color=C["txt2"],
            corner_radius=6, command=lambda: self.mgr.cancel_all()).pack(side="left")

        self.queue_c = ctk.CTkScrollableFrame(self, fg_color=C["bg"], corner_radius=10,
            scrollbar_button_color=C["border"], scrollbar_button_hover_color=C["accent"])
        self.queue_c.grid(row=6, column=0, sticky="nsew", padx=20, pady=(0, 4))
        self.queue_c.grid_columnconfigure(0, weight=1)

        self.empty_lbl = ctk.CTkLabel(self.queue_c,
            text="🎯  Chưa có video nào\nDán link và nhấn 'Tải Video' để bắt đầu",
            font=ctk.CTkFont(size=12), text_color=C["txt3"], justify="center")
        self.empty_lbl.grid(row=0, column=0, pady=24)

    # ── STATUS BAR ──
    def _statusbar(self):
        bar = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=0, height=30)
        bar.grid(row=7, column=0, sticky="ew")
        bar.grid_columnconfigure(0, weight=1)
        bar.grid_propagate(False)

        self.stat_lbl = ctk.CTkLabel(bar, text="  Sẵn sàng  •  Dán link để bắt đầu",
            font=ctk.CTkFont(size=10), text_color=C["txt3"], anchor="w")
        self.stat_lbl.grid(row=0, column=0, sticky="w", padx=14, pady=5)

        ok = os.path.exists(FFMPEG_PATH)
        ctk.CTkLabel(bar, text=f"FFmpeg: {'✅' if ok else '❌'}", font=ctk.CTkFont(size=10),
            text_color=C["success"] if ok else C["error"], anchor="e").grid(
            row=0, column=1, sticky="e", padx=14, pady=5)

    # ── HANDLERS ──
    def _paste(self):
        try:
            c = self.clipboard_get()
            self.url_e.delete(0, "end")
            self.url_e.insert(0, c.strip())
        except: pass

    def _browse(self):
        f = filedialog.askdirectory(initialdir=self.output_dir)
        if f:
            self.output_dir = f
            self.out_e.delete(0, "end")
            self.out_e.insert(0, f)

    def _fetch(self):
        url = self.url_e.get().strip()
        if not url:
            self._status("⚠ Nhập link video!", C["warning"])
            return
        if self.is_fetching: return

        self.is_fetching = True
        self.fetch_btn.configure(text="⏳ Đang tải...", state="disabled")
        self.v_title.configure(text="🔄  Đang lấy thông tin...")
        self.v_detail.configure(text="Vui lòng chờ...", text_color=C["txt2"])
        self.v_qual.grid_remove()
        self.v_plat.grid_remove()
        self.v_live.grid_remove()
        self.q_hint.configure(text="")

        p = detect_platform(url)
        self._status(f"  Đang kết nối {plat_label(p)}...", plat_color(p))
        self.mgr.fetch_info(url, self._on_info)

    def _on_info(self, info, err):
        self.is_fetching = False
        self.after(0, lambda: self.fetch_btn.configure(text="🔍 Lấy thông tin", state="normal"))
        if err:
            self.after(0, lambda: self._show_error(err))
        else:
            self.cur_info = info
            self.after(0, lambda: self._show_info(info))

    def _show_info(self, info):
        title = info.get("title", "Không rõ")
        dur = info.get("duration")
        up = info.get("uploader", info.get("channel", ""))
        url = info.get("webpage_url", info.get("original_url", ""))
        plat = detect_platform(url)
        thumb = info.get("thumbnail")
        is_live = info.get("is_live", False)

        self.v_title.configure(text=title if len(title) <= 62 else title[:59] + "...")

        pts = []
        if dur: pts.append(f"⏱ {fmt_dur(dur)}")
        if up:
            u = up if len(up) <= 25 else up[:22] + "..."
            pts.append(f"👤 {u}")
        self.v_detail.configure(text="  •  ".join(pts), text_color=C["txt2"])

        # Quality info
        qs = extract_qualities(info)
        if qs:
            labels = [q["label"] for q in qs[:6]]
            b = qs[0]
            fps = f" {b['fps']}fps" if b.get("fps") and b["fps"] > 30 else ""
            sz = f"  ~{fmt_size(b['filesize'])}" if b.get("filesize") and b["filesize"] > 0 else ""
            self.v_qual.configure(text=f"📺  Có sẵn: {' · '.join(labels)}   |   Tốt nhất: {b['label']}{fps}{sz}")
            self.v_qual.grid()
            self.q_hint.configure(text=f"ℹ Tối đa {b['label']}{fps}", text_color=C["success"])
        else:
            self.v_qual.grid_remove()
            self.q_hint.configure(text="")

        # Platform badge
        self.v_plat.configure(text=f"  {plat_label(plat)}  ", text_color=plat_color(plat))

        # Live indicator
        if is_live:
            self.v_live.grid()
            self.v_plat.grid_remove()
            self.live_var.set(True)  # Auto-enable livestream mode
        else:
            self.v_live.grid_remove()
            self.v_plat.grid()
            self.live_var.set(False)

        if thumb:
            threading.Thread(target=self._load_thumb, args=(thumb,), daemon=True).start()

        self._status(f"  ✅ Lấy thông tin xong: {title[:40]}", C["success"])

    def _load_thumb(self, url):
        try:
            data = urlopen(url, timeout=10).read()
            img = Image.open(io.BytesIO(data)).resize((140, 80), Image.Resampling.LANCZOS)
            ci = ctk.CTkImage(light_image=img, dark_image=img, size=(140, 80))
            self.after(0, lambda: self.thumb.configure(image=ci, text=""))
            self._tr = ci
        except: pass

    def _show_error(self, err):
        self.v_title.configure(text="❌  Không thể lấy thông tin")
        self.v_qual.grid_remove()
        self.v_plat.grid_remove()
        self.v_live.grid_remove()
        self.q_hint.configure(text="")

        if "not a valid URL" in err or "Unsupported URL" in err:
            msg = "Link không hợp lệ."
        elif "Private video" in err:
            msg = "Video riêng tư."
        elif "Video unavailable" in err:
            msg = "Video không tồn tại hoặc đã xóa."
        elif "HTTP Error 429" in err:
            msg = "Quá nhiều yêu cầu, thử lại sau."
        elif "Sign in" in err or "login" in err.lower():
            msg = "Video yêu cầu đăng nhập."
        else:
            msg = err[:100]

        self.v_detail.configure(text=msg, text_color=C["error"])
        self._status(f"  ❌ {msg[:50]}", C["error"])

    def _download(self):
        url = self.url_e.get().strip()
        if not url:
            self._status("⚠ Nhập link!", C["warning"])
            return

        out = self.out_e.get().strip()
        if out: self.output_dir = out
        os.makedirs(self.output_dir, exist_ok=True)

        is_live = self.live_var.get()

        item = DLItem(url, self.output_dir, self.q_var.get(), self.fmt_var.get(), is_live=is_live)

        if self.cur_info:
            fu = self.cur_info.get("webpage_url", self.cur_info.get("original_url", ""))
            if fu == url or self.cur_info.get("original_url", "") == url:
                item.title = self.cur_info.get("title", item.title)
                item.duration = self.cur_info.get("duration")
                item.uploader = self.cur_info.get("uploader")

        self.empty_lbl.grid_remove()
        w = DLWidget(self.queue_c, item, self.mgr)
        w.grid(sticky="ew", pady=(0, 6))
        self.widgets.append(w)
        self.mgr.add(item)

        # Reset
        self.url_e.delete(0, "end")
        self.cur_info = None
        self.v_title.configure(text="Chưa có video — Dán link và nhấn 'Lấy thông tin'")
        self.v_detail.configure(text="", text_color=C["txt2"])
        self.v_qual.grid_remove()
        self.v_plat.grid_remove()
        self.v_live.grid_remove()
        self.thumb.configure(image=None, text="🎥")
        self.q_hint.configure(text="")
        self._update_statusbar()

    def _clear(self):
        done = {DLItem.DONE, DLItem.ERROR, DLItem.CANCELLED}
        rm = [w for w in self.widgets if w.item.status in done]
        for w in rm:
            w.destroy()
            self.widgets.remove(w)
        self.mgr.clear_done()
        if not self.widgets: self.empty_lbl.grid()
        self._update_statusbar()

    def _update_widget(self, item):
        if item.widget:
            try: item.widget.update()
            except: pass
        self._update_statusbar()

    def _update_statusbar(self):
        s = self.mgr.stats()
        ps = []
        if s["dl"]: ps.append(f"⬇ Đang tải: {s['dl']}")
        if s["wait"]: ps.append(f"⏳ Chờ: {s['wait']}")
        if s["done"]: ps.append(f"✅ Xong: {s['done']}")
        if s["err"]: ps.append(f"❌ Lỗi: {s['err']}")
        self.stat_lbl.configure(text=("  " + "  •  ".join(ps)) if ps else "  Sẵn sàng")

    def _status(self, txt, col=None):
        self.stat_lbl.configure(text=txt, text_color=col or C["txt3"])


# ==============================================================================
if __name__ == "__main__":
    App().mainloop()
