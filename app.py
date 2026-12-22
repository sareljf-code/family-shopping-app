from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path

import gspread
import requests
from flask import Flask, jsonify, render_template, request
from google.oauth2.service_account import Credentials

BASE_DIR = Path(__file__).resolve().parent
app = Flask(__name__, template_folder=str(BASE_DIR / "templates"))

# ==========================================
# CONFIGURATION
# ==========================================
SERVICE_ACCOUNT_FILE = BASE_DIR / "service_account.json"
SPREADSHEET_ID = os.environ.get(
    "SPREADSHEET_ID", "1aIEq0_M0TvR1hCX8RYgd_HAze92YiWTmujk61o8S9tY"
)
SHEET_NAME = os.environ.get("SHEET_NAME", "ShoppingList")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODELS = ("gemini-2.5-flash", "gemini-2.0-flash")

VALID_CATEGORIES = [
    "פירות וירקות",
    "בשר ודגים",
    "מוצרי חלב וביצים",
    "מאפייה ולחם",
    "מזווה ומוצרים יבשים",
    "חטיפים ומתוקים",
    "משקאות",
    "קפואים",
    "טואלטיקה",
    "ניקיון",
    "פארמה ובריאות",
    "חיות מחמד",
    "שונות",
]

# Ordered priority rules: multi-word & pantry/cleaning/frozen overrides come BEFORE
# generic produce/dairy words (e.g., "שמן זית" -> pantry, "עגבניות מרוסקות" -> pantry,
# "אפונה קפואה" -> frozen, "נייר טואלט" -> toiletries).
LOCAL_CATEGORY_RULES = [
    (
        "קפואים",
        (
            "קפוא", "קפואה", "קפואים", "גלידה", "גלידת", "ארטיק", "שלגון",
            "פיצה קפואה", "צ'יפס קפוא", "אפונה קפואה", "שעועית קפואה",
            "תירס קפוא", "פירות יער קפואים", "בצק עלים", "מלאווח", "ג'חנון",
            "בורקס קפוא", "אדממה", "סורבה", "frozen", "ice cream", "sorbet",
        ),
    ),
    (
        "חיות מחמד",
        (
            "אוכל לכלב", "אוכל לחתול", "חול לחתול", "חטיף לכלב", "עצם לכלב",
            "מזון לכלב", "מזון לחתול", "כלבים", "חתולים", "dog food", "cat food",
            "cat litter", "pet food",
        ),
    ),
    (
        "פארמה ובריאות",
        (
            "אקמול", "אדוויל", "נורופן", "אופטלגין", "ויטמין", "מגנזיום",
            "ברזל", "פרוביוטיקה", "אומגה", "פלסטר", "תחבושת", "מדחום",
            "טיפות עיניים", "טיפות אף", "סירופ שיעול", "תרופה", "משחה",
            "כדורים לכאב", "אלקטרוליטים", "vitamin", "ibuprofen", "paracetamol",
            "band-aid", "plaster", "probiotic", "pharmacy",
        ),
    ),
    (
        "ניקיון",
        (
            "אקונומיקה", "סבון כלים", "נוזל כלים", "טבליות למדיח", "מלח למדיח",
            "אבקת כביסה", "ג'ל כביסה", "מרכך כביסה", "קפסולות כביסה",
            "נוזל רצפות", "חומר ניקוי", "מסיר שומנים", "מסיר אבנית",
            "שקיות אשפה", "שקיות זבל", "שקיות סנדוויץ", "שקיות הקפאה",
            "נייר סופג", "מגבות נייר", "נייר אפייה", "נייר אפיה", "נייר כסף",
            "ניילון נצמד", "ספוג", "סקוץ", "מטליות", "מטלית", "מגבונים לניקוי",
            "תרסיס חלונות", "bleach", "detergent", "dish soap", "trash bag",
            "paper towel", "foil", "cling wrap", "baking paper", "sponge",
        ),
    ),
    (
        "טואלטיקה",
        (
            "נייר טואלט", "טישו", "מגבונים", "שמפו", "מרכך שיער", "סבון גוף",
            "סבון ידיים", "תחליב רחצה", "ג'ל רחצה", "משחת שיניים",
            "מברשת שיניים", "חוט דנטלי", "מי פה", "דאודורנט", "קרם גוף",
            "קרם פנים", "קרם ידיים", "קרם הגנה", "תחבושות", "טמפונים",
            "חיתולים", "סכין גילוח", "קצף גילוח", "מקלות אוזניים", "צמר גפן",
            "toilet paper", "tissue", "shampoo", "conditioner", "toothpaste",
            "toothbrush", "deodorant", "body wash", "hand soap", "diaper",
            "tampon", "razor", "cotton",
        ),
    ),
    (
        "מוצרי חלב וביצים",
        (
            "חלב שקדים", "חלב שיבולת שועל", "חלב סויה", "חלב אורז",
            "almond milk", "oat milk", "soy milk",
        ),
    ),
    (
        "מזווה ומוצרים יבשים",
        (
            "רסק עגבניות", "עגבניות מרוסקות", "עגבניות מיובשות", "שמן זית",
            "שמן קנולה", "שמן חמניות", "שמן שומשום", "שמן קוקוס", "תרסיס שמן",
            "חלב קוקוס", "קרם קוקוס", "זיתי", "זיתים", "חמוצים", "מלפפון חמוץ",
            "צימוקים", "פקאן", "אגוז", "שקדים", "קשיו", "פיסטוק", "בוטנים",
            "גרעיני", "חמוציות", "משמש מיובש", "שזיף מיובש", "תמרים",
            "שמרים", "אבקת אפיה", "אבקת אפייה", "סודה לשתייה", "סודה לשתיה",
            "תמצית וניל", "סוכר", "קמח", "אורז", "פסטה", "ספגטי", "פנה",
            "מקרוני", "אטריות", "נודלס", "קוסקוס", "בורגול", "קינואה",
            "כוסמת", "עדשים", "שעועית", "גרגירי חומוס", "אפונה יבשה",
            "קורנפלור", "רוטב סויה", "רוטב", "טחינה", "דבש", "סילאן",
            "מייפל", "ריבה", "חמאת בוטנים", "שיבולת שועל", "קוואקר",
            "קורנפלקס", "דגני בוקר", "תבלין", "מלח", "פלפל שחור", "פפריקה",
            "כמון", "כורכום", "קינמון", "אורגנו", "זעתר", "סומאק", "קארי",
            "פירורי לחם", "פנקו", "חומץ", "קטשופ", "מיונז", "חרדל", "פסטו",
            "שימורים", "טונה", "סרדינים", "קפה", "נס קפה", "אספרסו", "תה",
            "קקאו", "שמן", "olive oil", "oil spray", "rice", "pasta", "flour",
            "sugar", "yeast", "baking powder", "lentil", "beans", "cornstarch",
            "soy sauce", "raisin", "pecan", "walnut", "almond", "cashew",
            "olive", "tahini", "honey", "oats", "cereal", "coffee", "tea",
            "salt", "spice", "vinegar", "ketchup", "mayo", "mustard", "tuna",
            "canned", "tomato paste",
        ),
    ),
    (
        "חטיפים ומתוקים",
        (
            "שוקולד", "במבה", "ביסלי", "צ'יפס", "תפוצ'יפס", "דוריטוס",
            "בייגלה", "פופקורן", "חטיף", "וופל", "ופלים", "ביסקוויט",
            "פתי בר", "עוגיות", "סוכריות", "גומי", "מסטיק", "חלבה",
            "נוטלה", "ממרח שוקולד", "קרקר", "פריכיות", "גרנולה", "מרשמלו",
            "chocolate", "chips", "snack", "cookie", "biscuit", "candy",
            "gum", "nutella", "popcorn", "cracker", "granola", "pretzel",
            "bamba",
        ),
    ),
    (
        "משקאות",
        (
            "מים", "סודה", "קולה", "זירו", "ספרייט", "פאנטה", "מיץ",
            "לימונדה", "אייס טי", "תה קר", "קפה קר", "בירה", "יין",
            "ויסקי", "וודקה", "ג'ין", "משקה", "שייק", "נקטר", "סירופ פטל",
            "water", "soda", "cola", "juice", "beer", "wine", "drink",
            "beverage", "lemonade", "iced tea",
        ),
    ),
    (
        "מאפייה ולחם",
        (
            "לחם", "חלה", "פיתות", "פיתה", "לחמני", "בגט", "טורטיה",
            "טורטיות", "פוקאצ", "קרואסון", "בורקס", "עוגה", "בייגל",
            "לאפה", "מצה", "מצות", "ג'בטה", "בריוש", "bread", "challah",
            "pita", "bun", "roll", "baguette", "tortilla", "croissant",
            "cake", "bagel", "bakery",
        ),
    ),
    (
        "מוצרי חלב וביצים",
        (
            "חלב", "יוגורט", "קוטג", "גבינה", "גבינת", "צהובה", "מוצרלה",
            "פרמזן", "פטה", "בולגרית", "צפתית", "קשקבל", "שמנת", "חמאה",
            "ביצים", "ביצה", "לבן", "אשל", "גיל", "מילקי", "דני", "שוקו",
            "ריקוטה", "מסקרפונה", "לאבנה", "טופו", "סויה", "מעדן",
            "milk", "yogurt", "yoghurt", "cottage", "cheese", "butter",
            "cream", "egg", "eggs", "tofu", "ricotta", "mozzarella",
            "parmesan", "feta",
        ),
    ),
    (
        "בשר ודגים",
        (
            "עוף", "חזה עוף", "כרעיים", "שוקיים", "כנפיים", "שניצל",
            "הודו", "בקר", "בשר", "סטייק", "אנטריקוט", "סינטה", "צלי",
            "כבד", "נקניק", "נקניקיות", "פסטרמה", "קבב", "המבורגר",
            "סלמון", "דג", "דגים", "דניס", "לברק", "אמנון", "בקלה",
            "מוסר", "פילה", "שרימפס", "chicken", "beef", "meat", "steak",
            "turkey", "sausage", "pastrami", "salmon", "fish", "fillet",
        ),
    ),
    (
        "פירות וירקות",
        (
            "בננה", "בננות", "תפוח", "תפוז", "קלמנטינ", "לימון", "ליים",
            "אשכולית", "עגבני", "מלפפון", "גזר", "בצל", "שום", "תפוח אדמה",
            "תפו\"א", "בטטה", "פלפל", "גמבה", "חסה", "כרוב", "ברוקולי",
            "כרובית", "קישוא", "זוקיני", "חציל", "פטריות", "פטרייה",
            "פטרוזיליה", "כוסברה", "שמיר", "נענע", "בזיליקום", "רוזמרין",
            "תימין", "אבוקדו", "תות", "ענבים", "אבטיח", "מלון", "מנגו",
            "אפרסק", "נקטרינה", "שזיף", "משמש", "אגס", "קיווי", "רימון",
            "אננס", "פסיפלורה", "אוכמניות", "פטל", "דובדבן", "סלרי",
            "צנון", "צנונית", "סלק", "תרד", "רוקט", "ארוגולה", "קייל",
            "מנגולד", "אספרגוס", "דלעת", "דלורית", "שעועית ירוקה", "אפונה",
            "כרישה", "ג'ינג'ר", "זנגביל", "קולורבי", "שומר", "תירס",
            "banana", "apple", "orange", "lemon", "tomato", "cucumber",
            "carrot", "onion", "garlic", "potato", "sweet potato", "pepper",
            "lettuce", "cabbage", "broccoli", "cauliflower", "zucchini",
            "eggplant", "mushroom", "parsley", "cilantro", "mint", "basil",
            "avocado", "strawberry", "grape", "watermelon", "melon", "mango",
            "peach", "pear", "kiwi", "spinach", "celery", "ginger", "berry",
            "berries", "fruit", "vegetable",
        ),
    ),
]


