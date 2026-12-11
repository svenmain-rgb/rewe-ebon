"""Kategorisierung von REWE-Artikeln über Stichwörter.

Bon-Texte sind kurz und in Großbuchstaben (z. B. "JA! H-MILCH 3,5%", "BIO BANANE").
Ein Stichwort trifft, wenn ein Wort damit beginnt, oder (ab 4 Zeichen) wenn es irgendwo
in einem Wort steckt. Bei mehreren Treffern gewinnt das erste Wort mit Treffer ("REIS LANGKORN" ist Reis),
innerhalb eines Wortes der Treffer, der am weitesten hinten endet: Bei deutschen
Komposita steht das Grundwort hinten ("ERDBEERJOGHURT" ist ein Joghurt).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import unicodedata

from .const import CATEGORY_DEPOSIT, CATEGORY_DISCOUNT, CATEGORY_OTHER

DEFAULT_RULES: dict[str, list[str]] = {
    "Obst & Gemüse": [
        "APFEL", "AEPFEL", "ÄPFEL", "BANANE", "BIRNE", "ORANGE", "MANDARINE", "CLEMENTINE",
        "ZITRONE", "LIMETTE", "TRAUBE", "ERDBEER", "HEIDELBEER", "HIMBEER", "BEERE", "KIWI",
        "MANGO", "ANANAS", "MELONE", "AVOCADO", "PFIRSICH", "NEKTARINE", "PFLAUME", "GRANATAPF",
        "TOMATE", "GURKE", "PAPRIKA", "ZUCCHINI", "AUBERGINE", "KAROTTE", "MOEHRE", "MÖHRE",
        "KARTOFFEL", "SPEISEKART", "ZWIEBEL", "KNOBLAUCH", "SALAT", "RUCOLA", "SPINAT",
        "BROKKOLI", "BROCCOLI", "BLUMENKOHL", "KOHL", "LAUCH", "PORREE", "SELLERIE", "PILZ",
        "CHAMPIGNON", "SPARGEL", "RADIESCHEN", "INGWER", "KUERBIS", "KÜRBIS", "SUESSKART",
        "SÜSSKART", "FENCHEL", "ROTE BETE", "PETERSILIE", "BASILIKUM", "SCHNITTLAUCH",
        "KRAEUTER", "KRÄUTER", "MAIS", "ERBSEN", "BOHNEN", "OBST", "GEMUESE", "GEMÜSE",
    ],
    "Brot & Backwaren": [
        "BROT", "BROETCHEN", "BRÖTCHEN", "BAGUETTE", "TOAST", "BREZEL", "LAUGEN", "CROISSANT",
        "KUCHEN", "BRETZEL", "CIABATTA", "WRAP", "TORTILLA", "SEMMEL", "KNAECKE", "KNÄCKE",
        "ZWIEBACK", "BERLINER", "MUFFIN", "DONUT",
    ],
    "Milchprodukte & Eier": [
        "MILCH", "H-MILCH", "JOGHURT", "JOGH", "JOG.", "JOG ", "QUARK", "SKYR", "SAHNE", "SCHMAND", "BUTTER",
        "KAESE", "KÄSE", "GOUDA", "EMMENTALER", "MOZZARELLA", "FETA", "PARMESAN", "CAMEMBERT",
        "BRIE", "FRISCHKAESE", "FRISCHKÄSE", "HALLOUMI", "BURRATA", "KEFIR", "BUTTERMILCH",
        "PUDDING", "EIER", "CREME FR", "MASCARPONE", "RICOTTA", "MARGARINE", "HAFERDRINK",
        "OATLY", "SOJADRINK", "MANDELDRINK", "PHILADELPHIA", "BUKO", "ALMETTE",
    ],
    "Fleisch, Wurst & Fisch": [
        "FLEISCH", "HACK", "HAEHNCHEN", "HÄHNCHEN", "HUHN", "PUTE", "RIND", "SCHWEIN",
        "SCHNITZEL", "STEAK", "FILET", "BRATWURST", "WURST", "WUERSTCHEN", "WÜRSTCHEN",
        "WIENER", "SALAMI", "SCHINKEN", "SPECK", "BACON", "LEBERWURST", "AUFSCHNITT",
        "MORTADELLA", "CHORIZO", "GYROS", "BURGER", "FRIKADELLE", "LACHS", "THUNFISCH",
        "FISCH", "GARNELE", "FORELLE", "HERING", "KASSLER", "LEBERKAESE", "LEBERKÄSE",
        "MINUTENSTEAK", "GESCHNETZELTES",
    ],
    "Tiefkühl": [
        "TK ", "TK-", "TIEFKUEHL", "TIEFKÜHL", "PIZZA", "POMMES", "EISCREME", "EIS ",
        "MAGNUM", "LANGNESE", "BEN&JERRY", "FISCHSTAEBCHEN", "FISCHSTÄBCHEN", "WEDGES",
    ],
    "Vorrat & Konserven": [
        "NUDEL", "SPAGHETTI", "PENNE", "FUSILLI", "PASTA", "LASAGNE", "TORTELLINI", "GNOCCHI",
        "REIS", "MEHL", "ZUCKER", "SALZ", "PFEFFER", "GEWUERZ", "GEWÜRZ", "OEL", "ÖL",
        "OLIVENOEL", "ESSIG", "SENF", "KETCHUP", "MAYO", "SOSSE", "SOßE", "SAUCE", "PESTO",
        "BRUEHE", "BRÜHE", "FOND", "KONSERVE", "DOSE", "PASSATA", "TOMATENMARK", "MUESLI",
        "MÜSLI", "HAFERFLOCKEN", "CORNFLAKES", "FLAKES", "MARMELADE", "KONFITUERE",
        "KONFITÜRE", "HONIG", "NUTELLA", "AUFSTRICH", "LINSEN", "KICHERERBS", "COUSCOUS",
        "BULGUR", "QUINOA", "SCHAELTOMATE", "KIDNEYBOHNEN", "AIOLI", "ALLIOLI", "DIP ", "HUMMUS", "BACKPULVER", "HEFE", "VANILLE", "TOFU", "SUPPE", "MAGGI", "KNORR",
        "NUESSE", "NÜSSE", "MANDELN", "ERDNUSS", "CASHEW", "WALNUSS",
    ],
    "Süßes & Snacks": [
        "SCHOKO", "SCHOKOLADE", "RITTER", "MILKA", "LINDT", "KINDER", "HARIBO", "GUMMI",
        "BONBON", "KEKS", "KEKSE", "COOKIE", "WAFFEL", "RIEGEL", "CHIPS", "FLIPS", "SNACK",
        "SALZSTANGEN", "BREZELN", "POPCORN", "PRALINE", "TWIX", "MARS", "SNICKERS", "LAKRITZ",
        "KAUGUMMI", "CRACKER", "LINDOR", "FERRERO", "RAFFAELLO", "TOBLERONE", "ERDNUSSFLIPS", "LEIBNIZ", "OREO",
    ],
    "Getränke": [
        "WASSER", "MINERAL", "SPRUDEL", "MEDIUM", "SAFT", "NEKTAR", "SCHORLE", "LIMO",
        "COLA", "FANTA", "SPRITE", "MEZZO", "FRITZ", "EISTEE", "ICE TEA", "ENERGY", "RED BULL",
        "MATE", "KAFFEE", "ESPRESSO", "CAPSULE", "KAPSEL", "TEE", "KRAEUTERTEE",
        "FRUECHTETEE", "GRUENTEE", "PFEFFERMINZTEE", "KAKAO", "SMOOTHIE",
        "GETRAENK", "GETRÄNK", "TONIC", "GINGER ALE",
    ],
    "Alkohol": [
        "BIER", "PILS", "HELLES", "WEIZEN", "RADLER", "WEIN", "RIESLING", "MERLOT",
        "GRAUBURGUNDER", "PRIMITIVO", "ROSE", "ROSÉ", "SEKT", "PROSECCO", "CHAMPAGNER",
        "APEROL", "GIN", "VODKA", "WODKA", "RUM", "WHISKY", "WHISKEY", "LIKOER", "LIKÖR",
        "JAEGERMEISTER", "JÄGERMEISTER", "KORN", "SPIRITUOSE", "BECKS", "KROMBACHER",
        "AUGUSTINER", "PAULANER", "ERDINGER",
    ],
    "Drogerie & Haushalt": [
        "SHAMPOO", "DUSCH", "SEIFE", "ZAHNPASTA", "ZAHNCREME", "ZAHNB", "DEO", "CREME",
        "LOTION", "RASIER", "TAMPON", "BINDE", "WATTE", "PFLASTER", "TASCHENT", "TEMPO",
        "TOILETTENP", "KLOPAPIER", "KUECHENR", "KÜCHENR", "SPUELMITTEL", "SPÜLMITTEL",
        "SPUELMASCH", "SPÜLMASCH", "TABS", "WASCHMITTEL", "WEICHSPUELER", "WEICHSPÜLER",
        "REINIGER", "PUTZ", "SCHWAMM", "MUELLBEUTEL", "MUELLBTL", "MUELLSACK", "MÜLLBEUTEL", "ALUFOLIE", "FRISCHHALTE",
        "BACKPAPIER", "BATTERIE", "KERZE", "SERVIETTE", "WINDEL", "FEUCHTT", "SONNENCREME",
        "TRAGETASCHE", "TUETE", "TÜTE",
    ],
    "Blumen & Pflanzen": [
        "TOPFPFL", "PFLANZE", "BLUME", "STRAUSS", "TULPE", "ORCHIDEE", "KRAEUTERTOPF",
        "BLUMENERDE", "ERDE ",
    ],
    "Tierbedarf": [
        "KATZE", "HUNDE", "WHISKAS", "FELIX", "SHEBA", "PEDIGREE", "KATZENSTREU", "TIERNAHR",
    ],
}

# Reihenfolge für Anzeige; Pfand, Rabatte und Sonstiges kommen immer hinten dazu
ALL_DEFAULT_CATEGORIES = [*DEFAULT_RULES, CATEGORY_DEPOSIT, CATEGORY_DISCOUNT, CATEGORY_OTHER]


def normalize(text: str) -> str:
    """Großschreibung, Umlaute vereinheitlichen."""
    text = text.upper()
    for src, dst in (("Ä", "AE"), ("Ö", "OE"), ("Ü", "UE"), ("ß", "SS")):
        text = text.replace(src, dst)
    text = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def slugify(text: str) -> str:
    """Für Entity- und Statistik-IDs."""
    return re.sub(r"[^a-z0-9]+", "_", normalize(text).lower()).strip("_")


_WORD = re.compile(r"[A-Z0-9]+")


@dataclass
class Categorizer:
    """Ordnet Artikelnamen Kategorien zu."""

    rules: dict[str, list[str]] = field(default_factory=lambda: dict(DEFAULT_RULES))
    user_rules: dict[str, list[str]] = field(default_factory=dict)
    products: dict[str, str] = field(default_factory=dict)  # exakter Name -> Kategorie

    def __post_init__(self) -> None:
        self._compiled = self._compile(self.rules)
        self._compiled_user = self._compile(self.user_rules)
        self._products = {normalize(k).strip(): v for k, v in self.products.items()}

    @staticmethod
    def _compile(rules: dict[str, list[str]]) -> list[tuple[str, str]]:
        out = []
        for category, words in rules.items():
            for word in words:
                key = normalize(str(word))
                if key.strip():
                    out.append((key, category))
        return out

    @property
    def categories(self) -> list[str]:
        """Alle bekannten Kategorien in Anzeigereihenfolge."""
        cats = list(dict.fromkeys([*self.rules, *self.user_rules, *self.products.values()]))
        for fixed in (CATEGORY_DEPOSIT, CATEGORY_DISCOUNT, CATEGORY_OTHER):
            if fixed in cats:
                cats.remove(fixed)
            cats.append(fixed)
        return cats

    @staticmethod
    def _best(name: str, compiled: list[tuple[str, str]]) -> str | None:
        """Bester Treffer: frühestes Wort gewinnt, darin der am weitesten hinten endende."""
        words = [(m.start(), m.group()) for m in _WORD.finditer(name)]

        def word_index(pos: int) -> int:
            idx = 0
            for i, (start, _word) in enumerate(words):
                if start <= pos:
                    idx = i
            return idx

        best: tuple[int, int, int, str] | None = None
        for key, category in compiled:
            hits: list[tuple[int, int]] = []  # (Wortindex, Endposition)
            if not key.isalnum():
                # Stichwort mit Leer-/Sonderzeichen ("TK ", "ROTE BETE"): Teilsuche ab Wortanfang
                core = key.strip()
                pattern = r"(?<![A-Z0-9])" + re.escape(core)
                if key.endswith(" "):
                    pattern += r"(?![A-Z0-9])"
                hits.extend((word_index(m.start()), m.end()) for m in re.finditer(pattern, name))
            else:
                for idx, (start, word) in enumerate(words):
                    if word.startswith(key):
                        hits.append((idx, start + len(key)))
                    elif len(key) >= 4 and key in word:
                        hits.append((idx, start + word.rindex(key) + len(key)))
            for idx, end in hits:
                cand = (-idx, end, len(key), category)
                if best is None or cand[:3] > best[:3]:
                    best = cand
        return best[3] if best else None

    def categorize(self, name: str) -> str | None:
        """Kategorie für einen Artikelnamen, None wenn nichts passt."""
        norm = normalize(name).strip()
        if norm in self._products:
            return self._products[norm]
        if self._compiled_user and (cat := self._best(norm, self._compiled_user)):
            return cat
        return self._best(norm, self._compiled)

    def categorize_items(self, items: list[dict]) -> list[str]:
        """Kategorien für alle Positionen eines Bons (Rabatte erben vom Artikel davor)."""
        result: list[str] = []
        for item in items:
            kind = item.get("kind", "artikel")
            if kind == "pfand":
                result.append(CATEGORY_DEPOSIT)
            elif kind == "rabatt":
                result.append(result[-1] if result and result[-1] != CATEGORY_DEPOSIT
                              else CATEGORY_DISCOUNT)
            else:
                result.append(self.categorize(item["name"]) or CATEGORY_OTHER)
        return result


def load_categorizer(config: dict | None, manual: dict[str, str] | None = None) -> Categorizer:
    """Categorizer aus Nutzer-YAML bauen.

    Format von rewe_ebon_kategorien.yaml:

        produkte:            # exakte Artikelnamen vom Bon
          "JA! GOUDA JUNG": "Milchprodukte & Eier"
        stichwoerter:        # ergänzt bzw. überstimmt die eingebauten Regeln
          "Getränke": [CLUB-MATE, ZERO]
          "Babybedarf": [HIPP, WINDEL]   # neue Kategorie
        nur_eigene_regeln: false   # true = eingebaute Liste ignorieren
    """
    config = config or {}
    user_rules = {
        str(cat): [str(w) for w in (words or [])]
        for cat, words in (config.get("stichwoerter") or {}).items()
    }
    products = {str(k): str(v) for k, v in (config.get("produkte") or {}).items()}
    products.update(manual or {})  # Zuordnungen aus der Oberfläche haben Vorrang
    rules = {} if config.get("nur_eigene_regeln") else dict(DEFAULT_RULES)
    return Categorizer(rules=rules, user_rules=user_rules, products=products)
