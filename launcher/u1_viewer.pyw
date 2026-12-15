"""U1 G-code Viewer launcher for Windows.

Double-click (or use the shortcut) to open the viewer in its own window.
It serves index.html from this repo on http://localhost:8765, visible to
this computer only, which the U1's stock Moonraker accepts for uploads.

    pythonw u1_viewer.pyw              open the viewer
    pythonw u1_viewer.pyw --serve      serve only, no window and no idle exit (what runs at sign-in)
    python  u1_viewer.pyw --install    add Desktop and Start menu shortcuts, and serve at sign-in
    python  u1_viewer.pyw --uninstall  remove all of them

G-code files in Documents/U1 jobs are served at /jobs/<name>, so
http://localhost:8765/?file=<name> opens that file in the viewer.

/calibration is the calibration suite (calibration.html), and /api/cal/... reads and writes its
data in calibration/data through calibration/u1cal. Only pages served here can call it.

/relay/... forwards the viewer's printer requests to Moonraker, so the page never has to
reach the printer itself. Browsers that block pages from the local network (like the
browser pane a Claude chat session drives) can still send prints this way.
/relay/discover scans this computer's local network for Moonraker printers, for when the
printer's address changes.

The live link lets any Claude session put G-code in front of Yarden in the viewer window that's
already open. The server watches the U1 jobs folders: when a G-code file there is new or changed,
every open viewer window gets it through /api/live/events and shows it in its own tab (a changed
file updates its tab in place). If no viewer window is open, one opens. A session on this computer
can also say "show this file" directly:

    python u1_viewer.pyw --show "<path to print.gcode>"

which copies the file into the U1 jobs folder if it isn't there, starts the server if needed, and
brings the file up in the window.

Only the Python standard library is used.
"""
import http.client
import ipaddress
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

APP_NAME = "U1 Viewer"
HOST = "127.0.0.1"
PORTS = range(8765, 8775)          # 8765 is also what .claude/launch.json uses
IDLE_EXIT_SECONDS = 2 * 60 * 60    # stop the server after 2 hours without requests
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)       # the repo folder, where index.html lives
ICON = os.path.join(HERE, "u1.ico")
# Only these files are served; everything else (.git, .claude, the launcher) is a 404.
ALLOWED = {"/": "index.html", "/index.html": "index.html", "/favicon.ico": os.path.join("launcher", "u1.ico"),
           "/calibration": "calibration.html", "/calibration.html": "calibration.html", "/skin.css": "skin.css"}
MARKER = b"<title>U1 G-code Viewer</title>"
# G-code files dropped here can be opened with ?file=<name>. Only plain names with a G-code
# extension are served, from this folder only (no subfolders, no "..").
def documents_dirs():
    """Windows' Documents folder (often moved into OneDrive), then the plain one under the user folder."""
    dirs = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            dirs.append(os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0]))
    except Exception:
        pass
    dirs.append(os.path.join(os.environ.get("USERPROFILE") or os.path.expanduser("~"), "Documents"))
    out = []
    for d in map(os.path.abspath, dirs):
        if os.path.normcase(d) not in map(os.path.normcase, out):
            out.append(d)
    return out


# Files are looked up in every candidate folder; the first is where --install creates it.
JOBS_DIRS = [os.path.join(d, "U1 jobs") for d in documents_dirs()]
if os.environ.get("U1_JOBS_DIR"):  # for testing: this folder only, so a test copy never sees or reacts to the real one
    JOBS_DIRS = [os.environ["U1_JOBS_DIR"]]
JOBS = JOBS_DIRS[0]
JOB_NAME = re.compile(r"^[^/\\:*?\"<>|]+\.(gcode|gco|g)$", re.IGNORECASE)


# The printer relay forwards only the requests the viewer makes, only to addresses on the
# local network (never the internet or this computer).
# The calibration suite's code and data live in calibration/ next to the viewer.
sys.path.insert(0, os.path.join(ROOT, "calibration"))
try:
    from u1cal import api as cal_api, chamber
except Exception as e:  # the viewer still works without it
    cal_api, chamber, CAL_IMPORT_ERROR = None, None, e

RELAY_ROUTES = {("GET", "/server/info"), ("GET", "/printer/objects/query"), ("POST", "/server/files/upload")}
RELAY_TIMEOUT = {"GET": 5, "POST": 120}  # seconds per network step; the viewer gives up on GETs after 6


