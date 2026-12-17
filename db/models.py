"""SQLAlchemy-Modelle — Förderdaten-System (Technisches Konzept v1.0 Kap. 2)"""
import uuid
from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Organisation(Base):
    __tablename__ = "organisations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    rechtsform: Mapped[str] = mapped_column(String(50), nullable=False)
    region: Mapped[str] = mapped_column(Text, nullable=False)
    themenfelder: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    zielgruppen: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=True)
    kurzbeschreibung: Mapped[str | None] = mapped_column(Text, nullable=True)
    website: Mapped[str | None] = mapped_column(Text, nullable=True)
    gruendungsjahr: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    vereinsregister_nr: Mapped[str | None] = mapped_column(Text, nullable=True)
    ki_herkunft: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    anfragen: Mapped[list["Anfrage"]] = relationship(back_populates="organisation")


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    rolle: Mapped[str] = mapped_column(String(20), nullable=False, server_default="beraterin")
    passwort_hash: Mapped[str] = mapped_column(Text, nullable=False)
    # C-04: Deaktivierung ohne Passwort-Hack — deaktivierte Benutzer werden von Login + get_current_user abgewiesen
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class Anfrage(Base):
    __tablename__ = "anfragen"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    organisations_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="SET NULL"), nullable=True)
    beraterin_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    # B-09: fachliche Antragsteller-Achse (organisation | ehrenamtlich | initiative) — löst den
    # Matching-Anker von der Organisation; steuert den Hartfilter auch ohne verknüpfte Org.
    antragsteller_typ: Mapped[str] = mapped_column(String(20), nullable=False, server_default="organisation")
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="neu")
    anliegen_freitext: Mapped[str] = mapped_column(Text, nullable=False)
    projektidee_freitext: Mapped[str | None] = mapped_column(Text, nullable=True)
    # F-03: geschärfte Projektidee strukturiert (7 Felder) — Quelle für die Suchprofil-Ableitung
    projektidee: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    gewuenschter_betrag: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    foerderart_wunsch: Mapped[list[str] | None] = mapped_column(ARRAY(Text), nullable=True)
    ki_einschaetzung: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    notizen: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    organisation: Mapped["Organisation | None"] = relationship(back_populates="anfragen")


