"""Previews: what a link is, fetched only when the person points at it, and what a shared file is, for hover cards.

A link card is fetched by the server, never by the page, because the page's CSP (`img-src 'self' data:`) keeps it
from loading anything off the web: a chat could otherwise send data out through an image address. So the rule is the
README's: nothing remote is fetched from transcript text on its own. The page asks for a card only when the person
hovers or opens a link, and its picture and icon come back through the hub.

Every fetch is held to the same guards, at every hop of a redirect:
- http and https only, on the usual ports, with no user name or password in the address;
- the name is resolved here, every address it resolves to must be public (not private, loopback, link-local,
  multicast, reserved, or the tailnet's 100.64/10), and the connection goes to the address that was checked, so a
  second lookup can't swap in another one;
- two seconds for the whole fetch, redirects included, and at most 512 KB read;
- no cookies, no referrer, and a User-Agent that says nothing about who runs the hub.
Cards, pictures and refusals are kept on disk under the hub's state folder.
"""
import concurrent.futures, hashlib, html.parser, http.client, ipaddress, json, os, re, socket, ssl, struct, subprocess, tempfile, threading, time, zlib
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import hub_data as hub
from hub_base import STATE, Refused

CACHE = STATE / "previews"
TIMEOUT = 2.0
MAX_BYTES = 512 * 1024
MAX_HOPS = 4
PORTS = {"http": {80, 8080}, "https": {443, 8443}}
AGENT = "Mozilla/5.0 (compatible; LinkPreview)"
KEEP, KEEP_REFUSED = 7 * 86400, 600  # a card for a week; a refusal for ten minutes, so pointing again doesn't hammer a site
PAGE_TYPES = ("text/html", "application/xhtml+xml")
PICTURES = {"image/png": b"\x89PNG", "image/jpeg": b"\xff\xd8", "image/gif": b"GIF8", "image/webp": b"RIFF", "image/x-icon": b"\x00\x00\x01\x00", "image/vnd.microsoft.icon": b"\x00\x00\x01\x00"}
TAILNET = ipaddress.ip_network("100.64.0.0/10")
PICTURE_LINK = re.compile(r"\.(png|jpe?g|gif|webp)$", re.I)  # an address that names a picture the hub shows (never SVG)
NAT64 = ipaddress.ip_network("64:ff9b::/96")
_lookups = concurrent.futures.ThreadPoolExecutor(4, thread_name_prefix="preview-dns")


class NotFetched(Refused):
    """The address is one the hub won't fetch, or the fetch failed. The text says which, plainly."""


# ── the guards ──
def public(address: str) -> bool:
    """Whether an address is somewhere on the public internet. Anything else (this Mac, the home network, the tailnet,
    link-local and cloud metadata addresses, multicast, reserved space) is refused, including IPv4 hidden in IPv6."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if ip.version == 6:
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour:
            ip = ip.sixtofour
        elif ip.teredo:
            return False
        elif ip in NAT64:
            ip = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    if ip.version == 4 and ip in TAILNET:
        return False
    return ip.is_global and not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def checked_address(url: str):
    """(scheme, host, port, path, the public address to connect to), or NotFetched with the reason."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in PORTS:
        raise NotFetched("Only web addresses (http and https) are previewed.")
    if parts.username is not None or parts.password is not None:
        raise NotFetched("An address with a name or password in it isn't previewed.")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise NotFetched("That address has no host.")
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError:
        raise NotFetched("That address has a port that isn't a number.")
    future = _lookups.submit(socket.getaddrinfo, host, port, 0, socket.SOCK_STREAM)
    try:
        found = future.result(timeout=TIMEOUT)
    except concurrent.futures.TimeoutError:
        raise NotFetched(f"{host} didn't resolve in time.")
    except (OSError, UnicodeError):
        raise NotFetched(f"{host} doesn't resolve.")
    addresses = list(dict.fromkeys(info[4][0] for info in found))
    if not addresses or not all(public(a) for a in addresses):
        raise NotFetched(f"{host} is on this Mac or a private network, so the hub doesn't fetch it.")
    if port not in PORTS[scheme]:
        raise NotFetched(f"Only the usual web ports are previewed, not {port}.")
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    return scheme, host, port, path, addresses[0]


