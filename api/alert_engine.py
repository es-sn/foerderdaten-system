"""Alert-Engine (AP-08) — wöchentliche Benachrichtigung über neue Förderprogramme.

Ablauf:
  1. Alle Suchprofile mit alert_aktiv=True laden (+ verknüpfte Beraterin via Anfrage)
  2. Für jedes Suchprofil: Matching gegen Programme der letzten 7 Tage (seit-Parameter)
  3. Treffer pro Beraterin aggregieren
  4. E-Mail via Resend senden
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.config import settings
from api.matching.engine import run_matching
from db.models import Anfrage, Suchprofil, User

log = logging.getLogger(__name__)

_ALERT_TAGE = 7       # Programme der letzten N Tage berücksichtigen
_MIN_SCORE = 0.05     # Mindest-Gesamt-Score für einen Alert-Treffer


def _resend_key_fehlt() -> bool:
    """True, wenn der Resend-Key leer oder ein Platzhalter ist (analog zu den
    Claude-Pfaden, z. B. api/ki_autofill.py). Ohne diese Platzhalter-Prüfung läuft
    der Aufruf bis zur Resend-API durch und scheitert dort mit 'API key is invalid'."""
    key = settings.resend_api_key
    return not key or "placeholder" in key.lower()


# ── Interne Datenklassen ──────────────────────────────────────────────────────

@dataclass
class _AlertTreffer:
    name: str
    foerdergeber: str
    frist: str | None
    passungsgrad: int      # 0–100 (gesamt_score * 100, gerundet)
    quellen_url: str | None


@dataclass
class _AlertSuchprofil:
    suchprofil_id: UUID
    themenfelder: list[str]
    treffer: list[_AlertTreffer] = field(default_factory=list)


@dataclass
class _AlertBeraterin:
    beraterin_id: UUID
    beraterin_name: str
    beraterin_email: str
    suchprofile: list[_AlertSuchprofil] = field(default_factory=list)

    @property
    def gesamt_treffer(self) -> int:
        return sum(len(sp.treffer) for sp in self.suchprofile)


# ── Öffentliche Datenklasse für den API-Router ────────────────────────────────

@dataclass
class AlertLaufErgebnis:
    suchprofile_gesamt: int
    suchprofile_mit_treffern: int
    beraterinnen_benachrichtigt: int
    mails_gesendet: int
    fehler: list[str] = field(default_factory=list)


# ── Hauptfunktion ─────────────────────────────────────────────────────────────

async def run_alert_lauf(db: AsyncSession) -> AlertLaufErgebnis:
    """Führt einen Alert-Lauf durch: Matching + E-Mail-Versand für alle aktiven Suchprofile."""
    seit = datetime.now(tz=timezone.utc) - timedelta(days=_ALERT_TAGE)
    log.info("Alert-Lauf gestartet — berücksichtige Programme seit %s", seit.date())

    # Alle aktiven Suchprofile laden, mit LEFT JOIN auf Anfrage + Beraterin
    q = (
        select(Suchprofil, Anfrage, User)
        .join(Anfrage, Suchprofil.anfrage_id == Anfrage.id, isouter=True)
        .join(User, Anfrage.beraterin_id == User.id, isouter=True)
        .where(Suchprofil.alert_aktiv.is_(True))
    )
    rows = list((await db.execute(q)).all())

    ergebnis = AlertLaufErgebnis(
        suchprofile_gesamt=len(rows),
        suchprofile_mit_treffern=0,
        beraterinnen_benachrichtigt=0,
        mails_gesendet=0,
    )

    # Beraterin-ID → _AlertBeraterin
    beraterin_map: dict[str, _AlertBeraterin] = {}

    for sp, anfrage, user in rows:
        if user is None:
            log.debug(
                "Suchprofil %s hat keine Beraterin (anfrage_id=%s) — übersprungen",
                sp.id, sp.anfrage_id,
            )
            continue

        try:
            matching_ergebnis = await run_matching(
                suchprofil_id=sp.id,
                db=db,
                claude_api_key=settings.claude_api_key,
                bge_service_url=settings.bge_service_url,
                seit=seit,
            )
        except Exception as exc:
            msg = f"Matching für Suchprofil {sp.id} fehlgeschlagen: {exc}"
            log.warning(msg)
            ergebnis.fehler.append(msg)
            continue

        treffer = [
            _AlertTreffer(
                name=t.programm.name,
                foerdergeber=t.programm.foerdergeber,
                frist=t.programm.frist.isoformat() if t.programm.frist else None,
                passungsgrad=round(t.gesamt_score * 100),
                quellen_url=t.programm.quellen_url,
            )
            for t in matching_ergebnis.treffer
            if t.gesamt_score >= _MIN_SCORE
        ]

        if not treffer:
            continue

        ergebnis.suchprofile_mit_treffern += 1
        beraterin_key = str(user.id)

        if beraterin_key not in beraterin_map:
            beraterin_map[beraterin_key] = _AlertBeraterin(
                beraterin_id=user.id,
                beraterin_name=user.name,
                beraterin_email=user.email,
                suchprofile=[],
            )

        beraterin_map[beraterin_key].suchprofile.append(
            _AlertSuchprofil(
                suchprofil_id=sp.id,
                themenfelder=sp.themenfelder,
                treffer=treffer,
            )
        )

    # E-Mails senden
    for alert in beraterin_map.values():
        if _resend_key_fehlt():
            msg = f"RESEND_API_KEY nicht gesetzt — {alert.beraterin_email} nicht benachrichtigt"
            log.warning(msg)
            ergebnis.fehler.append(msg)
            continue

        try:
            _sende_alert_mail(alert)
            ergebnis.mails_gesendet += 1
            ergebnis.beraterinnen_benachrichtigt += 1
            log.info(
                "Alert-Mail gesendet an %s (%d Treffer in %d Suchprofilen)",
                alert.beraterin_email, alert.gesamt_treffer, len(alert.suchprofile),
            )
        except Exception as exc:
            msg = f"Mailversand an {alert.beraterin_email} fehlgeschlagen: {exc}"
            log.error(msg)
            ergebnis.fehler.append(msg)

    log.info(
        "Alert-Lauf abgeschlossen: %d Suchprofile, %d mit Treffern, %d Mails gesendet, %d Fehler",
        ergebnis.suchprofile_gesamt,
        ergebnis.suchprofile_mit_treffern,
        ergebnis.mails_gesendet,
        len(ergebnis.fehler),
    )
    return ergebnis


# ── E-Mail-Versand ────────────────────────────────────────────────────────────

def _sende_alert_mail(alert: _AlertBeraterin) -> None:
    """Versendet eine Alert-E-Mail via Resend (synchron, wird in async-Kontext aufgerufen)."""
    import resend  # verzögerter Import — nur wenn tatsächlich genutzt

    resend.api_key = settings.resend_api_key

    params: resend.Emails.SendParams = {
        "from": settings.resend_from_email,
        "to": [alert.beraterin_email],
        "subject": f"Förderprogramm-Alerts: {alert.gesamt_treffer} neue Treffer diese Woche",
        "html": _html_template(alert),
        "text": _text_template(alert),
    }
    resend.Emails.send(params)


def _html_template(alert: _AlertBeraterin) -> str:
    suchprofil_html = ""
    for sp in alert.suchprofile:
        themen = ", ".join(sp.themenfelder) if sp.themenfelder else "keine Angabe"
        zeilen = ""
        for t in sp.treffer:
            frist = t.frist or "keine Frist"
            link = (
                f'<a href="{t.quellen_url}" style="color:#0066cc;">Programm ansehen</a>'
                if t.quellen_url
                else "—"
            )
            zeilen += f"""
            <tr>
              <td style="padding:6px 8px;border-bottom:1px solid #eee;">{t.name}</td>
              <td style="padding:6px 8px;border-bottom:1px solid #eee;">{t.foerdergeber}</td>
              <td style="padding:6px 8px;border-bottom:1px solid #eee;">{frist}</td>
              <td style="padding:6px 8px;border-bottom:1px solid #eee;text-align:center;">{t.passungsgrad}&nbsp;%</td>
              <td style="padding:6px 8px;border-bottom:1px solid #eee;">{link}</td>
            </tr>"""

        suchprofil_html += f"""
        <h3 style="margin-top:24px;color:#333;">Suchprofil: {themen}</h3>
        <table style="width:100%;border-collapse:collapse;font-size:14px;">
          <thead>
            <tr style="background:#f5f5f5;">
              <th style="padding:8px;text-align:left;border-bottom:2px solid #ddd;">Programm</th>
              <th style="padding:8px;text-align:left;border-bottom:2px solid #ddd;">Fördergeber</th>
              <th style="padding:8px;text-align:left;border-bottom:2px solid #ddd;">Frist</th>
              <th style="padding:8px;text-align:center;border-bottom:2px solid #ddd;">Passung</th>
              <th style="padding:8px;text-align:left;border-bottom:2px solid #ddd;">Link</th>
            </tr>
          </thead>
          <tbody>{zeilen}
          </tbody>
        </table>"""

    return f"""<!DOCTYPE html>
