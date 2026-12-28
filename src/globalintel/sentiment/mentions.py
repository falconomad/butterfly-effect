"""What a headline has to do with a company, and which words belong to which company.

The model only hears a tone. This file decides, by fixed rules, whose tone it is:

about      the headline tells something about the firm: it counts
unsure     several firms are named and the tone cannot be given to one: stored, never counted
the rest   the firm is only a place, a platform, a broker with an opinion on others, a seller of
           an offer, the maker of a film or show, or the text is an automatic notice, or
           it is about a rival: never counted
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import pairwise

from .names import Found


def _r(pattern: str) -> re.Pattern[str]:
    return re.compile(re.sub(r"\n\s*", "", pattern), re.IGNORECASE)


# ---------------------------------------------------------------- headlines that tell no tone about a firm

NOTICE = _r(r"""class action|(?:securities|investor) (?:lawsuit|fraud) alert|investors may contact|upcoming deadline|shareholder alert|investor alert|(?:investors?|shareholders?) (?:with|who) (?:losses|lost|suffered)
|securities fraud (?:lawsuit|investigation)|law (?:firm|offices)|lead plaintiff|encourages .{0,40}investors|reminds .{0,40}(?:investors|shareholders)
|\bLLP\b|Rosen |Pomerantz|Levi & Korsinsky|Hagens Berman|Bronstein|Faruqi|Schall |Kessler Topaz|D I S R E G A R D|online[- ]casinos?|casinos? (?:online|en ligne)|\bslots? (?:machine|iron|online)|jeux d'argent""")
HOLDING = _r(r"""\b(?:shares?|stake|position|holdings?|stock) (?:of|in|held by)\b.*\b(?:LLC|L\.L\.C|LP|Inc\.?|Ltd\.?|Advisors?|Advisers|Management|Partners|Trust|Wealth|Capital|Group|Bank|Co\.|Fund|Associates)\b
|\b(?:LLC|LP|Inc\.?|Ltd\.?|Advisors?|Advisers|Management|Partners|Trust|Wealth|Capital|Group|Bank|Co\.|Fund|Associates|Corp)\b.{0,30}\b(?:sells?|sold|buys?|bought|acquires?|purchases?|trims?|cuts?|lowers?|raises?|boosts?|increases?|decreases?|reduces?|grows?|has|takes?|makes?|invests?)\b.{0,50}\b(?:shares?|stake|position|holdings?|stock)\b
|\b(?:director|insider|CEO|CFO|EVP|SVP|VP|COO|president|officer|chairman)\b.{0,40}\b(?:sells?|sold|unloads|buys)\b.{0,40}\b(?:shares|stock)\b
|\b(?:shares?|stock|position|holdings?|stake) (?:(?:position|holdings?|stake) )?(?:sold|bought|acquired|purchased|raised|lifted|boosted|increased|decreased|lowered|reduced|trimmed|cut|grown|sells|up|down) by\b|\$[\d.,]+ ?(?:million|m|k|bn)?\b.{0,20}\b(?:stake|position|holdings) in|\bmakes? new investment in\b|\bnew (?:position|stake|holdings) in\b|Form (?:4|144|13[FDG])|Director/PDMR""")
SHOPPING = _r(r"""\b(?:black friday|cyber monday|prime day|prime deals?|gift (?:guide|ideas|cards?)|coupons?|promo codes?|discount(?:ed)? (?:to|at|on)|\d+ ?% off|refurbished|used but|new in box|\(m/w/d\)|\(h/f\)|usado|nuevo en caja|nueva? sellad\w+|módulo|repuesto|blitzangebote|unter \d+ euro|für (?:nur )?\d+ euro|prezzo|best deals?|deals? (?:on|of the day|under)|save (?:up to )?(?:[$€£]|\d+ ?%)
|lowest price|lifetime (?:of|access)|super s(?:unday|aturday)|\d+ ?€ (?:su|bei|chez|en) amazon|su amazon a |geschenke\b|all-time low price|on sale (?:for|at|now)|for (?:just|only|under) [$€£]|under \$\d+|cheaper than ever|now [$€£]\d+|buying guide|we tested|hands-on
|im angebot|angebote?|günstiger|zum bestpreis|schnäppchen(?! ?\?)|rabatt|reduziert|statt \d+(?! ?(?:prozent|%))|gratis|sparen|oferta\w*|rebaja\w*|descuento\w*|al mejor precio|chollo|en promotion|promo|bon plan|soldes|à prix|moins cher|en réduction
|in offerta|offerte|sconto|sconti|prezzo più basso|minimo storico su amazon|desconto|promoção|em oferta|aanbieding|korting)\b""")
SHOW = _r(r"""\b(?:tv (?:series|show)|series|season|episodes?|finale|premieres?|trailer|teaser|films?|movies?|documentar(?:y|ies)|docu\w*|shows?|sitcom|drama|thriller|comedy|anime|k-drama|reality|review|rom-?com|cast(?:ing)?|starring|stars?|actors?|actress|director's cut|sequel|prequel|spin-?off|reboot|remake|box office|binge|stream it or skip it|now streaming|to (?:watch|stream)|what's (?:new|on|leaving)|playlist|album|songs?|music video|concert|recap|ending explained|cancelled after|renewed for|fight night|knockout|wrestl\w+|smackdown|wrestlemania
|staffel|folgen?|serien?|filme?|doku|schauspieler\w*|zu sehen|streamen|séries?|saisons?|épisodes?|acteurs?|actrices?|temporadas?|episodios?|película\w*|estrenos?|protagoni\w+|actor|actriz|serie|stagion[ei]|puntat[ae]|attor[ei]|temporada|filmes?|estreia\w*|seizoen|aflevering\w*)\b""")
PART_NUMBER = re.compile(r"(?<![$€£\d.,])\b(?=[\w-]*\d{3})[A-Z0-9]{2,}-?[A-Z0-9]*\d{4,}[\w-]*\b|\b\d{7,}\b")   # offers of used machine parts
ONLY_SHOWS = {"NFLX", "DIS", "SKYD"}    # their headlines are about films unless a business word is there
SCREEN = {"NFLX", "DIS", "SKYD", "AAPL", "AMZN", "GOOGL", "CMCSA", "FOXA", "TKO", "LYV"}
HOURS = _r(r"""\b(?:what(?:'s| is| stores?| restaurants?)? (?:are )?open|(?:holiday|store|opening|diner|christmas) hours|open (?:on )?(?:christmas|new year|thanksgiving)|horarios?|cerrarán|öffnungszeiten|orari|horaires)\b""")
HOWTO = _r(r"""^(?:how to|how do i|here's how to|\d+ (?:tips|tricks|ways|hidden|things you|best|iphone|android|features)|tips|tutorial|so (?:richten|nutzen|geht|funktioniert|aktivieren|schalten)|wie (?:man|sie)|comment (?:faire|activer|utiliser|désactiver)|cómo (?:activar|usar|saber|hacer|descargar|instalar|desactivar|recuperar)|come (?:fare|attivare|usare|disattivare|scaricare)|como (?:usar|ativar|fazer|saber|baixar))
|\b(?:wordle|horoscope|crossword|recipes?|easter eggs?|wallpapers?|gameplay|walkthrough|cheats|ringtone)\b|\bvs\.? (?:the )?(?:samsung|galaxy|pixel)\b""")
CRIME = _r(r"""\b(?:man|woman|teen(?:ager)?s?|suspects?|driver|passenger|police|cops?|deput(?:y|ies)|sheriff|robber\w*|shoplift\w*|stabb\w+|shooting|shot|kill\w*|murder\w*|homicide|assault\w*|theft|thie(?:f|ves)|stole|stolen|arrest\w*|burglar\w*|carjack\w*|crash(?:es|ed)? (?:into|on|in|kills?)|pedestrian|parking lot|hospitali[sz]ed|dies|polizei|unfall|festgenommen|raub|überfall|diebstahl|dieb\w*|täter|messer\w*|vole|volée?s?|drogue|agress\w+|couteau|cambriol\w+|ladr[oó]n\w*|rob[óa]\w*|policía|robo|asalto|detenid\w+|accidente|carabinieri|rapina|incidente|arrestat\w+|gendarmes|braquage|vol|polícia|assalto|preso)\b""")
PLACE_FIRMS = {"WMT", "COST", "KR", "MCD", "SBUX", "TGT", "UBER", "AMZN", "TSLA", "CVS", "BBY", "LOW", "HD", "DG", "DLTR", "CMG", "YUM", "DPZ",
               "UPS", "FDX", "ABNB", "DASH", "MAR", "HLT", "F", "GM", "BAC", "WFC", "C", "JPM", "TFC", "PNC", "USB", "RCL", "CCL", "NCLH", "META", "GOOGL"}