def normalize_category(raw: str) -> str:
    """Map a model string cleanly to one of VALID_CATEGORIES."""
    if not raw:
        return "שונות"
    text = raw.strip()
    if text in VALID_CATEGORIES:
        return text
    low = text.lower()
    if "פירות" in low or "ירקות" in low or "fruit" in low or "veg" in low:
        return "פירות וירקות"
    if "בשר" in low or "דגים" in low or "meat" in low or "fish" in low:
        return "בשר ודגים"
    if "חלב" in low or "ביצים" in low or "dairy" in low or "egg" in low or "milk" in low:
        return "מוצרי חלב וביצים"
    if "מאפייה" in low or "לחם" in low or "bakery" in low or "bread" in low:
        return "מאפייה ולחם"
    if "מזווה" in low or "יבשים" in low or "pantry" in low or "dry" in low:
        return "מזווה ומוצרים יבשים"
    if "חטיפים" in low or "מתוקים" in low or "snack" in low or "sweet" in low:
        return "חטיפים ומתוקים"
    if "משקאות" in low or "beverage" in low or "drink" in low:
        return "משקאות"
    if "קפואים" in low or "frozen" in low or "ice" in low:
        return "קפואים"
    if "טואלטיקה" in low or "toilet" in low or "bath" in low:
        return "טואלטיקה"
    if "ניקיון" in low or "clean" in low or "wash" in low:
        return "ניקיון"
    if "פארמה" in low or "בריאות" in low or "pharmacy" in low or "health" in low:
        return "פארמה ובריאות"
    if "חיות" in low or "pet" in low or "dog" in low or "cat" in low:
        return "חיות מחמד"
    return "שונות"