class _Pinned(http.client.HTTPConnection):
    """A connection to the address that was checked, whatever the name resolves to by now."""
    def __init__(self, host, port, address, timeout, secure):
        super().__init__(host, port, timeout=timeout)
        self._address, self._secure = address, secure

    def connect(self):
        sock = socket.create_connection((self._address, self.port), self.timeout)
        if self._secure:
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host)
        self.sock = self.held = sock  # held: http.client lets go of .sock once a response says it will close


def fetch(url: str, want, deadline=None, check=None):
    """GET a public address, following redirects through the same guards. `want` is the content types accepted.
    Returns (final url, content type, body of at most MAX_BYTES bytes, whether the body was cut short)."""
    deadline = deadline or time.monotonic() + TIMEOUT
    check = check or checked_address
    for _ in range(MAX_HOPS + 1):
        scheme, host, port, path, address = check(url)
        left = deadline - time.monotonic()
        if left <= 0:
            raise NotFetched("That page took too long to answer.")
        conn = _Pinned(host, port, address, left, scheme == "https")
        try:
            default = 443 if scheme == "https" else 80
            conn.putrequest("GET", path, skip_host=True, skip_accept_encoding=True)
            conn.putheader("Host", host if port == default else f"{host}:{port}")
            conn.putheader("User-Agent", AGENT)
            conn.putheader("Accept", ", ".join(want))
            conn.putheader("Accept-Encoding", "identity")
            conn.endheaders()
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                target = response.getheader("Location")
                if not target:
                    raise NotFetched("That page redirects nowhere.")
                url = urljoin(url, target.strip())
                continue
            if response.status != 200:
                raise NotFetched(f"That page answered {response.status}.")
            kind = (response.getheader("Content-Type") or "").split(";")[0].strip().lower()
            if kind not in want:
                raise NotFetched("That address isn't a web page." if "text/html" in want else "That picture isn't one the hub shows.")
            if (response.getheader("Content-Encoding") or "identity").lower() != "identity":
                raise NotFetched("That page came compressed.")
            body = b""
            while len(body) <= MAX_BYTES:
                if time.monotonic() > deadline:
                    raise NotFetched("That page took too long to answer.")
                if response.isclosed():
                    break
                conn.held.settimeout(max(0.05, deadline - time.monotonic()))
                chunk = response.read1(min(65536, MAX_BYTES + 1 - len(body)))  # whatever has come, so the deadline is checked between arrivals
                if not chunk:
                    break
                body += chunk
            return url, kind, body[:MAX_BYTES], len(body) > MAX_BYTES
        except (OSError, http.client.HTTPException) as error:
            if isinstance(error, socket.timeout) or "timed out" in str(error):
                raise NotFetched("That page took too long to answer.")
            raise NotFetched("That page couldn't be reached.")
        finally:
            conn.close()
    raise NotFetched("That page redirects too many times.")


