"""Parser für REWE-eBons (PDF aus der REWE-App bzw. per Mail).

Bewusst ohne Home-Assistant-Importe, damit er sich auch eigenständig testen lässt.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import hashlib
import io
import re

_PRICE = r"-?\d{1,5},\d{2}"

RE_ITEM = re.compile(
    rf"^(?P<name>.+?)\s+(?P<price>{_PRICE})\s+(?P<tax>[A-Z])(?:\s*\*+)?\s*$"
)
RE_QTY = re.compile(
    r"^(?P<amount>-?\d+(?:,\d+)?)\s*(?P<unit>Stk|kg|g|l|St)?\.?\s*x\s*"
    r"(?P<unit_price>-?\d+,\d{2})(?:\s*(?:EUR|€)\s*/\s*(?P<per>\w+))?",
    re.IGNORECASE,
)
RE_TOTAL = re.compile(rf"^SUMME\s*(?:EUR|€)?\s*(?P<total>{_PRICE})", re.IGNORECASE)
RE_PAYMENT = re.compile(r"^Geg\.\s*(?P<method>.+?)\s+(?:EUR|€)", re.IGNORECASE)
RE_DATE_BON = re.compile(
    r"(?P<d>\d{2})\.(?P<m>\d{2})\.(?P<y>\d{4})\s+(?P<H>\d{1,2}):(?P<M>\d{2})(?::\d{2})?"
    r"\s+Bon-Nr\.?\s*:?\s*(?P<bon>\d+)",
    re.IGNORECASE,
)
RE_DATE = re.compile(r"Datum\s*:?\s*(?P<d>\d{2})\.(?P<m>\d{2})\.(?P<y>\d{4})", re.IGNORECASE)
RE_TIME = re.compile(r"Uhrzeit\s*:?\s*(?P<H>\d{1,2}):(?P<M>\d{2})", re.IGNORECASE)
RE_BON = re.compile(r"Bon-Nr\.?\s*:?\s*(?P<bon>\d+)", re.IGNORECASE)
RE_MARKET = re.compile(
    r"Markt\s*:?\s*(?P<markt>\d+)(?:\s+Kasse\s*:?\s*(?P<kasse>\d+))?", re.IGNORECASE
)
RE_PLZ = re.compile(r"\b\d{5}\b")

# Negative Positionen mit diesen Wörtern gelten als Rabatt auf den Artikel davor
DISCOUNT_WORDS = (
    "RABATT",
    "BONUS",
    "COUPON",
    "AKTION",
    "NACHLASS",
    "PREISVORTEIL",
    "ERMAESSIGUNG",
    "ERMÄSSIGUNG",
    "ERSPARNIS",
    "GUTSCHEIN",
    "%",
)
DEPOSIT_WORDS = ("PFAND", "LEERGUT", "EINWEG", "MEHRWEG")


class EbonParseError(ValueError):
    """Bon konnte nicht gelesen werden."""


@dataclass
class Item:
    """Eine Position auf dem Bon."""

    name: str
    price: float
    tax: str = ""
    amount: float | None = None
    unit: str | None = None
    unit_price: float | None = None
    kind: str = "artikel"  # artikel | rabatt | pfand


@dataclass
class Receipt:
    """Ein geparster Bon."""

    id: str
    timestamp: str  # ISO 8601, lokale Zeit ohne Zeitzone
    total: float
    items: list[Item] = field(default_factory=list)
    market: str | None = None
    register: str | None = None
    bon_nr: str | None = None
    address: str | None = None
    store_name: str | None = None
    payment: str | None = None
    person: str | None = None
    source: str | None = None

    def as_dict(self) -> dict:
        """Als speicherbares dict."""
        return asdict(self)


def _num(value: str) -> float:
    return float(value.replace(".", "").replace(",", "."))


def pdf_to_text(data: bytes) -> str:
    """Text aus der PDF holen (pypdf, Layout-Modus wenn verfügbar)."""
    from pypdf import PdfReader  # Import hier, damit der Parser ohne pypdf testbar bleibt

    reader = PdfReader(io.BytesIO(data))
    pages: list[str] = []
    for page in reader.pages:
        try:
            text = page.extract_text(extraction_mode="layout")
        except TypeError:  # ältere pypdf-Versionen
            text = page.extract_text()
        pages.append(text or "")
    return "\n".join(pages)


def _clean_lines(text: str) -> list[str]:
    lines = []
    for raw in text.replace("\r", "").split("\n"):
        line = re.sub(r"[ \t ]+", " ", raw).strip()
        if line:
            lines.append(line)
    return lines


def _is_discount(name: str) -> bool:
    upper = name.upper()
    return any(word in upper for word in DISCOUNT_WORDS)


def _is_deposit(name: str) -> bool:
    upper = name.upper()
    return any(word in upper for word in DEPOSIT_WORDS)


def parse_text(text: str, fallback_time: datetime | None = None) -> Receipt:
    """Bon-Text in ein Receipt umwandeln."""
    lines = _clean_lines(text)
    if not lines:
        raise EbonParseError("Leerer Bon")

    # Artikelbereich: nach der Kopfzeile "EUR" bis zur Zeile "SUMME"
    start = 0
    for idx, line in enumerate(lines):
        if line.upper() in ("EUR", "€"):
            start = idx + 1
            break

    items: list[Item] = []
    total: float | None = None
    end = len(lines)
    for idx in range(start, len(lines)):
        line = lines[idx]
        if match := RE_TOTAL.match(line):
            total = _num(match["total"])
            end = idx
            break
        if match := RE_ITEM.match(line):
            name = match["name"].strip()
            price = _num(match["price"])
            if _is_deposit(name):
                kind = "pfand"
            elif price < 0 and (_is_discount(name) or items):
                kind = "rabatt"
            else:
                kind = "artikel"
            items.append(Item(name=name, price=price, tax=match["tax"], kind=kind))
            continue
        if items and (match := RE_QTY.match(line)):
            last = items[-1]
            last.amount = _num(match["amount"])
            last.unit = (match["unit"] or "Stk").lower().replace("stk", "Stk")
            last.unit_price = _num(match["unit_price"])
            continue

    if total is None:
        raise EbonParseError("Keine SUMME gefunden, vermutlich kein REWE-eBon")

    footer = "\n".join(lines[end:])
    header = lines[:start] if start else lines[:8]

    timestamp: datetime | None = None
    bon_nr: str | None = None
    if match := RE_DATE_BON.search(footer):
        timestamp = datetime(
            int(match["y"]), int(match["m"]), int(match["d"]), int(match["H"]), int(match["M"])
        )
        bon_nr = match["bon"]
    else:
        date_m = RE_DATE.search(footer)
        time_m = RE_TIME.search(footer)
        if date_m:
            timestamp = datetime(
                int(date_m["y"]),
                int(date_m["m"]),
                int(date_m["d"]),
                int(time_m["H"]) if time_m else 12,
                int(time_m["M"]) if time_m else 0,
            )
        if bon_m := RE_BON.search(footer):
            bon_nr = bon_m["bon"]
    if timestamp is None:
        if fallback_time is None:
            raise EbonParseError("Kein Datum auf dem Bon gefunden")
        timestamp = fallback_time.replace(tzinfo=None, second=0, microsecond=0)

    market = register = None
    if match := RE_MARKET.search(footer):
        market, register = match["markt"], match["kasse"]

    address = None
    for idx, line in enumerate(header):
        if RE_PLZ.search(line):
            street = header[idx - 1] if idx > 0 and not RE_PLZ.search(header[idx - 1]) else ""
            address = f"{street}, {line}" if street and idx > 1 else line
            break
    store_name = header[0] if header and not RE_PLZ.search(header[0]) else None

    payment = None
    for line in lines[end:]:
        if match := RE_PAYMENT.match(line):
            payment = match["method"].strip()
            break

    if bon_nr:
        receipt_id = f"{market or 'x'}-{register or 'x'}-{bon_nr}-{timestamp:%Y%m%d%H%M}"
    else:
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
        receipt_id = f"hash-{digest}"

    return Receipt(
        id=receipt_id,
        timestamp=timestamp.isoformat(),
        total=round(total, 2),
        items=items,
        market=market,
        register=register,
        bon_nr=bon_nr,
        address=address,
        store_name=store_name,
        payment=payment,
    )


def parse_pdf(data: bytes, fallback_time: datetime | None = None) -> Receipt:
    """PDF-Bytes parsen."""
    return parse_text(pdf_to_text(data), fallback_time)