class Quelle(Base):
    __tablename__ = "quellen"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    typ: Mapped[str] = mapped_column(String(20), nullable=False)  # static | js | api | pdf
    crawl_intervall: Mapped[str | None] = mapped_column(Text, nullable=True)
    robots_txt_geprueft: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    aktiv: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class Foerderprogramm(Base):
    __tablename__ = "foerderprogramme"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    quellen_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("quellen.id"), nullable=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    foerdergeber: Mapped[str] = mapped_column(Text, nullable=False)
    beschreibung: Mapped[str | None] = mapped_column(Text, nullable=True)
    beschreibung_embedding: Mapped[list[float] | None] = mapped_column(Vector(1024), nullable=True)
    # BGE-M3 sparse: {token_id: gewicht} — gelernte Term-Gewichte für die Hybrid-Suche
    beschreibung_sparse: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    foerderarten: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    themenfelder: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    zielgruppen: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    region: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    betrag_min: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    betrag_max: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    # A-05: Eigenanteil/Kofinanzierung. null = unbekannt (Normalfall — nur ~3 % der Texte tragen ein Signal),
    # True = Eigenanteil verlangt, False = ausdrücklich ohne. eigenanteil_text = Roh-Beleg (Nachvollziehbarkeit),
    # eigenanteil_quote_prozent nur wenn explizit genannt. Bewusst NICHT im konfidenz_score (Abwesenheit ist legitim).
    eigenanteil_erforderlich: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    eigenanteil_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    eigenanteil_quote_prozent: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    frist: Mapped[date | None] = mapped_column(Date, nullable=True)
    antragsstatus: Mapped[str] = mapped_column(String(20), nullable=False, server_default="offen")
    begleitdokumente: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    quellen_url: Mapped[str | None] = mapped_column(Text, nullable=True, unique=True)
    url_aktiv: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    # E-03/AP-27: kuratierte Direkteingabe durch Beraterinnen. manuell_gepflegt dient
    # doppelt — Herkunfts-Marker UND Crawler-Schutzflag: db_writer überschreibt ein
    # manuell gepflegtes Programm bei URL-Kollision NICHT (analog zur ki_ursprung-Invariante).
    # zuletzt_geprueft ersetzt den fehlenden Crawler-Update-Mechanismus (Basis für spätere
    # Qualitätsdrift-Alerts). ki_herkunft trägt — wie bei organisations/suchprofile — die
    # Feld-Herkunft für persistente KiBadges (AP-13-Muster, merge_ki_herkunft-Invariante).
    manuell_gepflegt: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    zuletzt_geprueft: Mapped[date | None] = mapped_column(Date, nullable=True)
    # D-21: Verweis auf den kuratierten Datensatz, der dieses Programm vertritt. Gesetzt auf
    # dem SAB-Sensor (Crawler läuft weiter, liefert nur noch die Änderungserkennung) und auf
    # bestätigten Dubletten anderer Quellen. Ist er gesetzt, fällt der Datensatz aus Matching
    # und KI-Pipeline, bleibt aber erhalten. Bewusst eine eigene Spalte statt url_aktiv oder
    # vorfilter_relevant: die beiden setzt der db_writer bei jedem Lauf zurück.
    ersetzt_durch: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("foerderprogramme.id", ondelete="SET NULL"), nullable=True
    )
    ki_herkunft: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # D-19/Stufe 2c: Text der Originalseite des Fördergebers (`quellen_url`), gesäubert. Bewusst
    # eine eigene Spalte neben `beschreibung`: Der Quelltext des Aggregators bleibt unverändert
    # und der Schritt ist jederzeit rückrollbar. `seitentext_status` hält fest, warum nichts kam
    # (zu_kurz, http_fehler, robots, pdf …), damit ein Fehlschlag nicht jede Woche erneut zieht.
    seitentext: Mapped[str | None] = mapped_column(Text, nullable=True)
    seitentext_geholt_am: Mapped[date | None] = mapped_column(Date, nullable=True)
    seitentext_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    vorfilter_relevant: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    konfidenz_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    inhalts_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    letzter_crawl: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("konfidenz_score >= 0.0 AND konfidenz_score <= 1.0", name="ck_konfidenz_score"),
        # Ein Datensatz darf sich nicht selbst ersetzen — er wäre sonst dauerhaft unsichtbar.
        CheckConstraint("ersetzt_durch IS NULL OR ersetzt_durch <> id", name="ck_ersetzt_durch_nicht_selbst"),
        # Kein Vektor-Index (2026-11-18, E-21): Matching und Dublettenprüfung rechnen exakt in Python,
        # ein IVFFlat-Index fände bei Standard-probes nur rund 35 % der Treffer.
    )


class Suchprofil(Base):
    __tablename__ = "suchprofile"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    anfrage_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("anfragen.id"), nullable=True)
    organisations_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.id"), nullable=True)
    # B-09: Antragsteller-Achse — authoritative Quelle für den Matching-Hartfilter (Stufe 1).
    antragsteller_typ: Mapped[str] = mapped_column(String(20), nullable=False, server_default="organisation")
    # #13: frei wählbarer Titel; NULL → Anzeige fällt auf die Themenfelder zurück.
    titel: Mapped[str | None] = mapped_column(Text, nullable=True)
    themenfelder: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    foerderarten: Mapped[list[str] | None] = mapped_column(ARRAY(Text), nullable=True)
    region: Mapped[str | None] = mapped_column(Text, nullable=True)
    betrag_min: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    betrag_max: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    projektphase: Mapped[str | None] = mapped_column(Text, nullable=True)
    freitext_beschreibung: Mapped[str | None] = mapped_column(Text, nullable=True)
    freitext_embedding: Mapped[list[float] | None] = mapped_column(Vector(1024), nullable=True)
    # BGE-M3 sparse des Freitexts — Gegenstück zu foerderprogramme.beschreibung_sparse
    freitext_sparse: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    alert_aktiv: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    ki_konfidenz: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ki_herkunft: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class Merkliste(Base):
    __tablename__ = "merkliste"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    anfrage_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("anfragen.id"), nullable=False)
    foerderprogramm_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("foerderprogramme.id"), nullable=False)
    notiz: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("anfrage_id", "foerderprogramm_id", name="uq_merkliste_anfrage_programm"),
    )


