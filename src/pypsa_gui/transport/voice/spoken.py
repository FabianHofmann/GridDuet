"""Turn the Markdown of an answer into sentences to speak.

The voice misreads many numbers in digits, such as 1,250. In words, it reads them right.
"""

import re
from collections.abc import Iterator

Language = str
"""`na` if it is neither English nor German. The voice then finds out by itself."""

COMMON = {
    "en": "the and is are was of to in it for with that this you not at on by from has "
    "there no what how can we be now have which do i",
    "de": "der die das und ist sind war von zu im für mit dass nicht sie ein "
    "eine auf bei aus hat den dem ich wir kann jetzt gibt kein keine wie nach",
}
TABLE = {
    "en": "The table is in the chat.",
    "de": "Die Tabelle steht im Chat.",
    "na": "",
}
MONTHS = {
    "en": "January February March April May June July August September October "
    "November December",
    "de": "Januar Februar März April Mai Juni Juli August September Oktober "
    "November Dezember",
}
UNITS = {
    "en": {
        "TWh": "terawatt hours",
        "GWh": "gigawatt hours",
        "MWh": "megawatt hours",
        "kWh": "kilowatt hours",
        "GW": "gigawatts",
        "MW": "megawatts",
        "kW": "kilowatts",
        "MVA": "M V A",
        "kV": "kilovolts",
        "km": "kilometres",
        "tCO2": "tonnes of C O two",
        "%": "percent",
        "€": "euros",
        "EUR": "euros",
    },
    "de": {
        "TWh": "Terawattstunden",
        "GWh": "Gigawattstunden",
        "MWh": "Megawattstunden",
        "kWh": "Kilowattstunden",
        "GW": "Gigawatt",
        "MW": "Megawatt",
        "kW": "Kilowatt",
        "MVA": "M V A",
        "kV": "Kilovolt",
        "km": "Kilometer",
        "tCO2": "Tonnen C O zwei",
        "%": "Prozent",
        "€": "Euro",
        "EUR": "Euro",
    },
}
PER = {
    "en": {
        "TWh": "terawatt hour",
        "GWh": "gigawatt hour",
        "MWh": "megawatt hour",
        "kWh": "kilowatt hour",
        "GW": "gigawatt",
        "MW": "megawatt",
        "kW": "kilowatt",
        "km": "kilometre",
        "h": "hour",
        "a": "year",
        "t": "tonne",
    },
    "de": {
        "TWh": "Terawattstunde",
        "GWh": "Gigawattstunde",
        "MWh": "Megawattstunde",
        "kWh": "Kilowattstunde",
        "GW": "Gigawatt",
        "MW": "Megawatt",
        "kW": "Kilowatt",
        "km": "Kilometer",
        "h": "Stunde",
        "a": "Jahr",
        "t": "Tonne",
    },
}
AFTER_NUMBER = {
    "en": {"h": "hours", "t": "tonnes", "Hz": "hertz", "°C": "degrees", "$": "dollars"},
    "de": {"h": "Stunden", "t": "Tonnen", "Hz": "Hertz", "°C": "Grad", "$": "Dollar"},
}
"""Without a number, these can mean something else."""
BETWEEN = {"en": " per ", "de": " pro "}
MILLIONS = {
    "en": {
        "million": "million",
        "billion": "billion",
        "bn": "billion",
        "M": "million",
        "k": "thousand",
    },
    "de": {
        "Millionen": "Millionen",
        "Milliarden": "Milliarden",
        "Million": "Millionen",
        "Milliarde": "Milliarden",
        "Mio.": "Millionen",
        "Mrd.": "Milliarden",
        "Tsd.": "Tausend",
    },
}

SHORT = "".join(
    rf"(?<!\b{word})"
    for word in (
        "Mio",
        "Mrd",
        "Tsd",
        "ca",
        "bzw",
        "usw",
        "vs",
        "approx",
        "No",
        "Nr",
        "Dr",
        "max",
        "min",
        "inkl",
        "exkl",
        "ggf",
        "evtl",
        "etc",
    )
)
"""A dot after these does not end a sentence."""
# Nor does one after a day, as in "am 15. Januar".
SENTENCE = re.compile(
    rf"(?:(?<=\w\w)(?<!\b\d\d){SHORT}|(?<=[%€)*`\"]))[.!?…:][*_)\"]*\s|\n"
)
NUMBER = re.compile(r"(?<![\w.,])([-−–+])?(\d+(?:[.,]\d+)*)")  # noqa: RUF001
PARTS = re.compile(r"\d+|[.,]")
POWER = re.compile(r"(?<![\w.,])\d+(?:\.\d+)?[eE][+-]?\d+\b")
SPACED = re.compile(r"(?<![\w.,])[1-9]\d{0,2}(?:[\u00a0\u2009\u202f]\d{3})+(?!\d)")
SPACED_WITH_UNIT = re.compile(
    r"(?<![\w.,])[1-9]\d{0,2}(?: \d{3})+(?=\s?(?:[TGMk]Wh?|MVA|€|EUR)\b)"
)
ORDINAL = re.compile(r"\b(\d+)(?:st|nd|rd|th)\b")
DATE = re.compile(r"\b(\d{4})-(\d\d)-(\d\d)\b")
TIME = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)(?::00)?\b(?:\s*Uhr\b)?")


