import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build  # noqa: E402

RSS = b"""<?xml version="1.0"?>
<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel><title>Blog ISS</title>
<item><title>Crew Prepares for Spacewalk</title><link>https://x.test/1</link>
<description>&lt;p&gt;The crew &lt;b&gt;prepared&lt;/b&gt; tools.&lt;/p&gt;</description>
<pubDate>Sat, 12 Dec 2026 10:00:00 GMT</pubDate><media:content url="https://x.test/a.jpg" medium="image"/></item>
<item><title>Older news</title><link>https://x.test/2</link><pubDate>Fri, 11 Dec 2026 10:00:00 GMT</pubDate></item>
</channel></rss>"""

GNEWS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Google News</title>
<item><title>La ISS recibe una nave de carga - El Mundo</title><link>https://news.google.com/x</link>
<description>&lt;a href="x"&gt;La ISS recibe...&lt;/a&gt;</description><source url="https://elmundo.es">El Mundo</source>
<pubDate>Sat, 12 Dec 2026 12:00:00 GMT</pubDate></item>
<item><title>Crew prepares for spacewalk! - Space.com</title><link>https://news.google.com/y</link>
<source url="https://space.com">Space.com</source><pubDate>Sat, 12 Dec 2026 09:00:00 GMT</pubDate></item>
</channel></rss>"""

DICC = {"Crew Prepares for Spacewalk": "La tripulación se prepara para una caminata espacial",
        "Crew prepares for spacewalk!": "La tripulación se prepara para una caminata espacial!",
        "The crew prepared tools.": "La tripulación preparó herramientas.",
        "Older news": "Noticias antiguas"}


def falso(textos, pistas=None):
    return [(DICC[t], "en") if t in DICC else (t, "es") for t in textos]


class Pruebas(unittest.TestCase):
    def setUp(self):
        build.DIAS = 100000  # las noticias de prueba tienen fechas fijas

    def test_leer_rss(self):
        n = build.leer_fuente("https://x.test/feed", RSS)
        self.assertEqual(len(n), 2)
        self.assertEqual(n[0]["resumen"], "The crew prepared tools.")
        self.assertEqual(n[0]["imagen"], "https://x.test/a.jpg")
        self.assertEqual(n[0]["fuente"], "Blog ISS")
        self.assertTrue(n[0]["fecha"].startswith("2026-12-12T10:00"))

    def test_google_noticias(self):
        n = build.leer_fuente("https://news.google.com/rss/search?q=x", GNEWS)
        self.assertEqual(n[0]["titulo"], "La ISS recibe una nave de carga")
        self.assertEqual(n[0]["fuente"], "El Mundo")
        self.assertEqual(n[0]["resumen"], "")

    def test_tema_traduce_ordena_y_quita_duplicados(self):
        feeds = {"https://x.test/feed": RSS, "G": GNEWS}

        def leer(url):
            return build.leer_fuente("https://news.google.com/" if url != "https://x.test/feed" else url,
                                     feeds["G"] if url != "https://x.test/feed" else RSS)

        tema = {"id": "iss", "nombre": "ISS", "fuentes": ["https://x.test/feed"], "buscar": ["iss"]}
        tr = build.Traductor(servicios=[falso])
        t = build.construir_tema(tema, leer=leer, traductor=tr, log=lambda *a: None)
        titulos = [n["titulo"] for n in t["noticias"]]
        self.assertEqual(titulos[0], "La ISS recibe una nave de carga")
        self.assertEqual(t["noticias"][0]["idioma"], "es")
        self.assertNotIn("titulo_original", t["noticias"][0])
        cam = [n for n in t["noticias"] if "caminata" in n["titulo"]]
        self.assertEqual(len(cam), 1)
        self.assertEqual(cam[0]["titulo_original"], "Crew Prepares for Spacewalk")
        self.assertEqual(cam[0]["resumen"], "La tripulación preparó herramientas.")
        self.assertIn("Noticias antiguas", titulos)

    def test_filtro(self):
        tema = {"id": "x", "nombre": "X", "fuentes": ["https://x.test/feed"], "filtro": ["spacewalk"]}
        t = build.construir_tema(tema, leer=lambda u: build.leer_fuente(u, RSS),
                                 traductor=build.Traductor(servicios=[falso]), log=lambda *a: None)
        self.assertEqual(len(t["noticias"]), 1)

    def test_traduccion_falla_deja_original(self):
        def roto(textos, pistas=None):
            raise OSError("sin red")
        tr = build.Traductor(servicios=[roto])
        self.assertEqual(tr("Hello"), ("Hello", None))
        self.assertEqual(tr.fallos, 1)

    def test_usa_segundo_servicio_y_cache(self):
        import tempfile
        llamadas = []

        def roto(textos, pistas=None):
            raise OSError("429")

        def bueno(textos, pistas=None):
            llamadas.append(len(textos))
            return falso(textos)
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "c.json"
            tr = build.Traductor(servicios=[roto, bueno], cache_path=ruta)
            r = tr.lote(["Older news", "Older news", "Hola"])
            self.assertEqual(r["Older news"], ("Noticias antiguas", "en"))
            self.assertEqual(llamadas, [2])
            tr.guardar()
            tr2 = build.Traductor(servicios=[], cache_path=ruta)
            self.assertEqual(tr2("Older news"), ("Noticias antiguas", "en"))


    def test_mezclar_conserva_anteriores(self):
        nuevas = [{"titulo": "A", "enlace": "a", "fecha": "2099-01-02"}]
        viejas = [{"titulo": "A", "enlace": "a", "fecha": "2099-01-02"},
                  {"titulo": "B", "enlace": "b", "fecha": "2099-01-01"},
                  {"titulo": "C", "enlace": "c", "fecha": "2000-01-01"}]
        r = build.mezclar(nuevas, viejas)
        self.assertEqual([n["enlace"] for n in r], ["a", "b"])
        self.assertTrue(all(len(n["id"]) == 12 for n in r))

    def test_id_estable_aunque_cambie_el_enlace(self):
        a = build.poner_id({"titulo": "Hola", "titulo_original": "Hello", "fuente": "X", "enlace": "1"})
        b = build.poner_id({"titulo": "Hola!", "titulo_original": "Hello", "fuente": "X", "enlace": "2"})
        self.assertEqual(a["id"], b["id"])


if __name__ == "__main__":
    unittest.main()