def categorize_local(name: str):
    """Instant (<1 ms) Hebrew + English grocery classifier. Returns None if unknown."""
    low = (name or "").strip().lower()
    if not low:
        return "שונות"
    for category, keywords in LOCAL_CATEGORY_RULES:
        for kw in keywords:
            if kw in low:
                return category
    return None


def call_gemini_rest(parts: list, timeout: int = 12):
    """Lightweight REST call to Gemini API (no grpcio/SDK bloat; Vercel serverless safe)."""
    if not GEMINI_API_KEY or GEMINI_API_KEY == "YOUR_GEMINI_API_KEY_HERE":
        return None
    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {"temperature": 0.0},
    }
    for model in GEMINI_MODELS:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={GEMINI_API_KEY}"
        )
        try:
            resp = requests.post(url, json=payload, timeout=timeout)
            if resp.status_code == 200:
                data = resp.json()
                cands = data.get("candidates") or []
                if cands:
                    text_parts = cands[0].get("content", {}).get("parts") or []
                    if text_parts and "text" in text_parts[0]:
                        return text_parts[0]["text"].strip()
            else:
                print(f"Gemini {model} HTTP {resp.status_code}: {resp.text[:160]}")
        except Exception as exc:
            print(f"Gemini {model} error: {exc}")
    return None


