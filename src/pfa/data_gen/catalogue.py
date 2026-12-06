"""Merchant catalogue for the synthetic UK bank data.

Each merchant has a clean display name and a ground-truth category (used only for
evaluation, never shown to the models) plus one or more *bank descriptor* templates,
i.e. the messy text a real statement shows ("TESCO STORES 3021 MANCHESTER").

Template placeholders:
    {store}  a store number, fixed per persona so descriptors repeat realistically
    {town}   the persona's home town
    {ref}    a random reference that changes on every transaction

Merchants marked ``long_tail=True`` are deliberately *not* covered by the dbt
rules seed, so the categorisation step has real work to do (rules first, then an
LLM fallback whose answers are cached).
"""

from __future__ import annotations

from dataclasses import dataclass

# Ground-truth category names. Must match dbt/seeds/categories.csv.
SALARY = "Salary"
BENEFITS = "Benefits"
STUDENT_FINANCE = "Student finance"
FREELANCE = "Freelance income"
OTHER_INCOME = "Other income"
HOUSING = "Housing"
COUNCIL_TAX = "Council tax"
UTILITIES = "Utilities"
BROADBAND_MOBILE = "Broadband & mobile"
INSURANCE = "Insurance"
CHILDCARE = "Childcare & education"
GROCERIES = "Groceries"
TRANSPORT = "Transport"
EATING_OUT = "Eating out"
TAKEAWAYS = "Takeaways"
SUBSCRIPTIONS = "Subscriptions"
SHOPPING = "Shopping"
HEALTH = "Health & fitness"
PERSONAL_CARE = "Personal care"
ENTERTAINMENT = "Entertainment"
TRAVEL = "Travel"
WORK = "Work expenses"
CHARITY = "Charity & gifts"
CASH = "Cash"
TAXES = "Taxes"
TRANSFERS = "Transfers"


@dataclass(frozen=True)
class Merchant:
    key: str
    name: str
    category: str
    descriptors: tuple[str, ...]
    long_tail: bool = False


