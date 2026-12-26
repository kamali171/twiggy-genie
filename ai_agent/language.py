"""Broad multilingual detection, normalization, and localized templates for Twiggy Genie.

Supports native scripts, romanized Indian code-switching (Tanglish, Manglish, Hinglish,
Kanglish), and major global languages (English, French, Italian, Spanish, German, etc.)
with automatic per-turn language switching and no forced manual selection.
"""

from __future__ import annotations

import re

SUPPORTED_LANGUAGES = {
    "auto": "Auto-detect",
    "en-IN": "English",
    "ta-IN": "Tamil",
    "ta-Latn": "Tanglish (Tamil in Latin script)",
    "ml-IN": "Malayalam",
    "ml-Latn": "Manglish (Malayalam in Latin script)",
    "hi-IN": "Hindi",
    "hi-Latn": "Hinglish (Hindi in Latin script)",
    "kn-IN": "Kannada",
    "kn-Latn": "Kanglish (Kannada in Latin script)",
    "te-IN": "Telugu",
    "mr-IN": "Marathi",
    "bn-IN": "Bengali",
    "gu-IN": "Gujarati",
    "pa-IN": "Punjabi",
    "fr-FR": "French",
    "it-IT": "Italian",
    "es-ES": "Spanish",
    "de-DE": "German",
}

_TAMIL_SCRIPT = re.compile(r"[\u0B80-\u0BFF]")
_DEVANAGARI_SCRIPT = re.compile(r"[\u0900-\u097F]")
_TELUGU_SCRIPT = re.compile(r"[\u0C00-\u0C7F]")
_KANNADA_SCRIPT = re.compile(r"[\u0C80-\u0CFF]")
_MALAYALAM_SCRIPT = re.compile(r"[\u0D00-\u0D7F]")
_BENGALI_SCRIPT = re.compile(r"[\u0980-\u09FF]")
_GUJARATI_SCRIPT = re.compile(r"[\u0A80-\u0AFF]")
_GURMUKHI_SCRIPT = re.compile(r"[\u0A00-\u0A7F]")
_ARABIC_SCRIPT = re.compile(r"[\u0600-\u06FF]")
_CJK_SCRIPT = re.compile(r"[\u4E00-\u9FFF]")
_HANGUL_SCRIPT = re.compile(r"[\uAC00-\uD7AF]")
_JAPANESE_SCRIPT = re.compile(r"[\u3040-\u30FF]")

# Strong Tanglish (romanized Tamil) markers
TANGLISH_MARKERS = {
    "enakku", "enaku", "venum", "vendam", "vendaam", "kulla", "irukura", "iruku",
    "irukka", "pannu", "pannunga", "sollu", "sollunga", "kammi", "konjam",
    "innum", "kaaram", "karam", "kaara", "saapadu", "sapadu", "saapda",
    "saivam", "kadalai", "oru", "rendu", "moonu", "naalu", "anju",
    "vera", "maathu", "maathunga", "kattunga", "kaattu", "kaatu",
    "aama", "aamaam", "illai", "illa", "thevai", "nalla", "romba",
    "engitta", "enga", "kedaikum", "kidaikum", "kodunga", "kudu",
    "seri", "vanakkam", "saaptingala", "poda", "podu", "vanganum", "vaanga",
    "machi", "machan", "anna", "akka", "mazhai", "evalo", "aagum",
    "illama", "panni", "kudunga", "cartla", "saapidalam",
}

# Strong Manglish (romanized Malayalam) markers
MANGLISH_MARKERS = {
    "enikku", "eniku", "venam", "venda", "thaazhe", "thazhe", "vilayulla", "vila",
    "bhakshanam", "erivu", "rupaykku", "roopa", "roopaykku", "tharu", "tharumo",
    "undo", "randu", "moonnu", "naalu", "anchu", "cheyyanam", "cheyyu",
    "mazha", "nalla", "kittum", "kittumo", "evide", "enthu", "ethra", "aayi",
    "illaathe", "illathe", "kazhikkan", "kazhikkanam", "mathi", "adipoli",
    "kochu", "chetta", "chechi", "sheri", "athe", "vech", "venamayirunnu",
}

# Strong Kanglish (romanized Kannada) markers
KANGLISH_MARKERS = {
    "nanage", "nange", "beku", "beda", "kadime", "olage", "oota", "thindi",
    "khara", "kaara", "maadi", "kodi", "heli", "torsi", "torisi", "eshtu",
    "aagutte", "sigutte", "sigo", "ondu", "eradu", "mooru", "naalku", "aidu",
    "illa", "illada", "male", "hasivu", "aagide", "houdu", "sari", "namaskara",
    "chennagide", "bere", "bodalisi",
}