def categorize_item(name: str) -> str:
    """Instant local classification first; synchronous Gemini REST fallback if unknown."""
    local = categorize_local(name)
    if local is not None:
        return local
    prompt = (
        f"Categorize this grocery item: '{name}'. It may be in Hebrew or English. "
        f"Choose EXACTLY one category from this list: {VALID_CATEGORIES}. "
        "Return ONLY the exact Hebrew category string."
    )
    raw = call_gemini_rest([{"text": prompt}], timeout=8)
    return normalize_category(raw) if raw else "שונות"


def categorize_batch_gemini(names: list[str]) -> dict[str, str]:
    """Classify multiple unknown items in a single Gemini REST call."""
    if not names:
        return {}
    numbered = "\n".join(f"{idx}. {nm}" for idx, nm in enumerate(names))
    prompt = (
        "Categorize each grocery item below into EXACTLY one Hebrew category from:\n"
        f"{VALID_CATEGORIES}\n"
        "Return ONLY a JSON object mapping each item string to its exact category string.\n"
        f"Items:\n{numbered}"
    )
    raw = call_gemini_rest([{"text": prompt}], timeout=12)
    out = {}
    if raw:
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()
        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    out[str(k).strip()] = normalize_category(str(v))
        except Exception as exc:
            print(f"Batch Gemini parse error: {exc}")
    return out