PLATFORM = _r(r"""\b(?:on|via|through|over|in|auf|bei|über|per|sur|dans|en|por|sul?|nel|tramite|no|pelo|op|een|une|a|un|ein|eine|her|his|their|une|son|seu|sua|private|viral|deleted|fake|deepfake|the|this|a)\s+(?:\w+\s)?$""")
PLATFORM_AFTER = _r(r"""^(?:[- ](?:posts?|stor(?:y|ies)|reels?|live|video|channel|page|group\w*|account|user\w*|followers|influencer\w*|chat\w*|message\w*|nachricht\w*|beitrag|gruppen?|kanal|konto|app\b|watch\b|clip|comments?|profile|star\w*|marketplace))""")
PLATFORMS = {"Instagram", "Facebook", "WhatsApp", "YouTube", "Threads", "Reddit", "LinkedIn", "Twitch", "Android", "iPhone", "Google", "Xbox"}
CHARITY = _r(r"""\b(?:donat\w+|foundation|scholar\w*|grants?|toys? (?:drive|for tots)|food bank|volunteer\w*|ribbon[- ]cutting|now hiring|job fair)\b""")
PRODUCT = _r(r"""\b(?:iphone|ipad|macbook|airpods|apple watch|apple tv|ios|macos|carplay|android|chromecast|pixel|gmail|chrome|google (?:maps|photos|home|calendar|play|docs|analytics|messages|drive)|fire tv|kindle|echo|alexa|ring (?:camera|doorbell)|xbox|game pass|windows \d+|outlook|surface|copilot|geforce|rtx \d+|playstation|galaxy|disney\+|prime video|photoshop|air force \d|air jordan|jordans?|sneakers?|dunk|us force)\b""")
BUSINESS = _r(r"""\b(?:shares?|stocks?|aktien?|acciones|azioni|ações|bourse|bolsa|borsa|earnings|profits?|revenues?|sales|umsatz\w*|gewinn\w*|ventas|vendite|ventes|vendas|guidance|outlook|analysts?|price target|kursziel|upgrad\w+|downgrad\w+|billions?|millions?|milliarden?|millionen|milliards?|millones|miliardi|milioni|bilhões|milhões|bn|antitrust|lawsuit|sues?|sued|fine[ds]?|probe[ds]?|investigat\w+|regulators?|recall\w*|layoffs?|job cuts|strike|union|ceo|merger|acqui\w+|takeover|deal with|partner\w*|supply|chips?|factory|plant|tariffs?|ban(?:s|ned)?|court|judge|senate|congress|outage|breach|hack\w*|invest\w*|demand|market share|raises? prices?|price (?:hike|increase|rise)|delays?|expands?|launch\w* in|quarter\w*|q[1-4])\b|[$€£] ?\d""")