def private_host(host):
    """True if every address the name resolves to is on a private or link-local network."""
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(host, None)}
    except OSError:
        return False
    def ok(a):
        ip = ipaddress.ip_address(a.split("%", 1)[0])
        return (ip.is_private or ip.is_link_local) and not ip.is_loopback and not ip.is_unspecified
    return bool(addrs) and all(ok(a) for a in addrs)


def local_networks():
    """The private IPv4 networks this computer is on, assumed to be /24 (what home routers hand out)."""
    addrs = set()
    try:
        addrs |= {ai[4][0] for ai in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        pass
    try:  # the address of the interface the default route uses; connecting a UDP socket sends nothing
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            addrs.add(s.getsockname()[0])
    except OSError:
        pass
    nets = []
    for a in sorted(addrs):
        ip = ipaddress.ip_address(a)
        if ip.is_private and not ip.is_loopback and not ip.is_link_local:
            net = ipaddress.ip_network(f"{a}/24", strict=False)
            if net not in nets:
                nets.append(net)
    return nets


# Moonraker's own port first: on the U1 it answers at once, while the web interface on port 80, which
# relays to it, sometimes takes seconds or times out. Both take the same requests.
SCAN_PORTS = (7125, 80)


def port_open(ip, port, timeout):
    try:
        socket.create_connection((ip, port), timeout=timeout).close()
        return True
    except OSError:
        return False


def moonraker_at(ip, port, tries=2):
    """Moonraker's /server/info at ip:port, or None. Printers on Wi-Fi can be slow to wake, so it's
    patient and asks twice."""
    def get(path):
        conn = http.client.HTTPConnection(ip, port, timeout=5)
        try:
            conn.request("GET", path, headers={"Accept": "application/json"})
            resp = conn.getresponse()
            return json.loads(resp.read(2_000_000)).get("result") if resp.status == 200 else None
        except (OSError, ValueError, AttributeError, http.client.HTTPException):
            return None
        finally:
            conn.close()
    for _ in range(tries):
        info = get("/server/info")
        if isinstance(info, dict) and ("moonraker_version" in info or "klippy_state" in info):
            break
    else:
        return None
    printer = get("/printer/info") if info.get("klippy_state") == "ready" else None
    return {"address": f"http://{ip}" + ("" if port == 80 else f":{port}"), "ip": ip,
            "hostname": (printer or {}).get("hostname") or "",
            "moonraker_version": info.get("moonraker_version") or "", "klippy_state": info.get("klippy_state") or ""}


def find_printers():
    """Every Moonraker printer on this computer's local networks. A fast sweep finds the addresses with
    a scan port open; only those few are then asked, patiently, whether they're Moonraker. Each hit's
    "web" is where its web interface (Fluidd) is, if port 80 is open."""
    from concurrent.futures import ThreadPoolExecutor
    hosts = [str(h) for net in local_networks() for h in net.hosts()]
    def sweep(pool, timeout):
        pairs = [(h, p) for h in hosts for p in SCAN_PORTS]
        out = {}
        for (h, p), ok in zip(pairs, pool.map(lambda hp: port_open(*hp, timeout), pairs)):
            if ok:
                out.setdefault(h, []).append(p)
        return out
    def check(ip, ports):
        hit = next((hit for p in SCAN_PORTS if p in ports and (hit := moonraker_at(ip, p))), None)
        if hit:  # port 80 only counts as the web interface if it answers a quick connect now
            hit["web"] = f"http://{ip}" if 80 in ports or port_open(ip, 80, 2) else hit["address"]
        return hit
    found = []
    # More connections at once makes Wi-Fi printers miss some; a slower second pass catches them.
    for workers, timeout in ((128, 1.0), (64, 2.0)):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            candidates = sweep(pool, timeout)
            found = [hit for hit in pool.map(lambda ip: check(ip, candidates[ip]), sorted(candidates)) if hit]
        if found:
            break
    return sorted(found, key=lambda p: ipaddress.ip_address(p["ip"]))


def message(text, error=False):
    """Show a Windows message box (pythonw has no console)."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10 if error else 0x40)
    except Exception:
        print(text, file=sys.stderr)


# ---------- live link ----------
# ---------- log ----------
# launcher/viewer.log: what the server and the viewer windows did, with the time, so "what closed my tab?" has
# an answer. One line per event; the file starts over (keeping the last one as viewer.log.1) past 1 MB.
LOG = os.path.join(HERE, "viewer.log")
LOG_LOCK = threading.Lock()


def log(text, port=None):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {port or '-'}  {text}\n"
    with LOG_LOCK:
        try:
            if os.path.exists(LOG) and os.path.getsize(LOG) > 1_000_000:
                os.replace(LOG, LOG + ".1")
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            pass


def job_path(name):
    """The file a jobs-folder name stands for, or None. The first folder that has it wins."""
    if not JOB_NAME.match(name) or ".." in name:
        return None
    return next((p for p in (os.path.join(d, name) for d in JOBS_DIRS) if os.path.isfile(p)), None)


def job_sig(path):
    """Changes whenever the file does. The viewer compares it to tell a new version from the same one."""
    st = os.stat(path)
    return f"{st.st_size}-{st.st_mtime_ns}"


class Live:
    """Tells every open viewer window when a G-code file should come up, and watches the jobs folders."""
    BACKLOG_SECONDS = 20  # a window that connects this soon after an announcement still gets it
    POLL_SECONDS = 1.0

    def __init__(self):
        self.lock = threading.Lock()
        self.clients = []           # (queue, is_window) per open viewer page; is_window: a launcher window, not
                                    # some other browser (like Claude's browser pane) that has the page open
        self.backlog = []           # (time, event) of recent announcements
        self.seen = {}              # name -> sig, as last announced or found
        self.quiet = threading.Lock()  # held while the calibration suite writes its own files
        self.window_opened = 0.0

    def connect(self, is_window):
        q = queue.Queue()
        with self.lock:
            self.clients.append((q, is_window))
            now = time.monotonic()
            for t, ev in self.backlog:
                if now - t < self.BACKLOG_SECONDS:
                    q.put(ev)
        return q

    def disconnect(self, q):
        with self.lock:
            self.clients = [c for c in self.clients if c[0] is not q]

    def windows(self):
        with self.lock:
            return len(self.clients)

    def announce(self, name, sig, port):
        """Send the file to every open page; open a window if no launcher window is open. Returns
        (pages it went to, whether a window was opened)."""
        ev = {"type": "open", "name": name, "sig": sig}
        with self.lock:
            now = time.monotonic()
            self.backlog = [(t, e) for t, e in self.backlog if now - t < self.BACKLOG_SECONDS and e["name"] != name]
            self.backlog.append((now, ev))
            for q, _ in self.clients:
                q.put(ev)
            n = len(self.clients)
            opened = not any(w for _, w in self.clients) and now - self.window_opened > self.BACKLOG_SECONDS
            if opened:
                self.window_opened = now
        log(f"file shown: {name} (to {n} open page{'s' if n != 1 else ''}{', and a new window opened' if opened else ''})", port)
        if opened:  # the new window picks up the rest of the backlog when it connects
            open_window(f"http://localhost:{port}/?file=" + urllib.parse.quote(name))
        return n, opened

    def scan(self):
        out = {}
        for d in JOBS_DIRS:
            try:
                entries = list(os.scandir(d))
            except OSError:
                continue
            for e in entries:
                if e.name not in out and JOB_NAME.match(e.name):
                    try:
                        if e.is_file():
                            st = e.stat()
                            out[e.name] = f"{st.st_size}-{st.st_mtime_ns}"
                    except OSError:
                        pass
        return out

    def mark_seen(self):
        """Take the folders as they are now, without announcing anything (after the calibration suite writes)."""
        self.seen = self.scan()

    def watch(self, port):
        """Announce a file once it's new or changed and has stayed the same for a poll, so a file still
        being written isn't shown half done."""
        with self.quiet:
            self.mark_seen()
        prev = dict(self.seen)
        while True:
            time.sleep(self.POLL_SECONDS)
            with self.quiet:
                now = self.scan()
                for name, sig in now.items():
                    if self.seen.get(name) != sig and prev.get(name) == sig and not sig.startswith("0-"):
                        self.seen[name] = sig
                        try:
                            self.announce(name, sig, port)
                        except Exception:
                            pass
                for name in [n for n in self.seen if n not in now]:
                    del self.seen[name]
            prev = now


live = Live()


# ---------- server ----------
last_request = time.monotonic()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def send_head(self):
        global last_request
        last_request = time.monotonic()
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        if path.startswith("/jobs/"):
            return self.send_job(urllib.parse.unquote(path[len("/jobs/"):]))
        rel = ALLOWED.get(path)
        if rel is None:
            self.send_error(404)
            return None
        self.path = "/" + rel.replace(os.sep, "/")
        return super().send_head()

    def send_job(self, name):
        full = job_path(name)
        if full is None:
            self.send_error(404)
            return None
        f = open(full, "rb")
        st = os.fstat(f.fileno())
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(st.st_size))
        self.send_header("X-U1-Sig", f"{st.st_size}-{st.st_mtime_ns}")
        self.end_headers()
        return f

    # ----- printer relay and calibration API -----
    def do_GET(self):
        if self.path.split("?", 1)[0] == "/api/live/events":
            return self.live_events()
        if self.path.split("?", 1)[0] == "/api/save":  # lets the page know this server can save files
            return self.relay_error(200, "save")
        if self.path.startswith("/relay/"):
            return self.relay("GET")
        if self.path.startswith("/api/cal/"):
            return self.calibration("GET")
        return super().do_GET()

    def do_POST(self):
        if self.path.split("?", 1)[0] == "/api/live/open":
            return self.live_open()
        if self.path.split("?", 1)[0] == "/api/save":
            return self.save_job()
        if self.path.split("?", 1)[0] == "/api/log":
            return self.page_log()
        if self.path.startswith("/relay/"):
            return self.relay("POST")
        if self.path.startswith("/api/cal/"):
            return self.calibration("POST")
        self.send_error(405)

    def local_host(self):
        port = self.server.server_address[1]
        return self.headers.get("Host") in {f"localhost:{port}", f"127.0.0.1:{port}"}

    def live_events(self):
        """A server-sent event stream: one "open" event per file to show. Open windows keep it open."""
        if not self.local_host():
            return self.relay_error(403, "Only the viewer on this computer can listen.")
        q = live.connect("w=1" in self.path.partition("?")[2].split("&"))
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            while True:
                try:
                    ev = q.get(timeout=15)
                    self.wfile.write(b"data: " + json.dumps(ev).encode() + b"\n\n")
                except queue.Empty:
                    self.wfile.write(b": still here\n\n")
                self.wfile.flush()
        except OSError:
            pass
        finally:
            live.disconnect(q)

    def live_open(self):
        """POST {"file": "<name in the U1 jobs folder>"} brings that file up in the viewer windows."""
        global last_request
        last_request = time.monotonic()
        if not self.from_this_page("X-U1-Live"):
            return self.relay_error(403, "Only programs on this computer can open files in the viewer.")
        try:
            length = int(self.headers.get("Content-Length") or 0)
            name = str(json.loads(self.rfile.read(min(length, 100_000)) or b"{}").get("file") or "")
        except (ValueError, AttributeError):
            return self.relay_error(400, 'Send JSON like {"file": "print.gcode"}.')
        full = job_path(name)
        if full is None:
            return self.relay_error(404, f"{name!r} isn't in the U1 jobs folder.")
        sig = job_sig(full)
        live.seen[name] = sig  # the folder watcher needn't announce it again
        windows, opened = live.announce(name, sig, self.server.server_address[1])
        body = json.dumps({"file": name, "windows": windows, "opened_window": opened}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def page_log(self):
        """POST {"text": "..."}: a viewer page notes what it did (a tab opened or closed, a muddle saved) in the log."""
        if not self.from_this_page("X-U1-Log"):
            return self.relay_error(403, "Only the viewer on this computer can write to the log.")
        try:
            length = int(self.headers.get("Content-Length") or 0)
            text = str(json.loads(self.rfile.read(min(length, 4000)) or b"{}").get("text") or "")
        except (ValueError, AttributeError):
            return self.relay_error(400, "Send JSON like {\"text\": \"...\"}.")
        log("page: " + re.sub(r"[\r\n]+", " ", text)[:500], self.server.server_address[1])
        self.send_response(204)
        self.end_headers()

    def save_job(self):
        """POST a G-code file as the body, ?name=<file name>: saved in the U1 jobs folder under that name, or
        "name (2)" and up if it's taken. The viewer's Muddle panel saves its result this way."""
        global last_request
        last_request = time.monotonic()
        if not self.from_this_page("X-U1-Save"):
            return self.relay_error(403, "Only the viewer on this computer can save files.")
        q = urllib.parse.parse_qs(self.path.partition("?")[2])
        name = os.path.basename((q.get("name") or [""])[0]).strip()
        if not JOB_NAME.match(name) or ".." in name:
            name = (re.sub(r"[^\w .()\-]", "_", os.path.splitext(name)[0]).strip(" .") or "print") + ".gcode"
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= 1_000_000_000:
            return self.relay_error(413, "Send the G-code file as the request body (up to 1 GB).")
        jobs = next((d for d in JOBS_DIRS if os.path.isdir(d)), JOBS)
        os.makedirs(jobs, exist_ok=True)
        base, ext = os.path.splitext(name)
        out_name, k = name, 2
        with live.quiet:  # the page shows it already; the folder watcher needn't announce it
            while os.path.exists(os.path.join(jobs, out_name)):  # never overwrite
                out_name = f"{base} ({k}){ext}"
                k += 1
            dest = os.path.join(jobs, out_name)
            part = dest + ".part"
            try:
                with open(part, "wb") as f:
                    while length > 0:
                        chunk = self.rfile.read(min(length, 1 << 20))
                        if not chunk:
                            raise OSError("the upload stopped part-way")
                        f.write(chunk)
                        length -= len(chunk)
                os.replace(part, dest)
            except OSError as e:
                try:
                    os.remove(part)
                except OSError:
                    pass
                return self.relay_error(500, f"Couldn't save it: {e}")
            live.seen[out_name] = job_sig(dest)
        log(f"saved from the viewer: {out_name}", self.server.server_address[1])
        body = json.dumps({"file": out_name, "sig": job_sig(dest)}, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def from_this_page(self, header):
        """Only pages served here may call the relay or the calibration API: a custom header makes browsers
        refuse it to other sites (they'd need a CORS preflight, which is never granted), and the Host and
        Origin checks stop DNS-rebinding pages."""
        port = self.server.server_address[1]
        local = {f"localhost:{port}", f"127.0.0.1:{port}"}
        origin = self.headers.get("Origin")
        return (self.headers.get(header) == "1" and self.headers.get("Host") in local
                and (origin is None or urllib.parse.urlsplit(origin).netloc in local))

    def calibration(self, method):
        global last_request
        last_request = time.monotonic()
        if not self.from_this_page("X-U1-Cal"):
            return self.relay_error(403, "Only the calibration page on this computer can use this.")
        if cal_api is None:
            return self.relay_error(500, f"The calibration suite didn't load: {CAL_IMPORT_ERROR}")
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > 1_000_000:
                return self.relay_error(413, "Too big.")
            body = json.loads(self.rfile.read(length) or b"{}") if method == "POST" else {}
            cal_api.set_jobs_dir(next((d for d in JOBS_DIRS if os.path.isdir(d)), JOBS))
            with live.quiet:  # files the calibration suite writes don't pop up as tabs
                try:
                    out = cal_api.handle(method, self.path.split("?", 1)[0], body)
                finally:
                    live.mark_seen()
            status = 200
        except cal_api.ApiError as e:
            out, status = {"error": {"message": str(e)}}, 400
        except Exception as e:
            out, status = {"error": {"message": f"Something went wrong: {e!r}"}}, 500
        data = json.dumps(out, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def relay_error(self, status, text):
        body = ('{"error":{"message":' + json.dumps(text) + '}}').encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def relay(self, method):
        """Forward a Moonraker request to the printer, so the page only ever talks to localhost."""
        global last_request
        last_request = time.monotonic()
        if not self.from_this_page("X-U1-Relay"):
            return self.relay_error(403, "Only the U1 viewer on this computer can use the printer relay.")
        path = self.path[len("/relay"):]
        if path == "/ping":  # lets the viewer know the relay is here
            return self.relay_error(200, "relay")
        if path == "/discover" and method == "GET":  # scan the local network for printers
            body = json.dumps({"networks": [str(n) for n in local_networks()], "printers": find_printers()}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if (method, path.split("?", 1)[0]) not in RELAY_ROUTES:
            return self.relay_error(404, "The relay doesn't forward that request.")
        target = urllib.parse.urlsplit(self.headers.get("X-U1-Printer", ""))
        if target.scheme not in ("http", "https") or not target.hostname or not private_host(target.hostname):
            return self.relay_error(400, "The printer's address must be on your own network, like 192.168.1.50.")
        conn_cls = http.client.HTTPSConnection if target.scheme == "https" else http.client.HTTPConnection
        conn = conn_cls(target.hostname, target.port, timeout=RELAY_TIMEOUT[method])
        try:
            conn.putrequest(method, path, skip_accept_encoding=True)
            for h in ("X-Api-Key", "Content-Type", "Accept"):
                if self.headers.get(h):
                    conn.putheader(h, self.headers[h])
            length = int(self.headers.get("Content-Length") or 0)
            if method == "POST":
                conn.putheader("Content-Length", str(length))
            conn.endheaders()
            while length > 0:  # stream the upload straight through
                chunk = self.rfile.read(min(length, 256 * 1024))
                if not chunk:
                    break
                conn.send(chunk)
                length -= len(chunk)
            resp = conn.getresponse()
            body = resp.read()
        except (OSError, http.client.HTTPException) as e:
            return self.relay_error(502, f"Couldn't reach the printer at {target.hostname}: {e}")
        finally:
            conn.close()
        if chamber and resp.status == 200 and path.startswith("/server/info") and b"klippy_state" in body:
            try:  # a printer: the chamber logger reads from it
                chamber.remember(f"{target.scheme}://{target.netloc.rpartition('@')[2]}")
            except (OSError, ValueError):
                pass
        self.send_response(resp.status)
        self.send_header("Content-Type", resp.getheader("Content-Type", "application/json"))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


def viewer_running(port):
    try:
        with urllib.request.urlopen(f"http://localhost:{port}/", timeout=1.5) as r:
            return MARKER in r.read(4096)
    except Exception:
        return False


def start_server(ports=PORTS):
    """Return the port the viewer is served on, starting a server if needed."""
    for port in ports:
        if viewer_running(port):
            return port, None
        try:
            srv = ThreadingHTTPServer((HOST, port), Handler)
        except OSError:
            continue  # port taken by something else
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        threading.Thread(target=live.watch, args=(port,), daemon=True).start()
        log(f"server started (process {os.getpid()}), watching {'; '.join(JOBS_DIRS)}", port)
        if chamber:
            chamber.start()  # logs the chamber temperature during calibration prints
        return port, srv
    raise RuntimeError(f"No free port between {ports[0]} and {ports[-1]}.")


# ---------- browser window ----------
def find_browser():
    pf = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    candidates = []
    for base in filter(None, pf):
        candidates += [os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                       os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")]
    return next((c for c in candidates if os.path.isfile(c)), None)


def open_window(url):
    log(f"window opened: {url}")
    exe = find_browser()
    if exe:
        # w=1 marks the page as a launcher window, so the live link knows a window is open
        url += ("&" if "?" in url else "?") + "w=1"
        subprocess.Popen([exe, f"--app={url}", "--window-size=1400,900"], close_fds=True)
    else:
        webbrowser.open(url)


# ---------- shortcuts ----------
def shortcut_paths():
    desktop = os.path.join(os.environ["USERPROFILE"], "Desktop")
    try:  # OneDrive can move the Desktop; ask Windows where it is
        out = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                             capture_output=True, text=True, timeout=20, creationflags=0x08000000)
        if out.stdout.strip():
            desktop = out.stdout.strip()
    except Exception:
        pass
    programs = os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs")
    return [os.path.join(desktop, APP_NAME + ".lnk"), os.path.join(programs, APP_NAME + ".lnk")]


def startup_path():
    startup = os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs", "Startup")
    return os.path.join(startup, APP_NAME + " (server).lnk")


def ps_quote(s):
    return "'" + s.replace("'", "''") + "'"


def make_shortcut(lnk, pyw, args, description):
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut(" + ps_quote(lnk) + ");"
          "$s.TargetPath=" + ps_quote(pyw) + ";"
          "$s.Arguments=" + ps_quote(args) + ";"
          "$s.WorkingDirectory=" + ps_quote(HERE) + ";"
          "$s.IconLocation=" + ps_quote(ICON + ",0") + ";"
          "$s.Description=" + ps_quote(description) + ";"
          "$s.Save()")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                       capture_output=True, text=True, timeout=30, creationflags=0x08000000)
    if r.returncode != 0 or not os.path.isfile(lnk):
        message(f"Couldn't create the shortcut:\n{lnk}\n\n{r.stderr.strip()}", error=True)
        return False
    return True


def install():
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.isfile(pyw):
        pyw = sys.executable
    script = '"' + os.path.abspath(__file__) + '"'
    for lnk in shortcut_paths():
        if not make_shortcut(lnk, pyw, script, "Open the U1 G-code Viewer"):
            return 1
    if not make_shortcut(startup_path(), pyw, script + " --serve", "Serve the U1 G-code Viewer on localhost"):
        return 1
    os.makedirs(JOBS, exist_ok=True)
    # start the background server now, so it's there before the next sign-in
    subprocess.Popen([pyw, os.path.abspath(__file__), "--serve"], close_fds=True, creationflags=0x08000000)
    message("Added the U1 Viewer shortcut to your Desktop and Start menu, and set the viewer to run in the "
            "background whenever you sign in, at http://localhost:8765.\n\n"
            f"G-code files in {JOBS} open with http://localhost:8765/?file=<name>.\n\n"
            "To pin it to the taskbar: open Start, right-click U1 Viewer, then Pin to taskbar.")
    return 0


def uninstall():
    removed = [p for p in shortcut_paths() + [startup_path()] if os.path.isfile(p)]
    for p in removed:
        os.remove(p)
    message("Removed the U1 Viewer shortcuts." if removed else "There were no U1 Viewer shortcuts to remove.")
    return 0


# ---------- --show: bring a file up in the open viewer ----------
def running_port():
    return next((p for p in PORTS if viewer_running(p)), None)


def show(path):
    """Copy the file into the U1 jobs folder if needed, make sure the server runs, and show the file."""
    path = os.path.abspath(path)
    name = os.path.basename(path)
    if not os.path.isfile(path):
        print(f"No such file: {path}", file=sys.stderr)
        return 1
    if not JOB_NAME.match(name):
        print(f"The viewer opens .gcode, .gco and .g files with plain names, not {name!r}.", file=sys.stderr)
        return 1
    if os.path.normcase(job_path(name) or "") != os.path.normcase(path):
        os.makedirs(JOBS, exist_ok=True)
        dest = os.path.join(JOBS, name)
        shutil.copyfile(path, dest)
        print(f"Copied it to {dest}")
    port = running_port()
    if port is None:  # start the background server, the same one that runs at sign-in
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        subprocess.Popen([pyw if os.path.isfile(pyw) else sys.executable, os.path.abspath(__file__), "--serve"],
                         close_fds=True, creationflags=0x08000000)
        for _ in range(40):
            time.sleep(0.25)
            if (port := running_port()) is not None:
                break
        else:
            print("The viewer's server didn't start.", file=sys.stderr)
            return 1
    req = urllib.request.Request(f"http://localhost:{port}/api/live/open", data=json.dumps({"file": name}).encode(),
                                 headers={"Content-Type": "application/json", "X-U1-Live": "1"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            out = json.loads(r.read())
    except Exception as e:
        print(f"The viewer didn't take it: {e}", file=sys.stderr)
        return 1
    where = ("opened a new viewer window" if out.get("opened_window") else
             f"sent to {out['windows']} open viewer page" + ("s" if out["windows"] != 1 else ""))
    print(f"{name}: {where}, at http://localhost:{port}/?file={urllib.parse.quote(name)}")
    return 0


# ---------- main ----------
def main():
    if "--show" in sys.argv:
        i = sys.argv.index("--show")
        if i + 1 >= len(sys.argv):
            print("Usage: python u1_viewer.pyw --show <file.gcode>", file=sys.stderr)
            return 2
        return show(sys.argv[i + 1])
    if "--install" in sys.argv:
        return install()
    if "--uninstall" in sys.argv:
        return uninstall()
    if not os.path.isfile(os.path.join(ROOT, "index.html")):
        message(f"index.html wasn't found next to the launcher folder:\n{ROOT}", error=True)
        return 1
    serve_only = "--serve" in sys.argv
    ports = PORTS
    if "--port" in sys.argv:  # a fixed port, for testing a changed copy beside the one running at sign-in
        ports = [int(sys.argv[sys.argv.index("--port") + 1])]
    try:
        port, srv = start_server(ports)
    except Exception as e:
        if not serve_only:
            message(f"Couldn't start the viewer: {e}", error=True)
        return 1
    if serve_only:
        while srv is not None:  # run until sign-out; if another copy is serving, just exit
            time.sleep(3600)
        return 0
    open_window(f"http://localhost:{port}/")
    if srv is None:
        return 0  # another copy is already serving; it keeps running
    while time.monotonic() - last_request < IDLE_EXIT_SECONDS or (chamber and chamber.current()) or live.windows():
        time.sleep(30)
    log("server stopped: no viewer page for two hours", srv.server_address[1])
    srv.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
