"""Conservative rule-based product and condition assessment for resale listings."""
import re

CATEGORY_RULES = [
    ("Power Tools", ("drill", "impact driver", "angle grinder", "circular saw", "jigsaw", "sander", "dewalt", "makita", "milwaukee", "festool", "bosch professional")),
    ("Hand Tools", ("spanner", "socket set", "ratchet", "torque wrench", "pliers", "screwdriver set", "tool kit")),
    ("Collectibles", ("lego", "technics", "trading card", "pokemon", "action figure", "diecast", "model railway")),
    ("Games Consoles", ("playstation", "ps5", "ps4", "xbox", "nintendo switch", "steam deck")),
    ("Cameras", ("camera body", "mirrorless camera", "dslr", "canon eos", "nikon z", "sony alpha", "lens")),
    ("Audio", ("headphones", "earbuds", "speaker", "soundbar", "amplifier", "turntable", "hifi")),
    ("Computers", ("laptop", "notebook", "macbook", "chromebook", "mini pc", "desktop pc", "thinkcentre", "optiplex")),
    ("Phones and Tablets", ("iphone", "smartphone", "galaxy s", "pixel phone", "ipad", "tablet", "galaxy tab")),
    ("Computer Components", ("graphics card", "gpu", "geforce", "radeon", "processor", "cpu", "ryzen", "intel core", "ddr4", "ddr5", "ram", "ssd", "nvme", "hard drive")),
    ("Networking", ("router", "mesh wifi", "access point", "network switch", "nas drive")),
    ("Home Appliances", ("coffee machine", "espresso machine", "vacuum", "dyson", "air fryer", "stand mixer", "kitchenaid", "food processor")),
    ("Garden Equipment", ("lawn mower", "strimmer", "chainsaw", "hedge trimmer", "pressure washer", "leaf blower")),
    ("Bicycles and Fitness", ("bicycle", "mountain bike", "road bike", "turbo trainer", "treadmill", "rowing machine", "dumbbell")),
    ("Musical Instruments", ("guitar", "bass guitar", "keyboard piano", "digital piano", "drum kit", "synthesizer")),
    ("Baby and Kids", ("buggy", "pushchair", "stroller", "high chair", "car seat", "pram")),
]

BRANDS = (
    "Acer", "AMD", "Apple", "Asus", "Bosch", "Canon", "Corsair", "Crucial", "DeWalt", "Dell", "Dyson", "Festool", "Garmin", "Gigabyte", "Google", "HP", "Intel", "JBL", "KitchenAid", "Kingston", "LEGO", "Lenovo", "Logitech", "Makita", "Microsoft", "Milwaukee", "MSI", "Nikon", "Nintendo", "Nvidia", "Razer", "Samsung", "Seagate", "Sony", "Stanley", "Stihl", "Western Digital", "WD", "Xiaomi", "Yamaha",
)
MODEL_PATTERNS = (
    re.compile(r"\bGalaxy\s+S\d{2,3}(?:\s+(?:Ultra|Plus|FE))?\b", re.I),
    re.compile(r"\bPixel\s+\d{1,2}(?:\s+(?:Pro|XL|a))?\b", re.I),
    re.compile(r"\bGalaxy\s+Tab\s+S\d{1,2}(?:\s+(?:Ultra|Plus))?\b", re.I),
    re.compile(r"\b(?:WH|WF)-1000XM\d\b", re.I),
    re.compile(r"\bDyson\s+V(?:6|7|8|10|11|12|15|16)\b", re.I),
    re.compile(r"\b(?:DHP|DDF|DTD|DGA|DHS|DJR|DHR)\d{3,4}\b", re.I),
    re.compile(r"\bEOS\s+R\d{1,2}(?:\s+Mark\s+[IVX]+)?\b", re.I),
    re.compile(r"\bZ\d{1,2}(?:\s+II)?\b", re.I),
    re.compile(r"\b(?:A7|A9)[A-Z]?(?:\s+(?:III|IV|V))?\b", re.I),
    re.compile(r"\bForerunner\s+\d{3}\b", re.I),
    re.compile(r"\bFenix\s+\d(?:\s?[A-Z])?(?:\s?Pro)?\b", re.I),
    re.compile(r"\bNintendo\s+Switch(?:\s+(?:OLED|Lite))?\b", re.I),
    re.compile(r"\bXbox\s+Series\s+[XS]\b", re.I),
    re.compile(r"\bSteam\s+Deck(?:\s+OLED)?\b", re.I),
    re.compile(r"\b(?:Ryzen\s+[3579]\s*)\d{4,5}[A-Z]{0,2}\b", re.I),
    re.compile(r"\b(?:Core\s+)?i[3579][\s-]?\d{4,5}[A-Z]{0,2}\b", re.I),
    re.compile(r"\b(?:RTX|GTX)\s?\d{3,4}(?:\s?(?:TI|SUPER))?\b", re.I),
    re.compile(r"\b(?:DCD|DCH|DCF|DTD|DCS)\d{3,4}\b", re.I),
    re.compile(r"\b(?:980\s?PRO|990\s?PRO|SN\d{3,4}[A-Z]?|KC\d{4}|MX\d{3,4})\b", re.I),
    re.compile(r"\b(?:ThinkCentre|OptiPlex|EliteDesk)\s+[A-Z]?\d{3,4}[A-Z]?\b", re.I),
    re.compile(r"\biPhone\s+(?:\d{1,2}|XS|XR|X|SE)(?:\s+(?:Pro\s?Max|Pro|Plus|Mini|2020|2022))?\b", re.I),
    re.compile(r"\b(?:CMK|CMW|KF|CT)[A-Z0-9]{5,18}\b", re.I),
    re.compile(r"\bPlayStation\s?[45](?:\s+(?:Pro|Slim|Digital(?:\s+Edition)?|Disc(?:\s+Edition)?))?\b", re.I),
)
NON_STANDALONE_TERMS = (
    "empty box", "box only", "empty packaging", "replacement screen",
    "lcd screen", "oled screen", "display assembly", "screen assembly",
    "touch display", "replacement display", "charging cable", "sim pin",
    "phone case", "protective case", "screen protector", "spare part",
    "replacement part", "accessory only", "manual only",
    "screen replacement", "display replacement", "touch screen replacement",
    "magsafe case", "silicone case", "leather case", "case only",
    "phone cover", "wallet case", "replacement battery", "battery only",
    "charging adapter", "wall charger", "power adapter",
    "case for", "carry case", "tool case", "battery charger", "charger only",
    "display stand", "instructions only", "instruction booklet", "sticker sheet",
    "minifigure only", "figures only", "replacement bricks",
)


