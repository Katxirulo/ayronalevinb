"""Descarga los datos del Torneo Cantabria Infinita (torneosanbernabe.com) y genera
torneo/data/torneo.json para la app. Escudos: se guardan en torneo/escudos y se calcula
el color dominante de cada uno para pintar la cabecera.
Se lanza desde GitHub Actions (cron-job.org / cron de GitHub cada 5 min)."""
import io
import re
import json
import hashlib
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from collections import Counter

import requests

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "data" / "torneo.json"
ESCUDOS = RAIZ / "escudos"
COLORES = RAIZ / "data" / "colores.json"
URL = "https://www.torneosanbernabe.com/api/data"
NOMBRE_TORNEO = "cantabria infinita"
MADRID = ZoneInfo("Europe/Madrid")

S = requests.Session()
S.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept": "application/json",
    "Referer": "https://www.torneosanbernabe.com/cantabria-infinita",
})


def slug(t):
    t = unicodedata.normalize("NFD", str(t)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "x"


def clave(t):
    return re.sub(r"\s+", " ", str(t or "")).strip().upper()


def color_dominante(contenido):
    """Color más frecuente con algo de saturación (ignora blancos, negros y transparentes)."""
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        im = Image.open(io.BytesIO(contenido)).convert("RGBA")
        im.thumbnail((64, 64))
        cuenta = Counter()
        for r, g, b, a in im.getdata():
            if a < 200:
                continue
            mx, mn = max(r, g, b), min(r, g, b)
            if mx < 40 or (mn > 215) or (mx - mn) < 45:
                continue
            cuenta[(r // 24 * 24 + 12, g // 24 * 24 + 12, b // 24 * 24 + 12)] += 1
        if not cuenta:
            return None
        (r, g, b), _ = cuenta.most_common(1)[0]
        return "#%02X%02X%02X" % (min(r, 255), min(g, 255), min(b, 255))
    except Exception:
        return None


def guardar_escudo(nombre, url, colores):
    """Descarga el escudo una sola vez (si cambia la URL, se vuelve a bajar)."""
    if not url:
        return None
    ext = ".png"
    m = re.search(r"\.(png|jpe?g|webp|gif|svg)(\?|$)", url, re.I)
    if m:
        ext = "." + m.group(1).lower().replace("jpeg", "jpg")
    fichero = ESCUDOS / f"{slug(nombre)}-{hashlib.md5(url.encode()).hexdigest()[:6]}{ext}"
    if not fichero.exists():
        try:
            r = S.get(url, timeout=20)
            if r.status_code != 200 or len(r.content) < 100:
                return url
            ESCUDOS.mkdir(exist_ok=True)
            fichero.write_bytes(r.content)
            colores[fichero.name] = color_dominante(r.content)
        except requests.RequestException:
            return url
    elif fichero.name not in colores:
        colores[fichero.name] = color_dominante(fichero.read_bytes())
    return "escudos/" + fichero.name


def main():
    r = S.get(URL, timeout=60)
    r.raise_for_status()
    datos = r.json()
    datos = datos.get("data", datos)

    torneo = next((t for t in datos.get("torneos", []) if NOMBRE_TORNEO in str(t.get("nombre", "")).lower()), None)
    if not torneo:
        raise SystemExit("No se encuentra el torneo Cantabria Infinita en /api/data")

    # nombres de equipos usados en el torneo
    usados = set()
    for c in torneo.get("categorias", []):
        for g in c.get("grupos", []):
            for e in g.get("equipos", []):
                usados.add(clave(e.get("nombre")))
        for p in c.get("partidos", []):
            usados.update([clave(p.get("equipoA")), clave(p.get("equipoB"))])
        for f in c.get("fasesEliminatorias", []):
            for rd in f.get("rondas", []):
                for p in rd.get("partidos", []):
                    usados.update([clave(p.get("equipoA")), clave(p.get("equipoB"))])
    usados.discard("")

    colores = json.loads(COLORES.read_text("utf-8")) if COLORES.exists() else {}
    escudos = {}
    for e in datos.get("equipos", []):
        k = clave(e.get("nombre"))
        if k in usados and k not in escudos:
            ruta = guardar_escudo(k, e.get("imagen"), colores)
            if ruta:
                escudos[k] = {"escudo": ruta, "color": colores.get(Path(ruta).name)}
    COLORES.parent.mkdir(exist_ok=True)
    COLORES.write_text(json.dumps(colores, ensure_ascii=False, indent=0, sort_keys=True), "utf-8")

    sedes = {s.get("nombre"): {"ciudad": s.get("ciudad"), "direccion": s.get("direccion")} for s in datos.get("sedes", [])}

    salida = {
        "torneo": {k: torneo.get(k) for k in ("id", "nombre", "edicion", "fechaInicio", "fechaFin", "estado")},
        "categorias": [
            {k: c.get(k) for k in ("id", "nombre", "grupos", "partidos", "fasesEliminatorias", "criteriosDesempate")}
            for c in torneo.get("categorias", [])
        ],
        "equipos": escudos,
        "sedes": sedes,
    }

    anterior = json.loads(DATOS.read_text("utf-8")) if DATOS.exists() else {}
    comparar = lambda d: json.dumps({k: v for k, v in d.items() if k != "actualizado"}, sort_keys=True, ensure_ascii=False)
    ahora = datetime.now(MADRID).isoformat(timespec="seconds")
    if comparar(anterior) == comparar(salida):
        print("Sin cambios en los datos")
        return
    salida["actualizado"] = ahora
    DATOS.parent.mkdir(exist_ok=True)
    DATOS.write_text(json.dumps(salida, ensure_ascii=False, separators=(",", ":")), "utf-8")
    fin = sum(1 for c in salida["categorias"] for p in c["partidos"] if p.get("estado") == "Finalizado")
    print(f"Datos actualizados {ahora}: {fin} partidos finalizados")


if __name__ == "__main__":
    main()
