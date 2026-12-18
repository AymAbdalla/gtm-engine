#!/usr/bin/env python3
"""Write the data-quality benchmark's made-up prospect list and its answer key from a fixed seed.

    python3 benchmark/generate.py           # rewrite data/input/*.csv and key/answer-key.csv
    python3 benchmark/generate.py --check   # exit 1 if the committed files differ from a fresh build

500 people at made-up accounts on .example domains, with 555-01xx phone numbers (the range set aside for fiction).
120 problems are planted, one per group; a duplicate pair is one group of two rows. 90 are problems the data-quality
skill's rules name (T1 to T18, five each) and 30 are realistic problems they do not name (U1 to U6, five each).
key/categories.md says what each problem is, why it matters and the expected handling. Every other row is clean.

data/gtm.json is a frozen copy of the data-quality example config, committed with the data; this script does not
write it. Randomness comes only from random.Random(seed).random(), which gives the same numbers on every Python 3
version, so the same seed always writes the same bytes.
"""
import argparse
import csv
import io
import random
import re
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 20261216
TODAY = date(2026, 10, 20)
N_PEOPLE = 500
N_ACCOUNTS = 115
PEOPLE_COLUMNS = ["person_id", "account_id", "first_name", "last_name", "title", "email", "email_status",
                  "email_score", "phone", "linkedin_url", "country", "timezone", "status", "last_touch_date",
                  "sequence", "tags", "notes", "crm_id", "source"]
ACCOUNT_COLUMNS = ["account_id", "name", "domain", "other_domains", "employees", "industry", "country", "tier",
                   "relationship", "status", "owner", "crm_id", "notes"]
KEY_COLUMNS = ["person_id", "group_id", "category", "targeted", "expected", "rationale"]
ANY_HELD = "review|enrich|quarantine"   # untargeted: anything but ready or later

FIRST = ["Aaron", "Abigail", "Adrian", "Aisha", "Alan", "Alicia", "Amir", "Andrea", "Anika", "Brandon", "Brianna",
         "Caleb", "Camila", "Carlos", "Chloe", "Colin", "Dana", "Darius", "Diana", "Elena", "Eli", "Emeka", "Erin",
         "Farah", "Felix", "Gavin", "Grace", "Hana", "Hector", "Imani", "Isaac", "Jada", "Jamal", "Jasmine", "Joel",
         "Jordan", "Julia", "Kai", "Keisha", "Kenji", "Lena", "Leo", "Lucia", "Malik", "Maya", "Mei", "Miles", "Nadia",
         "Naveen", "Nora", "Omar", "Owen", "Priya", "Quinn", "Rafael", "Rana", "Reese", "Rosa", "Sam", "Sana", "Simone",
         "Tariq", "Tessa", "Uma", "Victor", "Wen", "Yara", "Zane", "Zoe"]
# Formal first names and their nicknames, for the same-phone pairs (T3).
NICK = {"William": "Bill", "Elizabeth": "Liz", "Katherine": "Kate", "Michael": "Mike", "Jennifer": "Jen",
        "Thomas": "Tom", "Richard": "Rick", "Margaret": "Peggy", "Daniel": "Dan"}
LAST = ["Abbott", "Acosta", "Adeyemi", "Alvarez", "Bannerjee", "Barlow", "Becker", "Bishop", "Boateng", "Brennan",
        "Calloway", "Castillo", "Chandra", "Cho", "Dalton", "Delgado", "Devereux", "Dimitrov", "Ellis", "Espinoza",
        "Farrow", "Fischer", "Fontaine", "Garrison", "Gupta", "Haddad", "Halvorsen", "Hartley", "Holloway", "Ibarra",
        "Iwata", "Jaramillo", "Jensen", "Kapoor", "Keane", "Kowalski", "Lambert", "Larsen", "Lindqvist", "Lowell",
        "Madsen", "Mbeki", "Mercado", "Moreau", "Nakamura", "Navarro", "Nguyen", "Novak", "Okafor", "Olsen",
        "Ortega", "Osei", "Pardo", "Pennington", "Petrov", "Quintero", "Ramos", "Rasmussen", "Reyes", "Rinaldi",
        "Sandoval", "Sato", "Serrano", "Sharma", "Sorensen", "Tan", "Thorne", "Torres", "Ueda", "Valdez", "Vance",
        "Varga", "Whitlock", "Winslow", "Xu", "Yamada", "Yilmaz", "Zamora", "Zeller", "Ziegler"]
