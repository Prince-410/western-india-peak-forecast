"""State holidays for 2019-2027, written once to data/holidays.csv.

The dates come from the open-source `holidays` package, then data/holiday_fixes.csv corrects the
ones that differ from the states' own lists. All of these dates are announced before the year
starts, so using them never looks ahead. Run `python -m peakcast.sources.holidays` to rebuild.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from peakcast import config, store

YEARS = range(2019, 2028)
COLUMNS = ("date", "state", "festival", "name")

# Our short names for the package's festival names.
FESTIVALS = {
    "Uttarayan": "uttarayan",
    "Republic Day": "republic_day",
    "Chhatrapati Shivaji Maharaj's Birthday": "shivaji_jayanti",
    "Maha Shivaratri": "shivratri",
    "Holi": "holi",
    "Eid al-Fitr": "eid_fitr",
    "Gudi Padwa": "gudi_padwa",
    "Cheti Chand": "gudi_padwa",
    "Ram Navami": "ram_navami",
    "Mahavira's Birthday": "mahavir_jayanti",
    "Dr. B. R. Ambedkar's Birthday": "ambedkar_jayanti",
    "Good Friday": "good_friday",
    "Maharashtra Day": "may_day",
    "Lord Shri Parshuram's Birthday": "parshuram_jayanti",
    "Buddha Purnima": "buddha_purnima",
    "Eid al-Adha": "eid_adha",
    "Ashura": "muharram",
    "Independence Day": "independence_day",
    "Raksha Bandhan": "raksha_bandhan",
    "Janmashtami (Vaishnava)": "janmashtami",
    "Prophet's Birthday": "eid_milad",
    "Ganesh Chaturthi": "ganesh_chaturthi",
    "Samvatsari Day": "samvatsari",
    "Mahatma Gandhi's Birthday": "gandhi_jayanti",
    "Dussehra": "dussehra",
    "Diwali": "diwali",
    "Gujarati New Year": "diwali_new_year",
    "Diwali (Bali Pratipada)": "diwali_new_year",
    "Guru Nanak's Birthday": "guru_nanak",
    "Chhath Puja": "chhath",
    "Hareli": "hareli",
    "Hartalika Teej": "teej",
    "Guru Ghasidas's Birthday": "guru_ghasidas",
    "Saint Francis Xavier's Day": "st_francis_xavier",
    "Goa Liberation Day": "goa_liberation_day",
    "Christmas": "christmas",
}
CODES = {**config.STATE_CODES}


def _from_package() -> dict[tuple[str, str, date], str]:
    from holidays import country_holidays  # only needed when rebuilding the file

    found = {}
    for state, code in CODES.items():
        # "optional" catches festivals the package drops when they fall on a Sunday.
        for category in ("optional", "government", "public"):
            days = country_holidays(
                "IN", subdiv=code, years=YEARS, categories=(category,), language="en_US"
            )
            for day, names in days.items():
                for name in names.split("; "):
                    if name in FESTIVALS:
                        found[state, FESTIVALS[name], day] = name
    for year in YEARS:
        found["Goa", "may_day", date(year, 5, 1)] = "May Day"
        for state in config.STATES:
            found[state, "new_years_day", date(year, 1, 1)] = "New Year's Day"
    return found


def build() -> list[dict[str, str]]:
    found = _from_package()
    for fix in store.read_file(config.DATA / "holiday_fixes.csv"):
        wrong = (fix["state"], fix["festival"], date.fromisoformat(fix["package_date"]))
        right = (fix["state"], fix["festival"], date.fromisoformat(fix["official_date"]))
        if wrong in found:
            found[right] = found.pop(wrong)
        elif right not in found:
            raise ValueError(f"correction does not match the package any more: {fix}")

    # Some years the states celebrate Holi on two different days, and demand drops on both.
    # Those years get their own names, so that they are not averaged with ordinary ones.
    holi_days: dict[int, set[date]] = defaultdict(set)
    for _, festival, day in found:
        if festival == "holi":
            holi_days[day.year].add(day)
    for year, split in holi_days.items():
        if len(split) == 1:
            continue
        first, second = sorted(split)
        if second - first != timedelta(days=1):
            raise ValueError(f"Holi dates for {year} are not next to each other: {sorted(split)}")
        for state in config.STATES:
            for day, festival in ((first, "holi_split_first"), (second, "holi_split_second")):
                official = found.pop((state, "holi", day), None)
                found[state, festival, day] = (
                    "Holi" if official else "Holi (official in neighbouring states)"
                )
    return [
        {"date": day.isoformat(), "state": state, "festival": festival, "name": name}
        for (state, festival, day), name in sorted(
            found.items(), key=lambda item: (item[0][2], item[0][0], item[0][1])
        )
    ]


if __name__ == "__main__":
    rows = build()
    store.write_file(config.DATA / "holidays.csv", COLUMNS, rows)
    print(f"{len(rows)} holidays written")