# ── reading a page ──
class _Head(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta, self.icons, self.title, self._in_title, self.done = {}, [], "", False, False

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key and "content" in a and key not in self.meta:
                self.meta[key] = a["content"]
        elif tag == "link" and a.get("href"):
            rel = set(a.get("rel", "").lower().split())
            if rel & {"icon", "apple-touch-icon"}:
                self.icons.append((a["href"], "apple-touch-icon" in rel, a.get("sizes", "")))
        elif tag == "body":
            self.done = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "head":
            self.done = True

    def handle_data(self, data):
        if self._in_title and len(self.title) < 400:
            self.title += data


def _tidy(text, limit):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def _picture(base, value):
    """An id for a picture the page names, kept so the hub fetches only pictures a fetched card pointed to."""
    if not value:
        return None
    url = urljoin(base, value.strip())
    if urlsplit(url).scheme not in PORTS:
        return None
    pid = _key(url)
    folder = CACHE / "img"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{pid}.url").write_text(url)
    return pid


def read_card(url, body):
    head = _Head()
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        text = body.decode("latin-1")
    try:
        head.feed(text)
    except Exception:  # a broken page still gives what was read before it broke
        pass
    m = head.meta
    host = urlsplit(url).hostname or ""
    icons = sorted(head.icons, key=lambda i: (not i[1], i[2] == ""))  # a touch icon is sharper than a 16px favicon
    return {"url": url, "host": host.removeprefix("www."),
            "title": _tidy(m.get("og:title") or m.get("twitter:title") or head.title, 200),
            "description": _tidy(m.get("og:description") or m.get("twitter:description") or m.get("description"), 300),
            "site": _tidy(m.get("og:site_name"), 80),
            "image": _picture(url, m.get("og:image") or m.get("og:image:url") or m.get("twitter:image")),
            "icon": _picture(url, icons[0][0] if icons else "/favicon.ico")}


def _cached(path: Path, keep: int):
    try:
        kept = json.loads(path.read_text())
        return kept if time.time() - kept["at"] < keep else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def link_card(url: str, fetch_it: bool = True) -> dict:
    """The card for a link: title, description, site name, and ids for its picture and icon (see `picture`)."""
    url = str(url or "").strip()
    if not re.match(r"^https?://", url, re.I) or len(url) > 2048:
        raise NotFetched("Only web addresses (http and https) are previewed.")
    path = CACHE / f"{_key(url)}.json"
    kept = _cached(path, KEEP)
    if kept and "card" in kept:
        return kept["card"]
    if kept and "refused" in kept and time.time() - kept["at"] < KEEP_REFUSED:
        raise NotFetched(kept["refused"])
    if not fetch_it:
        return {}
    CACHE.mkdir(parents=True, exist_ok=True)
    parts = urlsplit(url)
    if PICTURE_LINK.search(parts.path):
        # A link to a picture is its own card: nothing is fetched now, and the picture comes through `picture`, under
        # the same guards as any card's picture (public address, 512 KB, checked by its first bytes, never SVG).
        card = {"url": url, "host": (parts.hostname or "").removeprefix("www."), "title": unquote(parts.path.rsplit("/", 1)[-1])[:200],
                "description": "", "site": "", "image": _picture(url, url), "icon": None, "kind": "image", "asked": url}
        path.write_text(json.dumps({"at": time.time(), "card": card}))
        return card
    try:
        final, _, body, _ = fetch(url, PAGE_TYPES)
        card = {**read_card(final, body), "asked": url}
    except NotFetched as refused:
        path.write_text(json.dumps({"at": time.time(), "refused": str(refused)}))
        raise
    path.write_text(json.dumps({"at": time.time(), "card": card}))
    return card


def cached_cards(urls) -> dict:
    """The cards already fetched for these links. Never fetches: this is what a list can show without anyone pointing."""
    out = {}
    for url in list(urls)[:60]:
        try:
            card = link_card(url, fetch_it=False)
        except Refused:
            continue
        if card:
            out[url] = card
    return out


def sniff(data: bytes, kind: str) -> bool:
    lead = PICTURES.get(kind)
    return bool(lead) and data.startswith(lead) and (kind != "image/webp" or data[8:12] == b"WEBP")


def picture(pid: str):
    """A card's picture or icon, through the hub. Only ids a fetched card named; fetched under the same guards."""
    if not re.fullmatch(r"[0-9a-f]{32}", pid or ""):
        raise NotFetched("That picture isn't available.")
    folder = CACHE / "img"
    data_path, meta_path = folder / f"{pid}.bin", folder / f"{pid}.json"
    meta = _cached(meta_path, KEEP)
    if meta and meta.get("type") and data_path.exists():
        return data_path.read_bytes(), meta["type"]
    if meta and meta.get("refused") and time.time() - meta["at"] < KEEP_REFUSED:
        raise NotFetched(meta["refused"])
    try:
        url = (folder / f"{pid}.url").read_text()
    except OSError:
        raise NotFetched("That picture isn't available.")
    try:
        _, kind, data, cut = fetch(url, tuple(PICTURES))
        if cut:
            raise NotFetched("That picture is over 512 KB.")
        if not sniff(data, kind):
            raise NotFetched("That picture isn't one the hub shows.")
    except NotFetched as refused:
        meta_path.write_text(json.dumps({"at": time.time(), "refused": str(refused)}))
        raise
    data_path.write_bytes(data)
    meta_path.write_text(json.dumps({"at": time.time(), "type": kind}))
    return data, kind


# ── what a shared file is, for a hover card ──
def image_size(path: Path):
    """Width and height from the file's header, for PNG, GIF, JPEG and WebP. None when it can't tell."""
    try:
        with open(path, "rb") as f:
            return hub.pixel_size(f.read(64 * 1024))
    except OSError:
        return None


# ── what a video, a recording or a PDF is: its length, picture size and pages, read from the file, never fetched ──
QLMANAGE, MDLS = "/usr/bin/qlmanage", "/usr/bin/mdls"
_facts = {}  # (path, mtime_ns, size) → what media_facts found, so a list of cards asking again reads nothing


def _boxes(f, start: int, end: int):
    """The boxes (atoms) of an MP4/MOV between two offsets: (type, where its body starts, where it ends). A box that
    doesn't fit stops the walk, so a broken file gives what was read before the break."""
    at, seen = start, 0
    while at + 8 <= end and seen < 4000:
        seen += 1
        f.seek(at)
        head = f.read(16)
        if len(head) < 8:
            return
        size, kind = struct.unpack(">I4s", head[:8])
        body = at + 8
        if size == 1:
            if len(head) < 16:
                return
            size, body = struct.unpack(">Q", head[8:16])[0], at + 16
        elif size == 0:
            size = end - at
        if size < body - at or at + size > end:
            return
        yield kind, body, at + size
        at += size


def movie_facts(path: Path) -> dict:
    """A movie's or recording's length in seconds (mvhd's duration over its timescale) and its picture size (the
    first track whose tkhd has one, turned by its matrix as a phone's upright video is), from the boxes of an MP4,
    MOV, M4A or M4V: about 20 small reads, wherever the moov box is. {} for a file that isn't one; `boxes` when it is
    one, and `track` whether its moov box was found with a video track in it."""
    out = {}
    try:
        with open(path, "rb") as f:
            end = os.fstat(f.fileno()).st_size
            f.seek(4)
            if f.read(4) not in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip"):
                return {}
            out["boxes"] = True  # it is one, whole or not
            for kind, body, stop in _boxes(f, 0, end):
                if kind != b"moov":
                    continue
                out["track"] = False
                for kind, inner, last in _boxes(f, body, stop):
                    if kind == b"mvhd":
                        f.seek(inner)
                        data = f.read(32)
                        scale, length = struct.unpack(">IQ", data[20:32]) if data[:1] == b"\x01" else struct.unpack(">II", data[12:20])
                        if scale and 0 < length < (1 << 63) - 1 and length != 0xFFFFFFFF:
                            out["duration"] = round(length / scale, 2)
                    elif kind == b"trak" and not out["track"]:
                        for part, at, _ in _boxes(f, inner, last):
                            if part != b"tkhd":
                                continue
                            f.seek(at)
                            data = f.read(96)
                            matrix = 52 if data[:1] == b"\x01" else 40
                            if len(data) < matrix + 44:
                                break
                            a, _b, _u, _c, d = struct.unpack(">iiiii", data[matrix:matrix + 20])
                            w, h = (v >> 16 for v in struct.unpack(">II", data[matrix + 36:matrix + 44]))
                            if w and h:
                                out.update(track=True, width=h if a == 0 and d == 0 else w, height=w if a == 0 and d == 0 else h)
                            break
                break
    except (OSError, struct.error):
        return {}
    return out


def _spotlight(path: Path, names) -> dict:
    """What Spotlight knows of a file (mdls), for what the file itself didn't say. {} when it isn't indexed."""
    try:
        said = subprocess.run([MDLS, *[x for name in names for x in ("-name", name)], str(path)], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    out = {}
    for line in said.splitlines():
        key, _, value = line.partition("=")
        try:
            out[key.strip()] = float(value.strip())
        except ValueError:
            pass
    return out


def pdf_pages(path: Path):
    """How many pages a PDF has, best effort: the largest /Count of a /Type /Pages in its page tree, read from the file
    and from its compressed object streams, else Spotlight's count. None when neither says."""
    try:
        with open(path, "rb") as f:
            data = f.read(24 * 1024 * 1024)
    except OSError:
        return None
    counts = []

    def scan(text: bytes):
        for found in re.finditer(rb"/Type\s*/Pages\b", text):
            near = text[max(0, found.start() - 600):found.end() + 600]
            counts.extend(int(n) for n in re.findall(rb"/Count\s+(\d{1,7})\b", near))

    scan(data)
    if not counts:
        for streams, found in enumerate(re.finditer(rb"/Type\s*/ObjStm\b.*?stream\r?\n", data, re.S)):
            if streams >= 200:
                break
            try:
                scan(zlib.decompressobj().decompress(data[found.end():found.end() + 4 * 1024 * 1024], 8 * 1024 * 1024))
            except zlib.error:
                continue
    if counts:
        return max(counts)
    pages = _spotlight(path, ["kMDItemNumberOfPages"]).get("kMDItemNumberOfPages")
    return int(pages) if pages else None


def media_facts(path: Path, kind: str) -> dict:
    """For a video: duration, width, height, and `poster` when a poster frame can be made; for a recording: duration;
    for a PDF: pages. From the file's own boxes or page tree first, Spotlight second, else nothing."""
    try:
        st = path.stat()
    except OSError:
        return {}
    key = (str(path), st.st_mtime_ns, st.st_size, kind)
    if key in _facts:
        return dict(_facts[key])
    out = {}
    if kind == "pdf":
        pages = pdf_pages(path)
        if pages:
            out["pages"] = pages
    elif kind in ("video", "audio"):
        found = movie_facts(path)
        if "duration" not in found or (kind == "video" and "width" not in found):
            known = _spotlight(path, ["kMDItemDurationSeconds", "kMDItemPixelWidth", "kMDItemPixelHeight"])
            if "duration" not in found and known.get("kMDItemDurationSeconds"):
                found["duration"] = round(known["kMDItemDurationSeconds"], 2)
            if kind == "video" and "width" not in found and known.get("kMDItemPixelWidth") and known.get("kMDItemPixelHeight"):
                found.update(width=int(known["kMDItemPixelWidth"]), height=int(known["kMDItemPixelHeight"]))
        if "duration" in found:
            out["duration"] = found["duration"]
        if kind == "video":
            if "width" in found:
                out["width"], out["height"] = found["width"], found["height"]
            out["poster"] = _poster_possible(path, found)
    if len(_facts) > 512:
        _facts.clear()
    _facts[key] = out
    return dict(out)


def file_info(sid: str, raw: str) -> dict:
    """Name, folder, size, time, and for text its line count and first lines; for an image its pixel size; for a
    video its length, picture size and whether a poster can be made; for a recording its length; for a PDF its pages."""
    path = hub.resolve_shared(sid, raw)
    st = path.stat()
    kind = hub.kind_of(path.name)
    home = str(Path.home())
    folder = str(path.parent)
    info = {"name": path.name, "path": str(path), "folder": "~" + folder[len(home):] if folder.startswith(home) else folder,
            "kind": kind, "size": st.st_size, "modified": st.st_mtime}
    if kind == "text":
        with open(path, "rb") as f:
            data = f.read(2_000_000)
        text = data.decode("utf-8", errors="replace")
        info["lines"] = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
        info["more"] = st.st_size > len(data)
        info["head"] = [line[:160] for line in text.splitlines()[:8]]
    elif kind == "image":
        size = image_size(path)
        if size:
            info["width"], info["height"] = size
    elif kind in ("video", "audio", "pdf"):
        info.update(media_facts(path, kind))
    return info


# ── thumbnails ──
THUMB_PX = 320
SIZES = (320, 640, 960)  # the list and filmstrip ask for the smallest; a chat asks for more, one picture alone the most


HEIC_QUALITY = "70"
AS_HEIC = ("image/png", "image/webp", "application/pdf")
KEPT = {"heic": "image/heic", "png": "image/png", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}


def _kept_thumb(folder: Path, key: str):
    """A thumbnail made before, whatever kind it was kept as, or None."""
    for ext, mime in KEPT.items():
        out = folder / f"{key}.{ext}"
        if out.exists():
            return out.read_bytes(), mime
    return None


def thumbnail(sid: str, path_text: str = "", ref: str = "", px=THUMB_PX, kind: str = ""):
    """A small copy of a shared image, the first page of a shared PDF, or a shared video's poster frame (`poster`),
    made once with macOS's sips (and Quick Look) and kept, so a chat or a panel of screenshots stays light. An image sips can't read (or an SVG, which is drawn at any size) comes back whole.

    `kind` "heic" (the iPhone app asks for it, `&as=heic`): the small copy of a PNG, a WebP or a PDF's page as a HEIC,
    which keeps its transparency and is about a quarter of the PNG's bytes at the same size. Every other caller gets
    what it always got."""
    heic = kind == "heic"
    try:
        px = int(px)
    except (TypeError, ValueError):
        px = THUMB_PX
    px = min(SIZES, key=lambda one: abs(one - px))
    folder = CACHE / "thumbs"
    folder.mkdir(parents=True, exist_ok=True)
    if ref:
        # A picture in the record itself: finding it reads the whole transcript (0.25 s for 65 MB), so one made before
        # is answered first. A ref is a place in one transcript, which only grows; the transcript is in the key, since
        # a session gets another one after /clear, where the same ref names another picture.
        hub.session_meta(sid)
        transcript = hub.transcript_of(sid)
        source, key = None, _key(f"{transcript}:{ref}:{px}{':heic' if heic else ''}")
        if hub.BLOB_REF.match(ref) and transcript is not None:
            held = _kept_thumb(folder, key)
            if held:
                return held
        data, mime = hub.blob_of(sid, ref)
    else:
        source = hub.resolve_shared(sid, path_text)
        if hub.kind_of(source.name) not in ("image", "pdf", "video"):
            raise Refused("That file isn't an image.")
        st = source.stat()
        mime, key = hub.mime_of(source), _key(f"{source}:{st.st_mtime_ns}:{st.st_size}:{px}")
        data = None
        if heic and mime in AS_HEIC:
            key = _key(f"{source}:{st.st_mtime_ns}:{st.st_size}:{px}:heic")
    if mime == "image/svg+xml":
        return source.read_bytes(), mime
    if mime.startswith("video/"):
        return poster(source, px, folder, key)
    out_kind = "jpeg" if mime == "image/jpeg" else "heic" if heic and mime in AS_HEIC else "png"
    out = folder / f"{key}.{out_kind}"
    if out.exists():
        return out.read_bytes(), f"image/{out_kind}"
    pdf = mime == "application/pdf"
    small = not pdf and (len(data) if data is not None else source.stat().st_size) < (32_000 if out_kind == "heic" else 48_000 if px == THUMB_PX else 96_000)
    if not small:
        with tempfile.TemporaryDirectory(dir=folder) as scratch:
            given = source
            if data is not None:
                given = Path(scratch) / f"in.{mime.split('/')[1]}"
                given.write_bytes(data)
            made = Path(scratch) / f"out.{out_kind}"
            quality = ["-s", "formatOptions", HEIC_QUALITY] if out_kind == "heic" else []
            try:
                subprocess.run(["/usr/bin/sips", "-Z", str(px), "-s", "format", out_kind, *quality, str(given), "--out", str(made)],
                               capture_output=True, timeout=8, check=True)
                os.replace(made, out)
                return out.read_bytes(), f"image/{out_kind}"
            except (OSError, subprocess.SubprocessError):
                if out_kind == "heic":  # a Mac that can't write one: the PNG's small copy, never the whole picture
                    return thumbnail(sid, path_text, ref, px)
    if pdf:
        raise Refused("That PDF has no page to show.")
    if data is not None and mime.split("/")[1] in KEPT:  # small enough to go whole: kept, so the next ask needn't read the transcript
        try:
            spare = folder / f"{key}.{os.getpid()}-{threading.get_ident()}.tmp"
            spare.write_bytes(data)
            os.replace(spare, folder / f"{key}.{mime.split('/')[1]}")
        except OSError:
            pass
    return (data if data is not None else source.read_bytes()), mime


# A video's poster: Quick Look's thumbnail of it (qlmanage, which macOS ships; it reads the video with AVFoundation),
# made into a JPEG with sips and kept beside the other thumbnails. qlmanage waits for ever on a file it can't read, so
# an MP4 or MOV goes to it only once its own boxes show a video track, anything else with a deadline, and a video that
# gave no frame is remembered (a .none file) for a day, or until it changes. One at a time: a list of
# cards asking for posters at once waits in turn rather than starting a Quick Look each.
POSTER_WAIT, POSTER_RETRY = 8, 86400
_posters = threading.Lock()


def _no_poster_mark(source: Path, folder: Path) -> Path:
    st = source.stat()
    return folder / f"{_key(f'{source}:{st.st_mtime_ns}:{st.st_size}:poster')}.none"


def _poster_possible(source: Path, found: dict) -> bool:
    """Whether Quick Look is worth asking: an MP4 or MOV whose boxes hold a video track, or a WebM that starts as one."""
    if not os.access(QLMANAGE, os.X_OK):
        return False
    if found.get("boxes") or source.suffix.lower() in (".mp4", ".mov", ".m4v"):
        if not found.get("track"):
            return False
    else:
        try:
            with open(source, "rb") as f:
                if f.read(4) != b"\x1a\x45\xdf\xa3":  # EBML, as every WebM starts
                    return False
        except OSError:
            return False
    try:
        return time.time() - _no_poster_mark(source, CACHE / "thumbs").stat().st_mtime > POSTER_RETRY
    except FileNotFoundError:
        return True
    except OSError:
        return False


def poster(source: Path, px: int, folder: Path, key: str):
    out = folder / f"{key}.jpeg"
    if out.exists():
        return out.read_bytes(), "image/jpeg"
    if not _poster_possible(source, movie_facts(source)):
        raise Refused("That video has no frame to show.")
    with _posters:
        if out.exists():
            return out.read_bytes(), "image/jpeg"
        with tempfile.TemporaryDirectory(dir=folder) as scratch:
            try:
                subprocess.run([QLMANAGE, "-t", "-s", str(px), "-o", scratch, str(source)], capture_output=True, timeout=POSTER_WAIT, check=True)
                made = next(Path(scratch).glob("*.png"), None)
                if made is not None:
                    jpeg = Path(scratch) / "poster.jpeg"
                    subprocess.run(["/usr/bin/sips", "-s", "format", "jpeg", str(made), "--out", str(jpeg)], capture_output=True, timeout=8, check=True)
                    os.replace(jpeg, out)
                    return out.read_bytes(), "image/jpeg"
            except (OSError, subprocess.SubprocessError):
                pass
        try:
            _no_poster_mark(source, folder).touch()
        except OSError:
            pass
    raise Refused("That video has no frame to show.")
