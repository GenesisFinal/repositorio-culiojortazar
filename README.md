![El Substack de Culio Jortázar](web/assets/banner.jpg)

# Repositorio Interactivo — El Substack de Culio Jortázar (`@culiojortazar`)

Sitio estático interactivo que centraliza:
1. **Calendario de Efemérides (1 de abril al 31 de marzo):** selector por Mes y Día, botón «Hoy», exploración rápida por mes y enlaces directos a cada entrega en `https://culiojortazar.substack.com`.
2. **Biblioteca de Series y Especiales:** artículos agrupados por unidad temática con miniatura, eje temático, breve descripción, «por qué vale la pena leerla», cantidad de entregas y enlaces a cada artículo.
3. **Actualización automática:** GitHub Actions consulta dos veces al día el archivo público de Substack (`/api/v1/archive`), actualiza `web/catalog.json` y redespliega el sitio en GitHub Pages sin contraseñas ni cookies.

## Ejecución local

```bash
python3 scripts/sync_catalog.py
python3 -m http.server 8765 --directory web
```