def is_standalone_resale_item(title):
    """Reject listings that are clearly parts, accessories or packaging."""
    normalized = (title or "").casefold()
    if any(term in normalized for term in NON_STANDALONE_TERMS):
        return False
    # Compatibility titles often name the complete product after the part.
    if re.search(r"^\s*(?:replacement\s+)?(?:for|fits|compatible with)\s+", normalized):
        return False
    if re.search(r"\b(?:installation|repair service|service only)\b|"
                 r"\bservice\s*[.:-]", normalized):
        return False
    if re.search(
        r"\b(?:stator|armature|rotor|gearbox|carbon brushes|side grip|"
        r"side handle|angle grinder guard|grinding guard|plastic housing|"
        r"housing set|motor assembly|motor unit|rotor assembly|"
        r"lens (?:protection |protective |uv )?filter|"
        r"(?:uv|protective|protection) (?:lens )?filter|"
        r"lens manual|instruction manual|user manual)\b", normalized
    ):
        return False
    # Listings often describe replacement screens with intervening words,
    # e.g. "OLED display touch screen replacement". Catch these without
    # rejecting complete phones that merely mention their display.
    screen_replacement = re.search(
        r"(?:replacement|replace|for parts|spares).*?(?:screen|display|digitizer|digitiser)"
        r"|(?:screen|display|digitizer|digitiser).*?(?:replacement|replace|for parts|spares)",
        normalized,
    )
    return screen_replacement is None


RISK_TERMS = {
    "for parts": "Listed for parts or repair", "spares or repair": "Listed for parts or repair",
    "untested": "Function not confirmed", "faulty": "Seller reports a fault",
    "not working": "Seller reports it does not work", "read description": "Check listing details carefully",
    "no returns": "No returns stated", "cracked": "Possible physical damage",
    "damaged": "Possible physical damage", "missing parts": "Parts may be missing",
    "incomplete": "Check completeness", "does not power": "Power-on failure reported",
    "collection only": "Collection required; resale logistics may be harder",
}


