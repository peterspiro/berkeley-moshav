#!/usr/bin/env python3
"""
Counts the changed and cancelled occurrences ("exceptions") of the
recurring events on the signed-in account's calendars. It's a read-only
report, for working out why guests who don't use Google Calendar get many
emails about one recurring event.

Google Calendar shows a Google account a recurring event as one event, and
emails it once when it's invited, changed, or uninvited. Anyone else (an
address at another domain, or a Google Group's members there) gets
standard calendar emails instead: one for the series, and one more for
each occurrence that differs from it (a changed time, title,
description, location, guest list, guest's response, or Zoom or Meet
link) or was cancelled. So adding a Google Group to a series with 300 changed
occurrences sends its non-Google members about 300 invitations, and
removing it sends about 300 cancellations.

For each series with exceptions (on every calendar, or those given with
-c, and only those whose titles contain -t), it shows how many of its
occurrences from today on are changed or cancelled, how far ahead they
go, what differs in them from the series, and when they were last
changed (by month), most exceptions first. -v lists each exception, with
whose responses differ, and for one that differs in nothing it compares
("other"), the event fields that differ.

Nothing is changed. It asks Google only to view calendars ("See and
download any calendar you can access using your Google Calendar"); the
scripts' saved sign-in, which can also edit them, serves it too.
"""

import argparse
import datetime
import sys
from collections import Counter
from dataclasses import dataclass, field

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from util.google_group_utils import DEFAULT_CLIENT_SECRETS_PATH, get_credentials

SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]

# What can differ in an occurrence, in the order they're shown.
DIFFERENCES = ("cancelled", "time", "title", "description", "location", "guests",
               "responses", "Zoom or Meet link", "other")

# Event fields that tell occurrences apart, or that differences() compares;
# other_fields() names the rest that differ.
_NOT_OTHER_FIELDS = {"id", "etag", "htmlLink", "iCalUID", "recurringEventId",
                     "originalStartTime", "recurrence", "created", "updated", "start", "end",
                     "status", "summary", "description", "location", "attendees",
                     "conferenceData"}


def _is_builtin(calendar_id: str) -> bool:
    """Google's holiday, birthday, and week-number calendars."""
    return calendar_id.endswith("group.v.calendar.google.com") or "#contacts@" in calendar_id


def _when(t: dict | None) -> datetime.datetime | datetime.date | None:
    """An event's start, end, or originalStartTime, parsed."""
    if not t:
        return None
    if t.get("dateTime"):
        return datetime.datetime.fromisoformat(t["dateTime"].replace("Z", "+00:00"))
    if t.get("date"):
        return datetime.date.fromisoformat(t["date"])
    return None


def _day(t: dict | None) -> datetime.date | None:
    when = _when(t)
    return when.date() if isinstance(when, datetime.datetime) else when


def _duration(event: dict) -> datetime.timedelta | None:
    start, end = _when(event.get("start")), _when(event.get("end"))
    if start is None or end is None or type(start) is not type(end):
        return None
    return end - start


def _guests(event: dict) -> set[str]:
    return {a["email"].lower() for a in event.get("attendees", []) if a.get("email")}


def _responses(event: dict) -> dict[str, str]:
    return {a["email"].lower(): a.get("responseStatus", "needsAction")
            for a in event.get("attendees", []) if a.get("email")}


def response_changes(series: dict | None, occurrence: dict) -> list[str]:
    """ "address: response" for each guest of both the series and the
    occurrence whose response to the occurrence differs from theirs to the
    series."""
    if series is None or occurrence.get("status") == "cancelled":
        return []
    before, after = _responses(series), _responses(occurrence)
    return [f"{email}: {after[email]}" for email in sorted(after)
            if email in before and after[email] != before[email]]


def other_fields(series: dict | None, occurrence: dict) -> list[str]:
    """The event fields, besides those differences() compares and those
    every occurrence has its own of, that differ between the series and the
    occurrence (or that only one of them has)."""
    if series is None or occurrence.get("status") == "cancelled":
        return []
    keys = (set(series) | set(occurrence)) - _NOT_OTHER_FIELDS
    return sorted(k for k in keys if series.get(k) != occurrence.get(k))


