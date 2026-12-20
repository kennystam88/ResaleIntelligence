"""Target models for the free UK resale trial. Groups are research categories."""
import re

GROUPS = {
    "Power tools": ("Power Tools", (
        ("DeWalt", "DCD796"), ("DeWalt", "DCD777"), ("DeWalt", "DCF887"),
        ("DeWalt", "DCD791"), ("Makita", "DHP482"), ("Makita", "DTD152"),
        ("Makita", "DHR171"), ("Makita", "DGA504"), ("Bosch", "GSR 18V-55"),
        ("Milwaukee", "M18 BLPD2"),
    )),
    "Camera lenses": ("Cameras", (
        ("Canon", "EF 50mm f/1.8 STM"), ("Canon", "EF-S 18-55mm IS II"),
        ("Canon", "EF-S 55-250mm IS STM"), ("Canon", "EF 40mm f/2.8 STM"),
        ("Nikon", "AF-S DX 35mm f/1.8G"), ("Nikon", "AF-S 50mm f/1.8G"),
        ("Nikon", "AF-S DX 18-55mm VR II"), ("Sony", "SEL 50F18"),
        ("Sony", "SEL 16F28"), ("Panasonic", "H-H025"),
    )),
    "Coffee machines": ("Home Appliances", (
        ("DeLonghi", "EC685"), ("DeLonghi", "EC155"), ("DeLonghi", "EC230"),
        ("Sage", "BES450"), ("Sage", "BES500"), ("Nespresso", "C30"),
        ("Nespresso", "D30"), ("Nespresso", "XN100"), ("Krups", "EA8108"),
        ("Gaggia", "Classic 2015"),
    )),
    "Gaming": ("Games Consoles", (
        ("Nintendo", "Nintendo Switch Lite"), ("Sony", "PlayStation 4 Slim"),
        ("Sony", "PlayStation 4 Pro"), ("Microsoft", "Xbox One S"),
        ("Microsoft", "Xbox One X"), ("Nintendo", "Nintendo 2DS"),
        ("Nintendo", "Nintendo 3DS"), ("Sony", "PS Vita PCH-2000"),
        ("Nintendo", "New Nintendo 2DS XL"), ("Nintendo", "New Nintendo 3DS XL"),
    )),
    "Premium audio": ("Audio", (
        ("Sony", "WH-1000XM3"), ("Sony", "WH-1000XM4"), ("Sony", "WH-CH720N"),
        ("Sony", "WH-CH710N"), ("JBL", "Tune 770NC"), ("JBL", "Tune 760NC"),
        ("Sennheiser", "HD 599"), ("Sennheiser", "HD 560S"),
        ("Bose", "QuietComfort 35 II"), ("Bose", "SoundLink Mini II"),
    )),
    "Computer components": ("Computer Components", (
        ("Samsung", "980 PRO"), ("Samsung", "990 PRO"), ("Samsung", "970 EVO Plus"),
        ("Western Digital", "SN770"), ("Western Digital", "SN850X"),
        ("Crucial", "P3 Plus"), ("Crucial", "MX500"), ("Nvidia", "GTX 1660 SUPER"),
        ("AMD", "RX 580"), ("AMD", "RX 6600"),
    )),
    "Dyson appliances": ("Home Appliances", (
        ("Dyson", "V6"), ("Dyson", "V7"), ("Dyson", "V8"), ("Dyson", "V10"),
        ("Dyson", "DC40"), ("Dyson", "DC50"), ("Dyson", "DC24"),
        ("Dyson", "DC25"), ("Dyson", "DC41"), ("Dyson", "DC75"),
    )),
    "LEGO sets": ("Collectibles", (
        ("LEGO", "21034"), ("LEGO", "43274"), ("LEGO", "75300"), ("LEGO", "75301"),
        ("LEGO", "75312"), ("LEGO", "76989"), ("LEGO", "76990"), ("LEGO", "42151"),
        ("LEGO", "42161"), ("LEGO", "10312"),
    )),
    "Musical equipment": ("Musical Instruments", (
        ("Boss", "DS-1"), ("Boss", "SD-1"), ("Boss", "BD-2"), ("Boss", "CH-1"),
        ("Boss", "TU-3"), ("Ibanez", "TS9"), ("Ibanez", "TS808"),
        ("Electro-Harmonix", "Big Muff Pi"), ("TC Electronic", "Ditto Looper"),
        ("Zoom", "G1X Four"),
    )),
    "Garden equipment": ("Garden Equipment", (
        ("Bosch", "EasyGrassCut 18V-26"), ("Bosch", "EasyHedgeCut 18-45"),
        ("Bosch", "UniversalGardenTidy"), ("Makita", "DUR181"),
        ("Makita", "DUH523"), ("Makita", "DUB185"), ("Ryobi", "RLT1831"),
        ("Ryobi", "RLT1825"), ("Flymo", "EasiTrim 600"), ("Black+Decker", "GL8033"),
    )),
}

MODELS = tuple((brand, model, category, group)
               for group, (category, items) in GROUPS.items()
               for brand, model in items)


def catalogue_identity(title):
    text = title or ""
    from product_matching import title_matches_product
    for brand, model, category, _ in sorted(MODELS, key=lambda row: -len(row[1])):
        if not re.search(r"(?<!\w)" + re.escape(brand) + r"(?!\w)", text, re.I):
            continue
        pattern = re.escape(model).replace(r"\ ", r"\s+")
        if (re.search(r"(?<!\w)" + pattern + r"(?!\w)", text, re.I)
                and title_matches_product(text, brand, model)):
            return brand, model, category
    return None


def research_group(brand, model):
    normalise = lambda value: re.sub(r"[^a-z0-9]", "", str(value or "").casefold())
    for maker, target, _, group in MODELS:
        if normalise(brand) == normalise(maker) and normalise(model) in (
            normalise(target), normalise(maker + target)
        ):
            return group
    return "Other"
