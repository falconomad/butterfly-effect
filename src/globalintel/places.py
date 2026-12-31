"""Countries: ISO codes, GDELT's older FIPS codes, and the English words that name them in a title.

Each line: ISO2 ISO3 FIPS, then a regular expression of names. Only words that point to one country
are listed. "Georgia" and "Jordan" are left to the full form, because they are also a US state and a
first name. A capital stands for its government, as headlines use it.
"""

from __future__ import annotations

import re

_TABLE = """
AF AFG AF Afghan\\w*|Kabul|Taliban
AL ALB AL Albania\\w*|Tirana
DZ DZA AG Algeria\\w*|Algiers
AO AGO AO Angola\\w*|Luanda
AR ARG AR Argentin\\w+|Buenos Aires|Milei
AM ARM AM Armenia\\w*|Yerevan
AU AUS AS Australia\\w*|Canberra
AT AUT AU Austrian?|Vienna
AZ AZE AJ Azerbaijan\\w*|Baku
BH BHR BA Bahrain\\w*
BD BGD BG Bangladesh\\w*|Dhaka
BY BLR BO Belarus\\w*|Minsk|Lukashenko
BE BEL BE Belgi(?:um|an)
BJ BEN BN Benin
BO BOL BL Bolivia\\w*
BA BIH BK Bosnia\\w*|Sarajevo
BW BWA BC Botswana
BR BRA BR Brazil\\w*|Brasilia|Lula
BN BRN BX Brunei
BG BGR BU Bulgaria\\w*
BF BFA UV Burkina Faso|Burkinabe
BI BDI BY Burundi\\w*
KH KHM CB Cambodia\\w*|Phnom Penh
CM CMR CM Cameroon\\w*
CA CAN CA Canad(?:a|ian|ians)|Ottawa|Carney
CF CAF CT Central African Republic
TD TCD CD Chad(?:ian)?
CL CHL CI Chile(?:an)?
CN CHN CH China|Chinese|Beijing|Xi Jinping|PRC|PBOC
CO COL CO Colombia\\w*|Bogot[aá]
CG COG CF Republic of Congo|Congo-Brazzaville
CD COD CG (?<!Republic of )Congo(?:lese)?(?!-Brazzaville)|DR ?Congo\\w*|DRC|Democratic Republic of (?:the )?Congo|Kinshasa|Goma|M23
CR CRI CS Costa Rica\\w*
CI CIV IV Ivory Coast|C[oô]te d'Ivoire|Ivorian
HR HRV HR Croatia\\w*
CU CUB CU Cuban?s?|Havana
CY CYP CY Cypr\\w+
CZ CZE EZ Czech\\w*|Prague
DK DNK DA Denmark|Danish|Copenhagen
DJ DJI DJ Djibouti
DO DOM DR Dominican Republic
EC ECU EC Ecuador\\w*|Quito
EG EGY EG Egypt\\w*|Cairo
SV SLV ES El Salvador|Salvador(?:an|ean)
ER ERI ER Eritrea\\w*
EE EST EN Estonia\\w*
ET ETH ET Ethiopia\\w*|Addis Ababa
FI FIN FI Finland|Finnish|Finns|Helsinki
FR FRA FR France|French|Macron|[EÉ]lys[eé]e
GA GAB GB Gabon\\w*
GE GEO GG Tbilisi|Georgian (?:government|president|parliament|protest\\w*)
DE DEU GM German[ys]?|Berlin|Merz|Bundesbank
GH GHA GH Ghana\\w*|Accra|Mahama
GR GRC GR Greece|Greek\\w*|Athens
GL GRL GL Greenland\\w*
GT GTM GT Guatemala\\w*
GN GIN GV Guinea(?!-Bissau)(?: Conakry)?
GY GUY GY Guyan\\w+
HT HTI HA Haiti\\w*
HN HND HO Hondura\\w+
HK HKG HK Hong Kong
HU HUN HU Hungar\\w+|Budapest|Orb[aá]n
IS ISL IC Iceland\\w*
IN IND IN Indian?s?|New Delhi|Modi|RBI|Rupee
ID IDN ID Indonesia\\w*|Jakarta
IR IRN IR Iran\\w*|Tehran|IRGC
IQ IRQ IZ Iraq\\w*|Baghdad|Kurdistan
IE IRL EI Ireland|Irish|Dublin
IL ISR IS Israel\\w*|IDF|Tel Aviv|Netanyahu|Eisenkot
IT ITA IT Ital(?:y|ian|ians)|Meloni
JM JAM JM Jamaica\\w*
JP JPN JA Japan\\w*|Tokyo|BOJ|Takaichi
JO JOR JO Jordanian\\w*|Amman|Hashemite Kingdom
KZ KAZ KZ Kazakh\\w*|Astana
KE KEN KE Kenyan?s?|Nairobi|Ruto
KP PRK KN North Korea\\w*|Pyongyang|Kim Jong Un|DPRK
KR KOR KS South Korea\\w*|Seoul
KW KWT KU Kuwait\\w*
KG KGZ KG Kyrgyz\\w*|Bishkek
LA LAO LA Laos|Laotian
LV LVA LG Latvia\\w*
LB LBN LE Leban(?:on|ese)|Beirut|Hezbollah
LR LBR LI Liberia\\w*
LY LBY LY Libyan?s?|Tripoli
LT LTU LH Lithuania\\w*|Vilnius
LU LUX LU Luxembourg
MG MDG MA Madagascar|Malagasy
MW MWI MI Malawi\\w*
MY MYS MY Malaysia\\w*|Kuala Lumpur
ML MLI ML Mali(?:an|ans)?|Bamako
MR MRT MR Mauritania\\w*
MX MEX MX Mexic(?:o|an|ans)(?<!New Mexico)|Sheinbaum
MD MDA MD Moldova\\w*
MN MNG MG Mongolia\\w*
ME MNE MJ Montenegr\\w+
MA MAR MO Morocc\\w+|Rabat
MZ MOZ MZ Mozambi\\w+
MM MMR BM Myanmar|Burm(?:a|ese)
NA NAM WA Namibia\\w*
NP NPL NP Nepal\\w*|Kathmandu
NL NLD NL Netherlands|Dutch|The Hague
NZ NZL NZ New Zealand\\w*
NI NIC NU Nicaragua\\w*
NE NER NG Niger(?:ien)?|Niamey
NG NGA NI Nigeria\\w*|Abuja|Boko Haram|Tinubu
MK MKD MK North Macedonia\\w*
NO NOR NO Norw(?:ay|egian|egians)|Oslo
OM OMN MU Omani?|Muscat
PK PAK PK Pakistan\\w*|Islamabad
PS PSE GZ Gazan?s?|Palestin\\w+|West Bank|Hamas
PA PAN PM Panam(?:a|anian)
PG PNG PP Papua New Guinea
PY PRY PA Paraguay\\w*
PE PER PE Peru|Peruvian\\w*|Lima
PH PHL RP Philippin\\w+|Filipin\\w+|Manila|Marcos
PL POL PL Poland|Polish|Warsaw|Tusk
PT PRT PO Portug\\w+|Lisbon
QA QAT QA Qatar\\w*|Doha
RO ROU RO Romania\\w*|Bucharest
RU RUS RS Russia\\w*|Moscow|Kremlin|Putin|Gazprom|Rosneft
RW RWA RW Rwanda\\w*|Kigali
SA SAU SA Saudi\\w*|Riyadh|Aramco
SN SEN SG Senegal\\w*|Dakar
RS SRB RI Serbia\\w*|Belgrade|Vu[cč]i[cć]
SL SLE SL Sierra Leone
SG SGP SN Singapore\\w*
SK SVK LO Slovak\\w*|Bratislava|Fico
SI SVN SI Sloven(?:ia|ian|ians|e)
SO SOM SO Somali\\w*|Mogadishu|Al[- ]Shabaab
ZA ZAF SF South Africa\\w*|Pretoria|Ramaphosa
SS SSD OD South Sudan\\w*|Juba
ES ESP SP Spain|Spanish|Madrid
LK LKA CE Sri Lanka\\w*|Colombo
SD SDN SU Sudan(?:ese)?|Khartoum|RSF
SR SUR NS Surinam\\w+
SE SWE SW Swed(?:en|ish)|Stockholm
CH CHE SZ Switzerland|Swiss|SNB
SY SYR SY Syrian?s?|Damascus
TW TWN TW Taiwan\\w*|Taipei
TJ TJK TI Tajik\\w*
TZ TZA TZ Tanzania\\w*
TH THA TH Thailand|Thais?|Bangkok
TG TGO TO Togo(?:lese)?
TT TTO TD Trinidad\\w*
TN TUN TS Tunisia\\w*
TR TUR TU T[uü]rkiye|Turkey|Turkish|Turks|Ankara|Erdo[gğ]an
TM TKM TX Turkmen\\w*
UG UGA UG Uganda\\w*|Kampala
UA UKR UP Ukrain\\w+|Kyiv|Kiev|Zelensk\\w+|Odes+a|Kharkiv|Donetsk|Crimea\\w*
AE ARE AE UAE|Emirat\\w+|Abu Dhabi|Dubai|Fujairah
GB GBR UK UK|U\\.K\\.|Britain|British|United Kingdom|England|London|Downing Street|Starmer
US USA US USA?|U\\.S\\.(?:A\\.)?|United States|America\\w*|Washington|White House|Trump|Pentagon|\
Hegseth|Rubio|Vance|Federal Reserve|the Fed|Fed(?= (?:cuts?|holds?|raises?|hikes?|rate|\
chair|officials?|governor|minutes|keeps?|policy))
UY URY UY Uruguay\\w*
UZ UZB UZ Uzbek\\w*|Tashkent
VE VEN VE Venezuela\\w*|Caracas|Maduro
VN VNM VM Vietnam\\w*|Hanoi
EH ESH WI Western Sahara
YE YEM YM Yemen\\w*|Houthis?|Sana'?a
ZM ZMB ZA Zambia\\w*
ZW ZWE ZI Zimbabwe\\w*|Harare
XK XKX KV Kosov[oa]\\w*|Pristina
EU EUR EU EU|E\\.U\\.|European (?:Union|Commission|Council|Parliament|leaders)|Brussels|ECB|\
von der Leyen|Euro ?zone|euro area
"""