def guess_language(text: str) -> Language:
    words = re.findall(r"[^\W\d_]+", text.lower())
    found = {
        language: sum(word in common.split() for word in words)
        for language, common in COMMON.items()
    }
    best = max(found, key=lambda language: found[language])
    share = found[best] / max(len(words), 1)
    is_sure = share > 0.12 and (found[best] > 1 or share > 0.3)
    return best if is_sure and found[best] > min(found.values()) else "na"


def in_words(number: float, language: Language, ordinal: bool = False) -> str:
    from num2words import num2words

    kind = "ordinal" if ordinal else "cardinal"
    return str(num2words(number, lang=language, to=kind)).replace(",", "")


def read_number(text: str, language: Language) -> str:
    """What 1,250 and 1.250 mean depends on the language, but not what 85.4 means."""
    thousands, decimal = (".", ",") if language == "de" else (",", ".")
    groups = rf"[1-9]\d{{0,2}}(?:\{thousands}\d{{3}})+(?:\{decimal}\d+)?"
    if re.fullmatch(groups, text):
        text = text.replace(thousands, "").replace(",", ".")
    elif re.fullmatch(r"\d+[.,]\d+", text):
        text = text.replace(",", ".")
    elif not text.isdigit():
        # A list such as 1,2,3 or a version such as 1.35.2.
        point = {"en": " point ", "de": " Punkt "}[language]
        return "".join(
            {".": point, ",": ", "}.get(part) or in_words(int(part), language)
            for part in PARTS.findall(text)
        )
    return in_words(float(text) if "." in text else int(text), language)


def one_million(found: re.Match[str]) -> str:
    return "eine Million" if found[1] == "ion" else "eine Milliarde"


def spell_numbers(text: str, language: Language) -> str:
    def name_day(year: int, month: int, day: int) -> str | None:
        if not (1 <= month <= 12 and 1 <= day <= 31):
            return None
        name = MONTHS[language].split()[month - 1]
        nth = in_words(day, language, ordinal=True)
        spelled = f"{name} {nth}" if language == "en" else f"{nth}n {name}"
        return f"{spelled} {in_words(year, language)}"

    def date(found: re.Match[str]) -> str:
        return name_day(int(found[1]), int(found[2]), int(found[3])) or found[0]

    def german_date(found: re.Match[str]) -> str:
        return name_day(int(found[3]), int(found[2]), int(found[1])) or found[0]

    def day(found: re.Match[str]) -> str:
        return in_words(int(found[1]), language, ordinal=True) + "n"

    def power(found: re.Match[str]) -> str:
        value = float(found[0])
        return f"{value:.0f}" if value.is_integer() else f"{value:f}".rstrip("0")

    def time(found: re.Match[str]) -> str:
        hour, minute = in_words(int(found[1]), language), int(found[2])
        after = in_words(minute, language) if minute else ""
        if language == "de":
            hour = "ein" if hour == "eins" else hour
            return f"{hour} Uhr {after}".strip()
        return f"{hour} {after or "o'clock"}"

    def number(found: re.Match[str]) -> str:
        sign = "minus " if found[1] in {"-", "−", "–"} else ""  # noqa: RUF001
        return sign + read_number(found[2], language)

    text = re.sub(r"(?<=\d-\d\d)T(?=\d\d:)", " ", text)
    text = DATE.sub(date, text)
    if language == "de":
        text = re.sub(r"\b(\d\d?)\.\s?(\d\d?)\.\s?(\d{4})\b", german_date, text)
        months = MONTHS["de"].replace(" ", "|")
        text = re.sub(rf"\b(\d\d?)\.(?=\s(?:{months})\b)", day, text)
        # One is "ein" or "eine" before what it counts.
        text = re.sub(r"(?<![\w.,])1 Mill(ion|iard)en\b", one_million, text)
        text = re.sub(r"(?<![\w.,])1(?= \w+(?:stunde|Stunde|Tonne)\b)", "eine", text)
        text = re.sub(
            r"(?<![\w.,])1(?= (?:\w+watt|Kilo\w+|Euro|Prozent)\b)", "ein", text
        )
    else:
        text = ORDINAL.sub(
            lambda found: in_words(int(found[1]), language, ordinal=True), text
        )
    text = TIME.sub(time, POWER.sub(power, text))
    # A range such as 10-20, and a name such as Line3.
    text = re.sub(
        r"(?<=\d)\s?[-–]\s?(?=\d)",  # noqa: RUF001
        " to " if language == "en" else " bis ",
        text,
    )
    text = re.sub(r"(?<=[^\W\d_])[-_]?(?=\d)", " ", text)
    text = NUMBER.sub(number, text)
    return text