# ==========================================
# CACHED GOOGLE SHEETS CLIENT
# ==========================================
_cached_sheet = None
_cached_sheet_ts = 0.0
_SHEET_CLIENT_TTL = 2400.0  # Refresh client every 40 min (OAuth token lasts 60 min)

_list_cache = None
_list_cache_ts = 0.0
_LIST_CACHE_TTL = 5.0


def invalidate_list_cache():
    global _list_cache, _list_cache_ts
    _list_cache = None
    _list_cache_ts = 0.0


def get_sheet(force_refresh: bool = False):
    """Returns a cached gspread worksheet opened directly by SPREADSHEET_ID."""
    global _cached_sheet, _cached_sheet_ts
    now = time.time()
    if (
        not force_refresh
        and _cached_sheet is not None
        and (now - _cached_sheet_ts) < _SHEET_CLIENT_TTL
    ):
        return _cached_sheet

    try:
        scopes = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive.readonly",
        ]
        google_creds_json = os.environ.get("GOOGLE_CREDENTIALS", "").strip()
        if google_creds_json:
            creds_dict = json.loads(google_creds_json)
            credentials = Credentials.from_service_account_info(creds_dict, scopes=scopes)
        elif SERVICE_ACCOUNT_FILE.exists():
            credentials = Credentials.from_service_account_file(
                str(SERVICE_ACCOUNT_FILE), scopes=scopes
            )
        else:
            print("Google Sheets credentials not found.")
            return None

        gc = gspread.authorize(credentials)
        if SPREADSHEET_ID:
            sh = gc.open_by_key(SPREADSHEET_ID)
        else:
            sh = gc.open(SHEET_NAME)
        _cached_sheet = sh.sheet1
        _cached_sheet_ts = now
        return _cached_sheet
    except Exception as exc:
        print(f"Google Sheets Error: {exc}")
        _cached_sheet = None
        return None


def read_sheet_values():
    """Fetch all rows with 1 automatic auth-refresh retry."""
    sheet = get_sheet()
    if not sheet:
        return None, []
    try:
        return sheet, sheet.get_all_values()
    except Exception as exc:
        print(f"Sheet read retry after error: {exc}")
        sheet = get_sheet(force_refresh=True)
        if not sheet:
            return None, []
        return sheet, sheet.get_all_values()


def parse_items_from_values(values):
    if not values:
        return 0, []
    first_row = [str(x).lower().strip() for x in values[0]]
    has_headers = any(
        h in ("name", "item", "product", "qty", "quantity", "amount") for h in first_row
    )
    start_idx = 1 if has_headers else 0
    items = []
    for i in range(start_idx, len(values)):
        row = values[i]
        if not row:
            continue
        name = str(row[0]).strip() if len(row) > 0 else ""
        if not name:
            continue
        quantity = str(row[1]).strip() if len(row) > 1 and str(row[1]).strip() else "1"
        category = str(row[2]).strip() if len(row) > 2 else ""
        items.append({
            "id": str(i + 1),
            "name": name,
            "quantity": quantity,
            "category": category,
        })
    return start_idx, items


def find_target_row(values, row_hint, name_hint: str = ""):
    """Safely resolve target 1-indexed row even if concurrent deletes shifted indices."""
    name_clean = (name_hint or "").strip()
    if row_hint is not None:
        try:
            idx = int(row_hint) - 1
            if 0 <= idx < len(values) and values[idx]:
                if not name_clean or str(values[idx][0]).strip() == name_clean:
                    return idx + 1
        except (ValueError, TypeError):
            pass
    if name_clean:
        for i in range(len(values) - 1, -1, -1):
            if values[i] and str(values[i][0]).strip() == name_clean:
                return i + 1
    return None