# Strong Hinglish (romanized Hindi) markers
HINGLISH_MARKERS = {
    "mujhe", "chahiye", "chaahiye", "chahie", "rupaye", "rupye", "andar",
    "khana", "khaana", "batao", "bataiye", "dikhao", "dikha", "karo", "kardo",
    "kar do", "haan", "hanji", "nahi", "nahin", "mat", "thoda", "kam", "jyada",
    "zyada", "teekha", "tikha", "mirchi", "swadisht", "shakahari", "bina",
    "moongfali", "mungfali", "aur", "kuch", "alag", "badal", "badlo", "do",
    "teen", "char", "ek", "paanch", "bhai", "yaar", "namaste", "mera", "meri",
    "kitna", "milega", "mangao", "mangwana", "hata", "hatao", "rakh",
    "sab", "sabji", "khilao", "bhookh", "bhook", "lag", "rahi", "hai", "hain",
    "barish", "baarish", "mausam",
}

# Latin-script European language markers
FRENCH_MARKERS = {
    "je", "voudrais", "veux", "j'aimerais", "bonjour", "salut", "merci", "poulet",
    "végétarien", "vegetarien", "épicé", "epice", "sans", "moins", "commander",
    "manger", "plat", "plats", "nourriture", "pluie", "faim", "chercher", "avec",
    "pour", "mon", "ma", "s'il", "plait", "plaît", "au", "du", "un", "une",
}
ITALIAN_MARKERS = {
    "vorrei", "voglio", "ciao", "grazie", "pollo", "vegetariano", "piccante",
    "senza", "sotto", "ordinare", "mangiare", "cibo", "piatto", "piatti", "pioggia",
    "fame", "cosa", "quale", "consiglia", "consigliami", "per", "favore", "il",
    "un", "una", "di", "con", "quanto",
}
SPANISH_MARKERS = {
    "quiero", "quisiera", "hola", "gracias", "pollo", "vegetariano", "picante",
    "sin", "menos", "pedir", "comer", "comida", "plato", "lluvia", "hambre",
    "por", "favor", "sugiere", "cuanto", "cuánto",
}
GERMAN_MARKERS = {
    "ich", "möchte", "moechte", "hallo", "danke", "hähnchen", "vegetarisch",
    "scharf", "ohne", "unter", "bestellen", "essen", "gericht", "regen", "hunger",
    "bitte", "mir", "was", "empfehlen",
}