def spell_units(text: str, language: Language) -> str:
    units, per = UNITS[language], PER[language]

    def spell(found: re.Match[str]) -> str:
        first = found["unit"]
        amount = MILLIONS[language].get(found["times"] or "")
        words = [found["number"], amount, (units | AFTER_NUMBER[language])[first]]
        spelled = " ".join(word for word in words if word)
        for part in (found["per"] or "").split("/")[1:]:
            spelled += BETWEEN[language] + per.get(part, part)
        return spelled

    text = SPACED_WITH_UNIT.sub(lambda found: found[0].replace(" ", ""), text)
    text = text.replace("CO₂", "CO2").replace("t CO2", "tCO2")
    times = "|".join(map(re.escape, MILLIONS[language]))
    text = re.sub(
        rf"([€$])\s?(\d[\d.,]*\d|\d)(\s?(?:{times})(?!\w))?", r"\2\3 \1", text
    )
    names = "|".join(map(re.escape, sorted(units, key=len, reverse=True)))
    counted = units | AFTER_NUMBER[language]
    all_names = "|".join(map(re.escape, sorted(counted, key=len, reverse=True)))
    pattern = (
        rf"(?P<number>\d)\s?(?:(?P<times>{times})\s?)?(?P<unit>{all_names})"
        r"(?P<per>(?:/[A-Za-z]+)*)(?!\w)"
    )
    text = re.sub(pattern, spell, text)
    for unit, singular in per.items():
        text = re.sub(
            rf"(?<![\w.,])1 {counted.get(unit, singular)}\b", f"1 {singular}", text
        )
    # Without a number, as in "in MW" or "the price in €/MWh".
    text = re.sub(
        rf"(?<![\w/])(?P<number>)(?P<times>)(?P<unit>{names})(?P<per>(?:/[A-Za-z]+)*)(?!\w)",
        spell,
        text,
    )
    return text.replace("CO2", "C O 2")


def plain(text: str) -> str:
    """Take the marks of Markdown away."""
    # These hold the thousands of a number together.
    text = SPACED.sub(lambda found: re.sub(r"\s", "", found[0]), text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^\s*(?:#+|[-*+]|\d+[.)]|>)\s+", "", text)
    text = re.sub(r"[*`~]+|(?<!\w)_+|_+(?!\w)", "", text)
    text = re.sub(r"\s*(?:→|->)\s*", ", ", text).replace("≈", "")
    text = text.replace("_", " ").replace("|", " ")
    return re.sub(r"\s+", " ", text).strip()


def speakable(text: str, language: Language) -> str:
    text = plain(text)
    if language in UNITS:
        text = spell_numbers(spell_units(text, language), language)
    return text if re.search(r"\w", text) else ""


class Reader:
    """Reads one answer while it is still being written."""

    def __init__(self, language: Language = "na") -> None:
        self.language = language
        """Of what was said before, for an answer that does not show its own."""
        self.read = 0
        self.in_code = False
        self.in_table = False

    def sentences(self, text: str, ended: bool) -> Iterator[tuple[str, Language]]:
        """Those that are complete since the last call, and their language."""
        if (guess := guess_language(text)) != "na":
            self.language = guess
        language = self.language
        while self.read < len(text):
            found = SENTENCE.search(text, self.read)
            line = text[text.rfind("\n", 0, self.read) + 1 :].lstrip()
            if line.startswith(("|", "```")) or self.in_code:
                # These are whole lines.
                end = text.find("\n", self.read)
                found = None
                stop = end + 1 if end >= 0 else None
            else:
                stop = found.end() if found else None
            if stop is None:
                if not ended:
                    return
                stop = len(text)
            part, self.read = text[self.read : stop], stop
            if line.startswith("```"):
                self.in_code = not self.in_code
                continue
            if self.in_code:
                continue
            is_table = line.startswith("|")
            is_new, self.in_table = is_table and not self.in_table, is_table
            if is_new and TABLE[language]:
                yield TABLE[language], language
            spoken = "" if is_table else speakable(part, language)
            if spoken:
                yield spoken, language
