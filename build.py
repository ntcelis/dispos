#!/usr/bin/env python3
"""
Agrège plusieurs agendas ICS en une page de disponibilités.

Ne conserve QUE les couples début/fin des plages occupées : aucun intitulé,
lieu, participant ou description ne quitte ce script.

Sources : toute variable d'environnement dont le nom commence par ICS_
          et qui contient une URL (ICS_COMMUNE, ICS_SQUAREFLOW, ICS_FAMILLE...).

Usage : python build.py          -> écrit public/index.html
"""

import os
import re
import sys
import json
import pathlib
import urllib.error
import urllib.request
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

import icalendar
import recurring_ical_events

# ----------------------------------------------------------------- réglages
TZ = ZoneInfo("Europe/Brussels")
WEEKS_BACK = 2           # on garde un peu de passé : la navigation ← reste utile
WEEKS_AHEAD = 12         # horizon publié
ROUND_TO_MINUTES = 0     # 0 = horaires exacts ; 15 ou 30 pour flouter un peu
MIN_MINUTES = 10         # ignore les micro-événements (rappels, trajets de 5 min)
OUT_DIR = pathlib.Path("public")
TEMPLATE = pathlib.Path("template.html")

# Statuts à ne PAS considérer comme occupés.
SKIP_BUSYSTATUS = {"FREE"}          # X-MICROSOFT-CDO-BUSYSTATUS
SKIP_STATUS = {"CANCELLED"}         # STATUS
# TRANSP:TRANSPARENT => l'organisateur a coché « disponible » : on ignore.


def log(msg: str) -> None:
    print(msg, file=sys.stderr)


def sources() -> list[tuple[str, str]]:
    out = []
    for name, value in sorted(os.environ.items()):
        if name.startswith("ICS_") and value.strip():
            url = value.strip()
            # Google/Outlook acceptent webcal:// ; urllib non.
            url = re.sub(r"^webcal://", "https://", url, flags=re.I)
            out.append((name, url))
    return out


