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
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(SCRIPT_DIR)
WORKSPACE_DIR = os.path.dirname(REPO_DIR)

META_PATH = os.path.join(REPO_DIR, "data", "series_meta.json")
CATALOG_PATH = os.path.join(REPO_DIR, "web", "catalog.json")
SYNC_CATALOG_SCRIPT = os.path.join(SCRIPT_DIR, "sync_catalog.py")

BRAVE_EXECUTABLE = "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"
DEFAULT_PROFILE_DIR = os.path.expanduser("~/.config/tuiteador_substack_profile")
SUBSTACK_BASE_URL = "https://culiojortazar.substack.com"
SUBSTACK_SCHEDULED_URL = f"{SUBSTACK_BASE_URL}/publish/posts/scheduled"
DEFAULT_OUT_PATH = os.path.join(WORKSPACE_DIR, "scratch", "scheduled_substack.json")
EXIT_AUTH_REQUIRED = 2

TZ_ART = timezone(timedelta(hours=-3))
STATE_DIR = os.path.expanduser("~/.config/tuiteador_sync_state")
STATUS_PATH = os.path.join(STATE_DIR, "substack_scheduled_sync.json")


def today_art_str() -> str:
    return datetime.now(TZ_ART).strftime("%Y-%m-%d")


def _load_status() -> dict[str, Any]:
    try:
        with open(STATUS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def is_done_for_date(date_str: str) -> bool:
    st = _load_status()
    return st.get("date") == date_str and st.get("ok") is True


def write_status(ok: bool, note: str = "") -> None:
    today = today_art_str()
    if not ok and is_done_for_date(today):
        # Preservar éxito previo del mismo día para no disparar reintentos innecesarios
        return
    os.makedirs(STATE_DIR, exist_ok=True)
    os.chmod(STATE_DIR, 0o700)
    payload: dict[str, Any] = {
        "date": today,
        "ok": bool(ok),
        "updated_at": datetime.now(TZ_ART).isoformat(timespec="seconds"),
    }
    if note:
        payload["note"] = note
    tmp_path = f"{STATUS_PATH}.tmp.{os.getpid()}"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, STATUS_PATH)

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
    t = (post.get("title") or post.get("draft_title") or "").strip().lower()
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


def _ensure_private_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)
    os.chmod(path, 0o700)


def _looks_like_auth_or_captcha(url: str, title: str, body_snippet: str) -> str | None:
    u = (url or "").lower()
    t = (title or "").lower()
    b = (body_snippet or "").lower()

    if "/sign-in" in u or "/login" in u or "substack.com/sign-in" in u:
        return f"redirección a inicio de sesión ({url})"
    if not u.startswith(f"{SUBSTACK_BASE_URL}/publish"):
        return f"URL fuera de /publish ({url})"

    indicators = (
        "just a moment",
        "verify you are human",
        "attention required",
        "cf-turnstile",
        "hcaptcha",
        "recaptcha",
        "captcha",
        "sign in to substack",
        "iniciar sesión",
    )
    for marker in indicators:
        if marker in t or marker in b:
            return f"verificación/login detectado ({marker})"
    return None


def _require_brave_and_playwright() -> Any:
    if not os.path.exists(BRAVE_EXECUTABLE):
        print(f"[error] No se encontró Brave Browser en: {BRAVE_EXECUTABLE}", file=sys.stderr)
        sys.exit(1)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[error] Playwright no está instalado en este Python. Instalalo con `pip install playwright`.", file=sys.stderr)
        sys.exit(1)
    return sync_playwright


def login_brave_session(profile_dir: str, timeout_sec: int = 300) -> None:
    """Abre Brave en modo visible para iniciar sesión una vez y persistir cookies en profile_dir."""
    sync_playwright = _require_brave_and_playwright()
    _ensure_private_dir(profile_dir)

    print(f"[login] Abriendo Brave con perfil persistente en: {profile_dir}", flush=True)
    print("[login] Iniciá sesión en Substack en la ventana que se abrió. El script cerrará la ventana al detectar sesión activa.", flush=True)

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            executable_path=BRAVE_EXECUTABLE,
            headless=False,
            viewport={"width": 1280, "height": 860},
        )
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(SUBSTACK_SCHEDULED_URL, wait_until="domcontentloaded", timeout=30000)

            deadline = time.time() + timeout_sec
            while time.time() < deadline:
                try:
                    if page.url.startswith(f"{SUBSTACK_BASE_URL}/publish"):
                        res = page.evaluate(
                            """async () => {
                                const resp = await fetch("/api/v1/post_management/scheduled?limit=1&offset=0&order_by=trigger_at&order_direction=asc", {
                                    method: "GET",
                                    credentials: "include",
                                    headers: { "Accept": "application/json" }
                                });
                                let data = null;
                                try { data = await resp.json(); } catch (e) {}
                                return { status: resp.status, data };
                            }"""
                        )
                        data = res.get("data")
                        if res.get("status") == 200 and (isinstance(data, list) or (isinstance(data, dict) and "posts" in data)):
                            print("[ok] Sesión de Substack verificada y guardada en el perfil de Brave.", flush=True)
                            time.sleep(1.0)
                            return
                except Exception:
                    pass
                time.sleep(2.0)

            print(
                f"[auth] Tiempo de espera agotado ({timeout_sec}s) sin detectar sesión activa de Substack.",
                file=sys.stderr,
            )
            sys.exit(EXIT_AUTH_REQUIRED)
        finally:
            ctx.close()