# ---------------------------------------------------------------- a bank or rating firm that speaks about others

VOICES = {"GS", "MS", "JPM", "C", "BAC", "WFC", "RJF", "BLK", "KKR", "BX", "APO", "MCO", "SPGI", "MSCI", "IT", "STT", "SCHW", "BNY", "TROW", "IVZ", "BEN", "USB", "PNC", "NTRS", "MRSH", "NDAQ", "ICE", "FDS", "CBOE", "CME", "CBRE", "TFC", "KEY", "RF", "FITB", "CFG", "HBAN", "MTB"}
FUNDS = {"IVZ", "TROW", "BLK", "BEN", "STT", "GS", "JPM", "SCHW"}    # an ETF with their name is a product
OPINION = _r(r"""\b(?:price targets?|upgrades?d?|downgrades?d?|initiat\w+|reiterat\w+|overweight|underweight|equal[- ]weight|outperform|buy rating|rating|ratings|sees?|says?|said|expects?|forecasts?|predicts?|warns?|according to|analysts?|strategists?|economists?|note|survey|report|recommends?|picks?|favou?rs?|bullish|bearish|cuts?|raises?|lifts?|migliora|peggiora|conferma|lowers|maintains?|affirms?|assigns?
|kursziel|analyse|stuft|belässt|hebt|senkt|sieht|erwartet|rät|warnt|laut|recommand\w+|relève|abaisse|objectif de cours|selon|prévoit|según|prevé|ve|recorta|eleva|advierte|recomienda|secondo|alza|taglia|vede|prevede|mantém|vê|segundo|recomenda|corta|volgens|verhoogt|verlaagt|neutral|hold|halten|kaufen|verkaufen|buy|sell|projec\w+|proyecta\w*|study|studie|étude|estudio|studio|onderzoek|index)\b""")
RESEARCH = {"IT"}    # a firm whose work is to speak about others: only its own shares and results count
RIVAL = _r(r"""^(?:['’]s)?(?:[- ]\w+)?[- ](?:rivals?|challengers?|killers?|competitors?|konkurrent\w*|rivale?n?|concurrente?s?)\b""")
OWN_NEWS = _r(r"""\b(?:earnings|profits?|revenue|net income|quarter\w*|q[1-4]|results|dividend|buyback|layoffs?|job cuts|fined?|sued|lawsuit|settle\w*|probe|gewinn|quartal\w*|bénéfice|beneficio|ganancias|utile|utili|lucro|(?:its|own) (?:stock|shares))\b""")

