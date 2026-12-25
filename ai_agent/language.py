"""Language detection and multilingual normalization for English, Tamil, Tanglish, Hindi, and Hinglish."""

from __future__ import annotations

import re

SUPPORTED_LANGUAGES = {
    "en-IN": "English",
    "ta-IN": "Tamil",
    "ta-Latn": "Tanglish (Tamil written in English letters)",
    "hi-IN": "Hindi",
    "hi-Latn": "Hinglish (Hindi written in English letters)",
    "te-IN": "Telugu",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
    "mr-IN": "Marathi",
    "bn-IN": "Bengali",
}

_TAMIL_SCRIPT = re.compile(r"[\u0B80-\u0BFF]")
_DEVANAGARI_SCRIPT = re.compile(r"[\u0900-\u097F]")
_TELUGU_SCRIPT = re.compile(r"[\u0C00-\u0C7F]")
_KANNADA_SCRIPT = re.compile(r"[\u0C80-\u0CFF]")
_MALAYALAM_SCRIPT = re.compile(r"[\u0D00-\u0D7F]")
_BENGALI_SCRIPT = re.compile(r"[\u0980-\u09FF]")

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
    "machi", "machan", "anna", "akka", "pazham", "dosa venum", "order pannu",
    "cart la", "cartla", "kudunga", "panni", "aagum", "varum", "evalo",
}

# Strong Hinglish (romanized Hindi) markers
HINGLISH_MARKERS = {
    "mujhe", "chahiye", "chaahiye", "chahie", "rupaye", "rupye", "andar",
    "khana", "khaana", "batao", "bataiye", "dikhao", "dikha", "karo", "kardo",
    "kar do", "haan", "hanji", "nahi", "nahin", "mat", "thoda", "kam", "jyada",
    "zyada", "teekha", "tikha", "mirchi", "swadisht", "shakahari", "bina",
    "moongfali", "mungfali", "aur", "kuch", "alag", "badal", "badlo", "do",
    "teen", "char", "ek", "paanch", "bhai", "yaar", "namaste", "mera", "meri",
    "kitna", "milega", "mangao", "mangwana", "becho", "hata", "hatao", "rakh",
    "sab", "sabji", "khilao", "bhookh", "bhook", "lag", "rahi", "hai", "hain",
}

# Phrase translation map (romanized/native -> canonical English search tokens)
MULTILINGUAL_TERM_MAP: list[tuple[str, str]] = [
    # Tamil script
    ("எனக்கு", "i want"),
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
    ("உணவு", "food"),
    ("வேண்டும்", "want"),
    ("வேணும்", "venum"),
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
    # Hindi script
    ("मुझे", "i want"),
    ("तीखा", "spicy"),
    ("कम तीखा", "less spicy"),
    ("शाकाहारी", "veg"),
    ("वेज", "veg"),
    ("जैन", "jain"),
    ("मूंगफली", "peanut"),
    ("पनीर", "paneer"),
    ("बिरयानी", "biryani"),
    ("डोसा", "dosa"),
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
    ("kulla", "under"),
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
]


def detect_language(text: str, preferred_lang: str | None = None, history_lang: str | None = None) -> str:
    """Detect user language from script + romanized Tanglish/Hinglish lexicon.

    Preserves conversation language preference for ambiguous short follow-ups (e.g. 'yes', '2', 'ok').
    """
    raw = (text or "").strip()
    if not raw:
        return preferred_lang or history_lang or "en-IN"

    # 1. Native Unicode scripts win immediately
    if _TAMIL_SCRIPT.search(raw):
        return "ta-IN"
    if _DEVANAGARI_SCRIPT.search(raw):
        return "hi-IN"
    if _TELUGU_SCRIPT.search(raw):
        return "te-IN"
    if _KANNADA_SCRIPT.search(raw):
        return "kn-IN"
    if _MALAYALAM_SCRIPT.search(raw):
        return "ml-IN"
    if _BENGALI_SCRIPT.search(raw):
        return "bn-IN"

    low = raw.lower()
    words = set(re.findall(r"[a-z]+", low))

    # 2. Check romanized Tanglish & Hinglish markers
    tanglish_hits = sum(1 for m in TANGLISH_MARKERS if (" " in m and m in low) or m in words)
    hinglish_hits = sum(1 for m in HINGLISH_MARKERS if (" " in m and m in low) or m in words)

    if tanglish_hits >= 1 and tanglish_hits >= hinglish_hits:
        return "ta-Latn"
    if hinglish_hits >= 1:
        return "hi-Latn"

    # 3. For very short follow-ups ("ok", "yes", "2", "make it two"), preserve active language
    if len(words) <= 2 and history_lang and history_lang != "en-IN":
        return history_lang

    # 4. Respect explicit UI language selector when user picked non-English
    if preferred_lang and preferred_lang != "en-IN":
        # If user clearly writes a full English sentence, respond in English; otherwise keep selector
        english_cues = {"i", "want", "show", "find", "order", "suggest", "recommend", "please", "what", "which", "make", "change", "swap", "preview", "track", "cancel", "add", "view", "clear", "my", "the", "something", "different", "under", "below", "without"}
        if len(words & english_cues) >= 2:
            return "en-IN"
        return preferred_lang

    return "en-IN"