# ==========================================
# ROUTES
# ==========================================
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"ok": True})


@app.route("/api/list", methods=["GET"])
def get_list():
    global _list_cache, _list_cache_ts
    fresh = request.args.get("fresh") == "1"
    now = time.time()
    if not fresh and _list_cache is not None and (now - _list_cache_ts) < _LIST_CACHE_TTL:
        return jsonify(_list_cache)

    sheet, values = read_sheet_values()
    if not sheet:
        return jsonify([])

    _, items = parse_items_from_values(values)

    # Retroactively categorize empty or Pending... rows in ONE batch (local first, then 1 Gemini call)
    needs_cat = [it for it in items if it["category"] in ("", "Pending...")]
    if needs_cat:
        updates = []
        unknowns = []
        for it in needs_cat:
            local = categorize_local(it["name"])
            if local is not None:
                it["category"] = local
                updates.append({"range": f"C{it['id']}", "values": [[local]]})
            else:
                unknowns.append(it)
        if unknowns:
            gem_map = categorize_batch_gemini([u["name"] for u in unknowns])
            for it in unknowns:
                cat = gem_map.get(it["name"], "שונות")
                it["category"] = cat
                updates.append({"range": f"C{it['id']}", "values": [[cat]]})
        if updates:
            try:
                sheet.batch_update(updates)
            except Exception as exc:
                print(f"Batch category save error: {exc}")

    for it in items:
        if not it["category"]:
            it["category"] = "שונות"

    _list_cache = items
    _list_cache_ts = time.time()
    return jsonify(items)


@app.route("/api/add", methods=["POST"])
def add_item():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    quantity = str(data.get("quantity", "1")).strip() or "1"

    if not name:
        return jsonify({"error": "Name is required"}), 400

    sheet = get_sheet()
    if not sheet:
        return jsonify({"error": "Google Sheets not configured"}), 500

    category = categorize_item(name)
    try:
        resp = sheet.append_row([name, quantity, category], value_input_option="USER_ENTERED")
        invalidate_list_cache()
        row_id = ""
        updated_range = (resp or {}).get("updates", {}).get("updatedRange", "")
        if "!" in updated_range:
            cell_part = updated_range.split("!")[1].split(":")[0]
            digits = "".join(ch for ch in cell_part if ch.isdigit())
            if digits:
                row_id = digits
        return jsonify({
            "success": True,
            "item": {
                "id": row_id or str(int(time.time())),
                "name": name,
                "quantity": quantity,
                "category": category,
            },
        })
    except Exception as exc:
        print(f"Add error: {exc}")
        return jsonify({"error": "Could not add item"}), 500


@app.route("/api/update_qty", methods=["POST"])
def update_qty():
    data = request.get_json(silent=True) or {}
    row_hint = data.get("id")
    name_hint = data.get("name", "")
    new_qty = data.get("quantity")

    if (row_hint is None and not name_hint) or new_qty is None:
        return jsonify({"error": "ID/name and new quantity are required"}), 400

    sheet, values = read_sheet_values()
    if not sheet:
        return jsonify({"error": "Google Sheets not configured"}), 500

    target_row = find_target_row(values, row_hint, name_hint)
    if not target_row:
        return jsonify({"error": "Item not found"}), 404

    try:
        sheet.update_cell(target_row, 2, str(new_qty))
        invalidate_list_cache()
        return jsonify({"success": True, "id": str(target_row), "quantity": str(new_qty)})
    except Exception as exc:
        print(f"Update error: {exc}")
        return jsonify({"error": "Could not update item"}), 500


@app.route("/api/remove", methods=["POST"])
def remove_item():
    data = request.get_json(silent=True) or {}
    row_hint = data.get("id")
    name_hint = data.get("name", "")

    if row_hint is None and not name_hint:
        return jsonify({"error": "ID or name is required"}), 400

    sheet, values = read_sheet_values()
    if not sheet:
        return jsonify({"error": "Google Sheets not configured"}), 500

    target_row = find_target_row(values, row_hint, name_hint)
    if not target_row:
        return jsonify({"error": "Item not found"}), 404

    try:
        sheet.delete_rows(target_row)
        invalidate_list_cache()
        return jsonify({"success": True})
    except Exception as exc:
        print(f"Delete error: {exc}")
        return jsonify({"error": "Could not delete item"}), 500