# Phrase translation map (native/romanized -> canonical English search hints)
MULTILINGUAL_TERM_MAP: list[tuple[str, str]] = [
    # Tamil script
    ("எனக்கு", "i want"),
    ("சிக்கன்", "chicken"),
    ("மட்டன்", "mutton"),
    ("முட்டை", "egg"),
    ("காரமான", "spicy"),
    ("காரம்", "spicy"),
    ("கம்மி காரம்", "less spicy"),
    ("சைவம்", "veg"),
    ("சைவ", "veg"),
    ("அசைவம்", "nonveg"),
    ("ஜெயின்", "jain"),
    ("கடலை", "peanut"),
    ("வேர்க்கடலை", "peanut"),
    ("தோசை", "dosa"),
    ("மசாலா தோசை", "masala dosa"),
    ("பன்னீர்", "paneer"),
    ("பிரியாணி", "biryani"),
    ("இட்லி", "idli"),
    ("வடை", "vada"),
    ("மழை", "rain"),
    ("உணவு", "food"),
    ("வேண்டும்", "want"),
    ("வேணும்", "want"),
    ("இரண்டு", "two"),
    ("ஒன்று", "one"),
    ("மூன்று", "three"),
    ("ஆமாம்", "yes"),
    ("ஆர்டர்", "order"),
    ("ரத்து", "cancel"),
    ("கார்ட்", "cart"),
    ("காட்டு", "show"),
    ("வேறு", "different"),
    ("மாற்று", "swap"),
    ("குறைந்த", "under"),
    ("உள்ளே", "under"),
    ("எவ்வளவு", "how much"),
    # Malayalam script
    ("എനിക്ക്", "i want"),
    ("ചിക്കൻ", "chicken"),
    ("മട്ടൺ", "mutton"),
    ("മുട്ട", "egg"),
    ("ബിരിയാണി", "biryani"),
    ("ബിര്യാനി", "biryani"),
    ("ദോശ", "dosa"),
    ("മസാല ദോശ", "masala dosa"),
    ("പനീർ", "paneer"),
    ("ഇഡ്ഡലി", "idli"),
    ("വട", "vada"),
    ("എരിവുള്ള", "spicy"),
    ("എരിവ്", "spicy"),
    ("സസ്യാഹാരം", "veg"),
    ("വെജ്", "veg"),
    ("മഴ", "rain"),
    ("ഭക്ഷണം", "food"),
    ("വേണം", "want"),
    ("താഴെ", "under"),
    ("വിലയുള്ള", "price"),
    ("രൂപയ്ക്ക്", "rupees"),
    ("രൂപ", "rupees"),
    ("ഓർഡർ", "order"),
    ("കാർട്ട്", "cart"),
    ("കാണിക്കൂ", "show"),
    ("രണ്ട്", "two"),
    ("ഒന്ന്", "one"),
    ("മൂന്ന്", "three"),
    ("എത്ര", "how much"),
    # Kannada script
    ("ನನಗೆ", "i want"),
    ("ಚಿಕನ್", "chicken"),
    ("ಮಟನ್", "mutton"),
    ("ಮೊಟ್ಟೆ", "egg"),
    ("ಬಿರಿಯಾನಿ", "biryani"),
    ("ದೋಸೆ", "dosa"),
    ("ಮಸಾಲೆ ದೋಸೆ", "masala dosa"),
    ("ಪನೀರ್", "paneer"),
    ("ಇಡ್ಲಿ", "idli"),
    ("ವಡೆ", "vada"),
    ("ಖಾರ", "spicy"),
    ("ಸಸ್ಯಾಹಾರಿ", "veg"),
    ("ವೆಜ್", "veg"),
    ("ಮಳೆ", "rain"),
    ("ಊಟ", "food"),
    ("ತಿಂಡಿ", "food"),
    ("ಬೇಕು", "want"),
    ("ಕಡಿಮೆ", "under"),
    ("ಒಳಗೆ", "under"),
    ("ರೂಪಾಯಿ", "rupees"),
    ("ಆರ್ಡರ್", "order"),
    ("ಕಾರ್ಟ್", "cart"),
    ("ತೋರಿಸಿ", "show"),
    ("ಎರಡು", "two"),
    ("ಒಂದು", "one"),
    ("ಮೂರು", "three"),
    ("ಎಷ್ಟು", "how much"),
    # Hindi script
    ("मुझे", "i want"),
    ("चिकन", "chicken"),
    ("मटन", "mutton"),
    ("अंडा", "egg"),
    ("तीखा", "spicy"),
    ("कम तीखा", "less spicy"),
    ("शाकाहारी", "veg"),
    ("वेज", "veg"),
    ("जैन", "jain"),
    ("मूंगफली", "peanut"),
    ("पनीर", "paneer"),
    ("बिरयानी", "biryani"),
    ("डोसा", "dosa"),
    ("बारिश", "rain"),
    ("खाना", "food"),
    ("चाहिए", "want"),
    ("के अंदर", "under"),
    ("से कम", "under"),
    ("रुपये", "rupees"),
    ("रुपए", "rupees"),
    ("दो ", "two "),
    ("तीन", "three"),
    ("ऑर्डर", "order"),
    ("रद्द", "cancel"),
    ("कार्ट", "cart"),
    ("दिखाओ", "show"),
    ("अलग", "different"),
    ("बदलो", "swap"),
    ("हाँ", "yes"),
    ("हां", "yes"),
    ("कितना", "how much"),
    # Telugu script
    ("నాకు", "i want"),
    ("చికెన్", "chicken"),
    ("బిర్యానీ", "biryani"),
    ("దోశ", "dosa"),
    ("పనీర్", "paneer"),
    ("కారం", "spicy"),
    ("కావాలి", "want"),
    ("వెజ్", "veg"),
    # Common spelling variants across Tanglish / Manglish / Kanglish
    ("biriyani", "biryani"),
    ("briyani", "biryani"),
    ("biriyanii", "biryani"),
    ("chiken", "chicken"),
    ("doshai", "dosa"),
    ("dosai", "dosa"),
    ("dosay", "dosa"),
    ("panneer", "paneer"),
    # Tanglish
    ("oru", "1"),
    ("rendu", "2"),
    ("moonu", "3"),
    ("naalu", "4"),
    ("anju", "5"),
    ("kammi spicy", "less spicy"),
    ("spicy kammi", "less spicy"),
    ("kammi kaaram", "less spicy"),
    ("kaaram kammi", "less spicy"),
    ("kaaram ah", "spicy"),
    ("karam ah", "spicy"),
    ("kaaram", "spicy"),
    ("karam", "spicy"),
    ("saivam", "veg"),
    ("kadalai illama", "no peanut"),
    ("peanut illama", "no peanut"),
    ("peanuts illama", "no peanut"),
    ("dairy illama", "no dairy"),
    ("milk illama", "no dairy"),
    ("egg illama", "no egg"),
    ("vera edhavadhu", "something different"),
    ("vera food", "different food"),
    ("vera item", "different food"),
    ("vera suggest", "suggest different"),
    ("innum konjam", "more"),
    ("maathu", "swap"),
    ("maathunga", "swap"),
    ("add pannu", "add to cart"),
    ("add pannunga", "add to cart"),
    ("cart la podu", "add to cart"),
    ("cart la add", "add to cart"),
    ("cart kaattu", "show cart"),
    ("cart kattu", "show cart"),
    ("cart la enna", "show cart"),
    ("order pannu", "order"),
    ("order pannunga", "order"),
    ("confirm pannu", "yes confirm"),
    ("confirm pannunga", "yes confirm"),
    ("aama order", "yes confirm order"),
    ("aamaam", "yes"),
    ("preview kattu", "preview order"),
    ("preview kaattu", "preview order"),
    ("track pannu", "track order"),
    ("cancel pannu", "cancel order"),
    ("saapadu", "food"),
    ("sapadu", "food"),
    ("mazhai", "rain"),
    ("evalo aagum", "how much"),
    ("evalo", "how much"),
    ("kulla", "under"),
    # Manglish
    ("enikku", "i want"),
    ("venam", "want"),
    ("randu", "2"),
    ("moonnu", "3"),
    ("thaazhe vilayulla", "under"),
    ("thazhe vilayulla", "under"),
    ("thaazhe", "under"),
    ("thazhe", "under"),
    ("erivu", "spicy"),
    ("bhakshanam", "food"),
    ("mazha", "rain"),
    ("order chey", "order"),
    ("order cheyyu", "order"),
    ("ethra aayi", "how much"),
    ("ethra", "how much"),
    ("illaathe", "without"),
    ("illathe", "without"),
    ("rupaykku", "rupees"),
    ("roopaykku", "rupees"),
    ("roopa", "rupees"),
    # Kanglish
    ("nanage", "i want"),
    ("nange", "i want"),
    ("beku", "want"),
    ("ondu", "1"),
    ("eradu", "2"),
    ("mooru", "3"),
    ("khara", "spicy"),
    ("oota", "food"),
    ("thindi", "food"),
    ("kadime", "under"),
    ("olage", "under"),
    ("order maadi", "order"),
    ("eshtu aagutte", "how much"),
    ("eshtu", "how much"),
    ("illada", "without"),
    ("male", "rain"),
    # Hinglish
    ("ek ", "1 "),
    ("teen ", "3 "),
    ("char ", "4 "),
    ("kam teekha", "less spicy"),
    ("kam tikha", "less spicy"),
    ("teekha", "spicy"),
    ("tikha", "spicy"),
    ("shakahari", "veg"),
    ("bina moongfali", "no peanut"),
    ("bina peanut", "no peanut"),
    ("bina dairy", "no dairy"),
    ("bina egg", "no egg"),
    ("kuch alag", "something different"),
    ("alag dikhao", "something different"),
    ("badal do", "swap"),
    ("badlo", "swap"),
    ("cart mein daalo", "add to cart"),
    ("cart me daalo", "add to cart"),
    ("cart dikhao", "show cart"),
    ("order karo", "order"),
    ("order kar do", "order"),
    ("haan confirm", "yes confirm"),
    ("haan order", "yes confirm order"),
    ("rupaye ke andar", "under"),
    ("ke andar", "under"),
    ("se kam", "under"),
    ("rupaye", "rupees"),
    ("khana", "food"),
    ("mangwana", "order"),
    ("hatao", "remove"),
    ("barish", "rain"),
    ("baarish", "rain"),
    ("kitna hua", "how much"),
    ("kitna", "how much"),
    # French
    ("je voudrais", "i want"),
    ("j'aimerais", "i want"),
    ("je veux", "i want"),
    ("biryani au poulet", "chicken biryani"),
    ("poulet", "chicken"),
    ("végétarien", "veg"),
    ("vegetarien", "veg"),
    ("épicé", "spicy"),
    ("epice", "spicy"),
    ("moins de", "under"),
    ("sans", "without"),
    ("cacahuètes", "peanut"),
    ("cacahuetes", "peanut"),
    ("commander", "order"),
    ("pluie", "rain"),
    ("nourriture", "food"),
    ("combien", "how much"),
    # Italian
    ("vorrei", "i want"),
    ("voglio", "i want"),
    ("biryani di pollo", "chicken biryani"),
    ("pollo", "chicken"),
    ("vegetariano", "veg"),
    ("piccante", "spicy"),
    ("senza", "without"),
    ("arachidi", "peanut"),
    ("sotto", "under"),
    ("ordinare", "order"),
    ("pioggia", "rain"),
    ("cibo", "food"),
    ("quanto", "how much"),
    # Spanish
    ("quiero", "i want"),
    ("quisiera", "i want"),
    ("vegetariano", "veg"),
    ("picante", "spicy"),
    ("sin ", "without "),
    ("menos de", "under"),
    ("pedir", "order"),
    ("lluvia", "rain"),
    ("comida", "food"),
    # German
    ("ich möchte", "i want"),
    ("ich moechte", "i want"),
    ("hähnchen", "chicken"),
    ("vegetarisch", "veg"),
    ("scharf", "spicy"),
    ("ohne", "without"),
    ("unter", "under"),
    ("bestellen", "order"),
    ("regen", "rain"),
]