def _meeting_links(event: dict) -> set[str]:
    return {e.get("uri", "") for e in (event.get("conferenceData") or {}).get("entryPoints", [])}


def differences(series: dict | None, occurrence: dict) -> list[str]:
    """What differs in an exception (an occurrence with "recurringEventId")
    from its series, as names from DIFFERENCES. A cancelled occurrence is
    just "cancelled"; one whose series isn't known, "other"."""
    if occurrence.get("status") == "cancelled":
        return ["cancelled"]
    if series is None:
        return ["other"]
    found = []
    if (_when(occurrence.get("start")) != _when(occurrence.get("originalStartTime"))
            or _duration(occurrence) != _duration(series)):
        found.append("time")
    if (occurrence.get("summary") or "") != (series.get("summary") or ""):
        found.append("title")
    if (occurrence.get("description") or "") != (series.get("description") or ""):
        found.append("description")
    if (occurrence.get("location") or "") != (series.get("location") or ""):
        found.append("location")
    if _guests(occurrence) != _guests(series):
        found.append("guests")
    if response_changes(series, occurrence):
        found.append("responses")
    if _meeting_links(occurrence) != _meeting_links(series):
        found.append("Zoom or Meet link")
    return found or ["other"]


@dataclass
class SeriesReport:
    title: str
    recurrence: list[str]
    guests: int
    # (original day, differences, last changed, details) of each exception
    # from today on; details are its response_changes(), and for an "other"
    # one, its other_fields().
    exceptions: list[tuple[datetime.date, list[str], str, list[str]]] = field(
        default_factory=list)
    past: int = 0  # exceptions before today

    @property
    def cancelled(self) -> int:
        return sum(1 for _, diffs, _, _ in self.exceptions if diffs == ["cancelled"])

    def difference_counts(self) -> Counter:
        return Counter(d for _, diffs, _, _ in self.exceptions for d in diffs)

    def changed_months(self) -> Counter:
        return Counter(updated[:7] for _, _, updated, _ in self.exceptions if updated)


def series_reports(events: list[dict], today: datetime.date,
                   title_filter: str | None = None) -> list[SeriesReport]:
    """One SeriesReport per recurring series in events (a calendar's events
    listed with singleEvents=False and showDeleted=True) that has
    exceptions from today on, most exceptions first; not deleted series. title_filter keeps
    only series whose title contains it (ignoring case)."""
    masters = {e["id"]: e for e in events if e.get("recurrence")}
    # Deleted series (listed with showDeleted) email no one: left out.
    deleted = {e["id"] for e in events if e.get("status") == "cancelled" and not e.get("recurringEventId")}
    reports: dict[str, SeriesReport] = {}
    for e in events:
        series_id = e.get("recurringEventId")
        if not series_id or series_id in deleted:
            continue
        master = masters.get(series_id)
        title = (master or e).get("summary") or "(untitled)"
        if title_filter and title_filter.lower() not in title.lower():
            continue
        report = reports.get(series_id)
        if report is None:
            report = reports[series_id] = SeriesReport(
                title=title, recurrence=(master or {}).get("recurrence", []),
                guests=len(_guests(master or {})))
        day = _day(e.get("originalStartTime"))
        if day is None or day < today:
            report.past += 1
            continue
        diffs = differences(master, e)
        details = response_changes(master, e)
        if diffs == ["other"]:
            details += [f"fields: {', '.join(other_fields(master, e)) or 'none'}"]
        report.exceptions.append((day, diffs, e.get("updated", ""), details))
    found = [r for r in reports.values() if r.exceptions]
    for r in found:
        r.exceptions.sort(key=lambda x: x[0])
    return sorted(found, key=lambda r: (-len(r.exceptions), r.title.lower()))