# ---------------------------------------------------------------- several firms in one headline

BREAKS = re.compile(r"\s*(?:;|\s[-–—|]\s|,\s(?=(?:while|as|but|after|whereas|während|aber|mientras|pero|mentre|ma|tandis|mais|enquanto|mas|terwijl|maar)\b)"
                    r"|\b(?:while|whereas|but|as|während|aber|mientras|pero|mentre|tandis que|mais|enquanto|terwijl|maar)\b)\s*", re.IGNORECASE)
JOIN = re.compile(r"^(?:\s|,|&|/|\+|'s?|and|und|et|y|e|en|ed|or|oder|o|ou|as well as|both|stocks?|shares?|aktien?)*$", re.IGNORECASE)
AGAINST = _r(r"""\b(?:beats?|overtakes?|surpass\w*|passes|tops|outperforms?|instead of|rather than|over|versus|vs\.?|than|sues?|sued|rivals?|competitor\w*|challenges?|threat\w*|against|loses? to|replac\w+|switch\w* (?:from|to)|ditch\w*|better|bad news for|good news for|overholt|überholt|statt|gegen|als|supera|contra|frente a|mejor que|dépasse|contre|devant|batte|contro|meglio|ultrapassa|tegen|dan)\b""")


@dataclass(frozen=True)
class Mention:
    found: Found
    use: str            # about, unsure or the reason why it is not counted
    text: str           # the words whose tone is asked for. The whole headline, or a part of it
    sure: float         # how sure we are that the tone belongs to this firm, 0 to 1. Fixed steps
    why: str


PROOF = {"ticker": 1.0, "name": 0.95, "organisation": 0.9, "money": 0.75}