def detect_language(text: str, preferred_lang: str | None = None, history_lang: str | None = None) -> str:
    """Auto-detect user language from Unicode script, romanized Indian code-switching, and global lexicons."""
    raw = (text or "").strip()
    pref = None if (not preferred_lang or preferred_lang == "auto") else preferred_lang
    if not raw:
        return pref or history_lang or "en-IN"

    # 1. Native Unicode scripts win immediately
    if _TAMIL_SCRIPT.search(raw):
        return "ta-IN"
    if _MALAYALAM_SCRIPT.search(raw):
        return "ml-IN"
    if _KANNADA_SCRIPT.search(raw):
        return "kn-IN"
    if _TELUGU_SCRIPT.search(raw):
        return "te-IN"
    if _DEVANAGARI_SCRIPT.search(raw):
        return "hi-IN"
    if _BENGALI_SCRIPT.search(raw):
        return "bn-IN"
    if _GUJARATI_SCRIPT.search(raw):
        return "gu-IN"
    if _GURMUKHI_SCRIPT.search(raw):
        return "pa-IN"
    if _JAPANESE_SCRIPT.search(raw):
        return "ja-JP"
    if _HANGUL_SCRIPT.search(raw):
        return "ko-KR"
    if _CJK_SCRIPT.search(raw):
        return "zh-CN"
    if _ARABIC_SCRIPT.search(raw):
        return "ar-SA"

    low = raw.lower()
    words = set(re.findall(r"[a-zà-ÿ']+", low))

    def _score(markers: set[str]) -> int:
        return sum(1 for m in markers if (" " in m and m in low) or m in words)

    scores = {
        "ml-Latn": _score(MANGLISH_MARKERS),
        "kn-Latn": _score(KANGLISH_MARKERS),
        "ta-Latn": _score(TANGLISH_MARKERS),
        "hi-Latn": _score(HINGLISH_MARKERS),
        "fr-FR": _score(FRENCH_MARKERS),
        "it-IT": _score(ITALIAN_MARKERS),
        "es-ES": _score(SPANISH_MARKERS),
        "de-DE": _score(GERMAN_MARKERS),
    }
    # Require >= 2 hits for European languages to avoid colliding with English words like "un"/"di"
    # Allow >= 1 hit for strong Indic romanized markers (enikku, enakku, nanage, mujhe, venam, venum, beku, chahiye)
    best_lang, best_score = max(scores.items(), key=lambda kv: kv[1])
    if best_lang in ("fr-FR", "it-IT", "es-ES", "de-DE"):
        if best_score >= 2 or (best_score == 1 and bool(words & {"voudrais", "vorrei", "quisiera", "möchte", "bonjour", "grazie", "gracias"})):
            return best_lang
    elif best_score >= 1:
        return best_lang

    # Preserve active language for very short follow-ups ("ok", "yes", "2", "make it two")
    if len(words) <= 2 and history_lang and history_lang != "en-IN":
        return history_lang

    # Respect explicit non-English UI override if user did not write a full English sentence
    if pref and pref != "en-IN":
        english_cues = {
            "i", "want", "show", "find", "order", "suggest", "recommend", "please",
            "what", "which", "make", "change", "swap", "preview", "track", "cancel",
            "add", "view", "clear", "my", "the", "something", "different", "under",
            "below", "without", "today", "raining", "mood", "weather", "tired", "better",
        }
        if len(words & english_cues) >= 2:
            return "en-IN"
        return pref

    return "en-IN"


