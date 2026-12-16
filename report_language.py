"""Per-report English/German presentation without changing the process locale.

SPDX-License-Identifier: GPL-3.0-or-later
"""

import re


REPORT_LANGUAGES = (("en", "English"), ("de", "Deutsch"))

_GERMAN = {
    "Track Table": "Streckentabelle", "Overview Map": "Übersichtskarte",
    "Unassigned photos": "Fotos ohne zugeordnete Etappe",
    "Track summary": "Streckenübersicht", "Overview": "Übersicht", "Track": "Strecke",
    "No.": "Nr.", "Sources and licences": "Quellen und Lizenzen",
    "Sort Order": "Sortiernr.", "Track No.": "Streckennr.", "Row": "Zeile",
    "Show": "Sichtbar", "Name": "Name", "Date": "Datum",
    "Count": "Zählt",
    "Length": "Länge", "Duration": "Dauer", "Sum": "Summe", "Distance": "Distanz",
    "Speed": "Tempo", "avg": "Ø", "mov": "in Bew.", "Ascent": "Aufstieg", "Descent": "Abstieg",
    "Points": "Punkte", "Total": "Gesamt", "Average": "Mittel", "N/A": "k. A.",
    "yes": "ja", "no": "nein", "Page {page} of {total}": "Seite {page} von {total}",
    "Hidden tracks: gray rows and dashed gray routes; excluded from totals, averages and cumulative distance.":
        "Ausgeblendete Strecken: grau und gestrichelt; nicht in Summen, Mittelwerten und Gesamtdistanz enthalten.",
    "Gray rows and dashed routes do not count in totals, averages or cumulative distance.":
        "Graue Zeilen und gestrichelte Strecken zählen nicht zu Summen, Mittelwerten und Gesamtdistanz.",
    "Hiking": "Wandern", "Pilgrimage": "Pilgern", "Bike": "Fahrrad", "Horse": "Reiten",
    "Car": "Auto", "Bus": "Bus", "Train": "Bahn", "Metro": "U-Bahn", "Airplane": "Flugzeug",
    "Rest": "Ruhetag", "Sightseeing": "Besichtigung",
    "Avg. speed": "Ø-Tempo", "Moving speed": "Tempo in Bew.",
    "Speed in motion": "Tempo in Bewegung", "Asc.": "Aufst.", "Desc.": "Abst.",
    "Len.": "Länge", "Dur.": "Dauer", "Mov. speed": "Tempo in Bew.",
    "Journey distance": "Reisedistanz", "Distance to anchor": "Zum Bezugspunkt",
    "Time": "Zeit", "Dist.": "Dist.", "Avg.": "Ø", "Mov.": "In Bew.",
    "Height": "Höhe", "Place": "Ort", "Weather": "Wetter",
    "Sun": "Sonne", "Partly cloudy": "Heiter", "Cloud": "Wolkig", "Fog": "Nebel",
    "Rain": "Regen", "Snow": "Schnee", "Storm": "Gewitter",
    "Historical estimates": "Historische Schätzwerte",
    "Weather estimates at checkpoints, condensed and formatted for this report.":
        "Historische Wetterschätzwerte an Wegmarken, für diesen Bericht gekürzt und formatiert.",
    "1 checkpoint omitted to fit this page.": "1 Wegmarke aus Platzgründen ausgelassen.",
    "{count} checkpoints omitted to fit this page.": "{count} Wegmarken aus Platzgründen ausgelassen.",
    "1 track": "1 Strecke", "{count} tracks": "{count} Strecken",
    "Elevation profile": "Höhenprofil", "Route map": "Streckenkarte",
    "Start": "Start", "End": "Ziel",
    "Photo report": "Fotobericht", "Adventure report": "Reisebericht",
    "Stage": "Etappe", "Stage {number}": "Etappe {number}",
    "Unnumbered stage": "Etappe ohne Nummer", "Date unknown": "Datum unbekannt",
    "Day before": "Vortag", "Day after": "Folgetag",
    "{section} (continued)": "{section} (Fortsetzung)",
}

_MONTHS = {
    "en": "January February March April May June July August September October November December".split(),
    "de": "Januar Februar März April Mai Juni Juli August September Oktober November Dezember".split(),
}


def report_language(value):
    return "de" if value == "de" else "en"


def report_text(language, message, **values):
    text = _GERMAN.get(message, message) if language == "de" else message
    return text.format(**values) if values else text


def report_decimal(language, text):
    return text.replace(".", ",") if language == "de" else text


def report_weather(language, text):
    return re.sub(r"(?<=\d)\.(?=\d)", ",", text) if language == "de" else text


def report_date(language, value, *, long=False, time=False):
    local = value.astimezone()
    if long:
        separator = ". " if language == "de" else " "
        return f"{local.day}{separator}{_MONTHS[report_language(language)][local.month - 1]} {local.year}"
    text = local.strftime("%d.%m.%Y" if language == "de" else "%Y-%m-%d")
    return text + local.strftime(" %H:%M") if time else text


def report_heading_date(language, value):
    return value.astimezone().strftime("%d.%m.%Y" if language == "de" else "%m/%d/%Y")


def report_duration(language, seconds, *, inline=False):
    if seconds is None:
        return report_text(language, "N/A")
    hours, minutes = divmod(max(0, int(seconds // 60)), 60)
    if hours >= 24:
        days, hours = divmod(hours, 24)
        day = "T" if language == "de" else "d"
        return f"{days} {day} {hours} h" if inline else f"{days}{day} {hours}h"
    return f"{hours} h {minutes:02} min" if inline else f"{hours}h {minutes:02}m"


def report_day_suffix(language):
    return "T" if language == "de" else "d"
