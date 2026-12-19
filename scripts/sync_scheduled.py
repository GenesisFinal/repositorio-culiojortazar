#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sincroniza automáticamente la sección «Lo que viene» de repositorio-culiojortazar
a partir de un JSON de posts programados extraído (solo lectura) desde Substack.

Uso:
  python3 scripts/sync_scheduled.py --input scratch/scheduled_substack.json [--push] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(SCRIPT_DIR)
WORKSPACE_DIR = os.path.dirname(REPO_DIR)

META_PATH = os.path.join(REPO_DIR, "data", "series_meta.json")
CATALOG_PATH = os.path.join(REPO_DIR, "web", "catalog.json")
SYNC_CATALOG_SCRIPT = os.path.join(SCRIPT_DIR, "sync_catalog.py")

TZ_ART = timezone(timedelta(hours=-3))

AXIS_KEYWORDS: list[tuple[str, list[str]]] = [
    (
        "Finanzas, Riesgo y Probabilidad",
        [
            "finanzas", "bolsa", "banco", "burbuja", "crisis", "moneda", "credito",
            "seguro", "aseguradora", "riesgo", "probabilidad", "balanc", "accion",
            "bono", "dolar", "libra", "oro", "subprime", "enron", "ltcm", "quiebra",
            "cooperativa", "deuda", "impuesto", "inflacion", "derivado", "contabilidad",
            "casino", "ruleta", "paradoja", "utilidad", "mercado", "econom",
        ],
    ),
    (
        "Ingeniería Forense y Catástrofes",
        [
            "naufragio", "tragedia", "accidente", "vuelo", "avion", "barco", "buque",
            "incendio", "explosion", "derrumbe", "colapso", "minero", "catastrofe",
            "siniestro", "forense", "titanic", "lapa", "costa concordia", "estonia",
        ],
    ),
    (
        "Historia Argentina y Crónica Forense",
        [
            "argentin", "buenos aires", "patagonia", "rio tercero", "robo del siglo",
            "acassuso", "gordon", "huemul", "balseiro", "peron", "evita", "cuartel",
            "golpe de estado", "ferrocarril", "rieles", "sancor", "la anonima", "aca",
            "policlinico", "comodoro", "ypf", "san martin", "belgrano", "malvinas",
        ],
    ),
    (
        "Geopolítica e Historia Contemporánea",
        [
            "geopolit", "guerra", "imperio", "tratado", "estrecho", "canal", "suez",
            "panama", "ormuz", "malaca", "oceano", "antartida", "polo sur", "eichmann",
            "garibaldi", "nazismo", "11-s", "ira", "tolkien", "poder absoluto", "ejercito",
            "frontera", "soberania", "europa", "china", "rusia", "urss", "ee.uu.",
        ],
    ),
]

STOPWORDS = {
    "de", "del", "la", "las", "el", "los", "en", "y", "o", "a", "al", "por", "para",
    "con", "sin", "un", "una", "unos", "unas", "que", "se", "su", "sus", "sobre",
    "como", "mas", "parte", "entrega", "capitulo", "series", "serie",
}


def strip_accents(text: str) -> str:
    rep = str.maketrans(
        "áéíóúàèìòùäëïöüñçÁÉÍÓÚÀÈÌÒÙÄËÏÖÜÑÇ",
        "aeiouaeiouaeiouncAEIOUAEIOUAEIOUNC",
    )
    return (text or "").translate(rep)


def normalize(text: str) -> str:
    t = strip_accents(text).lower()
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def slugify(text: str) -> str:
    t = strip_accents(text).lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t or "serie"