_ROWS = [line.split(" ", 3) for line in _TABLE.strip().splitlines()]
FROM_FIPS = {fips: iso2 for iso2, _, fips, _ in _ROWS} | {"WE": "PS"}
FROM_ISO3 = {iso3: iso2 for iso2, iso3, _, _ in _ROWS}
NAMES = {
    iso2: re.compile(rf"(?<![\w-])(?:{words})(?![\w])") for iso2, _, _, words in _ROWS}
# The look at the first letter saves trying 200 names at every letter of a title: 80 times faster.
_ANY = re.compile(r"(?<![\w-])(?=[A-Zetv])(?:" + "|".join(
    f"(?P<c_{iso2}>(?:{words})(?!\\w))" for iso2, _, _, words in _ROWS) + ")")
_NOT_A_COUNTRY = re.compile(
    r"New Mexico\w*|Indian Ocean|Latin America\w*|South America\w*|North America\w*"
    r"|Central America\w*|African American\w*|Native American\w*|Bank of America|American Airlines"
    r"|Air India|Persian Gulf|French Open|New England|English Channel|South China Sea"
    r"|Washington (?:Post|State|Commanders)|New London|Dutch auction|Indiana\w*|Swiss Re\b"
    r"|American Express|Chinese New Year|Bank of England|Turkey (?:dinner|sandwich|day)")


# "India-EU deal" names two countries. The names with a hyphen of their own stay whole.
_PAIR = re.compile(r"(?<=[A-Za-z.])(?<!Guinea)(?<!Congo)(?<!Al)[-\u2013/](?=[A-Z])")


def in_title(title: str) -> list[str]:
    """ISO2 codes in the order in which an English title names them. "EU" is used for the Union."""
    held = title.replace("Bank of England", "UK central bank")
    held = _NOT_A_COUNTRY.sub(" ", held)
    held = _PAIR.sub(" ", held)
    if held.isupper():
        held = held.title().replace("Us ", "US ").replace("Uk ", "UK ").replace("Eu ", "EU ")
    return list(dict.fromkeys(m.lastgroup[2:] for m in _ANY.finditer(held)))


def without(title: str) -> str:
    """The title without the names of countries, so that they are not also counted as words."""
    return _ANY.sub(" ", title)