@app.route("/api/recategorize", methods=["POST"])
def recategorize_misc():
    """Re-evaluate all items currently in 'שונות' / empty / 'Pending...' in one batch."""
    sheet, values = read_sheet_values()
    if not sheet:
        return jsonify({"error": "Google Sheets not configured"}), 500

    _, items = parse_items_from_values(values)
    candidates = [it for it in items if it["category"] in ("", "Pending...", "שונות")]
    updates = []
    unknowns = []
    for it in candidates:
        local = categorize_local(it["name"])
        if local is not None and local != it["category"]:
            it["category"] = local
            updates.append({"range": f"C{it['id']}", "values": [[local]]})
        elif local is None:
            unknowns.append(it)

    if unknowns:
        gem_map = categorize_batch_gemini([u["name"] for u in unknowns])
        for it in unknowns:
            new_cat = gem_map.get(it["name"], "שונות")
            if new_cat != it["category"]:
                it["category"] = new_cat
                updates.append({"range": f"C{it['id']}", "values": [[new_cat]]})

    if updates:
        sheet.batch_update(updates)
        invalidate_list_cache()

    return jsonify({"success": True, "updated": len(updates)})


@app.route("/api/vision", methods=["POST"])
def analyze_image():
    """Receives client-compressed JPEG, extracts Hebrew product name + category via Gemini REST."""
    if "image" not in request.files:
        return jsonify({"error": "No image uploaded"}), 400
    if not GEMINI_API_KEY or GEMINI_API_KEY == "YOUR_GEMINI_API_KEY_HERE":
        return jsonify({"error": "Gemini API key not configured"}), 500

    img_bytes = request.files["image"].read()
    img_b64 = base64.b64encode(img_bytes).decode("ascii")
    mime_type = request.files["image"].mimetype or "image/jpeg"

    prompt = (
        "Look at this image and extract the name of the main grocery or shopping product. "
        "You MUST return the product name strictly in Hebrew, translating it to Hebrew if the package is in English or another language. "
        "Keep the name very brief (1-3 words). Also categorize it into EXACTLY one of these categories: "
        f"{VALID_CATEGORIES}. "
        "Return the response in this EXACT format: 'Name: <product_name_in_hebrew> | Category: <category>'"
    )
    raw = call_gemini_rest(
        [
            {"text": prompt},
            {"inline_data": {"mime_type": mime_type, "data": img_b64}},
        ],
        timeout=15,
    )
    if not raw:
        return jsonify({"error": "Could not analyze image"}), 502

    product_name = raw[:40].strip()
    category = None
    if "Name:" in raw and "Category:" in raw:
        parts = raw.split("|", 1)
        product_name = parts[0].replace("Name:", "").strip()
        raw_cat = parts[1].replace("Category:", "").strip() if len(parts) > 1 else ""
        category = normalize_category(raw_cat)

    local_cat = categorize_local(product_name)
    if not category or category == "שונות":
        category = local_cat or category or "שונות"

    sheet = get_sheet()
    if not sheet:
        return jsonify({"error": "Google Sheets not configured"}), 500

    resp = sheet.append_row([product_name, "1", category], value_input_option="USER_ENTERED")
    invalidate_list_cache()
    row_id = ""
    updated_range = (resp or {}).get("updates", {}).get("updatedRange", "")
    if "!" in updated_range:
        cell_part = updated_range.split("!")[1].split(":")[0]
        digits = "".join(ch for ch in cell_part if ch.isdigit())
        if digits:
            row_id = digits

    return jsonify({
        "success": True,
        "item": {
            "id": row_id or str(int(time.time())),
            "name": product_name,
            "quantity": "1",
            "category": category,
        },
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001, debug=True)