def fetch(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "dispos-builder/1.0 (+github actions)"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
    return raw.decode("utf-8", errors="replace")


def as_local(value):
    """DTSTART/DTEND -> datetime aware en heure de Bruxelles, ou date si jour entier."""
    if isinstance(value, datetime):
        if value.tzinfo is None:          # heure « flottante » : déjà locale
            return value.replace(tzinfo=TZ)
        return value.astimezone(TZ)
    return value                           # datetime.date => journée entière


def is_busy(ev) -> bool:
    if str(ev.get("STATUS", "")).upper() in SKIP_STATUS:
        return False
    if str(ev.get("TRANSP", "OPAQUE")).upper() == "TRANSPARENT":
        return False
    if str(ev.get("X-MICROSOFT-CDO-BUSYSTATUS", "")).upper() in SKIP_BUSYSTATUS:
        return False
    return True


def round_slot(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    if not ROUND_TO_MINUTES:
        return start, end
    step = timedelta(minutes=ROUND_TO_MINUTES)
    base = start.replace(hour=0, minute=0, second=0, microsecond=0)
    down = base + ((start - base) // step) * step
    up_steps = -((base - end) // step)      # ceil
    return down, base + up_steps * step


def merge(slots: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    """Fusionne les plages qui se chevauchent ou se touchent."""
    out: list[list[datetime]] = []
    for s, e in sorted(slots):
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [(a, b) for a, b in out]


JOURS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]


def fr_date(d: date) -> str:
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} {d.year}"


def plain_list(busy: list[dict]) -> str:
    """Liste des plages occupées, écrite EN DUR dans le HTML.

    Elle doit exister dans la source de la page, pas être construite par
    JavaScript : les lecteurs automatiques (assistants, scripts) ne l'exécutent
    pas et ne verraient qu'une page vide — donc « libre » partout.
    """
    rows = []
    for item in busy:
        if "d" in item:
            d = date.fromisoformat(item["d"])
            rows.append((d.isoformat() + "T00:00", f"{fr_date(d)} — journée entière"))
        else:
            s = datetime.fromisoformat(item["s"])
            e = datetime.fromisoformat(item["e"])
            tail = "" if s.date() == e.date() else " (le lendemain)"
            rows.append((item["s"],
                         f"{fr_date(s.date())} — {s:%H:%M} à {e:%H:%M}{tail}"))
    rows.sort()
    if not rows:
        return ("<p>Aucune plage occupée sur la période publiée : "
                "tout est libre.</p>")
    lis = "\n".join(f"      <li>{txt}</li>" for _, txt in rows)
    return ("<ul>\n" + lis + "\n    </ul>\n"
            "    <p>Ces plages sont occupées. Tout créneau absent de cette "
            "liste est libre.</p>")


def main() -> int:
    srcs = sources()
    if not srcs:
        log("ERREUR : aucune variable ICS_* définie. Rien à agréger.")
        return 1

    window_start = datetime.now(TZ) - timedelta(weeks=WEEKS_BACK)
    window_start = window_start.replace(hour=0, minute=0, second=0, microsecond=0)
    window_end = window_start + timedelta(weeks=WEEKS_BACK + WEEKS_AHEAD)

    timed: list[tuple[datetime, datetime]] = []
    fulldays: set[str] = set()

    for name, url in srcs:
        try:
            raw = fetch(url)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
            # On s'arrête net : publier une page amputée d'un agenda, c'est
            # afficher « libre » sur un créneau déjà pris. Pire que pas de page.
            log(f"ERREUR : {name} injoignable ({exc}). Page inchangée.")
            return 1

        try:
            cal = icalendar.Calendar.from_ical(raw)
            events = recurring_ical_events.of(cal).between(window_start, window_end)
        except Exception as exc:                      # ICS malformé
            log(f"ERREUR : {name} illisible ({exc}). Page inchangée.")
            return 1

        kept = 0
        for ev in events:
            if not is_busy(ev):
                continue
            start = as_local(ev["DTSTART"].dt)
            raw_end = ev.get("DTEND")
            end = as_local(raw_end.dt) if raw_end else None

            if isinstance(start, date) and not isinstance(start, datetime):
                # journée entière : DTEND est exclusif
                last = end if isinstance(end, date) else start + timedelta(days=1)
                day = start
                while day < last:
                    fulldays.add(day.isoformat())
                    day += timedelta(days=1)
                kept += 1
                continue

            if end is None:
                end = start + timedelta(hours=1)
            if (end - start) < timedelta(minutes=MIN_MINUTES):
                continue
            timed.append(round_slot(start, end))
            kept += 1

        log(f"{name} : {kept} plages retenues")

    busy: list[dict] = [{"d": d} for d in sorted(fulldays)]
    for s, e in merge(timed):
        busy.append({"s": s.strftime("%Y-%m-%dT%H:%M"),
                     "e": e.strftime("%Y-%m-%dT%H:%M")})

    stamp = datetime.now(TZ).strftime("%Y-%m-%dT%H:%M")

    page = TEMPLATE.read_text(encoding="utf-8")
    page = page.replace("__BUSY__", json.dumps(busy, ensure_ascii=False, indent=2))
    page = page.replace("__GENERATED_AT__", stamp)
    page = page.replace("__PLAIN_LIST__", plain_list(busy))

    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / "index.html").write_text(page, encoding="utf-8")
    (OUT_DIR / ".nojekyll").write_text("", encoding="utf-8")

    # Versions lisibles par un script ou un assistant : la page HTML garde ses
    # données dans un <script>, que la plupart des lecteurs automatiques ignorent.
    lines = ["# Plages OCCUPEES (heure de Bruxelles). Tout le reste est libre.",
             f"# Genere le {stamp}", ""]
    for item in busy:
        if "d" in item:
            lines.append(f"{item['d']}  journee entiere")
        else:
            day, start = item["s"].split("T")
            end_day, end = item["e"].split("T")
            suffix = "" if end_day == day else f"  (fin le {end_day})"
            lines.append(f"{day}  {start}-{end}{suffix}")
    (OUT_DIR / "busy.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUT_DIR / "busy.json").write_text(
        json.dumps({"generated_at": stamp, "timezone": "Europe/Brussels", "busy": busy},
                   ensure_ascii=False, indent=2),
        encoding="utf-8")

    log(f"OK : {len(busy)} plages écrites dans {OUT_DIR}/ (index.html, busy.txt, busy.json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
