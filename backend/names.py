"""Keep names in explicit introductions and high-confidence Marathi person contexts."""

import re
from functools import lru_cache

_NAME_WORD = r"[\u0900-\u0963A-Za-z][\u0900-\u0963A-Za-z'’-]{0,38}"
_QUESTION_WORDS = {"काय", "कोण", "कोणते", "कोणतं", "कसं", "क्या", "कौन", "किसका", "what", "who"}
_NAME = rf"{_NAME_WORD}(?:[ \t]+{_NAME_WORD}){{0,3}}?"
_MARATHI_NAME = re.compile(
    rf"(?<!\S)(?:माझं|माझे|माझ|तुझं|तुझे|तुमचं|तुमचे|त्याचं|त्याचे|तिचं|तिचे|आपलं|आपले|यांचं|यांचे)"
    rf"\s+नाव\s+(?P<name>{_NAME})(?=\s+(?:आहेत?|होतं|होते)(?![\u0900-\u0963])|[.!?।]|$)"
)
_HINDI_NAME = re.compile(
    rf"(?<!\S)(?:मेरा|तेरा|तुम्हारा|आपका|उसका|इनका|उनका|इनके)"
    rf"\s+नाम\s+(?P<name>{_NAME})(?=\s+(?:है|हैं|था)(?![\u0900-\u0963])|[.!?।]|$)"
)
# These names also have dictionary meanings. Outside explicit introductions,
# only protect them when the surrounding words refer to a person.
_AMBIGUOUS_NAMES = {
    "दीपक": "Deepak", "आशा": "Asha", "किरण": "Kiran", "प्रकाश": "Prakash",
    "पूजा": "Pooja", "सुमन": "Suman", "चंदन": "Chandan", "कमल": "Kamal",
    "आनंद": "Anand", "विकास": "Vikas", "विश्वास": "Vishwas", "विजय": "Vijay",
    "शांती": "Shanti", "ज्योती": "Jyoti", "कल्पना": "Kalpana", "प्रेम": "Prem",
    "वर्षा": "Varsha", "चेतना": "Chetana", "रोशनी": "Roshni",
}
_ROMAN_SPELLINGS = {
    **_AMBIGUOUS_NAMES,
    "हर्षद": "Harshad", "कुलकर्णी": "Kulkarni", "पाटील": "Patil",
    "पियूष": "Piyush", "पियुष": "Piyush", "देशमुख": "Deshmukh", "ओंकार": "Omkar",
}
_ROMAN_NAMES = {name.casefold() for name in _ROMAN_SPELLINGS.values()}
_AMBIGUOUS = "|".join(_AMBIGUOUS_NAMES)
_MARATHI_PERSON = (
    re.compile(
        rf"(?<!\S)(?:मी|तो|ती|हे\s+माझे\s+मित्र|ही\s+माझी\s+मैत्रीण)\s+"
        rf"(?P<name>{_AMBIGUOUS})(?=\s+आहेत?(?![\u0900-\u0963]))"
    ),
    re.compile(
        rf"(?<!\S)(?P<name>{_AMBIGUOUS})ला\s+(?:फोन|कॉल|भेटायला|भेटण्यासाठी|भेटलो|भेटले)"
        rf"(?![\u0900-\u0963])"
    ),
)


def is_known_name(text):
    name = text.strip().strip(".,!?।").casefold()
    return name in _ROMAN_SPELLINGS or name in _ROMAN_NAMES


@lru_cache(maxsize=1)
def _romanizer():
    from uroman import Uroman

    return Uroman(cache_size=0)


def _render_name(name, target):
    if target != "en":
        return name
    words = name.split()
    return " ".join(
        _ROMAN_SPELLINGS.get(word)
        or (_romanizer().romanize_string(word, lcode="mar").capitalize() if not word.isascii() else word)
        for word in words
    )


def mask_names(text, source, target):
    patterns = (
        (_MARATHI_NAME, *_MARATHI_PERSON) if source == "mr" else
        (_HINDI_NAME,) if source == "hi" and target == "mr" else ()
    )
    spans = sorted({
        match.span("name")
        for pattern in patterns
        for match in pattern.finditer(text)
        if not (_QUESTION_WORDS & set(match["name"].lower().split()))
    })
    if not spans:
        return text, {}
    prefix = "ZXQNAME"
    while prefix.casefold() in text.casefold():
        prefix = "X" + prefix
    pieces = []
    names = {}
    end = 0
    for start, stop in spans:
        if start < end:
            continue
        key = prefix if len(spans) == 1 else f"{prefix}{len(names) + 1}"
        names[key] = _render_name(text[start:stop], target)
        pieces.extend((text[end:start], key))
        end = stop
    pieces.append(text[end:])
    return "".join(pieces), names


def restore_names(text, names):
    remaining = text
    for marker, name in names.items():
        pattern = re.compile(rf"(?<![A-Za-z0-9]){re.escape(marker)}(?![A-Za-z0-9])", re.IGNORECASE)
        text, count = pattern.subn(lambda _: name, text)
        if count != 1:
            return None
        remaining = pattern.sub("", remaining)
    return text if any(char.isalpha() for char in remaining) else None
