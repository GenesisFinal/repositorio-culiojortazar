#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sincronizador automático del Repositorio de Substack (@culiojortazar).

Consulta el endpoint público de solo lectura `/api/v1/archive` (paginado por cursor,
sin contraseñas ni cookies), clasifica:
  1) Efemérides diarias (ciclo editorial 1 de abril -> 31 de marzo).
  2) Series temáticas curadas en `data/series_meta.json`.
  3) Detección automática de series nuevas o artículos unitarios aún no curados.

Genera `web/catalog.json` listo para ser consumido por el sitio estático.
Solo utiliza la biblioteca estándar de Python 3 (cero dependencias externas).
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
META_PATH = os.path.join(BASE_DIR, "data", "series_meta.json")
RAW_CACHE_PATH = os.path.join(BASE_DIR, "data", "raw_archive.json")
CATALOG_OUT_PATH = os.path.join(BASE_DIR, "web", "catalog.json")

SUBSTACK_BASE = "https://culiojortazar.substack.com"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

MONTHS_ES = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}

MONTH_NAMES = {
    1: "Enero",
    2: "Febrero",
    3: "Marzo",
    4: "Abril",
    5: "Mayo",
    6: "Junio",
    7: "Julio",
    8: "Agosto",
    9: "Septiembre",
    10: "Octubre",
    11: "Noviembre",
    12: "Diciembre",
}

# Orden del año editorial: 1 de abril al 31 de marzo
EDITORIAL_MONTH_ORDER = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]


def fetch_all_posts(publication_url: str, max_pages: int = 80) -> list:
    """Descarga todos los posts publicados vía /api/v1/archive con paginación por cursor."""
    base = f"{publication_url.rstrip('/')}/api/v1/archive?sort=new"
    all_posts = []
    seen_ids = set()
    cursor = None
    page = 0

    while page < max_pages:
        url = base + (f"&cursor={urllib.parse.quote(cursor)}" if cursor else "")
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(2.5)
                continue
            raise

        posts = data.get("posts", [])
        if not posts:
            break

        for p in posts:
            pid = p.get("id")
            if pid in seen_ids:
                continue
            seen_ids.add(pid)
            all_posts.append(
                {
                    "id": pid,
                    "title": (p.get("title") or "").strip(),
                    "subtitle": (p.get("subtitle") or "").strip(),
                    "description": (p.get("description") or "").strip(),
                    "slug": (p.get("slug") or "").strip(),
                    "post_date": p.get("post_date") or "",
                    "canonical_url": p.get("canonical_url")
                    or f"{publication_url.rstrip('/')}/p/{p.get('slug', '')}",
                    "cover_image": p.get("cover_image") or "",
                    "wordcount": p.get("wordcount") or 0,
                    "section_name": p.get("section_name") or "",
                    "tags": [
                        t.get("name")
                        for t in (p.get("postTags") or [])
                        if isinstance(t, dict) and t.get("name")
                    ],
                }
            )

        cursor = data.get("nextCursor")
        page += 1
        if not cursor:
            break
        time.sleep(0.15)

    return all_posts


def parse_efemeride_date(post: dict):
    """Devuelve (mes, dia) si el post es una efeméride diaria; de lo contrario None."""
    title = (post.get("title") or "").strip()
    slug = (post.get("slug") or "").strip().lower()
    t_low = title.lower()

    if "efem" not in t_low and "efem" not in slug:
        return None

    m = re.search(r"(\d{1,2})\s+de\s+([a-záéíóú]+)", t_low)
    if not m:
        m = re.search(r"(\d{1,2})-de-([a-z]+)", slug)
    if not m:
        return None

    day = int(m.group(1))
    month_name = m.group(2)
    month = MONTHS_ES.get(month_name)
    if not month or not (1 <= day <= 31):
        return None
    return month, day


def matches_series(post: dict, rule: dict) -> bool:
    slug = (post.get("slug") or "").lower()
    title = (post.get("title") or "").lower()

    if slug in [s.lower() for s in rule.get("slugs", [])]:
        return True
    for pref in rule.get("slug_prefixes", []):
        if slug.startswith(pref.lower()):
            return True
    for pref in rule.get("title_prefixes", []):
        if title.startswith(pref.lower()):
            return True
    return False


def infer_series_prefix(title: str):
    """Extrae un posible tronco común de serie en títulos nuevos no curados (antes de ' - ' o ': ')."""
    for sep in [" - ", " — ", " | ", ": "]:
        if sep in title:
            head = title.split(sep, 1)[0].strip()
            if 4 <= len(head) <= 65:
                return head
    return None


