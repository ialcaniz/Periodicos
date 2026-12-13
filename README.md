# Periódicos

Web con noticias de los temas que elijas, reunidas de varios periódicos y traducidas al español.
Se actualiza sola cada hora con GitHub Actions y se publica en GitHub Pages.

## Añadir o cambiar temas

Edita [`temas.yml`](temas.yml) desde GitHub (icono del lápiz) y guarda. La web se vuelve a generar en un par de minutos.

```yaml
  - id: futbol
    nombre: Fútbol
    buscar:
      - 'LaLiga'
    fuentes:
      - https://e00-marca.uecdn.es/rss/portada.xml
```

- `buscar`: búsquedas en Google Noticias (en ediciones española e inglesa).
- `fuentes`: direcciones RSS o Atom de cualquier periódico.
- `filtro`: palabras para quedarte solo con las noticias que las contengan.

## Cómo funciona

`build.py` lee las fuentes de cada tema, quita duplicados, traduce al español lo que venga en otro idioma
(traductores gratuitos de Microsoft y Google, con caché) y genera `site/noticias.json`, que lee `site/index.html`.

Para actualizar a mano: pestaña **Actions** → **Actualizar noticias** → **Run workflow**.

Nota: GitHub pausa las tareas programadas si el repositorio pasa 60 días sin cambios; basta con volver a activarlas en Actions.