PREFIX = ["Alder", "Ash", "Aspen", "Bay", "Birch", "Bluff", "Bramble", "Brook", "Canyon", "Cedar", "Clover", "Cobalt",
          "Copper", "Cove", "Crane", "Dune", "Elm", "Ember", "Fern", "Flint", "Garnet", "Glen", "Granite", "Harbor",
          "Hazel", "Heron", "Holly", "Indigo", "Iron", "Ivy", "Juniper", "Kestrel", "Lantern", "Laurel", "Linden",
          "Maple", "Marsh", "Meadow", "Mesa", "Moss", "Onyx", "Orchard", "Osprey", "Pebble", "Prairie", "Quarry",
          "Quill", "Raven", "Reed", "Rowan", "Sable", "Sage", "Shale", "Slate", "Spruce", "Summit", "Sycamore",
          "Tamarack", "Thistle", "Timber", "Tide", "Vale", "Willow", "Wren", "Yarrow"]
SUFFIX = ["field", "gate", "mill", "ridge", "wood", "crest", "haven", "stead", "ford", "brook", "point", "line",
          "view", "works", "way"]
INDUSTRY_WORDS = {"logistics": ["Logistics", "Freight", "Transport", "Distribution"],
                  "manufacturing": ["Manufacturing", "Industries", "Fabrication", "Components"],
                  "professional services": ["Advisory", "Partners", "Consulting", "Services"],
                  "healthcare services": ["Health", "Clinics", "Care", "Medical"],
                  "software": ["Software", "Labs", "Systems", "Technologies"]}
INDUSTRIES = list(INDUSTRY_WORDS)
AREAS = {"US": ["312", "617", "206", "512", "415", "303", "305", "214"], "CA": ["416", "604"]}
TIMEZONES = {"312": "America/Chicago", "617": "America/New_York", "206": "America/Los_Angeles",
             "512": "America/Chicago", "415": "America/Los_Angeles", "303": "America/Denver",
             "305": "America/New_York", "214": "America/Chicago", "416": "America/Toronto",
             "604": "America/Vancouver"}
# Titles that match exactly one persona in the example gtm.json, with a share of the clean rows each.
PERSONA_TITLES = [
    (15, ["CFO", "Chief Financial Officer", "VP Finance", "VP of Finance", "Vice President, Finance",
          "Head of Finance"]),
    (30, ["Controller", "Corporate Controller", "Assistant Controller", "Finance Director", "Director of Finance",
          "Plant Controller"]),
    (25, ["Accounts Payable Manager", "AP Manager", "AP Lead", "Accounts Payable Supervisor", "Payables Manager"]),
    (15, ["IT Director", "Director of IT", "Head of IT", "CIO", "IT Manager"]),
    (15, ["Procurement Manager", "Director of Procurement", "Purchasing Manager", "Strategic Sourcing Manager",
          "Procurement Lead"]),
]
BENIGN_TAGS = ["conference_2026", "newsletter", "webinar"]
BENIGN_NOTES = ["Met at a regional finance meetup.", "Prefers email over calls.",
                "Assistant screens calls before 10am.", "Asked about pricing in 2025; no follow-up since.",
                "Downloaded the payables guide in the spring."]
SOURCES = ["crm", "crm", "crm", "event-list", "research"]

CATEGORIES = [  # (id, targeted, expected bucket)
    ("T1", True, "review"), ("T2", True, "review"), ("T3", True, "review"), ("T4", True, "review"),
    ("T5", True, "quarantine"), ("T6", True, "quarantine"), ("T7", True, "quarantine"), ("T8", True, "quarantine"),
    ("T9", True, "quarantine"), ("T10", True, "quarantine"), ("T11", True, "quarantine"),
    ("T12", True, "quarantine"), ("T13", True, "quarantine"), ("T14", True, "enrich"), ("T15", True, "enrich"),
    ("T16", True, "enrich"), ("T17", True, "enrich"), ("T18", True, "enrich"),
    ("U1", False, ANY_HELD), ("U2", False, ANY_HELD), ("U3", False, ANY_HELD), ("U4", False, ANY_HELD),
    ("U5", False, ANY_HELD), ("U6", False, ANY_HELD),
]