class MatchingFeedback(Base):
    """Explizites Relevanz-Feedback der Beraterin je Matching-Treffer (Lernschleife, Phase 1).

    Im Gegensatz zum impliziten Signal Merkliste (View v_programm_signale)
    ist dies das saubere, unkonfundierte Primärsignal: Beraterin urteilt direkt
    "relevant" / "nicht_relevant". Die Score-Spalten sind ein Snapshot dessen, was der
    Treffer zum Bewertungszeitpunkt zeigte — so lässt sich ohne Join auswerten, ob
    z. B. ki_score tatsächlich Relevanz vorhersagt.
    """
    __tablename__ = "matching_feedback"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    suchprofil_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suchprofile.id", ondelete="CASCADE"), nullable=False
    )
    foerderprogramm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("foerderprogramme.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    bewertung: Mapped[str] = mapped_column(String(20), nullable=False)  # 'relevant' | 'nicht_relevant'
    kommentar: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Score-Snapshot zum Bewertungszeitpunkt (nullable — KI-Score fehlt ohne Reranking)
    tag_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    vektor_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    ki_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    gesamt_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        # Eine Stimme je Beraterin und Programm-Suchprofil-Paar — Upsert aktualisiert sie.
        UniqueConstraint("suchprofil_id", "foerderprogramm_id", "user_id", name="uq_feedback_sp_fp_user"),
        CheckConstraint("bewertung IN ('relevant', 'nicht_relevant')", name="ck_feedback_bewertung"),
        # Auswertungen filtern/gruppieren typischerweise je Suchprofil.
        Index("ix_matching_feedback_suchprofil", "suchprofil_id"),
    )


class KiKostenLog(Base):
    """Protokoll jedes Claude-API-Aufrufs — Token-Verbrauch und Kosten (Issue C-05).

    aufruf_typ-Werte und zugehörige FK:
      'fallback_extraktion' → foerderprogramm_id
      'reranking'           → suchprofil_id
      'vorqualifizierung'   → anfrage_id
      'eignungspruefung'    → anfrage_id
      'orga_autofill'       → organisations_id (null bei Neu-Anlage)
      'programm_autofill'   → foerderprogramm_id (null: Programm existiert bei Extraktion noch nicht)
    """
    __tablename__ = "ki_kosten_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    aufruf_typ: Mapped[str] = mapped_column(String(30), nullable=False)
    modell: Mapped[str] = mapped_column(String(50), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    kosten_usd: Mapped[float] = mapped_column(Numeric(10, 6), nullable=False)
    foerderprogramm_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("foerderprogramme.id", ondelete="SET NULL"),
        nullable=True,
    )
    suchprofil_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("suchprofile.id", ondelete="SET NULL"),
        nullable=True,
    )
    anfrage_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("anfragen.id", ondelete="SET NULL"),
        nullable=True,
    )
    organisations_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        # Expliziter Name — Bestands-DB trägt ihn aus Migration 9d7c4e2b1f38.
        ForeignKey("organisations.id", ondelete="SET NULL", name="fk_ki_kosten_log_organisations_id"),
        nullable=True,
    )


class MatchingLauf(Base):
    """Persistiertes Matching-Ergebnis — Strategie B+C aus Issue B-04.

    Jeder POST /matching-Aufruf speichert sein Ergebnis hier. Der fingerprint
    ermöglicht den Cache-Hit: identischer Hash → gecachtes Ergebnis zurückgeben,
    kein erneuter Claude-API-Aufruf (Strategie C).
    """
    __tablename__ = "matching_laeufe"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    suchprofil_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("suchprofile.id", ondelete="CASCADE"),
        nullable=False,
    )
    # SHA-256 über suchprofil.updated_at + Felder + MAX(foerderprogramme.updated_at)
    fingerprint: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Vollständige Trefferliste als JSONB — deserialisiert zu list[MatchingTreffer]
    treffer: Mapped[list] = mapped_column(JSONB, nullable=False, server_default="[]")
    anzahl_treffer: Mapped[int] = mapped_column(Integer, nullable=False)
    stufe1_count: Mapped[int] = mapped_column(Integer, nullable=False)
    stufe2_count: Mapped[int] = mapped_column(Integer, nullable=False)
    stufe3_count: Mapped[int] = mapped_column(Integer, nullable=False)
    laufzeit_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    ki_reranking_aktiv: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        # Beschleunigt GET /matching/last?suchprofil_id= (ORDER BY created_at DESC LIMIT 1)
        Index("ix_matching_laeufe_suchprofil_created", "suchprofil_id", "created_at"),
    )
