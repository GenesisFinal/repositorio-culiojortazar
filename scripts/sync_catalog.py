#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sincronizador automático del Repositorio de Substack (@culiojortazar).

Estrategia resiliente (cero dependencias externas, solo stdlib de Python 3):
  1) Intenta descargar el archivo completo vía `/api/v1/archive` (paginación por cursor).
  2) Si una IP de datacenter (ej. GitHub Actions) recibe 403/bloqueo en `/api/v1/archive`,
     hace fallback automático al RSS público `/feed` (últimos 20 posts) y los fusiona
     incrementalmente con el catálogo existente en `web/catalog.json`, preservando todo
     el histórico de 334+ artículos y sumando cada publicación nueva.
  3) Si ambos endpoints fallaran temporalmente, conserva `web/catalog.json` sin romper
     el despliegue de GitHub Pages.
"""

import email.utils
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
META_PATH = os.path.join(BASE_DIR, "data", "series_meta.json")
RAW_CACHE_PATH = os.path.join(BASE_DIR, "data", "raw_archive.json")
CATALOG_OUT_PATH = os.path.join(BASE_DIR, "web", "catalog.json")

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

EDITORIAL_MONTH_ORDER = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]


DEFAULT_EFEMERIDES_SECTION_ID = 533745


def fetch_all_posts_archive(
    publication_url: str,
    max_pages: int = 80,
    section_ids: list[int] | None = None,
) -> list:
    """Descarga todos los posts publicados vía /api/v1/archive (raíz + secciones) con cursor."""
    root = publication_url.rstrip("/")
    base_urls = [f"{root}/api/v1/archive?sort=new"]
    for sid in section_ids or []:
        if sid is not None:
            base_urls.append(f"{root}/api/v1/archive?sort=new&section_id={sid}")

    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
        "Referer": f"{root}/archive",
    }
    all_posts = []
    posts_by_id = {}

    for base in base_urls:
        cursor = None
        page = 0
        while page < max_pages:
            url = base + (f"&cursor={urllib.parse.quote(cursor)}" if cursor else "")
            req = urllib.request.Request(url, headers=headers)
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
                sec_name = p.get("section_name") or ""
                sec_id = p.get("section_id")
                if pid in posts_by_id:
                    if sec_name and not posts_by_id[pid].get("section_name"):
                        posts_by_id[pid]["section_name"] = sec_name
                    if sec_id is not None and posts_by_id[pid].get("section_id") is None:
                        posts_by_id[pid]["section_id"] = sec_id
                    continue
                item = {
                    "id": pid,
                    "title": (p.get("title") or "").strip(),
                    "subtitle": (p.get("subtitle") or "").strip(),
                    "description": (p.get("description") or "").strip(),
                    "slug": (p.get("slug") or "").strip(),
                    "post_date": p.get("post_date") or "",
                    "canonical_url": p.get("canonical_url")
                    or f"{root}/p/{p.get('slug', '')}",
                    "cover_image": p.get("cover_image") or "",
                    "wordcount": p.get("wordcount") or 0,
                    "section_id": sec_id,
                    "section_name": sec_name,
                    "tags": [
                        t.get("name")
                        for t in (p.get("postTags") or [])
                        if isinstance(t, dict) and t.get("name")
                    ],
                }
                posts_by_id[pid] = item
                all_posts.append(item)

            cursor = data.get("nextCursor")
            page += 1
            if not cursor:
                break
            time.sleep(0.15)

    return all_posts


def fetch_recent_posts_rss(
    publication_url: str,
    section_ids: list[int] | None = None,
) -> list:
    """Fallback público: descarga los últimos posts desde /feed y /feed?sectionId=<id>."""
    root_url = publication_url.rstrip("/")
    feed_urls = [f"{root_url}/feed"]
    for sid in section_ids or []:
        if sid is not None:
            feed_urls.append(f"{root_url}/feed?sectionId={sid}")

    posts = []
    seen_slugs = set()
    succeeded = 0
    last_err = None

    for feed_url in feed_urls:
        try:
            req = urllib.request.Request(
                feed_url,
                headers={
                    "User-Agent": "FeedFetcher-SubstackRepo/1.0 (+https://github.com/GenesisFinal/repositorio-culiojortazar)",
                    "Accept": "application/rss+xml, application/xml, text/xml, */*",
                },
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            succeeded += 1
        except Exception as err:
            print(f"[warn] Falló RSS {feed_url}: {err}")
            last_err = err
            continue

        for item in root.findall("./channel/item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            desc = (item.findtext("description") or "").strip()
            pub_raw = (item.findtext("pubDate") or "").strip()

            iso_date = ""
            if pub_raw:
                try:
                    dt = email.utils.parsedate_to_datetime(pub_raw)
                    iso_date = dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                except Exception:
                    iso_date = ""

            slug = ""
            m = re.search(r"/p/([^/?#]+)", link)
            if m:
                slug = m.group(1).strip()

            cover = ""
            enc = item.find("enclosure")
            if enc is not None and enc.attrib.get("url"):
                cover = enc.attrib["url"]

            if not slug or slug in seen_slugs:
                continue
            seen_slugs.add(slug)

            posts.append(
                {
                    "id": 900000000 - len(posts),
                    "title": title,
                    "subtitle": desc,
                    "description": desc,
                    "slug": slug,
                    "post_date": iso_date,
                    "canonical_url": link,
                    "cover_image": cover,
                    "wordcount": 0,
                    "section_id": None,
                    "section_name": "",
                    "tags": [],
                }
            )

    if succeeded == 0 and last_err is not None:
        raise last_err
    return posts


def extract_posts_from_existing_catalog(catalog_path: str) -> list:
    """Reconstruye la lista de posts planos a partir de un `web/catalog.json` previo."""
    if not os.path.exists(catalog_path):
        return []
    with open(catalog_path, "r", encoding="utf-8") as f:
        cat = json.load(f)

    posts = []
    seen_slugs = set()

    def slug_from_url(url: str) -> str:
        m = re.search(r"/p/([^/?#]+)", url or "")
        return m.group(1).strip() if m else ""

    for ef in (cat.get("efemerides") or {}).values():
        slug = slug_from_url(ef.get("url", ""))
        if not slug or slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        posts.append(
            {
                "id": 0,
                "title": ef.get("title", ""),
                "subtitle": ef.get("subtitle", ""),
                "description": ef.get("subtitle", ""),
                "slug": slug,
                "post_date": ef.get("post_date", ""),
                "canonical_url": ef.get("url", ""),
                "cover_image": ef.get("cover_image", ""),
                "wordcount": 0,
                "section_name": "",
                "tags": [],
            }
        )

    for s in cat.get("series") or []:
        for art in s.get("articulos") or []:
            slug = slug_from_url(art.get("url", ""))
            if not slug or slug in seen_slugs:
                continue
            seen_slugs.add(slug)
            posts.append(
                {
                    "id": art.get("orden", 0),
                    "title": art.get("title", ""),
                    "subtitle": art.get("subtitle", ""),
                    "description": art.get("subtitle", ""),
                    "slug": slug,
                    "post_date": art.get("post_date", ""),
                    "canonical_url": art.get("url", ""),
                    "cover_image": art.get("cover_image", ""),
                    "wordcount": art.get("wordcount", 0),
                    "section_name": "",
                    "tags": [],
                }
            )

    return posts


def merge_posts(existing: list, fresh: list) -> list:
    """Fusiona posts nuevos (RSS) sobre el histórico existente deduplicando por slug."""
    by_slug = {}
    for p in existing:
        if p.get("slug"):
            by_slug[p["slug"].lower()] = p
    for p in fresh:
        if p.get("slug"):
            by_slug[p["slug"].lower()] = p
    merged = list(by_slug.values())
    merged.sort(key=lambda x: x.get("post_date") or "", reverse=True)
    return merged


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
    """Extrae un posible tronco común de serie en títulos nuevos no curados."""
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

    # Los artículos unitarios no listados en series_meta.json se emiten individualmente
    # (1 artículo por tarjeta) en lugar de agruparse en una sola colección.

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

    for p in still_single:
        p_date = (p.get("post_date") or "")[:10]
        p_sub = p.get("subtitle") or p.get("description") or ""
        series_out.append(
            {
                "id": f"unitario-{slugify(p.get('slug') or p.get('title') or 'articulo')}",
                "titulo": p.get("title") or "Artículo especial",
                "eje_tematico": "Especiales y Ciencia",
                "descripcion": p_sub or f"Artículo especial publicado en {meta['publication']['name']}.",
                "por_que_es_interesante": "Detectado automáticamente desde el archivo de Substack como entrega unitaria.",
                "miniatura": p.get("cover_image") or "",
                "destacada": False,
                "cantidad_articulos": 1,
                "ultima_actualizacion": p_date,
                "auto_detectada": True,
                "articulos": [
                    {
                        "orden": 1,
                        "title": p.get("title") or "",
                        "subtitle": p_sub,
                        "url": p.get("canonical_url") or "",
                        "post_date": p_date,
                        "cover_image": p.get("cover_image") or "",
                        "wordcount": p.get("wordcount") or 0,
                    }
                ],
            }
        )

    series_out.sort(key=lambda s: s["ultima_actualizacion"], reverse=True)

    published_slugs = {(p.get("slug") or "").lower() for p in posts}
    proximamente_out = []
    for item in meta.get("proximamente", []):
        mrule = item.get("match_publicado", {})
        already_pub = any(s.lower() in published_slugs for s in mrule.get("slugs", []))
        if not already_pub:
            already_pub = any(
                ps.startswith(pref.lower())
                for pref in mrule.get("slug_prefixes", [])
                for ps in published_slugs
            )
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
    force_rss = "--rss-only" in sys.argv
    with open(META_PATH, "r", encoding="utf-8") as f:
        meta = json.load(f)

    pub_url = meta["publication"]["url"]
    efem_section_id = meta.get("publication", {}).get("efemerides_section_id", DEFAULT_EFEMERIDES_SECTION_ID)
    section_ids = [efem_section_id] if efem_section_id is not None else []
    posts = None

    if use_cache and os.path.exists(RAW_CACHE_PATH):
        with open(RAW_CACHE_PATH, "r", encoding="utf-8") as f:
            posts = json.load(f)
        print(f"[cache] Cargados {len(posts)} posts desde {RAW_CACHE_PATH}")
    else:
        if not force_rss:
            try:
                print(f"[sync] Consultando archivo completo de {pub_url} (secciones={section_ids}) ...")
                posts = fetch_all_posts_archive(pub_url, section_ids=section_ids)
                os.makedirs(os.path.dirname(RAW_CACHE_PATH), exist_ok=True)
                with open(RAW_CACHE_PATH, "w", encoding="utf-8") as f:
                    json.dump(posts, f, ensure_ascii=False, indent=2)
                print(f"[sync] Descargados {len(posts)} posts vía /api/v1/archive.")
            except Exception as err:
                print(f"[warn] /api/v1/archive no disponible ({err}). Probando fallback RSS /feed...")

        if posts is None:
            existing = extract_posts_from_existing_catalog(CATALOG_OUT_PATH)
            try:
                fresh = fetch_recent_posts_rss(pub_url, section_ids=section_ids)
                posts = merge_posts(existing, fresh)
                print(
                    f"[rss] Fusionados {len(fresh)} posts recientes de /feed con "
                    f"{len(existing)} históricos -> {len(posts)} posts totales."
                )
            except Exception as rss_err:
                print(f"[warn] Fallback RSS también falló ({rss_err}).")
                if existing:
                    print("[ok] Conservando web/catalog.json existente para no interrumpir el despliegue.")
                    return
                raise

    catalog = build_catalog(posts, meta)
    # Salvaguarda anti-borrado si Substack dejara de devolver efemérides
    if os.path.exists(CATALOG_OUT_PATH):
        try:
            with open(CATALOG_OUT_PATH, "r", encoding="utf-8") as f:
                prev_catalog = json.load(f)
            prev_efem = int((prev_catalog.get("stats") or {}).get("total_efemerides") or 0)
            new_efem = int((catalog.get("stats") or {}).get("total_efemerides") or 0)
            if prev_efem >= 100 and new_efem < 50:
                print(
                    f"[error] Salvaguarda activada: total_efemerides cayó de {prev_efem} a {new_efem}. "
                    f"No se sobreescribe {CATALOG_OUT_PATH}.",
                    file=sys.stderr,
                )
                sys.exit(1)
        except SystemExit:
            raise
        except Exception:
            pass

    os.makedirs(os.path.dirname(CATALOG_OUT_PATH), exist_ok=True)
    with open(CATALOG_OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=2)

    st = catalog["stats"]
    print(
        f"[ok] catalog.json generado: {st['total_efemerides']} efemérides | "
        f"{st['total_series']} bloques/series ({st['total_articulos_series']} artículos) | "
        f"{st['total_proximamente']} próximamente | Total: {st['total_posts']}"
    )


if __name__ == "__main__":
    main()