def _extract_raw_trigger(post: dict[str, Any]) -> str:
    if post.get("trigger_at"):
        return str(post["trigger_at"])
    triggers = post.get("postTriggers")
    if isinstance(triggers, list) and triggers:
        first = triggers[0]
        if isinstance(first, dict) and first.get("trigger_at"):
            return str(first["trigger_at"])
    if post.get("post_date"):
        return str(post["post_date"])
    return ""


def fetch_scheduled_via_brave(profile_dir: str, out_path: str) -> list[dict[str, Any]]:
    """Lee posts programados de Substack en modo estrictamente solo lectura usando Brave headless."""
    sync_playwright = _require_brave_and_playwright()
    _ensure_private_dir(profile_dir)

    all_posts: list[dict[str, Any]] = []
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            executable_path=BRAVE_EXECUTABLE,
            headless=True,
            viewport={"width": 1280, "height": 800},
        )
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(SUBSTACK_SCHEDULED_URL, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(2000)

            reason = _looks_like_auth_or_captcha(
                page.url,
                page.title(),
                page.content()[:8000],
            )
            if reason:
                print(
                    f"[auth] Sesión de Substack vencida o requiere verificación/CAPTCHA ({reason}). "
                    "Renovala ejecutando: python3 repositorio_substack/scripts/sync_scheduled.py --login-brave",
                    file=sys.stderr,
                )
                sys.exit(EXIT_AUTH_REQUIRED)

            offset = 0
            limit = 25
            for _ in range(100):
                url = (
                    f"/api/v1/post_management/scheduled?limit={limit}"
                    f"&offset={offset}&order_by=trigger_at&order_direction=asc"
                )
                res = page.evaluate(
                    """async (apiUrl) => {
                        const resp = await fetch(apiUrl, {
                            method: "GET",
                            credentials: "include",
                            headers: { "Accept": "application/json" }
                        });
                        const text = await resp.text();
                        return { status: resp.status, text };
                    }""",
                    url,
                )
                status = res.get("status", 0)
                if status in (401, 403):
                    print(
                        f"[auth] Sesión de Substack vencida o requiere verificación/CAPTCHA (HTTP {status}). "
                        "Renovala ejecutando: python3 repositorio_substack/scripts/sync_scheduled.py --login-brave",
                        file=sys.stderr,
                    )
                    sys.exit(EXIT_AUTH_REQUIRED)
                if status != 200:
                    print(f"[error] Substack respondió HTTP {status} en {url}", file=sys.stderr)
                    sys.exit(1)

                try:
                    payload = json.loads(res.get("text") or "")
                except json.JSONDecodeError:
                    print(
                        "[auth] Sesión de Substack vencida o requiere verificación/CAPTCHA (respuesta no JSON). "
                        "Renovala ejecutando: python3 repositorio_substack/scripts/sync_scheduled.py --login-brave",
                        file=sys.stderr,
                    )
                    sys.exit(EXIT_AUTH_REQUIRED)

                batch = payload.get("posts", []) if isinstance(payload, dict) else (payload if isinstance(payload, list) else [])
                if not batch:
                    break
                all_posts.extend(batch)
                if len(batch) < limit:
                    break
                offset += limit
        finally:
            ctx.close()

    cleaned: list[dict[str, Any]] = []
    seen_ids: set[Any] = set()
    for p in all_posts:
        if not isinstance(p, dict) or is_efemeride(p):
            continue
        pid = p.get("id")
        if pid is not None and pid in seen_ids:
            continue
        slug = (p.get("slug") or "").strip()
        title = (p.get("title") or p.get("draft_title") or "").strip()
        subtitle = p.get("subtitle") if p.get("subtitle") is not None else p.get("draft_subtitle")
        date_art = to_art_date(_extract_raw_trigger(p))
        if pid is not None:
            seen_ids.add(pid)
        cleaned.append(
            {
                "id": pid,
                "slug": slug,
                "title": title,
                "subtitle": subtitle,
                "trigger_at": date_art,
            }
        )

    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, ensure_ascii=False, indent=2)

    print(
        f"[fetch_brave] Posts programados leídos: {len(all_posts)} | "
        f"Temáticos (no efemérides) guardados en {out_path}: {len(cleaned)}",
        flush=True,
    )
    return cleaned