_M = Merchant
_MERCHANT_LIST: list[Merchant] = [
    # --- Income -------------------------------------------------------------
    _M("acme_salary", "Acme Analytics (salary)", SALARY, ("ACME ANALYTICS LTD SALARY",)),
    _M("northgate_salary", "Northgate Engineering (salary)", SALARY, ("NORTHGATE ENG LTD SALARY",)),
    _M("aspen_salary", "Aspen Academy Trust (salary)", SALARY, ("ASPEN ACADEMY TRUST SALARY",)),
    _M("brightwave_salary", "Brightwave Analytics (salary)", SALARY,
       ("BRIGHTWAVE ANALYTICS SALARY",)),
    _M("roastery_wages", "The Roastery Cafe (wages)", SALARY, ("THE ROASTERY CAFE WAGES",)),
    _M("child_benefit", "HMRC Child Benefit", BENEFITS, ("HMRC CHILD BENEFIT",)),
    _M("student_loans", "Student Loans Company", STUDENT_FINANCE, ("STUDENT LOANS CO {ref}",)),
    _M("from_mum", "Transfer from Mum", OTHER_INCOME, ("FROM MUM", "FROM MUM POCKET MONEY X"),
       long_tail=True),
    _M("client_northwind", "Northwind Studio", FREELANCE, ("NORTHWIND STUDIO LTD INV {store}",),
       long_tail=True),
    _M("client_blueharbour", "Blue Harbour Media", FREELANCE, ("BLUE HARBOUR MEDIA {store}",),
       long_tail=True),
    _M("client_kestrel", "Kestrel Digital", FREELANCE, ("KESTREL DIGITAL LTD",), long_tail=True),
    _M("client_orbital", "Orbital Foods", FREELANCE, ("ORBITAL FOODS LTD PAYMENT",),
       long_tail=True),
    # --- Housing & bills ----------------------------------------------------
    _M("pinnacle_lettings", "Pinnacle Lettings", HOUSING, ("PINNACLE LETTINGS LTD RENT",),
       long_tail=True),
    _M("campus_living", "Campus Living Bristol", HOUSING, ("CAMPUS LIVING BRISTOL",),
       long_tail=True),
    _M("camden_lettings", "Camden Lettings", HOUSING, ("CAMDEN LETTINGS LTD",), long_tail=True),
    _M("nationwide_mortgage", "Nationwide Mortgage", HOUSING, ("NATIONWIDE BS MORTGAGE",)),
    _M("manchester_ct", "Manchester City Council", COUNCIL_TAX, ("MANCHESTER CITY COUNCIL",)),
    _M("leeds_ct", "Leeds City Council", COUNCIL_TAX, ("LEEDS CITY COUNCIL",)),
    _M("camden_ct", "Camden Council Tax", COUNCIL_TAX, ("LB CAMDEN COUNCIL TAX",)),
    _M("octopus", "Octopus Energy", UTILITIES, ("OCTOPUS ENERGY",)),
    _M("british_gas", "British Gas", UTILITIES, ("BRITISH GAS",)),
    _M("edf", "EDF Energy", UTILITIES, ("EDF ENERGY",)),
    _M("united_utilities", "United Utilities", UTILITIES, ("UNITED UTILITIES",)),
    _M("yorkshire_water", "Yorkshire Water", UTILITIES, ("YORKSHIRE WATER",)),
    _M("thames_water", "Thames Water", UTILITIES, ("THAMES WATER",)),
    _M("tv_licence", "TV Licence", UTILITIES, ("TV LICENCE MBP",)),
    _M("virgin_media", "Virgin Media", BROADBAND_MOBILE, ("VIRGIN MEDIA",)),
    _M("bt", "BT", BROADBAND_MOBILE, ("BT GROUP PLC",)),
    _M("hyperoptic", "Hyperoptic", BROADBAND_MOBILE, ("HYPEROPTIC LTD",)),
    _M("giffgaff", "giffgaff", BROADBAND_MOBILE, ("GIFFGAFF",)),
    _M("ee", "EE", BROADBAND_MOBILE, ("EE LIMITED",)),
    _M("vodafone", "Vodafone", BROADBAND_MOBILE, ("VODAFONE LTD",)),
    _M("voxi", "VOXI", BROADBAND_MOBILE, ("VOXI",)),
    _M("three", "Three", BROADBAND_MOBILE, ("THREE UK",)),
    _M("admiral", "Admiral Insurance", INSURANCE, ("ADMIRAL INSURANCE",)),
    _M("legal_general", "Legal & General", INSURANCE, ("LEGAL & GENERAL",)),
    _M("little_acorns", "Little Acorns Nursery", CHILDCARE, ("LITTLE ACORNS NURSERY",),
       long_tail=True),
    _M("swim_school", "Leeds Swim School", CHILDCARE, ("LEEDS SWIM SCHOOL",), long_tail=True),
    # --- Groceries ----------------------------------------------------------
    _M("aldi", "Aldi", GROCERIES, ("ALDI {store} {town}",)),
    _M("lidl", "Lidl", GROCERIES, ("LIDL GB {town}",)),
    _M("tesco", "Tesco", GROCERIES, ("TESCO STORES {store} {town}", "TESCO EXPRESS {store}")),
    _M("sainsburys", "Sainsbury's", GROCERIES, ("SAINSBURYS S/MKTS {store}", "SAINSBURYS LOCAL")),
    _M("asda", "Asda", GROCERIES, ("ASDA STORES {town}",)),
    _M("morrisons", "Morrisons", GROCERIES, ("MORRISONS {store} {town}",)),
    _M("coop", "Co-op", GROCERIES, ("CO-OP GROUP {store}",)),
    _M("waitrose", "Waitrose", GROCERIES, ("WAITROSE {store}",)),
    _M("ms_food", "M&S Food", GROCERIES, ("M&S SIMPLY FOOD {store}",)),
    # --- Eating out & takeaways ---------------------------------------------
    _M("pret", "Pret A Manger", EATING_OUT, ("PRET A MANGER {store}",)),
    _M("costa", "Costa Coffee", EATING_OUT, ("COSTA COFFEE {store}",)),
    _M("nero", "Caffe Nero", EATING_OUT, ("CAFFE NERO {town}",)),
    _M("greggs", "Greggs", EATING_OUT, ("GREGGS PLC {store}",)),
    _M("leon", "Leon", EATING_OUT, ("LEON RESTAURANTS {store}",)),
    _M("itsu", "itsu", EATING_OUT, ("ITSU {store}",)),
    _M("gails", "GAIL's Bakery", EATING_OUT, ("GAILS {town}",)),
    _M("black_sheep", "Black Sheep Coffee", EATING_OUT, ("BLACK SHEEP COFFEE",)),
    _M("nandos", "Nando's", EATING_OUT, ("NANDOS {town}",)),
    _M("wagamama", "wagamama", EATING_OUT, ("WAGAMAMA {store}",)),
    _M("pizza_express", "PizzaExpress", EATING_OUT, ("PIZZA EXPRESS {store}",)),
    _M("toby", "Toby Carvery", EATING_OUT, ("TOBY CARVERY {town}",)),
    _M("wetherspoon", "Wetherspoon", EATING_OUT, ("J D WETHERSPOON {store}",)),
    _M("copper_kettle", "The Copper Kettle", EATING_OUT, ("THE COPPER KETTLE {town}",),
       long_tail=True),
    _M("sakura_ramen", "Sakura Ramen House", EATING_OUT, ("SAKURA RAMEN HOUSE",), long_tail=True),
    _M("foundry_bar", "The Foundry Bar", EATING_OUT, ("THE FOUNDRY BAR {town}",),
       long_tail=True),
    _M("stokes_croft", "Stokes Croft Kitchen", EATING_OUT, ("STOKES CROFT KITCHEN",),
       long_tail=True),
    _M("bear_book", "The Bear & Book", EATING_OUT, ("THE BEAR & BOOK",), long_tail=True),
    _M("brunswick_smoke", "Brunswick Smokehouse", EATING_OUT, ("BRUNSWICK SMOKEHOUSE",),
       long_tail=True),
    _M("old_forge", "The Old Forge", EATING_OUT, ("THE OLD FORGE {town}",), long_tail=True),
    _M("deliveroo", "Deliveroo", TAKEAWAYS, ("DELIVEROO", "DELIVEROO CO UK")),
    _M("just_eat", "Just Eat", TAKEAWAYS, ("JUST EAT.CO.UK LTD",)),
    _M("uber_eats", "Uber Eats", TAKEAWAYS, ("UBER *EATS",)),
    _M("dominos", "Domino's", TAKEAWAYS, ("DOMINOS PIZZA {town}",)),
    _M("kirkstall_fish", "Kirkstall Fish Bar", TAKEAWAYS, ("KIRKSTALL FISH BAR",),
       long_tail=True),
    # --- Transport ----------------------------------------------------------
    _M("tfl", "TfL", TRANSPORT, ("TFL TRAVEL CH",)),
    _M("metrolink", "Metrolink", TRANSPORT, ("TFGM METROLINK",)),
    _M("northern", "Northern Trains", TRANSPORT, ("NORTHERN TRAINS",)),
    _M("trainline", "Trainline", TRANSPORT, ("TRAINLINE.COM",)),
    _M("first_bus", "First Bus", TRANSPORT, ("FIRST BUS {town}",)),
    _M("uber", "Uber", TRANSPORT, ("UBER *TRIP",)),
    _M("lime", "Lime", TRANSPORT, ("LIME*RIDE",)),
    _M("shell", "Shell", TRANSPORT, ("SHELL {town}",)),
    _M("bp", "BP", TRANSPORT, ("BP CONNECT {town}",)),
    _M("esso", "Esso", TRANSPORT, ("ESSO {store}",)),
    _M("tesco_pfs", "Tesco Petrol", TRANSPORT, ("TESCO PFS {store}",)),
    _M("ncp", "NCP", TRANSPORT, ("NCP LTD {town}",)),
    _M("ringgo", "RingGo", TRANSPORT, ("RINGGO",)),
    _M("black_horse", "Black Horse (car finance)", TRANSPORT, ("BLACK HORSE LTD",)),
    _M("kwik_fit", "Kwik Fit", TRANSPORT, ("KWIK FIT {town}",)),
    # --- Subscriptions & work software --------------------------------------
    _M("netflix", "Netflix", SUBSCRIPTIONS, ("NETFLIX.COM",)),
    _M("spotify", "Spotify", SUBSCRIPTIONS, ("SPOTIFY UK",)),
    _M("disney_plus", "Disney+", SUBSCRIPTIONS, ("DISNEY PLUS",)),
    _M("amazon_prime", "Amazon Prime", SUBSCRIPTIONS, ("AMAZON PRIME*{ref}",)),
    _M("audible", "Audible", SUBSCRIPTIONS, ("AUDIBLE UK",)),
    _M("paramount", "Paramount+", SUBSCRIPTIONS, ("PARAMOUNT PLUS",)),
    _M("duolingo", "Duolingo", SUBSCRIPTIONS, ("DUOLINGO",)),
    _M("youtube_premium", "YouTube Premium", SUBSCRIPTIONS, ("GOOGLE *YOUTUBE PREMIUM",)),
    _M("masterclass", "MasterClass", SUBSCRIPTIONS, ("MASTERCLASS",)),
    _M("adobe", "Adobe", WORK, ("ADOBE *CREATIVE CLOUD",)),
    _M("figma", "Figma", WORK, ("FIGMA",)),
    _M("notion", "Notion", WORK, ("NOTION LABS",)),
    _M("google_workspace", "Google Workspace", WORK, ("GOOGLE *WORKSPACE",)),
    _M("hubspace", "HubSpace Coworking", WORK, ("HUBSPACE COWORKING",), long_tail=True),
    _M("figtree", "Figtree Accountants", WORK, ("FIGTREE ACCOUNTANTS",), long_tail=True),
    # --- Shopping -----------------------------------------------------------
    _M("amazon", "Amazon", SHOPPING, ("AMZN MKTP UK*{ref}", "AMAZON.CO.UK*{ref}")),
    _M("primark", "Primark", SHOPPING, ("PRIMARK {town}",)),
    _M("uniqlo", "Uniqlo", SHOPPING, ("UNIQLO {town}",)),
    _M("next", "Next", SHOPPING, ("NEXT RETAIL LTD",)),
    _M("asos", "ASOS", SHOPPING, ("ASOS.COM",)),
    _M("hm", "H&M", SHOPPING, ("H&M {store}",)),
    _M("cos", "COS", SHOPPING, ("COS {store}",)),
    _M("arket", "Arket", SHOPPING, ("ARKET {store}",)),
    _M("matalan", "Matalan", SHOPPING, ("MATALAN {town}",)),
    _M("ikea", "IKEA", SHOPPING, ("IKEA LTD",)),
    _M("bm", "B&M", SHOPPING, ("B&M RETAIL {store}",)),
    _M("john_lewis", "John Lewis", SHOPPING, ("JOHN LEWIS {store}",)),
    _M("currys", "Currys", SHOPPING, ("CURRYS {store}",)),
    _M("apple_store", "Apple Store", SHOPPING, ("APPLE STORE R{store}",)),
    _M("smyths", "Smyths Toys", SHOPPING, ("SMYTHS TOYS {town}",)),
    _M("waterstones", "Waterstones", SHOPPING, ("WATERSTONES {town}",)),
    # Suspicious-looking merchants used only for injected anomalies.
    _M("sus_globaldealz", "GlobalDealz (unknown)", SHOPPING, ("PAYPAL *GLOBALDEALZ {store}",),
       long_tail=True),
    _M("sus_vln", "Unknown online store", SHOPPING, ("ONLINE STORE*VLN LTD",), long_tail=True),
    _M("sus_digi", "Digi Services (unknown)", SHOPPING, ("DIGI SERVICES LU {ref}",),
       long_tail=True),
    _M("sus_bestprice", "BestPrice Shop (unknown)", SHOPPING, ("WWW.BESTPRICE-SHOP.COM",),
       long_tail=True),
    # --- Health, personal care, entertainment, travel ------------------------
    _M("puregym", "PureGym", HEALTH, ("PUREGYM LTD",)),
    _M("gym_group", "The Gym Group", HEALTH, ("THE GYM GROUP",)),
    _M("boots", "Boots", PERSONAL_CARE, ("BOOTS {store}",)),
    _M("superdrug", "Superdrug", PERSONAL_CARE, ("SUPERDRUG {store}",)),
    _M("fade_studio", "Fade Studio", PERSONAL_CARE, ("FADE STUDIO {town}",), long_tail=True),
    _M("old_school_barbers", "Old School Barbers", PERSONAL_CARE, ("OLD SCHOOL BARBERS",),
       long_tail=True),
    _M("odeon", "ODEON", ENTERTAINMENT, ("ODEON CINEMAS",)),
    _M("vue", "Vue", ENTERTAINMENT, ("VUE BSL LTD",)),
    _M("curzon", "Curzon", ENTERTAINMENT, ("CURZON CINEMAS",)),
    _M("ticketmaster", "Ticketmaster", ENTERTAINMENT, ("TICKETMASTER UK",)),
    _M("atg", "ATG Tickets", ENTERTAINMENT, ("ATG TICKETS",)),
    _M("steam", "Steam", ENTERTAINMENT, ("STEAMGAMES.COM {store}",)),
    _M("chester_zoo", "Chester Zoo", ENTERTAINMENT, ("CHESTER ZOO",)),
    _M("national_trust", "National Trust", ENTERTAINMENT, ("NATIONAL TRUST",)),
    _M("roundhay_farm", "Roundhay Fun Farm", ENTERTAINMENT, ("ROUNDHAY FUN FARM",),
       long_tail=True),
    _M("easyjet", "easyJet", TRAVEL, ("EASYJET {ref}",)),
    _M("ryanair", "Ryanair", TRAVEL, ("RYANAIR {ref}",)),
    _M("booking", "Booking.com", TRAVEL, ("BOOKING.COM HOTEL",)),
    _M("airbnb", "Airbnb", TRAVEL, ("AIRBNB * {ref}",)),
    _M("jet2", "Jet2holidays", TRAVEL, ("JET2HOLIDAYS",)),
    _M("eurostar", "Eurostar", TRAVEL, ("EUROSTAR INTERNATIONAL",)),
    # --- Other --------------------------------------------------------------
    _M("red_cross", "British Red Cross", CHARITY, ("BRITISH RED CROSS",)),
    _M("atm", "Cash withdrawal", CASH, ("ATM WITHDRAWAL {town}",)),
    _M("hmrc_sa", "HMRC Self Assessment", TAXES, ("HMRC SELF ASSESSMENT",)),
    _M("savings_out", "Transfer to savings", TRANSFERS, ("TRANSFER TO SAVINGS",)),
    _M("pension_out", "Transfer to pension", TRANSFERS, ("TRANSFER TO PENSION",)),
    _M("taxpot_out", "Transfer to tax pot", TRANSFERS, ("TRANSFER TO TAX POT",)),
    _M("taxpot_in", "Transfer from tax pot", TRANSFERS, ("TRANSFER FROM TAX POT",)),
]

MERCHANTS: dict[str, Merchant] = {m.key: m for m in _MERCHANT_LIST}

if len(MERCHANTS) != len(_MERCHANT_LIST):  # pragma: no cover - guards against typos
    raise ValueError("Duplicate merchant keys in catalogue")