def slugify(text: str) -> str:
    text = text.lower().strip()
    repl = {"á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ñ": "n", "ü": "u"}
    for k, v in repl.items():
        text = text.replace(k, v)
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "serie"


def build_catalog(posts: list, meta: dict) -> dict:
    efemerides = {}
    series_buckets = defaultdict(list)
    unmatched = []

    series_defs = meta.get("series", [])

    for post in posts:
        ef_date = parse_efemeride_date(post)
        if ef_date:
            month, day = ef_date
            key = f"{month:02d}-{day:02d}"
            # Si hubiera más de una para el mismo día, conserva la más reciente (posts viene desc)
            if key not in efemerides:
                efemerides[key] = {
                    "key": key,
                    "month": month,
                    "month_name": MONTH_NAMES[month],
                    "day": day,
                    "title": post["title"],
                    "subtitle": post["subtitle"] or post["description"],
                    "url": post["canonical_url"],
                    "cover_image": post["cover_image"],
                    "post_date": post["post_date"][:10],
                }
            continue

        matched_id = None
        for sdef in series_defs:
            if matches_series(post, sdef.get("match", {})):
                matched_id = sdef["id"]
                break

        if matched_id:
            series_buckets[matched_id].append(post)
        else:
            unmatched.append(post)

    # Detección automática de series nuevas no registradas aún en series_meta.json
    auto_groups = defaultdict(list)
    still_single = []
    prefix_counts = defaultdict(list)
    for p in unmatched:
        pref = infer_series_prefix(p["title"])
        if pref:
            prefix_counts[pref].append(p)
        else:
            still_single.append(p)

    for pref, grp in prefix_counts.items():
        if len(grp) >= 2:
            auto_groups[pref] = grp
        else:
            still_single.extend(grp)

    # Si hay artículos unitarios nuevos sin clasificar, los sumamos a "cronicas-especiales-unitarias"
    if still_single:
        series_buckets["cronicas-especiales-unitarias"].extend(still_single)

    # Construir lista final de series (solo las que ya tienen al menos 1 artículo publicado)
    series_out = []
    for sdef in series_defs:
        sid = sdef["id"]
        items = series_buckets.get(sid, [])
        if not items:
            continue

        # Orden cronológico estricto de publicación: el primero publicado va primero
        items_sorted = sorted(
            items,
            key=lambda x: (x.get("post_date") or "", int(x.get("id") or 0)),
        )

        # Elegir miniatura: la definida en meta, o la primera portada disponible de la serie
        cover = sdef.get("miniatura") or ""
        if not cover:
            for it in items_sorted:
                if it.get("cover_image"):
                    cover = it["cover_image"]
                    break

        latest_date = max((it.get("post_date", "")[:10] for it in items_sorted), default="")

        articles = []
        for idx, it in enumerate(items_sorted, 1):
            articles.append(
                {
                    "orden": idx,
                    "title": it["title"],
                    "subtitle": it["subtitle"] or it["description"],
                    "url": it["canonical_url"],
                    "post_date": it["post_date"][:10],
                    "cover_image": it["cover_image"],
                    "wordcount": it["wordcount"],
                }
            )

        series_out.append(
            {
                "id": sid,
                "titulo": sdef["titulo"],
                "eje_tematico": sdef["eje_tematico"],
                "descripcion": sdef["descripcion"],
                "por_que_es_interesante": sdef["por_que_es_interesante"],
                "miniatura": cover,
                "destacada": bool(sdef.get("destacada", False)),
                "cantidad_articulos": len(articles),
                "ultima_actualizacion": latest_date,
                "auto_detectada": False,
                "articulos": articles,
            }
        )

    # Agregar series auto-detectadas nuevas (aún no curadas en series_meta.json)
    for pref, grp in auto_groups.items():
        grp_sorted = sorted(
            grp,
            key=lambda x: (x.get("post_date") or "", int(x.get("id") or 0)),
        )
        cover = next((it["cover_image"] for it in grp_sorted if it.get("cover_image")), "")
        first_sub = grp_sorted[0].get("subtitle") or grp_sorted[0].get("description") or ""
        latest_date = max((it.get("post_date", "")[:10] for it in grp_sorted), default="")
        series_out.append(
            {
                "id": f"auto-{slugify(pref)}",
                "titulo": pref,
                "eje_tematico": "Nuevas Series",
                "descripcion": first_sub
                or f"Serie publicada recientemente en {meta['publication']['name']} con {len(grp_sorted)} entregas.",
                "por_que_es_interesante": "Detectada automáticamente desde el archivo de Substack al publicarse sus entregas.",
                "miniatura": cover,
                "destacada": True,
                "cantidad_articulos": len(grp_sorted),
                "ultima_actualizacion": latest_date,
                "auto_detectada": True,
                "articulos": [
                    {
                        "orden": idx,
                        "title": it["title"],
                        "subtitle": it["subtitle"] or it["description"],
                        "url": it["canonical_url"],
                        "post_date": it["post_date"][:10],
                        "cover_image": it["cover_image"],
                        "wordcount": it["wordcount"],
                    }
                    for idx, it in enumerate(grp_sorted, 1)
                ],
            }
        )

    # Ordenar series: series principales por fecha más reciente; unitarios al final
    tail_order = {"cronicas-especiales-unitarias": 0}
    main_series = sorted(
        [s for s in series_out if s["id"] not in tail_order],
        key=lambda s: s["ultima_actualizacion"],
        reverse=True,
    )
    tail_series = sorted(
        [s for s in series_out if s["id"] in tail_order],
        key=lambda s: tail_order[s["id"]],
    )
    series_out = main_series + tail_series

    # Procesar sección "Lo que viene" (programados con fecha cierta aún no publicados)
    published_slugs = {(p.get("slug") or "").lower() for p in posts}
    proximamente_out = []
    for item in meta.get("proximamente", []):
        mrule = item.get("match_publicado", {})
        already_pub = False
        for s in mrule.get("slugs", []):
            if s.lower() in published_slugs:
                already_pub = True
                break
        if not already_pub:
            for pref in mrule.get("slug_prefixes", []):
                if any(ps.startswith(pref.lower()) for ps in published_slugs):
                    already_pub = True
                    break
        if already_pub:
            continue
        proximamente_out.append(
            {
                "id": item["id"],
                "titulo": item["titulo"],
                "tipo": item.get("tipo", "Serie"),
                "eje_tematico": item.get("eje_tematico", ""),
                "fecha_estreno": item.get("fecha_estreno", ""),
                "fecha_fin": item.get("fecha_fin", ""),
                "entregas_previstas": item.get("entregas_previstas", 1),
                "adelanto": item.get("adelanto", ""),
            }
        )
    proximamente_out.sort(key=lambda x: x.get("fecha_estreno") or "9999-12-31")

    # Estadísticas
    total_series_articles = sum(s["cantidad_articulos"] for s in series_out)
    ejes = sorted({s["eje_tematico"] for s in series_out})

    return {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "publication": meta["publication"],
        "editorial_month_order": EDITORIAL_MONTH_ORDER,
        "stats": {
            "total_posts": len(posts),
            "total_efemerides": len(efemerides),
            "total_series": len(series_out),
            "total_articulos_series": total_series_articles,
            "total_proximamente": len(proximamente_out),
        },
        "ejes_tematicos": ejes,
        "efemerides": efemerides,
        "series": series_out,
        "proximamente": proximamente_out,
    }