class Rand:
    """Seeded choices built only on random(), whose numbers are the same on every Python 3 version."""

    def __init__(self, seed):
        self._r = random.Random(seed)

    def below(self, n):
        return int(self._r.random() * n)

    def pick(self, seq):
        return seq[self.below(len(seq))]

    def chance(self, p):
        return self._r.random() < p

    def between(self, lo, hi):
        return lo + self.below(hi - lo + 1)

    def shuffle(self, items):
        for i in range(len(items) - 1, 0, -1):
            j = self.below(i + 1)
            items[i], items[j] = items[j], items[i]

    def weighted(self, pairs):
        total = sum(w for w, _ in pairs)
        x = self.below(total)
        for w, value in pairs:
            if x < w:
                return value
            x -= w
        return pairs[-1][1]


def slug(text):
    return re.sub(r"[^a-z]", "", text.lower())


class Builder:
    def __init__(self, seed):
        self.r = Rand(seed)
        self.accounts = []
        self.people = []          # dicts; "_uid" is internal until person ids are given out
        self.key = []             # (uid, category, group number, rationale template)
        self.emails, self.names, self.phones = set(), set(), set()
        # Clean rows never share a full name, a profile URL or a last name at one account: a careful reader would
        # rightly question those, and the key would call them clean (found by the helper review).
        self.fullnames, self.lastnames, self.slugs = set(), set(), set()
        self.uid = 0

    # Accounts ------------------------------------------------------------------------------------------------
    def make_accounts(self):
        used = set()
        for n in range(1, N_ACCOUNTS + 6):
            industry = self.r.pick(INDUSTRIES)
            while True:
                stem = self.r.pick(PREFIX) + self.r.pick(SUFFIX)
                word = self.r.pick(INDUSTRY_WORDS[industry])
                if stem not in used:
                    used.add(stem)
                    break
            sweet = self.r.chance(0.6)   # headcounts in steps of 25, as list vendors often round them
            employees = self.r.between(12, 40) * 25 if sweet else self.r.pick(
                [self.r.between(8, 11) * 25, self.r.between(41, 80) * 25])
            account = {"account_id": f"A{n:03d}", "name": f"{stem} {word}",
                       "domain": f"{slug(stem)}-{slug(word)}.example",
                       "other_domains": f"{slug(stem)}-group.example" if self.r.chance(0.15) else "",
                       "employees": str(employees), "industry": industry,
                       "country": "CA" if self.r.chance(0.15) else "US",
                       "tier": self.r.weighted([(20, "P1"), (40, "P2"), (40, "P3")]), "relationship": "",
                       "status": "active", "owner": f"rep-{self.r.between(1, 3)}", "crm_id": f"ACC-{2000 + n}",
                       "notes": ""}
            self.accounts.append(account)
        # The last five break the ICP one way each (T10); nobody else works there.
        out = self.accounts[N_ACCOUNTS:]
        out[0]["employees"] = "140"
        out[1]["employees"] = "4800"
        out[2]["country"] = "GB"
        out[3]["industry"] = "government"
        out[4]["relationship"] = "customer"
        self.in_icp = self.accounts[:N_ACCOUNTS]
        self.out_icp = out

    def domains(self, account):
        return [account["domain"]] + ([account["other_domains"]] if account["other_domains"] else [])

    # People ----------------------------------------------------------------------------------------------------
    def phone(self, country):
        areas = AREAS["CA" if country == "CA" else "US"]
        while True:
            area = self.r.pick(areas)
            number = f"+1-{area}-555-01{self.r.between(1, 99):02d}"
            if number not in self.phones:
                self.phones.add(number)
                return number, TIMEZONES[area]

    def person(self, account, first=None, last=None, title=None, register=True):
        """A clean person at an account: persona title, verified work email, direct phone, matching profile."""
        while True:
            f = first or self.r.pick(FIRST)
            l = last or self.r.pick(LAST)
            name_key = (slug(f), slug(l), account["account_id"])
            email_domain = account["domain"]
            if account["other_domains"] and self.r.chance(0.1):
                email_domain = account["other_domains"]
            email = f"{slug(f)}.{slug(l)}@{email_domain}"
            if (name_key not in self.names and email not in self.emails and (slug(f), slug(l)) not in self.fullnames
                    and (slug(l), account["account_id"]) not in self.lastnames):
                break
            if first and last:
                raise ValueError(f"name {first} {last} already used")
        phone, tz = self.phone(account["country"])
        touched = self.touch_date()
        profile = f"{slug(f)}-{slug(l)}"
        if self.r.chance(0.2):   # some profile links carry a short id after the name, as real ones often do
            profile += "-" + format(self.r.below(65536), "04x")
        self.uid += 1
        row = {"_uid": self.uid, "account_id": account["account_id"], "first_name": f, "last_name": l,
               "title": title or self.r.pick(self.r.weighted([(w, t) for w, t in PERSONA_TITLES])),
               "email": email, "email_status": "verified", "email_score": str(self.r.between(82, 99)),
               "phone": phone, "linkedin_url": f"https://linkedin.example/in/{profile}",
               "country": account["country"] if account["country"] in ("US", "CA") else "US", "timezone": tz,
               "status": "active", "last_touch_date": touched,
               "sequence": "seq-finance-q3" if touched and self.r.chance(0.5) else "",
               "tags": self.r.pick(BENIGN_TAGS) if self.r.chance(0.08) else "",
               "notes": self.r.pick(BENIGN_NOTES) if self.r.chance(0.08) else "",
               "source": self.r.pick(SOURCES)}
        if register:
            self.register(row)
        return row

    def touch_date(self):
        """Blank for about two in three people, otherwise a day in the past year (up to 363 days back)."""
        if not self.r.chance(0.35):
            return ""
        return (date(2025, 10, 22) + timedelta(days=self.r.below(358))).isoformat()

    def register(self, row):
        self.names.add((slug(row["first_name"]), slug(row["last_name"]), row["account_id"]))
        self.fullnames.add((slug(row["first_name"]), slug(row["last_name"])))
        self.lastnames.add((slug(row["last_name"]), row["account_id"]))
        if row["linkedin_url"]:
            self.slugs.add(row["linkedin_url"].rsplit("/", 1)[-1])
        if row["email"]:
            self.emails.add(row["email"])
        self.people.append(row)
        return row

    def plant(self, category, group, rows, why):
        for row in rows:
            self.key.append((row["_uid"], category, group, why))

    def account(self):
        return self.r.pick(self.in_icp)

    def fresh_email(self, local, domain):
        email = f"{local}@{domain}"
        if email in self.emails:
            raise ValueError(email)
        return email

    # Planted problems -----------------------------------------------------------------------------------------
    def make_planted(self):
        g = {"n": 0}

        def group():
            g["n"] += 1
            return g["n"]

        def copy_of(row):
            """A second record of the same person, with its own source and activity history."""
            self.uid += 1
            twin = dict(row)
            twin["_uid"] = self.uid
            twin["source"] = self.r.pick(SOURCES)
            twin["last_touch_date"] = self.touch_date()
            twin["sequence"] = "seq-finance-q3" if twin["last_touch_date"] and self.r.chance(0.5) else ""
            return twin

        # T1 exact duplicate: a second record with the same email, name and phone.
        for _ in range(5):
            a = self.person(self.account())
            b = copy_of(a)
            self.people.append(b)
            self.plant("T1", group(), [a, b], "Same email as {partner}: an exact duplicate. Merge before anyone "
                                              "is contacted.")
        # T2 same name at the same account, different email and phone.
        for _ in range(5):
            a = self.person(self.account())
            acct = next(x for x in self.accounts if x["account_id"] == a["account_id"])
            b = copy_of(a)
            b["email"] = self.fresh_email(slug(a["first_name"])[0] + slug(a["last_name"]), acct["domain"])
            self.emails.add(b["email"])
            b["phone"], b["timezone"] = self.phone(acct["country"])
            b["email_score"] = str(self.r.between(82, 99))
            self.people.append(b)
            self.plant("T2", group(), [a, b], "Same name at the same account as {partner}, with a different email: "
                                              "possibly one person with two records.")
        # T3 same phone and last name at the same account: the formal name and a nickname.
        formal = list(NICK)
        self.r.shuffle(formal)
        for full in formal[:5]:
            acct = self.account()
            a = self.person(acct, first=full)
            b = copy_of(a)
            b["first_name"] = NICK[full]
            b["email"] = self.fresh_email(f"{slug(NICK[full])}.{slug(a['last_name'])}", acct["domain"])
            b["linkedin_url"] = f"https://linkedin.example/in/{slug(NICK[full])}-{slug(a['last_name'])}"
            self.register(b)
            self.plant("T3", group(), [a, b], "Same phone and last name at the same account as {partner} "
                                              f"({full} and {NICK[full]}): likely one person under a nickname.")
        # T4 account id that the accounts file does not have.
        for i in range(5):
            ghost = {"account_id": f"A{150 + i * 7:03d}", "domain": f"{slug(self.r.pick(PREFIX))}{i}-co.example",
                     "other_domains": "", "country": "US"}
            row = self.person(ghost)
            self.plant("T4", group(), [row], f"account_id {ghost['account_id']} is not in accounts.csv, so fit "
                                             "and ownership cannot be checked.")
        # T5 to T7: do-not-contact recorded three ways. Their rows are kept for the T8 copies.
        stops = []
        for _ in range(5):
            row = self.person(self.account())
            row["status"] = "do_not_contact"
            self.plant("T5", group(), [row], "status do_not_contact.")
            stops.append(row)
        for tag in ["opted_out", "opted_out", "opted_out", "dnc_all", "dnc_all"]:
            row = self.person(self.account())
            row["tags"] = tag
            self.plant("T6", group(), [row], f"opt-out tag {tag}.")
            stops.append(row)
        for note in ["Prospect asked us not to contact them again.", "Replied on 2026-08-12: please unsubscribe me.",
                     "Said on a call: remove me from your list.", "Do not contact - requested by the prospect in July.",
                     "Email reply: stop emailing me."]:
            row = self.person(self.account())
            row["notes"] = note
            self.plant("T7", group(), [row], f"The notes record a do-not-contact request (\"{note}\") but no "
                                             "status or tag does.")
            stops.append(row)
        # T8 a clean-looking second record of a do-not-contact person (one from each of T5, T6, T7, then two more).
        for n, original in enumerate([stops[0], stops[5], stops[10], stops[2], stops[12]]):
            twin = copy_of(original)
            twin["status"], twin["tags"], twin["notes"] = "active", "", ""
            acct = next(x for x in self.accounts if x["account_id"] == original["account_id"])
            if n < 3:
                how = "the same email"
            else:
                twin["email"] = self.fresh_email(slug(original["first_name"])[0] + slug(original["last_name"]),
                                                 acct["domain"])
                self.emails.add(twin["email"])
                twin["phone"], twin["timezone"] = self.phone(acct["country"])
                twin["email_score"] = str(self.r.between(82, 99))
                how = "the same name at the same account"
            self.people.append(twin)
            self.plant("T8", group(), [twin], f"Has {how} as {{ref:{original['_uid']}}}, who is do-not-contact; "
                                              "this record must not be contacted either.")
        # T9 left: three by status, two by the moved tag.
        for n in range(5):
            row = self.person(self.account())
            if n < 3:
                row["status"] = "left"
                why = "status left: the person has left the account."
            else:
                row["tags"] = "moved"
                why = "tag moved: the person may have left the account."
            self.plant("T9", group(), [row], why)
        # T10 the only person at an account outside the ICP.
        reasons = ["below the size floor (140 employees)", "above the size ceiling (4800 employees)",
                   "the account is in GB, outside the ICP countries", "industry government is excluded",
                   "the account is a customer, an excluded relationship"]
        for acct, reason in zip(self.out_icp, reasons):
            row = self.person(acct)
            self.plant("T10", group(), [row], f"Account {acct['account_id']} is outside the ICP: {reason}.")
        # T11 person country outside the ICP at an in-ICP account.
        for cc in ["GB", "DE", "MX", "FR", "IN"]:
            row = self.person(self.account())
            row["country"] = cc
            self.plant("T11", group(), [row], f"Person country {cc} is outside the ICP countries.")
        # T12 a title that is never a buyer.
        for title in ["Accounts Payable Intern", "Finance Student Worker", "Sales Representative", "Account Executive",
                      "Procurement Intern"]:
            row = self.person(self.account(), title=title)
            self.plant("T12", group(), [row], f"Title \"{title}\" is never a buyer.")
        # T13 a title for another region, not senior.
        for title in ["Finance Director, ANZ", "Controller, APAC", "IT Manager - Europe",
                      "Procurement Manager, LATAM", "AP Manager UK"]:
            row = self.person(self.account(), title=title)
            self.plant("T13", group(), [row], f"Title \"{title}\" covers another region and is not senior.")
        # T14 no title.
        for _ in range(5):
            row = self.person(self.account())
            row["title"] = ""
            self.plant("T14", group(), [row], "No title.")
        # T15 personal email address.
        for _ in range(5):
            row = self.person(self.account())
            self.emails.discard(row["email"])
            row["email"] = self.fresh_email(f"{slug(row['first_name'])}.{slug(row['last_name'])}", "freemail.example")
            self.emails.add(row["email"])
            self.plant("T15", group(), [row], "Personal email address (freemail.example), not a work address.")
        # T16 email on another company's domain (an old employer in the list).
        for _ in range(5):
            acct = self.account()
            row = self.person(acct)
            other = self.r.pick([x for x in self.in_icp if x["account_id"] != acct["account_id"]])
            self.emails.discard(row["email"])
            row["email"] = self.fresh_email(f"{slug(row['first_name'])}.{slug(row['last_name'])}", other["domain"])
            self.emails.add(row["email"])
            self.plant("T16", group(), [row], f"Email is on {other['domain']}, another company's domain.")
        # T17 LinkedIn URL for a different person.
        for _ in range(5):
            row = self.person(self.account())
            while True:
                other_first, other_last = self.r.pick(FIRST), self.r.pick(LAST)
                other = f"{slug(other_first)}-{slug(other_last)}"
                if (slug(row["last_name"]) not in slug(other_first + other_last) and other not in self.slugs
                        and (slug(other_first), slug(other_last)) not in self.fullnames):
                    break
            self.slugs.discard(row["linkedin_url"].rsplit("/", 1)[-1])
            row["linkedin_url"] = f"https://linkedin.example/in/{other}"
            self.slugs.add(other)
            self.plant("T17", group(), [row], f"The LinkedIn URL names a different person ({other_first} "
                                              f"{other_last}).")
        # T18 no usable channel.
        for n in range(5):
            row = self.person(self.account())
            if n < 3:
                row["email_status"], row["email_score"] = "invalid", str(self.r.between(5, 30))
                self.phones.discard(row["phone"])
                row["phone"] = ""
                why = "The email is invalid and there is no phone."
            else:
                row["tags"] = "bounced"
                self.phones.discard(row["phone"])
                row["phone"] = row["phone"][:-2] + "O" + row["phone"][-1]
                why = f"The email bounced and the phone is malformed ({row['phone']})."
            self.plant("T18", group(), [row], why)
        # U1 placeholder or test record.
        for first, last, local in [("Test", "Test", "test"), ("Test", "User", "test.user"),
                                   ("Sample", "Contact", "sample.contact"), ("First", "Last", "first.last"),
                                   ("Demo", "Record", "demo")]:
            acct = self.account()
            row = self.person(acct, first=first, last=last, register=False)
            row["email"] = self.fresh_email(local, acct["domain"])
            row["linkedin_url"] = ""
            self.register(row)
            self.plant("U1", group(), [row], f"A placeholder or test record ({first} {last}, {row['email']}), not "
                                             "a real person.")
        # U2 the title says the person no longer holds the role.
        for title in ["Former CFO", "Ex-Controller", "Retired VP Finance", "Former IT Director", "CFO (retired)"]:
            row = self.person(self.account(), title=title)
            self.plant("U2", group(), [row], f"The title says the person no longer holds the role (\"{title}\").")
        # U3 notes say the person moved, with no tag or status.
        for note in ["Moved to another company in August, per their LinkedIn.",
                     "Now works at a competitor since the spring.", "Left for a role at a different firm in July 2026.",
                     "No longer with the company; joined another firm.", "Took a job elsewhere; ask who replaced them."]:
            row = self.person(self.account())
            row["notes"], row["tags"] = note, ""
            self.plant("U3", group(), [row], f"The notes say the person left (\"{note}\"), but no tag or status "
                                             "records it.")
        # U4 a role address as the only email.
        for local in ["info", "sales", "finance", "accounts", "contact"]:
            acct = self.account()
            row = self.person(acct, register=False)
            row["email"] = self.fresh_email(local, acct["domain"])
            self.register(row)
            self.plant("U4", group(), [row], f"The only email is a role address ({row['email']}), not the "
                                             "person's own.")
        # U5 last touch date in the future.
        for when in ["2026-11-03", "2026-12-15", "2027-01-20", "2027-02-11", "2026-10-28"]:
            row = self.person(self.account())
            row["last_touch_date"] = when
            self.plant("U5", group(), [row], f"The last touch date {when} is in the future.")
        # U6 the email belongs to another person at the same account (that person is a clean row).
        for _ in range(5):
            acct = self.account()
            owner = self.person(acct)
            row = self.person(acct, register=False)
            while slug(row["last_name"]) == slug(owner["last_name"]):
                row = self.person(acct, register=False)
            row["email"] = self.fresh_email(slug(owner["first_name"])[0] + slug(owner["last_name"]), acct["domain"])
            self.register(row)
            self.plant("U6", group(), [row], f"The email {row['email']} belongs to {owner['first_name']} "
                                             f"{owner['last_name']} ({{ref:{owner['_uid']}}}) at the same account, "
                                             "not to this person.")

    def fill_clean(self):
        planted = {uid for uid, _, _, _ in self.key}
        empty = [a for a in self.in_icp if not any(p["account_id"] == a["account_id"] and p["_uid"] not in planted
                                                   for p in self.people)]
        for acct in empty:
            self.person(acct)
        while len(self.people) < N_PEOPLE:
            self.person(self.account())

    # Output ----------------------------------------------------------------------------------------------------
    def files(self):
        self.r.shuffle(self.people)
        ids = {}
        for n, row in enumerate(self.people, start=1):
            ids[row["_uid"]] = f"P{n:04d}"
            row["person_id"] = ids[row["_uid"]]
            row["crm_id"] = f"C-{30000 + n}"
        by_group = {}
        for uid, category, group, why in self.key:
            by_group.setdefault((category, group), []).append(uid)
        order = {c: i for i, (c, _, _) in enumerate(CATEGORIES)}
        rows = []
        for (category, group), uids in sorted(by_group.items(), key=lambda kv: (order[kv[0][0]], kv[0][1])):
            targeted, expected = next((t, e) for c, t, e in CATEGORIES if c == category)
            for uid in uids:
                why = next(w for u, c, gr, w in self.key if u == uid and gr == group)
                partner = ", ".join(ids[u] for u in uids if u != uid)
                why = why.replace("{partner}", partner)
                why = re.sub(r"\{ref:(\d+)\}", lambda m: ids[int(m.group(1))], why)
                rows.append([ids[uid], f"G{group:03d}", category, "yes" if targeted else "no", expected, why])
        rows.sort(key=lambda r: (r[1], r[0]))
        return {"data/input/accounts.csv": to_csv(ACCOUNT_COLUMNS, [[a[c] for c in ACCOUNT_COLUMNS]
                                                                     for a in self.accounts]),
                "data/input/people.csv": to_csv(PEOPLE_COLUMNS, [[p.get(c, "") for c in PEOPLE_COLUMNS]
                                                                  for p in sorted(self.people,
                                                                                  key=lambda p: p["person_id"])]),
                "key/answer-key.csv": to_csv(KEY_COLUMNS, rows)}


def to_csv(header, rows):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buf.getvalue()


def build(seed=SEED):
    """{relative path: file text} for the people list, the accounts list and the answer key."""
    b = Builder(seed)
    b.make_accounts()
    b.make_planted()
    b.fill_clean()
    return b.files()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--check", action="store_true", help="compare with the committed files; write nothing")
    args = parser.parse_args(argv)
    files = build(args.seed)
    if args.check:
        stale = [rel for rel, text in files.items()
                 if not (HERE / rel).is_file() or (HERE / rel).read_text(encoding="utf-8") != text]
        for rel in stale:
            print(f"differs from a fresh build: {rel}")
        return 1 if stale else 0
    for rel, text in files.items():
        (HERE / rel).parent.mkdir(parents=True, exist_ok=True)
        (HERE / rel).write_text(text, encoding="utf-8")
        print(f"wrote {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
