"""Lee los RSS de cada tema, traduce al español y genera site/noticias.json.

Uso: python build.py [carpeta_salida]
"""
import calendar
import hashlib
import html
import json
import os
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
DIAS = 7  # solo noticias de la última semana
MAX_RESUMEN = 400
AGENTE = "Mozilla/5.0 (compatible; periodicos-bot/1.0)"
EDICIONES = [("es", "ES", "ES:es"), ("en-US", "US", "US:en")]


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ---------- Fuentes ----------

def urls_google_noticias(consulta):
    q = urllib.parse.quote(f"{consulta} when:{DIAS}d")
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
    idioma_fuente = (datos.feed.get("language") or "").split("-")[0].lower() or None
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
            "idioma_fuente": idioma_fuente,
        })
    return noticias


# ---------- Traducción ----------

class Traductor:
    """Traduce al español probando varios servicios por orden. Guarda una caché
    para no repetir traducciones entre ejecuciones. Si todo falla, deja el original.

    - DeepL, si existe la variable de entorno DEEPL_KEY (gratis hasta 500.000 caracteres/mes).
    - MyMemory, gratuito y sin clave (usa el idioma que declara cada fuente).
    - Google Translate gratuito (suele bloquear a GitHub Actions).
    """

    G_URL = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=es&dt=t&q="
    LOTE = 40

    def __init__(self, servicios=None, cache_path=None):
        self.cache_path = Path(cache_path) if cache_path else None
        self.cache = {}
        if self.cache_path and self.cache_path.exists():
            try:
                self.cache = {k: tuple(v) for k, v in json.loads(self.cache_path.read_text("utf-8")).items()}
            except Exception:
                self.cache = {}
        if servicios is None:
            servicios = ([self._deepl] if os.environ.get("DEEPL_KEY") else []) + [self._mymemory, self._google]
        self.servicios = servicios
        self.fallos = 0

    # Cada servicio recibe (textos, pistas) y devuelve [(traducción, idioma), ...]
    # pistas: {texto: idioma declarado por la fuente o None}
    def _deepl(self, textos, pistas):
        clave = os.environ["DEEPL_KEY"].strip()
        host = "api-free.deepl.com" if clave.endswith(":fx") else "api.deepl.com"
        cuerpo = json.dumps({"text": [t[:4000] for t in textos], "target_lang": "ES"}).encode()
        req = urllib.request.Request(f"https://{host}/v2/translate", data=cuerpo, headers={
            "Authorization": "DeepL-Auth-Key " + clave, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            res = json.loads(r.read())["translations"]
        return [(x["text"], x.get("detected_source_language", "").lower() or None) for x in res]

    def _mymemory(self, textos, pistas):
        out = []
        for t in textos:
            origen = pistas.get(t) or "en"
            if origen == "es":
                origen = "en"
            url = ("https://api.mymemory.translated.net/get?q=" + urllib.parse.quote(t[:480])
                   + "&langpair=" + urllib.parse.quote(f"{origen}|es"))
            res = json.loads(descargar(url))
            if int(res.get("responseStatus", 0)) != 200:
                raise RuntimeError(res.get("responseDetails") or res.get("responseStatus"))
            out.append((html.unescape(res["responseData"]["translatedText"]) or t, origen))
            time.sleep(0.3)
        return out

    def _google(self, textos, pistas):
        out = []
        for t in textos:
            res = json.loads(descargar(self.G_URL + urllib.parse.quote(t[:4500])))
            out.append(("".join(p[0] for p in res[0] if p and p[0]) or t, res[2] if len(res) > 2 else None))
            time.sleep(0.2)
        return out

    def lote(self, textos, pistas=None):
        """Traduce varios textos. Devuelve {texto: (traducción, idioma)}."""
        pistas = pistas or {}
        def valida(t):
            r = self.cache.get(t)
            return r and not (r[0] == t and idioma_probable(t) == "en")
        pendientes = [t for t in dict.fromkeys(textos) if t and not valida(t)]
        for i in range(0, len(pendientes), self.LOTE):
            trozo = pendientes[i:i + self.LOTE]
            for servicio in self.servicios:
                try:
                    res = servicio(trozo, pistas)
                    if len(res) != len(trozo):
                        raise ValueError("respuesta incompleta")
                    for t, r in zip(trozo, res):
                        self.cache[t] = (r[0] or t, r[1])
                    break
                except Exception as ex:
                    log(f"  ! {getattr(servicio, '__name__', 'traductor')}: {ex}")
            else:
                self.fallos += len(trozo)
        return {t: self.cache.get(t, (t, None)) for t in textos if t}

    def __call__(self, texto):
        if not texto:
            return texto, None
        return self.lote([texto])[texto]

    def guardar(self):
        if self.cache_path:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            # Solo las más recientes, para que la caché no crezca sin límite
            items = list(self.cache.items())[-5000:]
            self.cache_path.write_text(json.dumps(dict(items), ensure_ascii=False), "utf-8")


ES = set("el la los las de del y que en un una por para con se su sus es al lo como más sobre tras ya sin entre".split())
EN = set("the of and to in a is for on with that by from at as its new how what are be has after this will you your why".split())


def idioma_probable(texto, por_defecto=None):
    """Distingue español e inglés por palabras frecuentes (las fuentes no siempre
    dicen bien su idioma: Google Noticias en español trae titulares en inglés)."""
    palabras = re.findall(r"[a-záéíóúñü]+", (texto or "").lower())
    es = sum(p in ES for p in palabras) + 2 * bool(re.search(r"[áéíóúñ¿¡]", texto or ""))
    en = sum(p in EN for p in palabras)
    if en > es:
        return "en"
    if es > en:
        return "es"
    return por_defecto


def traducir_todas(noticias, traductor):
    for n in noticias:
        n["idioma_fuente"] = idioma_probable(n["titulo"] + " " + n["resumen"], n.get("idioma_fuente"))
    pendientes = [n for n in noticias if n["idioma_fuente"] != "es"]
    textos = [n["titulo"] for n in pendientes] + [n["resumen"] for n in pendientes if n["resumen"]]
    pistas = {}
    for n in pendientes:
        pistas[n["titulo"]] = pistas[n["resumen"]] = n["idioma_fuente"]
    trad = traductor.lote(textos, pistas)
    for n in noticias:
        fuente = n.pop("idioma_fuente", None)
        if fuente == "es":
            n["idioma"] = "es"
            continue
        titulo, idioma = trad.get(n["titulo"], (n["titulo"], None))
        if idioma == "es" or titulo == n["titulo"]:
            # Ya estaba en español, o no se pudo traducir (se reintentará en la próxima)
            n["idioma"] = idioma if idioma == "es" else "?"
            continue
        n["idioma"] = idioma or fuente or "?"
        n["titulo_original"] = n["titulo"]
        n["titulo"] = titulo
        if n["resumen"]:
            n["resumen"] = trad.get(n["resumen"], (n["resumen"], None))[0]
    return noticias


def sin_traducir(noticias):
    """Noticias guardadas de antes que siguen en otro idioma."""
    return [n for n in noticias if not n.get("titulo_original") and idioma_probable(n["titulo"], "es") != "es"]


# ---------- Montaje ----------

def clave(titulo):
    return re.sub(r"\W+", " ", titulo.lower()).strip()[:90]


def construir_tema(tema, leer=leer_fuente, traductor=None, log=log):
    traductor = traductor or Traductor()
    # Cada fuente puede ser una dirección o {url, nombre, prefijo}
    fuentes = [f if isinstance(f, dict) else {"url": f} for f in tema.get("fuentes") or []]
    for consulta in tema.get("buscar") or []:
        fuentes += [{"url": u} for u in urls_google_noticias(consulta)]
    filtro = [f.lower() for f in tema.get("filtro") or []]

    vistas, noticias = set(), []
    for fuente in fuentes:
        url = fuente["url"]
        try:
            lote = leer(url)
            for n in lote:
                if fuente.get("nombre"):
                    n["fuente"] = fuente["nombre"]
                if fuente.get("prefijo"):
                    n["titulo"] = f'{fuente["prefijo"]} {n["titulo"]}'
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

    limite = datetime.fromtimestamp(time.time() - DIAS * 86400, timezone.utc).isoformat()
    noticias = [n for n in noticias if (n["fecha"] or "9") >= limite]
    noticias.sort(key=lambda n: n["fecha"] or "", reverse=True)
    noticias = noticias[:MAX_POR_TEMA]
    traducir_todas(noticias, traductor)

    # Tras traducir, quita duplicados (la misma noticia en español e inglés)
    vistas, unicas = set(), []
    for n in noticias:
        k = clave(n["titulo"])
        if k not in vistas:
            vistas.add(k)
            unicas.append(n)
    return {"id": tema["id"], "nombre": tema["nombre"], "noticias": unicas}


def anteriores():
    """Noticias de la última publicación, para no perderlas si una fuente falla."""
    url = os.environ.get("SITIO_URL")
    if not url:
        return {}
    try:
        datos = json.loads(descargar(url.rstrip("/") + "/noticias.json"))
        return {t["id"]: t["noticias"] for t in datos.get("temas", [])}
    except Exception as ex:
        log(f"  ! sin noticias anteriores: {ex}")
        return {}


def poner_id(n):
    """Id estable: no depende del enlace (Google Noticias da enlaces distintos
    según la edición) ni de la traducción."""
    base = clave(n.get("titulo_original") or n["titulo"]) + "|" + (n.get("fuente") or "").lower()
    n["id"] = hashlib.sha1(base.encode()).hexdigest()[:12]
    return n


def mezclar(nuevas, viejas, dias=DIAS):
    """Añade a las nuevas las anteriores que ya no aparecen, si son recientes."""
    limite = datetime.fromtimestamp(time.time() - dias * 86400, timezone.utc).isoformat()
    vistas = {n["enlace"] for n in nuevas} | {clave(n["titulo"]) for n in nuevas}
    for n in viejas:
        if n["enlace"] in vistas or clave(n["titulo"]) in vistas or (n.get("fecha") or "") < limite:
            continue
        nuevas.append(n)
    for n in nuevas:
        poner_id(n)
    nuevas.sort(key=lambda n: n.get("fecha") or "", reverse=True)
    return nuevas[:MAX_POR_TEMA]


def main():
    salida = Path(sys.argv[1] if len(sys.argv) > 1 else RAIZ / "site")
    config = yaml.safe_load((RAIZ / "temas.yml").read_text(encoding="utf-8"))
    traductor = Traductor(cache_path=RAIZ / ".cache" / "traducciones.json")
    previas = anteriores()
    temas = []
    for tema in config["temas"]:
        log(f"Tema: {tema['nombre']}")
        t = construir_tema(tema, traductor=traductor)
        t["noticias"] = mezclar(t["noticias"], previas.get(tema["id"], []))
        traducir_todas(sin_traducir(t["noticias"]), traductor)
        temas.append(t)
    traductor.guardar()
    log(f"Traducción: {traductor.fallos} textos sin traducir")
    datos = {"actualizado": datetime.now(timezone.utc).isoformat(), "temas": temas}
    salida.mkdir(parents=True, exist_ok=True)
    (salida / "noticias.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    total = sum(len(t["noticias"]) for t in temas)
    log(f"Listo: {total} noticias en {len(temas)} temas")
    if total == 0:
        sys.exit("No se ha conseguido ninguna noticia")


if __name__ == "__main__":
    main()