def to_art_date(raw: str) -> str:
    s = (raw or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(TZ_ART).strftime("%Y-%m-%d")
    except Exception:
        m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
        return m.group(1) if m else ""


def is_efemeride(post: dict[str, Any]) -> bool:
    t = (post.get("title") or "").strip().lower()
    s = (post.get("slug") or "").strip().lower()
    return "efemérides del" in t or "efemerides del" in t or s.startswith("efemerides-")


def matches_rule(post: dict[str, Any], rule: dict[str, Any]) -> bool:
    slug = (post.get("slug") or "").strip().lower()
    title = (post.get("title") or "").strip().lower()
    if slug in [x.lower() for x in (rule.get("slugs") or [])]:
        return True
    for pref in (rule.get("slug_prefixes") or []):
        if pref and slug.startswith(pref.lower()):
            return True
    for pref in (rule.get("title_prefixes") or []):
        if pref and title.startswith(pref.lower()):
            return True
    return False


def slug_stem(slug: str) -> str:
    s = (slug or "").strip().lower()
    # Quitar sufijos típicos de entregas numeradas
    s = re.sub(r"-parte-\d+-de-\d+$", "", s)
    s = re.sub(r"-parte-\d+$", "", s)
    s = re.sub(r"-\d+-de-\d+$", "", s)
    s = re.sub(r"-(\d{1,2})$", "", s)
    return s.strip("-") or s


def title_stem(title: str) -> str:
    t = (title or "").strip()
    t = re.sub(r"\s*[-—–|:]\s*(?:parte\s+)?\d+\s*(?:de\s*\d+)?\s*\.?$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*\(\s*\d+\s*de\s*\d+\s*\)\s*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\.\s*parte\s+\d+(?:\s+de\s+\d+)?\s*\.?$", "", t, flags=re.IGNORECASE)
    for sep in [" - ", " — ", " | ", ": "]:
        if sep in t:
            head = t.split(sep, 1)[0].strip()
            if 6 <= len(head) <= 85:
                return head
    return t.rstrip(". ").strip()


def infer_axis(text: str) -> str:
    norm = normalize(text)
    best_axis = "Especiales y Ciencia"
    best_score = 0
    for axis, kws in AXIS_KEYWORDS:
        score = sum(1 for kw in kws if normalize(kw) in norm)
        if score > best_score:
            best_score = score
            best_axis = axis
    return best_axis


def tokenize_sig(text: str) -> set[str]:
    return {tok for tok in normalize(text).split() if len(tok) >= 4 and tok not in STOPWORDS}


def index_local_series() -> list[dict[str, Any]]:
    """Indexa carpetas locales serie_*/ para enriquecer nuevas series programadas."""
    out: list[dict[str, Any]] = []
    if not os.path.isdir(WORKSPACE_DIR):
        return out
    for entry in sorted(os.listdir(WORKSPACE_DIR)):
        if not entry.startswith("serie_"):
            continue
        full = os.path.join(WORKSPACE_DIR, entry)
        if not os.path.isdir(full):
            continue
        mds = sorted(fn for fn in os.listdir(full) if fn.endswith(".md"))
        if not mds:
            continue
        first_md = os.path.join(full, mds[0])
        try:
            with open(first_md, "r", encoding="utf-8") as f:
                lines = [ln.strip() for ln in f.readlines()[:30]]
        except Exception:
            continue
        h1 = next((ln.lstrip("# ").strip() for ln in lines if ln.startswith("# ")), "")
        h3 = next((ln.lstrip("# ").strip() for ln in lines if ln.startswith("### ")), "")
        folder_hint = entry.replace("serie_", "").replace("_", " ")
        out.append(
            {
                "folder": entry,
                "folder_hint": folder_hint,
                "count": len(mds),
                "h1": h1,
                "h3": h3,
                "tokens": tokenize_sig(f"{folder_hint} {h1} {h3}"),
            }
        )
    return out


def find_local_match(group_title: str, group_slug: str, local_index: list[dict[str, Any]]) -> dict[str, Any] | None:
    q_tokens = tokenize_sig(f"{group_title} {group_slug.replace('-', ' ')}")
    if not q_tokens:
        return None
    best = None
    best_overlap = 0
    for loc in local_index:
        ov = len(q_tokens & loc["tokens"])
        # Requerir al menos 2 tokens significativos en común (o 1 si es muy distintivo >= 7 chars y match de carpeta)
        folder_tokens = tokenize_sig(loc["folder_hint"])
        folder_ov = len(q_tokens & folder_tokens)
        if ov >= 2 or (folder_ov >= 1 and any(len(t) >= 7 for t in (q_tokens & folder_tokens))):
            score = ov * 2 + folder_ov * 3
            if score > best_overlap:
                best_overlap = score
                best = loc
    return best


def run_cmd(args: list[str], cwd: str = REPO_DIR, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, text=True, capture_output=True, check=check)


def main() -> None:
    parser = argparse.ArgumentParser(description="Sincroniza «Lo que viene» desde posts programados en Substack")
    parser.add_argument("--input", required=True, help="Ruta al JSON con posts programados")
    parser.add_argument("--push", action="store_true", help="Hacer commit y push a origin/main si hubo cambios")
    parser.add_argument("--dry-run", action="store_true", help="Solo mostrar cambios propuestos sin escribir disco")
    args = parser.parse_args()

    with open(args.input, "r", encoding="utf-8") as f:
        raw_posts = json.load(f)
    if not isinstance(raw_posts, list):
        print("[error] El JSON de entrada debe ser una lista de posts.", file=sys.stderr)
        sys.exit(1)

    if args.push and not args.dry_run:
        pull = run_cmd(["git", "pull", "--rebase", "--autostash", "origin", "main"], check=False)
        if pull.returncode != 0:
            print(f"[warn] git pull --rebase falló (continuando local): {pull.stderr}", file=sys.stderr)

    with open(META_PATH, "r", encoding="utf-8") as f:
        meta = json.load(f)
    with open(CATALOG_PATH, "r", encoding="utf-8") as f:
        catalog = json.load(f)

    # Normalizar y filtrar posts no efemérides con fecha válida
    scheduled: list[dict[str, Any]] = []
    for p in raw_posts:
        if not isinstance(p, dict) or is_efemeride(p):
            continue
        date_str = to_art_date(p.get("trigger_at") or p.get("post_date") or "")
        slug = (p.get("slug") or "").strip()
        title = (p.get("title") or "").strip()
        if not date_str or not slug or not title:
            continue
        scheduled.append(
            {
                "id": p.get("id"),
                "slug": slug,
                "title": title,
                "subtitle": (p.get("subtitle") or "").strip(),
                "date": date_str,
            }
        )

    print(f"[sync_scheduled] Posts temáticos programados recibidos: {len(scheduled)}", flush=True)

    # Determinar qué definiciones de serie YA tienen entregas publicadas en catalog.json
    published_series_ids = {s["id"] for s in (catalog.get("series") or [])}
    published_series_rules = [
        sdef.get("match", {})
        for sdef in (meta.get("series") or [])
        if sdef["id"] in published_series_ids
    ]

    prox_list: list[dict[str, Any]] = meta.get("proximamente") or []
    prox_matches: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unmatched: list[dict[str, Any]] = []
    skipped_already_publishing = 0

    for p in scheduled:
        # 1) ¿Coincide con una entrada de proximamente existente?
        hit_prox = None
        for px in prox_list:
            if matches_rule(p, px.get("match_publicado") or {}):
                hit_prox = px
                break
        if hit_prox is not None:
            # Si ya empezó a publicarse, no reactivar en proximamente
            already_pub = any(matches_rule(p, r) for r in published_series_rules)
            if already_pub:
                skipped_already_publishing += 1
                continue
            prox_matches[hit_prox["id"]].append(p)
            continue

        # 2) ¿Pertenece a una serie ya publicada en curso (ej. Malditas Matemáticas 3/3)?
        if any(matches_rule(p, r) for r in published_series_rules):
            skipped_already_publishing += 1
            continue

        # 3) Nuevo post/serie programado
        unmatched.append(p)

    changes_log: list[str] = []

    # Actualizar fechas / cantidad en entradas existentes que sí estén en Substack
    for px in prox_list:
        grp = prox_matches.get(px["id"])
        if not grp:
            continue
        dates = sorted(x["date"] for x in grp)
        new_start = dates[0]
        new_end = dates[-1] if len(dates) > 1 else ""
        new_count = len(grp)

        old_start = px.get("fecha_estreno", "")
        old_end = px.get("fecha_fin", "")
        old_count = px.get("entregas_previstas", 1)

        if (new_start, new_end, new_count) != (old_start, old_end, old_count):
            changes_log.append(
                f"ACTUALIZADA: {px['titulo']} ({old_start}..{old_end}, n={old_count}) -> ({new_start}..{new_end}, n={new_count})"
            )
            px["fecha_estreno"] = new_start
            if new_end:
                px["fecha_fin"] = new_end
            else:
                px.pop("fecha_fin", None)
            px["entregas_previstas"] = new_count

    # Agrupar nuevos posts no reconocidos por slug_stem
    new_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in unmatched:
        new_groups[slug_stem(p["slug"])].append(p)

    local_index = index_local_series()
    existing_prox_ids = {x["id"] for x in prox_list}
    existing_series_ids = {x["id"] for x in (meta.get("series") or [])}

    for stem, grp in sorted(new_groups.items(), key=lambda kv: min(x["date"] for x in kv[1])):
        grp.sort(key=lambda x: (x["date"], x["slug"]))
        dates = [x["date"] for x in grp]
        start_d = dates[0]
        end_d = dates[-1] if len(dates) > 1 else ""
        count = len(grp)
        tipo = "Serie" if count >= 2 else "Especial unitario"

        first = grp[0]
        base_title = title_stem(first["title"]) if count >= 2 else first["title"]
        loc = find_local_match(base_title, stem, local_index)

        # Usar adelanto de carpeta local si existe y se encontró coincidencia clara
        if loc and loc.get("h3"):
            adelanto = loc["h3"]
        elif first.get("subtitle"):
            adelanto = first["subtitle"]
        else:
            adelanto = f"{tipo} programada en El Substack de Culio Jortázar ({count} {'entregas' if count > 1 else 'entrega'})."

        sample_text = f"{base_title} {adelanto} {loc['h1'] if loc else ''}"
        eje = infer_axis(sample_text)

        base_id = slugify(stem)
        prox_id = f"prox-{base_id}"
        series_id = base_id
        # Evitar colisiones
        if prox_id in existing_prox_ids:
            prox_id = f"prox-{base_id}-{start_d.replace('-', '')}"
        if series_id in existing_series_ids:
            series_id = f"{base_id}-{start_d.replace('-', '')}"

        if count >= 2:
            match_rule = {"slugs": [], "slug_prefixes": [f"{stem}-"]}
            series_match = {
                "slug_prefixes": [f"{stem}-"],
                "title_prefixes": [base_title.lower()] if len(base_title) >= 8 else [],
                "slugs": [],
            }
        else:
            match_rule = {"slugs": [first["slug"]], "slug_prefixes": []}
            series_match = {"slug_prefixes": [], "title_prefixes": [], "slugs": [first["slug"]]}

        new_px: dict[str, Any] = {
            "id": prox_id,
            "titulo": base_title,
            "tipo": tipo,
            "eje_tematico": eje,
            "fecha_estreno": start_d,
            "entregas_previstas": count,
            "adelanto": adelanto,
            "match_publicado": match_rule,
        }
        if end_d:
            new_px["fecha_fin"] = end_d

        new_sd: dict[str, Any] = {
            "id": series_id,
            "titulo": base_title,
            "eje_tematico": eje,
            "descripcion": adelanto,
            "por_que_es_interesante": "Agregada automáticamente desde las publicaciones programadas en Substack.",
            "destacada": count >= 3,
            "orden_articulos": "asc",
            "match": series_match,
        }

        prox_list.append(new_px)
        meta["series"].append(new_sd)
        existing_prox_ids.add(prox_id)
        existing_series_ids.add(series_id)

        loc_info = f" [local: {loc['folder']}]" if loc else ""
        changes_log.append(
            f"NUEVA: {base_title} ({start_d}{f'..{end_d}' if end_d else ''}, n={count}, eje={eje}){loc_info}"
        )

    print(
        f"[sync_scheduled] En curso/publicadas omitidas: {skipped_already_publishing} | "
        f"Cambios detectados: {len(changes_log)}",
        flush=True,
    )
    for line in changes_log:
        print(f"  - {line}", flush=True)

    if not changes_log:
        print("[ok] Sin novedades en la programación futura.")
        return

    if args.dry_run:
        print("[dry-run] No se modificó ningún archivo.")
        return

    prox_list.sort(key=lambda x: x.get("fecha_estreno") or "9999-12-31")
    meta["proximamente"] = prox_list
    with open(META_PATH, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print("[sync_scheduled] Regenerando web/catalog.json ...", flush=True)
    res = subprocess.run([sys.executable, SYNC_CATALOG_SCRIPT, "--from-cache"], cwd=REPO_DIR)
    if res.returncode != 0:
        print(f"[error] sync_catalog.py falló con código {res.returncode}", file=sys.stderr)
        sys.exit(res.returncode)

    if args.push:
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        commit_msg = f"chore: sincronizar programación futura en Lo que viene ({today_str})"
        run_cmd(["git", "add", "data/series_meta.json", "web/catalog.json"])
        status = run_cmd(["git", "status", "--porcelain", "data/series_meta.json", "web/catalog.json"]).stdout.strip()
        if not status:
            print("[ok] Sin diferencias para commitear.")
            return
        run_cmd(["git", "commit", "-m", commit_msg])
        push_res = run_cmd(["git", "push", "origin", "main"], check=False)
        if push_res.returncode != 0:
            print(f"[error] Falló git push:\n{push_res.stdout}\n{push_res.stderr}", file=sys.stderr)
            sys.exit(push_res.returncode)
        print(f"[ok] Cambios publicados en GitHub ({commit_msg}).")


if __name__ == "__main__":
    main()