def normalize_to_english_hints(text: str) -> str:
    """Map native/romanized food ordering keywords to canonical English search hints."""
    out = (text or "").lower()
    # Trailing budget phrases: "300 kulla", "150-al thaazhe", "300 ke andar"
    out = re.sub(
        r"(\d{2,5})\s*(?:-al|rs|rupees|rupaye|roopa|rupaykku|₹|रुपये|रुपए|ரூபாய்|രൂപ|ರೂಪಾಯಿ)?\s*(?:kulla|thaazhe|thazhe|kadime|olage|ke\s+andar|se\s+kam|के\s+अंदर|से\s+कम|க்குள்|உள்ளே|താഴെ|ಕಡಿಮೆ|ಒಳಗೆ)",
        r"under \1",
        out,
    )

    for src, dst in sorted(MULTILINGUAL_TERM_MAP, key=lambda x: len(x[0]), reverse=True):
        if re.search(r"[\u0900-\u0DFF\u0600-\u06FF]", src):
            out = out.replace(src, f" {dst} ")
        else:
            out = re.sub(rf"\b{re.escape(src.strip())}\b", dst, out)
    return re.sub(r"\s+", " ", out).strip()


def localize_template_reply(lang: str, kind: str, **ctx) -> str:
    """Natural localized responses for core actions across supported languages."""
    city = ctx.get("city", "your city")
    dish_name = ctx.get("dish_name", "")
    dish_id = ctx.get("dish_id", "")
    qty = ctx.get("qty", 1)
    rest = ctx.get("restaurant", "")
    total = ctx.get("total", 0.0)
    count = ctx.get("count", 0)
    diet = ctx.get("diet", "")
    budget = ctx.get("budget")
    excl = ctx.get("excl", [])
    allergen_str = ", ".join(excl) if excl else ""

    if lang == "ta-Latn":
        if kind == "clarify_general":
            return f"{city}-la ungalukku nalla food suggest panna ready! Enna cuisine venum (South Indian, Biryani, Healthy), evlo spice venum, apram budget enna nu sollunga?"
        if kind == "clarify_make_two":
            return "Endha dish-a 2 qty aakkanum? Dish peru illa ID sollunga, udane cart-la update pannuren!"
        if kind == "clarify_add":
            return "Endha dish cart-la add pannanum? Dish peru illa ID (e.g. `D0001`) sollunga!"
        if kind == "added_cart":
            return (
                f"**{qty}× {dish_name}** (`{dish_id}` — **{rest}**) unga cart-la add panniyachu! "
                f"Total (GST + delivery sethu): **₹{total:.2f}** ({count} item).\n"
                "Order preview paakka *preview my order* nu sollunga!"
            )
        if kind == "swapped_cart":
            return (
                f"Unga cart-la **{ctx.get('old_name')}** eduthutu, kammi spice-oda **{dish_name}** (`{dish_id}`, spice {ctx.get('spice')}/5 — ₹{ctx.get('price'):.0f}) add panniyachu! "
                f"Pudhu cart total: **₹{total:.2f}**."
            )
        if kind == "rec_header":
            parts = [f"{city}-la ungalukku **{count} best options**"]
            if diet:
                parts.append(f"({diet})")
            if budget:
                parts.append(f"₹{budget:.0f} kulla")
            if allergen_str:
                parts.append(f"{allergen_str} illama")
            if ctx.get("different"):
                parts.append("— vera pudhu dishes")
            return " ".join(parts) + ":"
        if kind == "confirm_note":
            return "\n*Ungal confirmation illama order place panna maatten.* **Add to Cart** click pannunga illa dish ID sollunga."
        if kind == "no_results":
            return f"Sorry! {city}-la ippo indha filters-oda (diet: {diet}, budget: {budget or 'any'}) open restaurant dishes kedaikkala. Budget illa spice konjam maathi try pannunga."
        if kind == "empty_cart":
            return "Unga cart ippo empty-ah irukku! Enna food venum nu sollunga, add pannuren."
        if kind == "cart_header":
            cust = f" — Customer: **{ctx.get('customer')}**" if ctx.get("customer") else ""
            return f"🛒 **Unga Cart**{cust} ({rest}):"
        if kind == "order_placed":
            return f"Order **{ctx.get('order_id')}** (**{rest}**) confirm aagiduchu! Total: **₹{total:.2f}** | ETA: ~{ctx.get('eta')} min | Status: **{ctx.get('status')}**."
        if kind == "order_cleared":
            return "Unga cart clear panniyachu. Vera enna saapadu paakkanum?"

    if lang == "ta-IN":
        if kind == "clarify_general":
            return f"{city}-ல் உங்களுக்கு பிடித்த உணவை தேட உதவுகிறேன்! எந்த வகை உணவு, எவ்வளவு காரம், மற்றும் பட்ஜெட் என்னவென்று சொல்லுங்கள்?"
        if kind == "clarify_make_two":
            return "எந்த உணவின் எண்ணிக்கையை 2 ஆக மாற்ற வேண்டும்? உணவின் பெயர் அல்லது ID சொல்லுங்கள்!"
        if kind == "added_cart":
            return f"**{qty}× {dish_name}** (`{dish_id}` — **{rest}**) உங்கள் கார்ட்டில் சேர்க்கப்பட்டது! மொத்தம்: **₹{total:.2f}** ({count} உருப்படி)."
        if kind == "rec_header":
            btxt = f" ₹{budget:.0f}-க்குள்" if budget else ""
            return f"{city}-ல் உங்களுக்கான **{count} சிறந்த பரிந்துரைகள்** ({diet}){btxt}:"
        if kind == "confirm_note":
            return "\n*உங்கள் உறுதிப்படுத்தல் இல்லாமல் ஆர்டர் செய்ய மாட்டேன்.* **Add to Cart** கிளிக் செய்யுங்கள்."
        if kind == "order_cleared":
            return "உங்கள் கார்ட் காலியாக்கப்பட்டது. அடுத்து என்ன உணவு வேண்டும்?"

    if lang == "ml-IN":
        if kind == "clarify_general":
            return f"{city}-ൽ നിങ്ങൾക്ക് ഇഷ്ടപ്പെട്ട ഭക്ഷണം കണ്ടെത്താൻ ഞാൻ സഹായിക്കാം! ഏത് വിഭവം, എരിവ്, ബജറ്റ് എന്നിവ പറയൂ."
        if kind == "added_cart":
            return f"**{qty}× {dish_name}** (`{dish_id}` — **{rest}**) നിങ്ങളുടെ കാർട്ടിൽ ചേർത്തു! ആകെ: **₹{total:.2f}**."
        if kind == "rec_header":
            btxt = f" ₹{budget:.0f}-ൽ താഴെ" if budget else ""
            return f"{city}-ൽ നിങ്ങൾക്കായി **{count} മികച്ച വിഭവങ്ങൾ** ({diet}){btxt}:"
        if kind == "confirm_note":
            return "\n*നിങ്ങളുടെ സ്ഥിരീകരണമില്ലാതെ ഓർഡർ ചെയ്യില്ല.* **Add to Cart** ക്ലിക്ക് ചെയ്യൂ."

    if lang == "ml-Latn":
        if kind == "clarify_general":
            return f"{city}-il ningalkku nalla bhakshanam kandupidikkan sahayikkam! Enthu dish, erivu, budget aanu vendathu?"
        if kind == "added_cart":
            return f"**{qty}× {dish_name}** (`{dish_id}` — **{rest}**) cart-il add cheythu! Total: **₹{total:.2f}** ({count} item)."
        if kind == "rec_header":
            btxt = f" ₹{budget:.0f}-al thaazhe" if budget else ""
            return f"{city}-il ningalkku **{count} nalla options** ({diet}){btxt}:"
        if kind == "confirm_note":
            return "\n*Confirm cheyyathe order cheyyilla.* **Add to Cart** click cheyyu."

    if lang == "kn-IN":
        if kind == "clarify_general":
            return f"{city}-ನಲ್ಲಿ ನಿಮಗೆ ಇಷ್ಟವಾಗುವ ಊಟ ಹುಡುಕಲು ಸಹಾಯ ಮಾಡುತ್ತೇನೆ! ಯಾವ ಆಹಾರ, ಖಾರ ಮತ್ತು ಬಜೆಟ್ ಬೇಕು ಹೇಳಿ."
        if kind == "added_cart":
            return f"**{qty}× {dish_name}** (`{dish_id}` — **{rest}**) ಕಾರ್ಟ್‌ಗೆ ಸೇರಿಸಲಾಗಿದೆ! ಒಟ್ಟು: **₹{total:.2f}**."
        if kind == "rec_header":
            btxt = f" ₹{budget:.0f} ಒಳಗೆ" if budget else ""
            return f"{city}-ನಲ್ಲಿ ನಿಮಗಾಗಿ **{count} ಉತ್ತಮ ಆಯ್ಕೆಗಳು** ({diet}){btxt}:"
        if kind == "confirm_note":
            return "\n*ನಿಮ್ಮ ದೃಢೀಕರಣವಿಲ್ಲದೆ ಆರ್ಡರ್ ಮಾಡುವುದಿಲ್ಲ.* **Add to Cart** ಕ್ಲಿಕ್ ಮಾಡಿ."

    if lang == "kn-Latn":
        if kind == "clarify_general":
            return f"{city}-alli nimage chennagiro oota hudukalu help maaduttene! Yaava dish, khara, mattu budget beku heli."
        if kind == "rec_header":
            btxt = f" ₹{budget:.0f} olage" if budget else ""
            return f"{city}-alli nimagaagi **{count} best options** ({diet}){btxt}:"

    if lang == "hi-IN":
        if kind == "clarify_general":
            return f"मैं {city} में आपके लिए बढ़िया खाना ढूंढने में मदद करूंगा! कृपया cuisine, spice level और बजट बताएं?"
        if kind == "clarify_make_two":
            return "आप किस डिश की quantity 2 करना चाहते हैं? डिश का नाम या ID बताएं!"
        if kind == "added_cart":
            return f"**{qty}× {dish_name}** (`{dish_id}` — **{rest}**) आपके कार्ट में जोड़ दिया गया है! कुल राशि: **₹{total:.2f}** ({count} आइटम)."
        if kind == "rec_header":
            btxt = f" ₹{budget:.0f} के अंदर" if budget else ""
            return f"{city} में आपके लिए **{count} बेहतरीन विकल्प** ({diet}){btxt}:"
        if kind == "confirm_note":
            return "\n*आपकी अनुमति के बिना ऑर्डर नहीं करूंगा।* **Add to Cart** क्लिक करें।"
        if kind == "order_cleared":
            return "आपका कार्ट खाली कर दिया गया है।"

    if lang == "hi-Latn":
        if kind == "clarify_general":
            return f"Main {city} mein aapke liye badhiya khana dhundhne mein help karunga! Kaunsa cuisine, kitna spicy, aur budget bataoge?"
        if kind == "clarify_make_two":
            return "Kaunse dish ki quantity 2 karni hai? Dish ka naam ya ID batao!"
        if kind == "added_cart":
            return f"**{qty}× {dish_name}** (`{dish_id}` — **{rest}**) aapke cart mein add ho gaya hai! Total: **₹{total:.2f}** ({count} item)."
        if kind == "rec_header":
            btxt = f" ₹{budget:.0f} ke andar" if budget else ""
            return f"{city} mein aapke liye **{count} best options** ({diet}){btxt}:"
        if kind == "confirm_note":
            return "\n*Aapke confirm kiye bina order place nahi karunga.* **Add to Cart** click karo."
        if kind == "order_cleared":
            return "Aapka cart clear ho gaya hai. Aur kya mangwana hai?"

    if lang == "fr-FR":
        if kind == "clarify_general":
            return f"Je serai ravi de vous trouver un délicieux plat à {city} ! Quel type de cuisine, niveau d'épices et budget préférez-vous ?"
        if kind == "rec_header":
            btxt = f" à moins de **₹{budget:.0f}**" if budget else ""
            return f"Voici **{count} recommandation(s)** à **{city}** ({diet}){btxt} :"
        if kind == "added_cart":
            return f"**{qty}× {dish_name}** (`{dish_id}` — **{rest}**) ajouté à votre panier ! Total : **₹{total:.2f}**."
        if kind == "confirm_note":
            return "\n*Je ne passerai aucune commande sans votre confirmation explicite.* Cliquez sur **Add to Cart**."

    if lang == "it-IT":
        if kind == "clarify_general":
            return f"Sarò felice di aiutarti a trovare qualcosa di delizioso a {city}! Che cucina, piccantezza e budget preferisci?"
        if kind == "rec_header":
            btxt = f" sotto **₹{budget:.0f}**" if budget else ""
            return f"Ecco **{count} consiglio(i)** a **{city}** ({diet}){btxt}:"
        if kind == "added_cart":
            return f"**{qty}× {dish_name}** (`{dish_id}` — **{rest}**) aggiunto al carrello! Totale: **₹{total:.2f}**."
        if kind == "confirm_note":
            return "\n*Non effettuerò alcun ordine senza la tua conferma esplicita.* Clicca **Add to Cart**."

    # Default English
    if kind == "clarify_general":
        return f"I'd love to help find something delicious in {city}! What type of food, spice level, and budget would you prefer?"
    if kind == "clarify_make_two":
        return "Which dish would you like me to make two of? Tell me the dish name or ID, and I'll update your cart safely."
    if kind == "clarify_add":
        return "Which dish would you like to add to your cart? Share the dish name or ID (e.g. `D0001`)."
    if kind == "added_cart":
        return (
            f"Added **{qty}× {dish_name}** (`{dish_id}`) from **{rest}** to your cart.\n"
            f"Cart total (incl. GST & delivery): **₹{total:.2f}** ({count} item(s)).\n"
            "Say *preview my order* whenever you're ready to review and confirm!"
        )
    if kind == "swapped_cart":
        return (
            f"Swapped **{ctx.get('old_name')}** in your cart for a milder option: **{dish_name}** (`{dish_id}`, spice {ctx.get('spice')}/5 — ₹{ctx.get('price'):.0f}) from **{rest}**.\n"
            f"Updated cart total: **₹{total:.2f}**."
        )
    if kind == "rec_header":
        parts = [f"Here are **{count} fresh recommendation(s)** in **{city}**" if ctx.get("different") else f"Here are **{count} personalized recommendation(s)** in **{city}**"]
        if diet:
            parts.append(f"({diet})")
        if budget:
            parts.append(f"under **₹{budget:.0f} total**")
        if allergen_str:
            parts.append(f", avoiding **{allergen_str}**")
        return " ".join(parts) + ":"
    if kind == "confirm_note":
        return "\n*I will not place any order without your explicit confirmation.* Click **Add to Cart** or tell me which dish ID to add or preview."
    if kind == "no_results":
        return f"I couldn't find safe dishes in **{city}** matching every constraint (diet: {diet}, allergens excluded: {allergen_str or 'none'}" + (f", budget: ₹{budget:.0f}" if budget else "") + "). Try relaxing the budget or ETA slightly."
    if kind == "empty_cart":
        return "Your shopping cart is currently empty. Ask me for recommendations or browse restaurants to add dishes!"
    if kind == "cart_header":
        cust = f" — Customer: **{ctx.get('customer')}**" if ctx.get("customer") else ""
        return f"🛒 **Your Cart**{cust} ({rest}):"
    if kind == "order_placed":
        return f"Your order **{ctx.get('order_id')}** at **{rest}** is confirmed! Total: ₹{total:.2f} | Estimated delivery: {ctx.get('eta')} min | Status: **{ctx.get('status')}**."
    if kind == "order_cleared":
        return "Your shopping cart has been cleared. What would you like to explore next?"
    return ""