def identify_product(title, condition=""):
    text = " ".join(part for part in (title or "", condition or "") if part)
    normalized = text.casefold()
    category = next((name for name, terms in CATEGORY_RULES if any(term in normalized for term in terms)), "Other / Unclassified")
    brand = next((candidate for candidate in sorted(BRANDS, key=len, reverse=True)
                  if re.search(rf"(?<![A-Za-z0-9]){re.escape(candidate)}(?![A-Za-z0-9])", text, re.I)), None)
    model = next((re.sub(r"\s+", " ", match.group(0)).strip()
                  for pattern in MODEL_PATTERNS if (match := pattern.search(text))), None)
    from model_catalogue import catalogue_identity
    known = catalogue_identity(title)
    if known:
        brand, model, category = known
    if not brand and model:
        for prefix, maker in (("iphone ", "Apple"), ("galaxy ", "Samsung"),
                              ("playstation ", "Sony")):
            if model.casefold().startswith(prefix):
                brand = maker
                break
    confidence = 0.2 + (0.35 if category != "Other / Unclassified" else 0) + (0.2 if brand else 0) + (0.25 if model else 0)
    flags = [message for term, message in RISK_TERMS.items() if term in normalized]
    standalone = is_standalone_resale_item(title)
    primary_product = standalone and is_primary_product_sale(title, category, brand, model)
    if not standalone:
        flags.append("Listing appears to be packaging, an accessory or a replacement part")
    elif not primary_product:
        flags.append("Listing is not the primary product; it appears to be a game, component or accessory")
    return {"brand": brand, "model": model, "category": category,
            "confidence": round(min(confidence, 1.0), 2), "risk_flags": flags,
            "is_resale_item": primary_product}


def assess_condition(condition="", title=""):
    """Return a conservative condition risk; this is not image-based inspection."""
    text = f"{condition or ''} {title or ''}".casefold()
    flags = [message for term, message in RISK_TERMS.items() if term in text]
    severe = any(term in text for term in ("for parts", "spares or repair", "faulty", "not working", "untested", "cracked", "damaged"))
    level = "High" if severe else ("Medium" if flags else "Low")
    return {"risk_level": level, "risk_flags": list(dict.fromkeys(flags)),
            "condition_assessment": "Seller-described condition only; physical testing is still required."}



def is_primary_product_sale(title, category, brand=None, model=None):
    """Reject category-level accessories that merely mention the target model.

    Deliberately conservative: false negatives are preferable to valuing an
    accessory as the complete product.
    """
    text = (title or "").casefold()
    category_key = (category or "").casefold()
    if not is_standalone_resale_item(title):
        return False
    if category_key == "collectibles" and re.search(
        r"\b(?:minifig(?:ure)?s?|figures?|parts?|pieces?)\s+only\b"
        r"|\bonly\s+(?:minifig(?:ure)?s?|figures?|parts?)\b", text
    ):
        return False

    if category_key == "games consoles":
        accessory_terms = (
            "controller", "headset", "gaming headset", "charging dock",
            "headphones", "earbuds", "earphones", "pouch", "carry bag",
            "carrying bag", "protective shell", "stylus", "screen protector",
            "charging station", "console stand", "console skin", "replacement shell",
            "faceplate", "remote control", "camera for", "controller charger",
            "thumb grips", "ic chip", "chip", "motherboard", "ssd disk",
            "hdmi port", "replacement part", "spares or repair", "for parts",
        )
        if any(term in text for term in accessory_terms):
            return False
        # A game title mentioning PlayStation is not a console listing. A bundle
        # remains eligible only when the console itself is explicitly included.
        if re.search(r"\b(game|videogame)\b", text) and not re.search(r"\b(console bundle|bundle with console|console with)\b", text):
            return False
        explicit_console = bool(re.search(r"\b(console|games console|gaming system|console bundle)\b", text))
        hardware_signals = (
            "digital edition", "disc edition", "1tb", "825gb",
            "cfi-", "playstation 5 slim", "playstation 5 pro",
            "ps5 slim", "ps5 pro",
        )
        from model_catalogue import catalogue_identity
        known = catalogue_identity(title)
        return explicit_console or any(signal in text for signal in hardware_signals) or bool(
            known and known[2] == "Games Consoles")

    if category_key == "home appliances" and (brand or "").casefold() == "dyson":
        accessory_terms = (
            "brush head", "motor head", "motorhead tool", "filter kit",
            "replacement filter", "bin lid", "dust bin lid", "hose",
            "wand", "extension tube", "crevice tool", "floor tool",
            "upholstery tool", "attachment", "accessory", "spare part",
            "replacement part", "battery only",
        )
        if any(term in text for term in accessory_terms):
            return False
        # Sellers often name the vacuum in a part title to describe compatibility.
        if re.search(r"\b(?:power pack|main body|motor assembly|"
                     r"motor unit|cyclone assembly|bin assembly|charger|replacement motor)\b", text):
            return False
        if re.search(r"\b(?:battery|batteries)\b", text) and not re.search(
            r"\b(?:with|including|incl\.?|and)\s+(?:a\s+)?(?:battery|batteries)\b", text
        ):
            return False
        return bool(re.search(r"\b(vacuum|cleaner)\b", text))

    return True