def main():
    use_cache = "--from-cache" in sys.argv
    with open(META_PATH, "r", encoding="utf-8") as f:
        meta = json.load(f)

    if use_cache and os.path.exists(RAW_CACHE_PATH):
        with open(RAW_CACHE_PATH, "r", encoding="utf-8") as f:
            posts = json.load(f)
        print(f"[cache] Cargados {len(posts)} posts desde {RAW_CACHE_PATH}")
    else:
        pub_url = meta["publication"]["url"]
        print(f"[sync] Descargando archivo completo de {pub_url} ...")
        posts = fetch_all_posts(pub_url)
        os.makedirs(os.path.dirname(RAW_CACHE_PATH), exist_ok=True)
        with open(RAW_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(posts, f, ensure_ascii=False, indent=2)
        print(f"[sync] Descargados {len(posts)} posts.")

    catalog = build_catalog(posts, meta)
    os.makedirs(os.path.dirname(CATALOG_OUT_PATH), exist_ok=True)
    with open(CATALOG_OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=2)

    st = catalog["stats"]
    print(
        f"[ok] catalog.json generado: {st['total_efemerides']} efemérides | "
        f"{st['total_series']} bloques/series ({st['total_articulos_series']} artículos) | "
        f"Total relevado: {st['total_posts']}"
    )
    for s in catalog["series"]:
        tag = " [AUTO]" if s["auto_detectada"] else ""
        print(
            f"  - {s['titulo']} ({s['eje_tematico']}): "
            f"{s['cantidad_articulos']} artículos | img: {'OK' if s['miniatura'] else 'NO'}{tag}"
        )


if __name__ == "__main__":
    main()