def role(title: str, found: Found) -> str:
    """Why this firm's mention does not count, or "about"."""
    before, after = title[:found.start], title[found.end:]
    if NOTICE.search(title):
        return "notice"
    if HOLDING.search(title):
        return "holding"
    if found.ticker in FUNDS and re.search(r"\bETFs?\b|\bfunds?\b", title) and not OWN_NEWS.search(title):
        return "product"
    if RIVAL.search(after):
        return "rival"
    speaks = OPINION.search(title) or after.startswith(":") or found.ticker in RESEARCH
    if found.ticker in VOICES and speaks and not OWN_NEWS.search(title):
        aktie = re.match(r"[- ](?:aktien?|stock|shares?)\b|\s?\((?:NYSE|NASDAQ)", after, re.IGNORECASE)
        if not aktie:
            return "voice"
    business = bool(BUSINESS.search(title))
    if found.name in PLATFORMS and (PLATFORM.search(before) or PLATFORM_AFTER.search(after)) and not re.search(
            r"\b(?:ban\w*|fine[ds]?|probe|sue[ds]?|lawsuit|outage|down|regulat\w+|billion)\b", title, re.IGNORECASE):
        return "platform"
    if SHOPPING.search(title) and not re.search(r"\b(?:stock|shares|aktie|acciones|azioni|earnings|revenue|sales (?:rise|fall|jump|drop))\b", title, re.IGNORECASE):
        return "offer"
    if PART_NUMBER.search(title) and not business:
        return "offer"
    if found.ticker in ONLY_SHOWS and not business:
        return "show"
    if found.ticker in SCREEN and SHOW.search(title) and not re.search(
            r"\b(?:shares?|stocks?|aktien?|earnings|subscribers?|abonn\w+|suscriptores|billions?|merger|acqui\w+|takeover|layoffs?|sued?|lawsuit|antitrust|analysts?|revenue|quarter\w*)\b", title, re.IGNORECASE):
        return "show"
    if HOWTO.search(title) or HOURS.search(title):
        return "howto"
    if found.kind == "brand" and found.name in PLATFORMS and not business and found.start > 0:
        return "platform"
    if found.ticker in PLACE_FIRMS and CRIME.search(title) and not re.search(
            r"\b(?:shares?|stocks?|recall\w*|nhtsa|autopilot|fsd|robotaxi|lawsuit|sue[ds]?|settle\w*|billion|million|regulator\w*|investigat\w+ into|probe)\b", title, re.IGNORECASE):
        return "local"
    if CHARITY.search(title) and not business:
        return "charity"
    if PRODUCT.search(title) and not business:
        return "product"
    return "about"


def _parts(title: str) -> list[tuple[int, int]]:
    out, start = [], 0
    for m in BREAKS.finditer(title):
        out.append((start, m.start()))
        start = m.end()
    out.append((start, len(title)))
    return [(a, b) for a, b in out if b > a]


def assign(title: str, found: list[Found]) -> list[Mention]:
    """One record per firm in the headline."""
    roles = {f.ticker: role(title, f) for f in found}
    real = [f for f in found if roles[f.ticker] == "about"]
    out = [Mention(f, roles[f.ticker], "", 0.0, "fixed word rule") for f in found if f not in real]
    if len(real) == 1:
        f = real[0]
        return [*out, Mention(f, "about", title, PROOF[f.proof], "the only firm that the headline is about")]
    parts = _parts(title)
    here = {f.ticker: next(((a, b) for a, b in parts if a <= f.start < b), (0, len(title))) for f in real}
    for f in real:
        a, b = here[f.ticker]
        same = [g for g in real if here[g.ticker] == (a, b)]
        words = title[a:b].strip(" ,:;-–—")
        if len(same) == 1 and (words == title or len(words.split()) >= 4 and BUSINESS.search(words.replace(f.name, ""))):
            out.append(Mention(f, "about", words, round(PROOF[f.proof] * .85, 3), "its own part of the headline"))
            continue
        listed = len(same) > 1 and all(JOIN.match(title[g.end:h.start]) for g, h in pairwise(same))
        if listed and not AGAINST.search(title[a:b]):
            out.append(Mention(f, "about", words, round(PROOF[f.proof] * .8, 3), "named in one list, so one tone for all"))
        elif len(same) == 1:
            out.append(Mention(f, "unsure", "", 0.0, "its part of the headline says too little"))
        else:
            out.append(Mention(f, "unsure", "", 0.0, "several firms in one statement"))
    return out
