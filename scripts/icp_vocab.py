"""The words the scorer understands. check_icp.py only accepts signals from these lists,
so every signal you put in icp.json is something the pipeline can actually detect."""

# Website / tech signals (detected by enrich.py from the lead's own website)
TECH_SIGNALS = {
    "weak_website": "website quality score under your threshold (mobile, speed, SSL, forms, age)",
    "not_mobile_ready": "site has no mobile viewport",
    "slow_site": "home page takes more than 4 seconds to load",
    "no_ssl": "no working https",
    "old_copyright": "footer copyright is 2+ years old (site not maintained)",
    "no_booking_or_form": "no booking widget and no contact form (leads can't convert)",
    "no_chat_widget": "no live chat / chatbot on the site",
    "no_analytics": "no Google Analytics / Tag Manager",
    "diy_builder": "built on Wix / GoDaddy / Squarespace / Weebly",
    "wordpress": "built on WordPress",
    "has_meta_pixel": "Meta (Facebook) pixel installed",
    "has_google_ads": "Google Ads conversion tag installed",
    "has_gtm": "Google Tag Manager installed",
    "has_booking_widget": "uses an online booking tool (Calendly, Acuity, etc.)",
    "has_crm": "uses a CRM / marketing tool (HubSpot, GoHighLevel, Mailchimp, Klaviyo)",
    "has_idx": "real estate IDX / MLS listings feed on the site",
}

# Buying signals: reasons they'd buy NOW
BUYING_SIGNALS = {
    "runs_ads": "pays for ads (Meta pixel or Google Ads tag found)",
    "hiring": "careers/jobs page or 'we're hiring' on the site",
    "new_listings": "listings / properties / inventory pages, or 'just listed' text",
    "new_location": "'new location', 'now open', 'grand opening' on the site",
    "funding": "'raised', 'seed round', 'series A', 'backed by' on the site (confirm with web research)",
    "many_reviews": "50+ Google reviews (needs review counts: Maps often hides them when logged out, a CSV/gosom export has them)",
    "few_reviews": "under 20 Google reviews (needs review counts, see many_reviews)",
    "low_rating": "Google rating under 4.2 (needs reputation help)",
    "active_social": "2+ active social profiles linked from the site",
    "no_social": "no social profiles linked (needs content help)",
    "recently_updated_site": "site updated this year (they invest in marketing)",
}

# Hard rules that REMOVE a lead (on top of your disqualifier keywords)
DISQUALIFY_RULES = {
    "no_website": "no website at all",
    "site_down": "website doesn't load",
    "outside_geography": "address/phone is outside your target countries/cities",
    "over_employee_max": "team looks bigger than your employees_max",
    "under_employee_min": "team looks smaller than your employees_min (only when team size is known)",
    "rating_below_min": "Google rating under geography.min_rating / company_size.min_rating",
    "no_contact_channel": "no usable email AND no valid phone",
    "chain_or_franchise": "franchise / chain wording or the same website used by many locations",
    "has_chat_widget": "already has a chatbot (skip if you sell chatbots)",
    "already_runs_ads": "already runs ads (skip if you sell ads and want untapped accounts)",
}

# Phrases that are never an ICP on their own
VAGUE = {
    "real estate", "real estate agents", "realtors", "agents", "brokers", "businesses", "business", "small businesses",
    "small business", "local businesses", "companies", "smbs", "sme", "smes", "startups", "ecommerce", "e-commerce",
    "dentists", "doctors", "clinics", "restaurants", "coaches", "contractors", "agencies", "everyone", "anyone",
    "all", "any", "b2b", "b2c", "entrepreneurs", "business owners", "service businesses", "home services", "saas",
    "med spas", "gyms", "lawyers", "law firms", "roofers", "plumbers", "hvac", "salons", "shops", "stores", "brands",
}
PLACEHOLDER_MARKERS = ("<fill", "fill me", "fill in", "todo", "tbd", "xxx", "e.g.", "lorem")
WORLDWIDE = {"worldwide", "global", "anywhere", "everywhere", "international", "all countries", "earth", "online"}