def main() -> None:
    parser = argparse.ArgumentParser(description="Sincroniza «Lo que viene» desde posts programados en Substack")
    parser.add_argument("--input", default=None, help="Ruta al JSON con posts programados")
    parser.add_argument("--fetch-brave", action="store_true", help="Lee posts programados vía Brave headless (solo lectura)")
    parser.add_argument("--login-brave", action="store_true", help="Abre Brave visible para iniciar sesión en Substack y persistir cookies")
    parser.add_argument("--out", default=DEFAULT_OUT_PATH, help="Ruta donde guardar el JSON al usar --fetch-brave")
    parser.add_argument("--profile-dir", default=DEFAULT_PROFILE_DIR, help="Directorio del perfil persistente de Brave")
    parser.add_argument("--push", action="store_true", help="Hacer commit y push a origin/main si hubo cambios")
    parser.add_argument("--dry-run", action="store_true", help="Solo mostrar cambios propuestos sin escribir disco")
    parser.add_argument(
        "--check-status",
        action="store_true",
        help="Sale con código 0 si hoy (ART) ya finalizó correctamente; 1 si está pendiente o falló.",
    )
    parser.add_argument("--quiet", action="store_true", help="No imprime salida al usar --check-status.")
    parser.add_argument("--date", default=None, help="Fecha YYYY-MM-DD (ART) opcional para --check-status.")
    args = parser.parse_args()

    if args.check_status:
        target_date = args.date or today_art_str()
        done = is_done_for_date(target_date)
        if not args.quiet:
            print(f"[status] {target_date}: {'DONE' if done else 'PENDING'}")
        sys.exit(0 if done else 1)

    if args.login_brave:
        login_brave_session(args.profile_dir)
        return

    if bool(args.input) == bool(args.fetch_brave):
        parser.error("Indicá exactamente una fuente: --input <archivo.json> o --fetch-brave")

    if args.fetch_brave:
        try:
            raw_posts = fetch_scheduled_via_brave(args.profile_dir, args.out)
        except SystemExit as exc:
            if not args.dry_run and exc.code not in (None, 0):
                write_status(False, note=f"fetch_brave exit={exc.code}")
            raise
        except Exception as exc:
            if not args.dry_run:
                write_status(False, note=f"fetch_brave error={exc}")
            raise
    else:
        with open(args.input, "r", encoding="utf-8") as f:
            raw_posts = json.load(f)
    if not isinstance(raw_posts, list):
        print("[error] El JSON de entrada debe ser una lista de posts.", file=sys.stderr)
        if not args.dry_run:
            write_status(False, note="invalid json input")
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
        if not args.dry_run:
            write_status(True, note="sin novedades")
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
        write_status(False, note=f"sync_catalog exit={res.returncode}")
        sys.exit(res.returncode)

    if args.push:
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        commit_msg = f"chore: sincronizar programación futura en Lo que viene ({today_str})"
        run_cmd(["git", "add", "data/series_meta.json", "web/catalog.json"])
        status = run_cmd(["git", "status", "--porcelain", "data/series_meta.json", "web/catalog.json"]).stdout.strip()
        if not status:
            write_status(True, note="sin diferencias para commitear")
            print("[ok] Sin diferencias para commitear.")
            return
        run_cmd(["git", "commit", "-m", commit_msg])
        push_res = run_cmd(["git", "push", "origin", "main"], check=False)
        if push_res.returncode != 0:
            print(f"[error] Falló git push:\n{push_res.stdout}\n{push_res.stderr}", file=sys.stderr)
            write_status(False, note=f"git push exit={push_res.returncode}")
            sys.exit(push_res.returncode)
        write_status(True, note="cambios publicados")
        print(f"[ok] Cambios publicados en GitHub ({commit_msg}).")
    else:
        write_status(True, note="actualizado local sin push")


if __name__ == "__main__":
    main()