def format_report(r: SeriesReport, verbose: bool = False) -> list[str]:
    """The lines that show a SeriesReport."""
    n = len(r.exceptions)
    lines = [f'  "{r.title}": {n} exception{"s" if n != 1 else ""} from today on'
             f" ({r.cancelled} cancelled), the last on {r.exceptions[-1][0]};"
             f" {r.past} before today; {r.guests} guest{'s' if r.guests != 1 else ''}"]
    if r.recurrence:
        lines.append(f"    repeats: {' '.join(r.recurrence)}")
    counts = r.difference_counts()
    lines.append("    differ in: " + ", ".join(
        f"{d} {counts[d]}" for d in DIFFERENCES if counts[d]))
    months = r.changed_months()
    if months:
        lines.append("    last changed: " + ", ".join(
            f"{m} ({months[m]})" for m in sorted(months)))
    if verbose:
        for day, diffs, updated, details in r.exceptions:
            extra = f"  [{'; '.join(details)}]" if details else ""
            lines.append(f"      {day}  {', '.join(diffs)}  (changed {updated[:10] or '?'})"
                         + extra)
    return lines


def list_calendars(calendar_service) -> list[dict]:
    """[{"id", "name"}] for every calendar on the signed-in account's list
    but Google's built-in ones and ones shared as free/busy only."""
    calendars = []
    page_token = None
    while True:
        resp = calendar_service.calendarList().list(pageToken=page_token).execute()
        for c in resp.get("items", []):
            if _is_builtin(c["id"]) or c.get("accessRole") == "freeBusyReader":
                continue
            calendars.append({"id": c["id"],
                              "name": c.get("summaryOverride") or c.get("summary") or c["id"]})
        page_token = resp.get("nextPageToken")
        if not page_token:
            return calendars


def list_events(calendar_service, calendar_id: str) -> list[dict]:
    """Every event on the calendar, each series once plus its exceptions."""
    events = []
    page_token = None
    while True:
        resp = calendar_service.events().list(
            calendarId=calendar_id, singleEvents=False, showDeleted=True,
            maxResults=2500, pageToken=page_token).execute()
        events += resp.get("items", [])
        page_token = resp.get("nextPageToken")
        if not page_token:
            return events


def main(calendar_prefixes: list[str], title_filter: str | None, verbose: bool,
         credentials_path: str) -> None:
    creds = get_credentials(credentials_path, SCOPES)
    calendar_service = build("calendar", "v3", credentials=creds)
    calendars = list_calendars(calendar_service)
    if calendar_prefixes:
        wanted = [p.lower() for p in calendar_prefixes]
        calendars = [c for c in calendars
                     if any(c["name"].lower().startswith(p) or c["id"].lower().startswith(p)
                            for p in wanted)]
        if not calendars:
            sys.exit("Error: no calendar on the account's list has a name or ID starting "
                     f"with {' or '.join(calendar_prefixes)}.")
    today = datetime.date.today()
    total = 0
    for c in sorted(calendars, key=lambda c: c["name"].lower()):
        try:
            events = list_events(calendar_service, c["id"])
        except HttpError as err:
            print(f"{c['name']}: can't read its events ({err.reason})")
            continue
        reports = series_reports(events, today, title_filter)
        if not reports:
            continue
        print(f"{c['name']} ({c['id']})")
        for r in reports:
            print("\n".join(format_report(r, verbose)))
            total += len(r.exceptions)
        print()
    print(f"{total} exception{'s' if total != 1 else ''} from today on, "
          f"on {len(calendars)} calendar{'s' if len(calendars) != 1 else ''} looked at.")


def cli():
    parser = argparse.ArgumentParser(
        description="Count the changed and cancelled occurrences of recurring events, "
                    "each of which Google emails separately to non-Google guests.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "-c", "--calendar", metavar="PREFIX", action="append", default=[],
        help="Only calendars whose name or ID starts with this (ignoring case); "
             "may be given more than once. Every calendar on the account's list if none",
    )
    parser.add_argument(
        "-t", "--title", metavar="TEXT",
        help="Only recurring events whose title contains this (ignoring case)",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="List each exception's date, what differs (with whose responses, and for "
             "'other', which fields), and when it was last changed",
    )
    args = parser.parse_args()
    if not DEFAULT_CLIENT_SECRETS_PATH.exists():
        sys.exit(
            f"Error: credentials file not found: {DEFAULT_CLIENT_SECRETS_PATH}\n"
            "Download a Desktop OAuth 2.0 client JSON from Google Cloud Console."
        )
    main(args.calendar, args.title, args.verbose, str(DEFAULT_CLIENT_SECRETS_PATH))


if __name__ == "__main__":
    cli()
