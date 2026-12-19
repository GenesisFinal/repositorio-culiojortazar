![El Substack de Culio Jortázar](web/assets/banner.jpg)

# Repositorio de Artículos — El Substack de Culio Jortázar (`@culiojortazar`)

Sitio estático interactivo dedicado exclusivamente a la **Biblioteca de Series y Artículos** de [culiojortazar.substack.com](https://culiojortazar.substack.com), con estética gemela (modo claro editorial Substack + modo oscuro estilo X.com) al [Calendario Interactivo de Efemérides](https://genesisfinal.github.io/calendario-efemerides/).

- **Series y Artículos:** tarjetas agrupadas por colección temática con buscador insensible a tildes, filtro por eje temático, ficha modal con orden de lectura y botones para compartir.
- **Lo que viene:** próximos estrenos programados con cuenta regresiva.
- **Enlace cruzado:** botón directo `📅 Efemérides` en la cabecera hacia `https://genesisfinal.github.io/calendario-efemerides/`. Los enlaces heredados `#efemeride=MM-DD` redirigen automáticamente al Calendario.
- **Sincronización:** `scripts/sync_catalog.py` actualiza `web/catalog.json` (manteniendo compatibilidad interna con el resto del workspace) y se ejecuta automáticamente desde la automatización diaria local junto con el Calendario.

## Ejecución local

```bash
python3 scripts/sync_catalog.py
python3 -m http.server 8765 --directory web
```
