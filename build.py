"""Lee los RSS de cada tema, traduce al español y genera site/noticias.json.

Uso: python build.py [carpeta_salida]
"""
import calendar
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import feedparser
import yaml

RAIZ = Path(__file__).parent
MAX_POR_TEMA = 80
MAX_RESUMEN = 400
AGENTE = "Mozilla/5.0 (compatible; periodicos-bot/1.0)"
EDICIONES = [("es", "ES", "ES:es"), ("en-US", "US", "US:en")]


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ---------- Fuentes ----------

def urls_google_noticias(consulta):
    q = urllib.parse.quote(f"{consulta} when:30d")
    return [
        f"https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}"
        for hl, gl, ceid in EDICIONES
    ]


def descargar(url):
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def limpiar(texto):
    texto = re.sub(r"<[^>]+>", " ", texto or "")
    texto = html.unescape(texto)
    return re.sub(r"\s+", " ", texto).strip()


def recortar(texto, n=MAX_RESUMEN):
    if len(texto) <= n:
        return texto
    return texto[:n].rsplit(" ", 1)[0] + "…"


def imagen_de(e):
    for m in e.get("media_content", []) + e.get("media_thumbnail", []):
        if m.get("url"):
            return m["url"]
    for l in e.get("links", []):
        if l.get("rel") == "enclosure" and l.get("type", "").startswith("image"):
            return l.get("href")
    m = re.search(r'<img[^>]+src="([^"]+)"', e.get("summary", "") or "")
    return m.group(1) if m else None


def fecha_de(e):
    t = e.get("published_parsed") or e.get("updated_parsed")
    if not t:
        return None
    return datetime.fromtimestamp(calendar.timegm(t), timezone.utc).isoformat()


def leer_fuente(url, contenido=None):
    """Devuelve una lista de noticias (dict) de un RSS/Atom."""
    datos = feedparser.parse(contenido if contenido is not None else descargar(url))
    nombre_fuente = limpiar(datos.feed.get("title", "")) or urllib.parse.urlparse(url).netloc
    es_google = "news.google.com" in url
    noticias = []
    for e in datos.entries:
        titulo = limpiar(e.get("title"))
        enlace = e.get("link")
        if not titulo or not enlace:
            continue
        fuente = nombre_fuente
        resumen = recortar(limpiar(e.get("summary")))
        if es_google:
            # Google Noticias: "Titular - Periódico"; el resumen solo repite el titular
            src = e.get("source", {})
            fuente = src.get("title") or fuente
            if fuente and titulo.endswith(" - " + fuente):
                titulo = titulo[: -len(fuente) - 3].strip()
            resumen = ""
        noticias.append({
            "titulo": titulo,
            "resumen": resumen,
            "enlace": enlace,
            "fuente": fuente,
            "fecha": fecha_de(e),
            "imagen": imagen_de(e),
        })
    return noticias


# ---------- Traducción ----------

class Traductor:
    """Traduce al español con el servicio gratuito de Google Translate.
    Si falla, deja el texto original."""

    URL = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=es&dt=t&q="

    def __init__(self, pedir=None):
        self.pedir = pedir or (lambda url: json.loads(descargar(url)))
        self.cache = {}

    def __call__(self, texto):
        """Devuelve (traducción, idioma_original)."""
        if not texto:
            return texto, None
        if texto in self.cache:
            return self.cache[texto]
        try:
            res = self.pedir(self.URL + urllib.parse.quote(texto[:4500]))
            trad = "".join(p[0] for p in res[0] if p and p[0])
            idioma = res[2] if len(res) > 2 else None
            out = (trad or texto, idioma)
            time.sleep(0.15)
        except Exception as ex:  # red, límite de uso, formato inesperado
            log(f"  ! no se pudo traducir: {ex}")
            out = (texto, None)
        self.cache[texto] = out
        return out


def traducir(noticia, traductor):
    titulo, idioma = traductor(noticia["titulo"])
    noticia["idioma"] = idioma or "?"
    if idioma and idioma != "es":
        noticia["titulo_original"] = noticia["titulo"]
        noticia["titulo"] = titulo
        if noticia["resumen"]:
            noticia["resumen"] = traductor(noticia["resumen"])[0]
    return noticia


# ---------- Montaje ----------

def clave(titulo):
    return re.sub(r"\W+", " ", titulo.lower()).strip()[:90]


def construir_tema(tema, leer=leer_fuente, traductor=None, log=log):
    traductor = traductor or Traductor()
    urls = list(tema.get("fuentes") or [])
    for consulta in tema.get("buscar") or []:
        urls += urls_google_noticias(consulta)
    filtro = [f.lower() for f in tema.get("filtro") or []]

    vistas, noticias = set(), []
    for url in urls:
        try:
            lote = leer(url)
            log(f"  {len(lote):3d} de {url}")
        except Exception as ex:
            log(f"  ! fallo en {url}: {ex}")
            continue
        for n in lote:
            if filtro and not any(f in (n["titulo"] + " " + n["resumen"]).lower() for f in filtro):
                continue
            k = clave(n["titulo"])
            if k in vistas:
                continue
            vistas.add(k)
            noticias.append(n)

    noticias.sort(key=lambda n: n["fecha"] or "", reverse=True)
    noticias = noticias[:MAX_POR_TEMA]
    for n in noticias:
        traducir(n, traductor)

    # Tras traducir, quita duplicados (la misma noticia en español e inglés)
    vistas, unicas = set(), []
    for n in noticias:
        k = clave(n["titulo"])
        if k not in vistas:
            vistas.add(k)
            unicas.append(n)
    return {"id": tema["id"], "nombre": tema["nombre"], "noticias": unicas}


def main():
    salida = Path(sys.argv[1] if len(sys.argv) > 1 else RAIZ / "site")
    config = yaml.safe_load((RAIZ / "temas.yml").read_text(encoding="utf-8"))
    traductor = Traductor()
    temas = []
    for tema in config["temas"]:
        log(f"Tema: {tema['nombre']}")
        temas.append(construir_tema(tema, traductor=traductor))
    datos = {"actualizado": datetime.now(timezone.utc).isoformat(), "temas": temas}
    salida.mkdir(parents=True, exist_ok=True)
    (salida / "noticias.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    total = sum(len(t["noticias"]) for t in temas)
    log(f"Listo: {total} noticias en {len(temas)} temas")
    if total == 0:
        sys.exit("No se ha conseguido ninguna noticia")


if __name__ == "__main__":
    main()
