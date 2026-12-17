"""Konten verwalten: anlegen, Passwort setzen, (de)aktivieren, auflisten (E-18).

Auf dem Server im Backend-Container aufrufen:
    docker compose exec backend python scripts/nutzer.py anlegen --email x@y.de --name "Vorname Nachname"
    docker compose exec backend python scripts/nutzer.py anlegen --email n8n@intern --name n8n --rolle technik
    docker compose exec backend python scripts/nutzer.py passwort --email x@y.de [--erzeugen]
    docker compose exec backend python scripts/nutzer.py deaktivieren --email x@y.de
    docker compose exec backend python scripts/nutzer.py aktivieren --email x@y.de
    docker compose exec backend python scripts/nutzer.py liste

Lokal: .venv\\Scripts\\python.exe scripts\\nutzer.py liste

Passwörter werden nie als Argument übergeben, damit sie nicht in der Shell-History landen:
entweder verdeckt per getpass eingeben oder mit --erzeugen zufällig erzeugen und einmal anzeigen.
"""
import argparse
import getpass
import logging
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy.orm import Session  # noqa: E402

from api.auth import ROLLEN, hash_password  # noqa: E402
from db.models import User  # noqa: E402

logger = logging.getLogger(__name__)

MIN_LAENGE = 12
# bcrypt verarbeitet höchstens 72 Byte; längere Passwörter würden still abgeschnitten oder abgelehnt
MAX_BYTES = 72


class NutzerFehler(Exception):
    """Fachlicher Fehler, der dem Aufrufer als Meldung gezeigt wird."""


def normiere_email(email: str) -> str:
    email = email.strip().lower()
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        raise NutzerFehler(f"Keine gültige E-Mail-Adresse: {email!r}")
    return email


def pruefe_passwort(passwort: str) -> None:
    if len(passwort) < MIN_LAENGE:
        raise NutzerFehler(f"Passwort zu kurz: mindestens {MIN_LAENGE} Zeichen")
    if len(passwort.encode()) > MAX_BYTES:
        raise NutzerFehler(f"Passwort zu lang: höchstens {MAX_BYTES} Byte")


def erzeuge_passwort() -> str:
    return secrets.token_urlsafe(18)


def _finde(db: Session, email: str) -> User:
    nutzer = db.query(User).filter(User.email == email).first()
    if nutzer is None:
        raise NutzerFehler(f"Kein Konto mit {email}")
    return nutzer


def anlegen(db: Session, email: str, name: str, rolle: str, passwort: str) -> User:
    email = normiere_email(email)
    if rolle not in ROLLEN:
        raise NutzerFehler(f"Unbekannte Rolle {rolle!r}, erlaubt: {', '.join(ROLLEN)}")
    if not name.strip():
        raise NutzerFehler("Name darf nicht leer sein")
    pruefe_passwort(passwort)
    if db.query(User).filter(User.email == email).first() is not None:
        raise NutzerFehler(f"Konto {email} existiert bereits")
    nutzer = User(email=email, name=name.strip(), rolle=rolle, passwort_hash=hash_password(passwort))
    db.add(nutzer)
    db.commit()
    return nutzer


def setze_passwort(db: Session, email: str, passwort: str) -> User:
    pruefe_passwort(passwort)
    nutzer = _finde(db, normiere_email(email))
    nutzer.passwort_hash = hash_password(passwort)
    db.commit()
    return nutzer


def setze_aktiv(db: Session, email: str, aktiv: bool) -> User:
    nutzer = _finde(db, normiere_email(email))
    nutzer.is_active = aktiv
    db.commit()
    return nutzer


def liste(db: Session) -> list[User]:
    return db.query(User).order_by(User.created_at).all()


def _frage_passwort(erzeugen: bool) -> tuple[str, bool]:
    """Liefert (Passwort, wurde_erzeugt)."""
    if erzeugen:
        return erzeuge_passwort(), True
    erstes = getpass.getpass("Passwort: ")
    if getpass.getpass("Passwort wiederholen: ") != erstes:
        raise NutzerFehler("Passwörter stimmen nicht überein")
    return erstes, False


def _zeige_erzeugtes(passwort: str) -> None:
    print(f"Erzeugtes Passwort (wird nur jetzt angezeigt): {passwort}")
    print("Direkt in den Passwortmanager übernehmen, nicht per Mail oder Chat weitergeben.")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Konten des Förderdaten-Systems verwalten (E-18)")
    sub = p.add_subparsers(dest="befehl", required=True)

    a = sub.add_parser("anlegen", help="neues Konto anlegen")
    a.add_argument("--email", required=True)
    a.add_argument("--name", required=True)
    a.add_argument("--rolle", default="beraterin", choices=ROLLEN)
    a.add_argument("--erzeugen", action="store_true", help="Passwort zufällig erzeugen statt eingeben")

    pw = sub.add_parser("passwort", help="Passwort neu setzen")
    pw.add_argument("--email", required=True)
    pw.add_argument("--erzeugen", action="store_true", help="Passwort zufällig erzeugen statt eingeben")

    for befehl in ("deaktivieren", "aktivieren"):
        sub.add_parser(befehl, help=f"Konto {befehl}").add_argument("--email", required=True)

    sub.add_parser("liste", help="alle Konten anzeigen (ohne Passwort-Hashes)")
    return p


def main(argv: list[str] | None = None) -> int:
    from db.session import SessionLocal  # erst hier: Import baut die DB-Engine aus .env

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = _parser().parse_args(argv)
    try:
        with SessionLocal() as db:
            if args.befehl == "anlegen":
                passwort, erzeugt = _frage_passwort(args.erzeugen)
                n = anlegen(db, args.email, args.name, args.rolle, passwort)
                print(f"Angelegt: {n.email} ({n.name}, Rolle {n.rolle})")
                if erzeugt:
                    _zeige_erzeugtes(passwort)
            elif args.befehl == "passwort":
                passwort, erzeugt = _frage_passwort(args.erzeugen)
                n = setze_passwort(db, args.email, passwort)
                print(f"Passwort gesetzt: {n.email}")
                if erzeugt:
                    _zeige_erzeugtes(passwort)
            elif args.befehl in ("deaktivieren", "aktivieren"):
                n = setze_aktiv(db, args.email, args.befehl == "aktivieren")
                print(f"{n.email}: {'aktiv' if n.is_active else 'deaktiviert'}")
            elif args.befehl == "liste":
                for n in liste(db):
                    status = "aktiv" if n.is_active else "deaktiviert"
                    print(f"{n.email:<40} {n.name:<30} {n.rolle:<10} {status:<11} {n.created_at:%Y-%m-%d}")
    except NutzerFehler as e:
        logger.error("%s", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
