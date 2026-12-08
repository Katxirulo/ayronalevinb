"""Descarga la web del torneo y sus scripts para estudiar su estructura (uso puntual)."""
import re, json, requests
from pathlib import Path
from urllib.parse import urljoin
OUT = Path(__file__).resolve().parent.parent / "_raw"
OUT.mkdir(exist_ok=True)
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
log = []
def get(url, name):
    try:
        r = S.get(url, timeout=30)
        (OUT / name).write_bytes(r.content[:3_000_000])
        log.append(f"{r.status_code} {len(r.content)} {r.headers.get('content-type')} {url} -> {name}")
        return r
    except Exception as e:
        log.append(f"ERR {url} {e}")
base = "https://www.torneosanbernabe.com/cantabria-infinita"
r = get(base + "?dia=2026-12-08", "dia08.html")
get(base, "base.html")
get("https://www.torneosanbernabe.com/api/data", "api_data.json")
get("https://www.torneosanbernabe.com/backups/latest.json", "latest.json")
if r is not None:
    srcs = re.findall(r'<script[^>]+src="([^"]+)"', r.text)
    for i, s in enumerate([]):
        u = urljoin(r.url, s)
        if "googletagmanager" in u or "analytics" in u: continue
        get(u, f"js{i}.js")
    links = sorted(set(re.findall(r'href="([^"#]+)"', r.text)))
    (OUT / "links.txt").write_text("\n".join(links))
(OUT / "log.txt").write_text("\n".join(log))
