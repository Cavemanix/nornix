"""The same 21 Swedish counties and 290 municipalities as Nornix desktop 1.5."""

COUNTIES = {
    "Stockholms län": ("01", "Botkyrka,Danderyd,Ekerö,Haninge,Huddinge,Järfälla,Lidingö,Nacka,Norrtälje,Nykvarn,Nynäshamn,Salem,Sigtuna,Södertälje,Sollentuna,Solna,Stockholm,Sundbyberg,Täby,Tyresö,Upplands-Bro,Upplands Väsby,Vallentuna,Vaxholm,Värmdö,Österåker"),
    "Uppsala län": ("03", "Enköping,Heby,Håbo,Knivsta,Tierp,Uppsala,Älvkarleby,Östhammar"),
    "Södermanlands län": ("04", "Eskilstuna,Flen,Gnesta,Katrineholm,Nyköping,Oxelösund,Strängnäs,Trosa,Vingåker"),
    "Östergötlands län": ("05", "Boxholm,Finspång,Kinda,Linköping,Mjölby,Motala,Norrköping,Ödeshög,Söderköping,Vadstena,Valdemarsvik,Ydre,Åtvidaberg"),
    "Jönköpings län": ("06", "Aneby,Eksjö,Gislaved,Gnosjö,Habo,Jönköping,Mullsjö,Nässjö,Sävsjö,Tranås,Vaggeryd,Vetlanda,Värnamo"),
    "Kronobergs län": ("07", "Alvesta,Älmhult,Lessebo,Ljungby,Markaryd,Tingsryd,Uppvidinge,Växjö"),
    "Kalmar län": ("08", "Borgholm,Emmaboda,Hultsfred,Högsby,Kalmar,Mönsterås,Mörbylånga,Nybro,Oskarshamn,Torsås,Vimmerby,Västervik"),
    "Gotlands län": ("09", "Gotland"),
    "Blekinge län": ("10", "Karlshamn,Karlskrona,Olofström,Ronneby,Sölvesborg"),
    "Skåne län": ("12", "Bjuv,Bromölla,Burlöv,Båstad,Eslöv,Helsingborg,Hässleholm,Höganäs,Hörby,Höör,Klippan,Kristianstad,Kävlinge,Landskrona,Lomma,Lund,Malmö,Osby,Perstorp,Simrishamn,Sjöbo,Skurup,Staffanstorp,Svalöv,Svedala,Tomelilla,Trelleborg,Vellinge,Ystad,Åstorp,Ängelholm,Örkelljunga,Östra Göinge"),
    "Hallands län": ("13", "Falkenberg,Halmstad,Hylte,Kungsbacka,Laholm,Varberg"),
    "Västra Götalands län": ("14", "Ale,Alingsås,Bengtsfors,Bollebygd,Borås,Dals-Ed,Essunga,Falköping,Färgelanda,Grästorp,Gullspång,Göteborg,Götene,Herrljunga,Hjo,Härryda,Karlsborg,Kungälv,Lerum,Lidköping,Lilla Edet,Lysekil,Mariestad,Mark,Mellerud,Munkedal,Mölndal,Orust,Partille,Skara,Skövde,Sotenäs,Stenungsund,Strömstad,Svenljunga,Tanum,Tibro,Tidaholm,Tjörn,Tranemo,Trollhättan,Töreboda,Uddevalla,Ulricehamn,Vara,Vårgårda,Vänersborg,Åmål,Öckerö"),
    "Värmlands län": ("17", "Arvika,Eda,Filipstad,Forshaga,Grums,Hagfors,Hammarö,Karlstad,Kil,Kristinehamn,Munkfors,Storfors,Sunne,Säffle,Torsby,Årjäng"),
    "Örebro län": ("18", "Askersund,Degerfors,Hallsberg,Hällefors,Karlskoga,Kumla,Laxå,Lekeberg,Lindesberg,Ljusnarsberg,Nora,Örebro"),
    "Västmanlands län": ("19", "Arboga,Fagersta,Hallstahammar,Kungsör,Köping,Norberg,Sala,Skinnskatteberg,Surahammar,Västerås"),
    "Dalarnas län": ("20", "Avesta,Borlänge,Falun,Gagnef,Hedemora,Leksand,Ludvika,Malung-Sälen,Mora,Orsa,Rättvik,Smedjebacken,Säter,Vansbro,Älvdalen"),
    "Gävleborgs län": ("21", "Bollnäs,Gävle,Hofors,Hudiksvall,Ljusdal,Nordanstig,Ockelbo,Ovanåker,Sandviken,Söderhamn"),
    "Västernorrlands län": ("22", "Härnösand,Kramfors,Sollefteå,Sundsvall,Timrå,Ånge,Örnsköldsvik"),
    "Jämtlands län": ("23", "Berg,Bräcke,Härjedalen,Krokom,Ragunda,Strömsund,Åre,Östersund"),
    "Västerbottens län": ("24", "Bjurholm,Dorotea,Lycksele,Malå,Nordmaling,Norsjö,Robertsfors,Skellefteå,Sorsele,Storuman,Umeå,Vilhelmina,Vindeln,Vännäs,Åsele"),
    "Norrbottens län": ("25", "Arjeplog,Arvidsjaur,Boden,Gällivare,Haparanda,Jokkmokk,Kalix,Kiruna,Luleå,Pajala,Piteå,Älvsbyn,Överkalix,Övertorneå"),
}
COUNTY_NAMES = tuple(COUNTIES)
MUNICIPALITY_TO_COUNTY = {
    municipality: county
    for county, (_, names) in COUNTIES.items()
    for municipality in names.split(",")
}
ALL_MUNICIPALITIES = tuple(sorted(MUNICIPALITY_TO_COUNTY))
REGION_CODES = {county: values[0] for county, values in COUNTIES.items()}


def selected_region_codes(selected_municipalities):
    selected = set(selected_municipalities or [])
    full_counties = {
        county for county, (_, names) in COUNTIES.items()
        if set(names.split(",")) <= selected
    }
    return sorted({REGION_CODES[MUNICIPALITY_TO_COUNTY[name]]
                   for name in selected if name in MUNICIPALITY_TO_COUNTY})


def matches_selected_location(job, selected_municipalities):
    selected = set(selected_municipalities or [])
    if not selected:
        return True
    place = str(job.get("place") or "").casefold()
    county = str(job.get("lan") or "").strip()
    full_counties = {
        name for name, (_, municipalities) in COUNTIES.items()
        if set(municipalities.split(",")) <= selected
    }
    if county and county in {REGION_CODES[name] for name in full_counties}:
        return True
    if not place:
        return False
    return any(name.casefold() in place for name in selected)
