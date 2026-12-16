"""Reference data: a tiny stand-in for a product master and the MedDRA dictionary.

All product names are fictional. In production these come from master data
(product dictionary) and the licensed MedDRA terminology, loaded as Gold dimensions.
"""
import re

PRODUCTS = {
    "Cardiolix": {"generic": "velaprazine", "area": "Cardiovascular"},
    "Oncovira": {"generic": "trastelimab", "area": "Oncology"},
    "Hemavance": {"generic": "rexolutide", "area": "Hematology"},
    "Immunora": {"generic": "selumacept", "area": "Immunology"},
    "Neurexa": {"generic": "dexanoprine", "area": "Neuroscience"},
}

# (pattern for the reporter's own words, standardised preferred term, tier)
# tier 1 = diagnosis, tier 2 = symptom. The primary event is the earliest
# tier-1 mention; if there is none, the earliest tier-2 mention.
EVENT_TERMS = [
    (r"gastro-?intestinal (?:bleed(?:ing)?|haemorrhage|hemorrhage)|gi bleed(?:ing)?|black (?:tarry )?stools?|mela?ena|blood in (?:the )?stools?",
     "Gastrointestinal haemorrhage", 1),
    (r"(?:community[\s-]acquired )?pneumonia|chest infection", "Pneumonia", 1),
    (r"(?:immune[\s-]mediated )?colitis", "Colitis", 1),
    (r"pneumonitis", "Pneumonitis", 1),
    (r"(?:severe |febrile )?neutropenia|low neutrophils?(?: count)?", "Neutropenia", 1),
    (r"thrombocytopenia|low platelets?(?: count)?", "Thrombocytopenia", 1),
    (r"(?:elevated|raised|increased) (?:liver enzymes|alt|ast|transaminases)|hepatitis",
     "Hepatic enzyme increased", 1),
    (r"seizures?|convulsions?", "Seizure", 1),
    (r"anaphyla(?:xis|ctic reaction)", "Anaphylactic reaction", 1),
    (r"injection site (?:reaction|redness|swelling|pain)", "Injection site reaction", 1),
    (r"(?:severe |watery )?diarrh(?:o)?ea", "Diarrhoea", 2),
    (r"(?:itchy |skin |maculopapular )?rash", "Rash", 2),
    (r"dizz(?:y|iness)", "Dizziness", 2),
    (r"insomnia|trouble sleeping|unable to sleep|difficulty sleeping", "Insomnia", 2),
    (r"nausea|nauseous", "Nausea", 2),
    (r"vomiting", "Vomiting", 2),
    (r"headaches?", "Headache", 2),
    (r"fatigue|tiredness", "Fatigue", 2),
    (r"fever|pyrexia", "Pyrexia", 2),
    (r"breathless(?:ness)?|shortness of breath|dyspno?ea", "Dyspnoea", 2),
    (r"abdominal (?:pain|cramps?)", "Abdominal pain", 2),
    (r"nose ?bleeds?|epistaxis", "Epistaxis", 2),
    (r"bruis(?:ing|es)", "Contusion", 2),
]

COUNTRY_ALIASES = {
    "india": "India",
    "united states": "United States",
    "usa": "United States",
    "united kingdom": "United Kingdom",
    "uk": "United Kingdom",
    "germany": "Germany",
    "france": "France",
    "japan": "Japan",
    "canada": "Canada",
    "australia": "Australia",
    "spain": "Spain",
    "italy": "Italy",
    "brazil": "Brazil",
    "singapore": "Singapore",
}

CITY_TO_COUNTRY = {
    "hyderabad": "India", "mumbai": "India", "pune": "India", "bengaluru": "India",
    "bangalore": "India", "chennai": "India", "delhi": "India", "kolkata": "India",
    "munich": "Germany", "berlin": "Germany", "london": "United Kingdom",
    "boston": "United States", "new york": "United States", "tokyo": "Japan",
}

SERIOUSNESS_CRITERIA = (
    "Death",
    "Life-threatening",
    "Hospitalization",
    "Disability",
    "Congenital anomaly",
    "Medically important",
)

OUTCOMES = (
    "Recovered",
    "Recovering",
    "Not recovered",
    "Recovered with sequelae",
    "Fatal",
    "Unknown",
)

REPORTER_TYPES = ("Physician", "Pharmacist", "Nurse", "Consumer", "Other")


def find_product(text: str | None) -> tuple[str | None, str | None, int]:
    """Return (canonical product, generic name, position) of the earliest product mention."""
    if not text:
        return None, None, -1
    best = (None, None, -1)
    for name, info in PRODUCTS.items():
        m = re.search(rf"\b(?:{re.escape(name)}|{re.escape(info['generic'])})\b", text, re.I)
        if m and (best[2] == -1 or m.start() < best[2]):
            best = (name, info["generic"], m.start())
    return best


def standardise_event(text: str | None) -> tuple[str | None, str | None]:
    """Map free text to (verbatim words, preferred term) using the event dictionary."""
    if not text:
        return None, None
    for pattern, pt, _tier in EVENT_TERMS:
        m = re.search(pattern, text, re.I)
        if m:
            return m.group(0), pt
    return None, None


def normalise_country(value: str | None) -> str | None:
    if not value:
        return None
    key = value.strip().strip(".").lower()
    known = COUNTRY_ALIASES.get(key) or CITY_TO_COUNTRY.get(key)
    if not known and "," in key:  # "Hyderabad, India": the most specific known part wins
        parts = [part.strip() for part in key.split(",")]
        known = next((COUNTRY_ALIASES.get(x) or CITY_TO_COUNTRY.get(x)
                      for x in reversed(parts) if COUNTRY_ALIASES.get(x) or CITY_TO_COUNTRY.get(x)), None)
    return known or value.strip().title()