<html lang="de">
<head><meta charset="utf-8"><title>Förderprogramm-Alerts</title></head>
<body style="font-family:Arial,sans-serif;max-width:800px;margin:0 auto;padding:20px;color:#333;">
  <h2 style="color:#1a5276;border-bottom:2px solid #1a5276;padding-bottom:8px;">
    Wöchentliche Förderprogramm-Alerts
  </h2>
  <p>Hallo {alert.beraterin_name},</p>
  <p>
    diese Woche gibt es <strong>{alert.gesamt_treffer} neue oder geänderte Förderprogramme</strong>,
    die zu Ihren aktiven Suchprofilen passen.
  </p>
  {suchprofil_html}
  <hr style="margin-top:32px;border:none;border-top:1px solid #ddd;">
  <p style="font-size:12px;color:#999;">
    Dieses System prüft jede Woche automatisch neue Förderprogramme gegen Ihre Suchprofile.<br>
    Alerts für ein Suchprofil deaktivieren: Metabase → Suchprofile → alert_aktiv = false setzen.
  </p>
</body>
</html>"""


def _text_template(alert: _AlertBeraterin) -> str:
    lines = [
        f"Wöchentliche Förderprogramm-Alerts",
        f"",
        f"Hallo {alert.beraterin_name},",
        f"",
        f"diese Woche gibt es {alert.gesamt_treffer} neue oder geänderte Förderprogramme,",
        f"die zu Ihren aktiven Suchprofilen passen.",
        f"",
    ]
    for sp in alert.suchprofile:
        themen = ", ".join(sp.themenfelder) if sp.themenfelder else "keine Angabe"
        lines.append(f"── Suchprofil: {themen} {'─' * 40}")
        for i, t in enumerate(sp.treffer, 1):
            frist = t.frist or "keine Frist"
            lines.append(f"{i}. {t.name}")
            lines.append(f"   Fördergeber:  {t.foerdergeber}")
            lines.append(f"   Frist:        {frist}")
            lines.append(f"   Passungsgrad: {t.passungsgrad} %")
            if t.quellen_url:
                lines.append(f"   Link:         {t.quellen_url}")
            lines.append("")
    lines += [
        "─" * 60,
        "Alerts deaktivieren: Metabase → Suchprofile → alert_aktiv = false",
    ]
    return "\n".join(lines)