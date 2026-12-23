"""Hand-curated seed: 5 real Canadian breaches from Linda's plan v2, each with its sources. Nothing estimated.

Lead figures follow Nova's decisions (Dec 22): HIBP's email-address counts first where HIBP has the breach, with
other reported figures in count_note. Every count carries its unit. Locations are company HQ (or the provincial
capital for a government), flagged as approximate. dedupe_key reuses the HIBP name so the daily HIBP poll refreshes
the same row instead of adding a duplicate.
"""

SEED_BREACHES = [
    {
        "dedupe_key": "hibp:CanadianTire",
        "slug": "canadian-tire-2025",
        "org_name": "Canadian Tire Corporation",
        "title": "Canadian Tire e-commerce database breach",
        "breach_date": "2025-10-02",          # detected Oct 2, 2025 (company notice)
        "disclosed_date": "2025-10-14",
        "affected_count": 38306562, "count_unit": "email_addresses",
        "count_note": "HIBP: 38,306,562 unique email addresses from about 42 million records (Canadian Tire, "
                      "SportChek, Mark's and Party City online accounts).",
        "data_classes": ["Dates of birth", "Email addresses", "Genders", "Names", "Partial credit card data",
                         "Passwords", "Phone numbers", "Physical addresses"],
        "sector": "Retail",
        "hq_city": "Toronto", "province": "ON", "lon": -79.3832, "lat": 43.6532,
        "sources": [
            ("hibp", "https://haveibeenpwned.com/Breach/CanadianTire", "Have I Been Pwned"),
            ("Canadian Tire Corporation", "https://corp.canadiantire.ca/English/Cyber-Incident/default.aspx",
             "Company cyber-incident notice"),
        ],
    },
    {
        "dedupe_key": "hibp:Bell2017",
        "slug": "bell-2017",
        "org_name": "Bell Canada",
        "title": "Bell customer data breach (May 2017)",
        "breach_date": "2017-05-15",
        "disclosed_date": "2017-05-15",
        "affected_count": 2231256, "count_unit": "email_addresses",
        "count_note": "HIBP: 2,231,256 email addresses. Bell said about 1.9 million active email addresses and about "
                      "1,700 names and phone numbers were taken.",
        "data_classes": ["Email addresses", "Geographic locations", "IP addresses", "Job titles", "Names", "Passwords",
                         "Phone numbers", "Spoken languages", "Survey results", "Usernames"],
        "sector": "Telecommunications",
        "hq_city": "Montréal", "province": "QC", "lon": -73.5673, "lat": 45.5017,
        "sources": [
            ("hibp", "https://haveibeenpwned.com/Breach/Bell2017", "Have I Been Pwned"),
            ("CBC News", "https://www.cbc.ca/lite/story/1.4116608", "CBC News, May 16 2017"),
        ],
    },
    {
        "dedupe_key": "hibp:CanadaGoose",
        "slug": "canada-goose-2025",
        "org_name": "Canada Goose",
        "title": "Canada Goose customer data leak",
        "breach_date": "2025-07-04",           # HIBP breach date (latest transaction in the data)
        "disclosed_date": "2026-02-17",        # published Feb 2026; added to HIBP
        "affected_count": 581877, "count_unit": "email_addresses",
        "count_note": "HIBP: 581,877 unique email addresses from about 920,000 records. Canada Goose says the data "
                      "came from a third party's breach, not its own systems.",
        "data_classes": ["Device information", "Email addresses", "IP addresses", "Names", "Partial credit card data",
                         "Phone numbers", "Physical addresses", "Purchases"],
        "sector": "Retail / apparel",
        "hq_city": "Toronto", "province": "ON", "lon": -79.3832, "lat": 43.6532,
        "sources": [("hibp", "https://haveibeenpwned.com/Breach/CanadaGoose", "Have I Been Pwned")],
    },
    {
        "dedupe_key": "hibp:CanadaLife",
        "slug": "canada-life-2026",
        "org_name": "Canada Life",
        "title": "Canada Life data breach (ShinyHunters extortion)",
        "breach_date": "2026-04-20",           # HIBP breach date
        "disclosed_date": "2026-04-20",        # company disclosure notice (Insurance Business, Apr 20 2026)
        "affected_count": 237810, "count_unit": "email_addresses",
        "count_note": "HIBP: 237,810 email addresses. News reported up to 70,000 people; Canada Life gave no number; "
                      "the threat actor later claimed 5.5 million records. Figures differ by source.",
        "data_classes": ["Email addresses", "Job titles", "Names", "Phone numbers", "Physical addresses",
                         "Salutations", "Support tickets"],
        "sector": "Insurance",
        "threat_actor": "ShinyHunters",
        "hq_city": "Winnipeg", "province": "MB", "lon": -97.1384, "lat": 49.8951,
        "sources": [
            ("hibp", "https://haveibeenpwned.com/Breach/CanadaLife", "Have I Been Pwned"),
            ("Insurance Business", "https://www.insurancebusinessmag.com/ca/news/breaking-news/canada-life-breach-"
             "exposes-data-of-up-to-70000-people--mostly-customers-572504.aspx", "Insurance Business: up to 70,000"),
        ],
    },
    {
        "dedupe_key": "seed:alberta-government-2026-12",
        "slug": "government-of-alberta-2026",
        "org_name": "Government of Alberta",
        "title": "Government of Alberta cybersecurity breach",
        "breach_date": "2026-12-12",           # province alerted by the Canadian Centre for Cyber Security
        "disclosed_date": "2026-12-16",
        "affected_count": 350000, "count_unit": "people", "count_is_estimate": True,
        "count_note": "Province's estimate: about 350,000 people may be affected (under review). The province says "
                      "the leaked data mixes real and fictitious records. Not in HIBP.",
        "data_classes": ["Names", "Dates of birth", "Physical addresses", "Alberta health care numbers",
                         "Social insurance numbers"],
        "sector": "Government",
        "threat_actor": "Azur Group",
        "hq_city": "Edmonton", "province": "AB", "lon": -113.4938, "lat": 53.5461,
        "sources": [
            ("Global News", "https://globalnews.ca/news/12199783/alberta-government-cyberattack-impacts-350k/",
             "Global News"),
            ("CTV News", "https://www.ctvnews.ca/edmonton/article/alberta-data-breach-may-affect-personal-info-for-"
             "350000-people/", "CTV News"),
        ],
    },
]