def normalize_to_english_hints(text: str) -> str:
    """Create a normalized helper string mapping Tanglish/Tamil/Hindi/Hinglish keywords to English."""
    out = (text or "").lower()
    # Handle trailing budget phrasing in Tamil/Hindi/Tanglish/Hinglish
    out = re.sub(r"(\d{2,5})\s*(?:rs|rupees|rupaye|₹|रुपये|रुपए)?\s*(?:kulla|ke\s+andar|se\s+kam|के\s+अंदर|से\s+कम|க்குள்|உள்ளே)", r"under \1", out)

    for src, dst in sorted(MULTILINGUAL_TERM_MAP, key=lambda x: len(x[0]), reverse=True):
        if re.search(r"[\u0900-\u0BFF]", src):
            out = out.replace(src, f" {dst} ")
        else:
            out = re.sub(rf"\b{re.escape(src.strip())}\b", dst, out)
    return re.sub(r"\s+", " ", out).strip()


def localize_template_reply(
    lang: str,
    kind: str,
    **ctx,
) -> str:
    """Natural localized responses for core actions in English, Tamil, Tanglish, Hindi, and Hinglish."""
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
            return "\n*Ungal confirmation illama order place panna maatten.* **Add** click pannunga illa dish ID sollunga."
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
            return f"{city}-ல் உங்களுக்கு பிடித்த உணவை தேட உதவுகிறேன்! எந்த வகை உணவு (South Indian, Biryani, Healthy), எவ்வளவு காரம், மற்றும் பட்ஜெட் என்னவென்று சொல்லுங்கள்?"
        if kind == "clarify_make_two":
            return "எந்த உணவின் எண்ணிக்கையை 2 ஆக மாற்ற வேண்டும்? உணவின் பெயர் அல்லது ID சொல்லுங்கள்!"
        if kind == "added_cart":
            return (
                f"**{qty}× {dish_name}** (`{dish_id}` — **{rest}**) உங்கள் கார்ட்டில் சேர்க்கப்பட்டது! "
                f"மொத்தம் (GST + டெலிவரி): **₹{total:.2f}** ({count} உருப்படி)."
            )
        if kind == "rec_header":
            btxt = f" ₹{budget:.0f}-க்குள்" if budget else ""
            return f"{city}-ல் உங்களுக்கான **{count} சிறந்த பரிந்துரைகள்** ({diet}){btxt}:"
        if kind == "confirm_note":
            return "\n*உங்கள் உறுதிப்படுத்தல் இல்லாமல் ஆர்டர் செய்ய மாட்டேன்.* **Add** கிளிக் செய்யுங்கள் அல்லது dish ID சொல்லுங்கள்."
        if kind == "order_cleared":
            return "உங்கள் கார்ட் காலியாக்கப்பட்டது. அடுத்து என்ன உணவு வேண்டும்?"

    if lang == "hi-IN":
        if kind == "clarify_general":
            return f"मैं {city} में आपके लिए बढ़िया खाना ढूंढने में मदद करूंगा! कृपया cuisine (South Indian, Biryani, Healthy), spice level और बजट बताएं?"
        if kind == "clarify_make_two":
            return "आप किस डिश की quantity 2 करना चाहते हैं? डिश का नाम या ID बताएं!"
        if kind == "added_cart":
            return (
                f"**{qty}× {dish_name}** (`{dish_id}` — **{rest}**) आपके कार्ट में जोड़ दिया गया है! "
                f"कुल राशि (GST + डिलीवरी): **₹{total:.2f}** ({count} आइटम)."
            )
        if kind == "rec_header":
            btxt = f" ₹{budget:.0f} के अंदर" if budget else ""
            return f"{city} में आपके लिए **{count} बेहतरीन विकल्प** ({diet}){btxt}:"
        if kind == "confirm_note":
            return "\n*आपकी अनुमति के बिना ऑर्डर नहीं करूंगा।* **Add** क्लिक करें या dish ID बताएं।"
        if kind == "order_cleared":
            return "आपका कार्ट खाली कर दिया गया है।"

    if lang == "hi-Latn":
        if kind == "clarify_general":
            return f"Main {city} mein aapke liye badhiya khana dhundhne mein help karunga! Kaunsa cuisine (South Indian, Biryani, Healthy), kitna spicy, aur budget bataoge?"
        if kind == "clarify_make_two":
            return "Kaunse dish ki quantity 2 karni hai? Dish ka naam ya ID batao!"
        if kind == "added_cart":
            return (
                f"**{qty}× {dish_name}** (`{dish_id}` — **{rest}**) aapke cart mein add ho gaya hai! "
                f"Total (GST + delivery): **₹{total:.2f}** ({count} item)."
            )
        if kind == "rec_header":
            btxt = f" ₹{budget:.0f} ke andar" if budget else ""
            return f"{city} mein aapke liye **{count} best options** ({diet}){btxt}:"
        if kind == "confirm_note":
            return "\n*Aapke confirm kiye bina order place nahi karunga.* **Add** click karo ya dish ID batao."
        if kind == "order_cleared":
            return "Aapka cart clear ho gaya hai. Aur kya mangwana hai?"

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
        return "\n*I will not place any order without your explicit confirmation.* Click **Add** or tell me which dish ID to add or preview."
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
