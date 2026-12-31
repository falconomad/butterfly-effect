"""Word rules of the event module: what a headline is about, who publishes it, what it adds.

Everything here is a fixed list that a reader can check. Nothing is learned from data, and no list
says how important a story is. docs/news.md explains each rule in plain words.
"""

from __future__ import annotations

import html
import re


def _c(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# ---------------------------------------------------------------- what an English headline is about

_ATTACK = (r"(?:attack\w*|(?<!-)strikes?|struck|(?<!-)(?<!outage )(?<!storm )hits?|sabotag\w*|bomb\w*"
           r"|drones?|missiles?"
           r"|damag\w*|sever\w*|destroy\w*|ablaze|on fire|shell(?:ed|ing))")
_SITE = (r"(?:refiner(?:y|ies)|pipelines?|power (?:plants?|grid|stations?|lines?|facilit\w+|infra\w+)"
         r"|substations?|energy (?:sites?|facilit\w+|infra\w+|system|sector|targets?)"
         r"|oil (?:depots?|terminals?|facilit\w+|sites?|fields?|infra\w+|hubs?|storage)"
         r"|gas (?:fields?|plants?|facilit\w+|storage|terminals?|infra\w+)|fuel depots?"
         r"|(?:undersea|subsea|data|submarine) cables?|nuclear (?:plants?|sites?|facilit\w+|power)"
         r"|ports?|railways?|bridges?|dams?|airports?|terminals?|desalination\w*|LNG"
         r"|arms factor\w+"
         r"|critical infrastructure|data cent(?:er|re)s?)")
_RISE = r"(?:rise|rises|rose|fall|falls|fell|jump\w*|drop\w*|grew|grow\w*|shr[aiu]nk\w*|surge\w*" \
        r"|slow\w*|slump\w*|climb\w*|eas(?:e|es|ed|ing)|cool\w*|hit\w*|accelerat\w*|soar\w*|wid\w+" \
        r"|narrow\w*|contract\w*|expand\w*|unchanged|steady|beat\w*|miss\w*|forecast\w*|up|down)"

# The first rule that matches gives the category. Order: the most specific act comes first.
_SHIP = r"(?:tankers?|cargo ships?|container ships?|bulk carriers?|(?:fuel |merchant |commercial )?" \
        r"vessels?|(?:LNG|gas|oil) carriers?|merchant ships?)"
_NO_LABOUR = (r"^(?!.*\b(?:unions?|workers|staff|pilots|cabin crew|walkouts?|security strikes?|pay talks"
              r"|industrial action|birds?|tarmac|sailboat|travellers|passengers)\b).*?")
_MOVE = r"(?:tripl\w+|doubl\w+|ris(?:e|es|ing)|rose|fall|falls|fell|jump\w*|surg\w+|soar\w*|slump\w*" \
        r"|drop\w*|climb\w*|grow\w*|grew|up|down|slow\w*|dip\w*|declin\w*|unchanged)"
CATEGORIES: list[tuple[str, re.Pattern[str]]] = [(name, _c(rule)) for name, rule in [
    ("shipping", rf"\b{_SHIP}\b.{{0,50}}\b{_ATTACK}\b|\b{_ATTACK}\b.{{0,40}}\b{_SHIP}\b"),
    ("infrastructure_attack",
     (_NO_LABOUR + rf"(?:\b{_ATTACK}\b.{{0,60}}\b{_SITE}\b|\b{_SITE}\b.{{0,45}}\b{_ATTACK}\b"
     r"|\bcyber ?-?attack.{0,60}\b(?:grid|bank|airport|port|ministry|hospital system|government))")),
    ("regulation", r"\bproposes? (?:a )?(?:new )?rules?\b|\bfinal rule\b"),
    ("export_control",
     (r"\bexport(?:s|ation)? (?:ban|curb|control|restriction|licen[cs]e|quota|limit|halt|embargo)\w*"
     r"|\b(?:bans?|banned|halts?|halted|curbs?|restrict\w*|suspend\w*|block\w*|limits?|stops?)"
     r"\b.{0,30}\bexports?\b(?! growth)|\bexports? of .{0,40}\b(?:banned|halted|suspended|curbed)\b"
     r"|\bentity list\b|\bchip (?:curbs?|bans?|restrictions?|export)"
     r"|\brare[- ]earths? .{0,25}(?:curb|ban|control|restrict|licen[cs])")),
    ("sanctions",
     (r"\b(?<!regulatory )(?<!facing )sanction(?:s|ed|ing)?\b(?! (?:strength|post|load|order|bus))"
     r"|\bOFAC\b|\bembargo\w*"
     r"|\b(?:asset|assets) (?:freeze|frozen)|\bfrozen (?:Russian |Iranian |state )?assets"
     r"|\boil price cap\b|\brestrictive measures\b|\bshadow fleet\b")),
    ("tariff",
     (r"^(?!.*\b(?:TRAI|telecom\w*|leased circuit|roaming|call rates?)\b).*?"
      r"\b(?<!power )(?<!electricity )(?<!water )(?<!energy )(?<!gas )tariffs?\b"
     r"|\bimport (?:dut(?:y|ies)|tax|lev(?:y|ies)|ban|curb|quota|surcharge)\w*"
     r"|\bcustoms dut(?:y|ies)\b|\banti-?dumping\b|\bcountervailing\b|\btrade war\b"
     r"|\bSection (?:301|232|122|201)\b|\bdut(?:y|ies) on (?:imports?|steel|goods|car|ethanol)"
     r"|\bdoubling duties\b|\bban\w* .{0,25}\bimports?\b")),
    ("trade_agreement",
     (r"\btrade (?:deal|pact|agreement|talks?|truce|treaty|negotiat\w+|accord|framework)s?\b"
     r"|\bfree[- ]trade\b|\bFTA\b|\bUSMCA\b|\bMercosur\b|\bCPTPP\b|\bRCEP\b|\bcustoms union\b"
     r"|\bWTO\b|\b(?:tariff|economic partnership) (?:deal|agreement|truce)\b")),
    ("shipping",
     (r"\bStrait of \w+|\bHormuz\b|\bRed Sea\b(?! (?:Global|resort|Film|Fund|International))|\bSuez\b|\bPanama Canal\b|\bBab[- ]el|\bBosphorus\b"
     r"|\b(?:oil |fuel |gas |LNG |chemical )?tankers?\b(?! (?:truck|lorry|driver|crash|overturn))"
     r"|\b(?:container|cargo|merchant|commercial) (?:ships?|vessels?|shipping)\b"
     r"|\bshipping (?:lanes?|routes?|rates?|lines?|traffic|firms?|giants?|costs?|disruption)"
     r"|\bfreight rates?\b|\bport (?:strike|closure|congestion|workers|shutdown)"
     r"|\bdockworkers?\b|\bnaval blockade\b|\bpira(?:cy|tes)\b.{0,40}\b(?:ship|vessel|somali|gulf)"
     r"|\bblockade of\b|\bmaritime (?:security|traffic|corridor|trade|insur\w+)")),
    ("macro_data",
     (r"^(?!.*\b(?:rates?|hikes?|ECB|minutes|governor)\b).*\b(?:PCE|CPI|inflation|consumer prices|GDP"
      r"|payrolls|unemployment rate|jobless claims|consumer confidence|retail sales"
      r"|industrial (?:output|production)|prices climbed)\b.*(?:\d|\b" + _MOVE + r"\b)"
      r"|\binflation (?:gauge|measure)\b"
      r"|^(?!.*\b(?:oil|crude|gas|LNG)\b).*\b(?:exports?|imports?)\b.{0,40}\b" + _MOVE
      + r"\b.{0,40}(?:%|\bpct|per ?cent|million|billion)")),
    ("central_bank",
     (r"(?:\bcentral banks?\b|\bFederal Reserve\b|\b(?:the |US |U\.S\. )?Fed\b(?!-|eral|Ex)|\bECB\b"
      r"|\bBank of (?:England|Japan|Canada|Korea|Israel|Thailand|Mexico|Russia|Ghana|Uganda|Italy"
      r"|France|Spain|Greece)\b|\bBundesbank\b|\bRBI\b|\bPBOC\b|\bBOJ\b|(?-i:\bBoE\b)|\bBOK\b"
      r"|\bRiksbank\b|\bNorges Bank\b|\bSNB\b|\bReserve Bank\b)"
      r"(?=.*\b(?:rates?|polic\w+|hikes?|cuts?|holds?|rais\w+|inflation|reserves?|liquidity|governor"
      r"|chair\w*|president|interven\w+|bonds?|minutes|forex|currency|decision|eas(?:e|es|ing)"
      r"|tighten\w*|gold|stimulus|stability|dollars?|independence|sees|warns?|fire|firing)\b"
      r"|.*\b(?:Cook|Bowman|Lagarde|Powell|Warsh|Hassett|Ueda|Bailey)\b)"
      r"|\b(?:rates?|hikes?|cuts?|inflation|policy|governor|independence)\b.{0,50}"
      r"(?:\bcentral bank|\bFederal Reserve\b|\bFed\b|\bECB\b|\bBank of (?:England|Japan|Canada)"
      r"|\bRBI\b|\bBOJ\b)|\bmonetary policy\b"
      r"|\b(?<!mortgage )(?:interest|policy|repo|benchmark|key) rates?\b"
      r"|\brate (?:cut|hike|decision|rise|increase)s?\b|\bquantitative (?:easing|tightening)\b")),
    ("corporate",
     (r"\b(?:LNG|gas|oil|lithium|copper|uranium|rare[- ]earths?|refinery)\b.{0,80}\b(?:FID"
      r"|final investment|sales and purchase|stake|slice|first cargo|private placement|drilling"
      r"|offtake)\b|\b(?:FID|final investment decision|stake in|slice of|first (?:\w+ )?cargo"
      r"|\d+-year|private placement)\b.{0,60}\b(?:LNG|gas|oil|lithium|copper|uranium|minerals?)\b")),
    ("resource_disruption",
     (r"\bOPEC\+?|\b(?:oil|crude|petroleum) (?:output|supply|supplies|production|prices?|exports?"
     r"|flows?|shipments?|stocks|market|field|reserves?|imports?)\b|\bBrent\b|\bcrude\b"
     r"|\b(?:natural )?gas (?:supply|supplies|prices?|exports?|flows?|shipments?|storage|output"
     r"|imports?|field|deal|transit)\b|\bLNG\b|\bpipelines?\b|\brefiner(?:y|ies)\b"
     r"|\b(?:nationwide|massive|widespread|major|rolling|national) (?:blackout|power (?:cut|outage))s?"
     r"|\bblackouts?\b|\bpower grid\b|\benergy (?:crisis|emergency|shortage|supplies|supply)\b"
     r"|\b(?:fuel|food|water|gas|petrol|diesel|helium|chip|fertili[sz]er|wheat|grain) shortages?\b"
     r"|\bforce majeure\b|\b(?:copper|lithium|uranium|cobalt|nickel|gold|coal|iron ore) (?:mines?(?! (?:rescue|collapse"
      r"|accident|blast|explosion|fire|disaster|tragedy))"
     r"|output|supply|production|prices?|miners?)\b|\brare[- ]earths?\b|\bcritical minerals?\b"
     r"|\b(?:wheat|grain|cocoa|coffee|rice|corn|soy\w*|fertili[sz]er|aluminium|aluminum|copper"
     r"|nickel) (?:supply|supplies|prices?|harvest|crop|exports?|output)\b")),
    ("election",
     (r"\b(?:presidential|parliamentary|general|snap|national|federal|legislative|early|mid-?term)"
     r" (?:elections?|vote|polls?|run-?off|ballot)\b|\belections?\b|\brun-?off\b|\breferendum\b"
     r"|\bpolls (?:open|close)\b|\bexit polls?\b|\bvoters? (?:head|go|cast|choose|reject)"
     r"|\bcoalition (?:talks|government|deal)\b|\belectoral\b")),
    ("conflict",
     (r"\bmissiles?\b|\bair ?-?strikes?\b|\bdrones? (?:attack|strike|raid|hit|kill|barrage|incursion)"
     r"|\b(?:attack|killer|enemy|Russian|Ukrainian|Iranian|Houthi) drones?\b|\bdrones? .{0,30}\b"
     r"(?:shot down|downed|intercept\w*)|\bshell(?:ing|ed)\b|\btroops?\b|\binva(?:sion|de|ded|ding)\b"
     r"|\bmilitary (?:strike|action|intervention|operation|build-?up|drills?|exercises?|attack"
     r"|offensive|aid|base|threat|response|campaign|presence|option)s?\b|\bwarplanes?\b"
     r"|\bfighter jets?\b|\bairspace\b|\bwarships?\b|\baircraft carriers?\b"
     r"|\b(?:peace|cease-?fire|truce)\b(?=.{0,40}\b(?:end|broke|collaps|violat|hold|expire|fail))"
     r"|\bcease-?fires?\b|\btruce\b|\bhostilities\b|(?<!secretary of )(?<!department of )(?<!cold )(?<!anti-)(?<!all-out )(?<!trade )\bwar\b(?! (?:zones?|memorial|hero|veteran|on drugs"
     r"|film|movie|game|room|chest|II|I|dead|graves?|of words|bride))"
     r"|\b(?:militants?|insurgents?|jihadis?t?s?|rebels?|gunmen|terrorists?|soldiers?|army|troops"
     r"|Boko Haram|ISWAP|RSF|M23|Hamas|Hezbollah|IDF|Taliban|Houthis?|Al[- ]Shabaab)\b"
     r".{0,60}\b(?:kill\w*|attack\w*|captur\w*|seiz\w*|advanc\w*|dead|ambush\w*|strikes?|clash\w*"
     r"|offensive|bomb\w*)\b|\bterror(?:ist)? attack\b|\bnuclear (?:test|weapon|warhead|strike|arsenal"
     r")s?\b|\bmobili[sz]ation\b|\bannex\w*|\bfront ?line\b|\bmartyr")),
    ("politics",
     (r"\bcoup\b(?! de)|\bimpeach\w*|\bas (?:vice[- ])?president\b|\bno-confidence\b|\bconfidence vote\b|\bmartial law\b"
     r"|\bstate of emergency\b|\bcabinet (?:reshuffle|collapse|crisis|minister)\w*"
     r"|\bgovernment (?:collapse|falls?|resigns?|shutdown|crisis)\w*|\bshutdown\b.{0,30}\b"
     r"(?:government|federal|Congress|Senate)|\bdissolv\w+ parliament|\bparliament dissol\w+"
     r"|\b(?:president|prime minister|premier|chancellor|finance minister|foreign minister|"
     r"defen[cs]e minister|governor of the)\b.{0,50}\b(?:resign\w*|quits?|steps? down|ousted|sacked"
     r"|fired|dismiss\w*|arrest\w*|dies|dead|assassinat\w*|sworn in|jailed|convicted|indicted)\b"
     r"|\b(?:resign\w*|ousts?|sacks?|sworn in|assassinat\w*)\b.{0,50}\b(?:president|prime minister"
     r"|premier|chancellor|minister|PM)\b|\bmass protests?\b|\bprotest(?:s|ers)\b.{0,60}\b"
     r"(?:government|president|prime minister|nationwide|thousands|parliament|regime)\b"
     r"|\b(?:thousands|nationwide)\b.{0,40}\bprotest\w*|\bgeneral strike\b|\bmilitary junta\b"
     r"|\bnew (?:prime minister|president|government|chancellor|premier)\b")),
    ("macro_data",
     (r"\b(?:inflation|consumer prices?|CPI|PPI|GDP|jobless (?:claims|rate)|unemployment(?! (?:systems?|insurance|benefits?|portals?|claims? system))"
     r"|nonfarm payrolls?|payrolls|retail sales|industrial (?:output|production|profits?)"
     r"|factory (?:output|activity|orders)|manufacturing (?:PMI|activity)|PMI|trade (?:deficit"
     r"|surplus|gap|balance)|current account|consumer confidence|business confidence|housing starts"
     r"|foreign (?:exchange )?reserves|public debt|government borrowing|budget deficit)\b"
     rf"|\b(?:economy|exports?|imports?)\b.{{0,25}}\b{_RISE}\b|\brecession\b|\bstagflation\b"
     r"|\beconomic (?:growth|output|contraction|slowdown|recovery)\b")),
    ("disaster",
     (r"\b(?:earthquakes?|quakes?|tsunami|hurricanes?|typhoons?|cyclones?|tornado(?:es)?|floods?"
     r"|flooding|flash floods?|wildfires?|bushfires?|volcan\w+|eruption|landslides?|mudslides?"
     r"|avalanche|famine|drought|heat ?wave|blizzard|winter storm|storms?|monsoon"
     r"|Ebola|cholera|outbreak|epidemic|pandemic|bird flu|mpox|virus"
     r"|(?:mine|factory|plant|building|bridge|dam) (?:collapse|rescue|accident|blast|explosion|fire|disaster)s?"
     r"|plane crash|air crash|train (?:crash|collision|derail\w*)|ferry (?:sinks?|capsiz\w*)"
     r"|(?:factory|plant|warehouse|refinery) .{0,20}(?:blasts?|explosions?)"
     r"|(?:blasts?|explosions?|detonations?) .{0,40}(?:factory|plant|warehouse|mine|depot))\b")),
    ("economic_policy",
     (r"\b(?:national|federal|supplementary|state|union|record|draft|austerity|wartime|defen[cs]e"
     r"|\d{4}(?:-\d+)?|EU|government) budget\b|\bbudget (?:bill|law|vote|talks|crisis|cuts?|plan|gap"
     r"|passed|approved)\b|\bstimulus\b|\bfiscal (?!year|20|quarter|first|second|third|fourth|Q\d)\w+|\bdebt (?:ceiling|brake|crisis|relief"
     r"|restructur\w+|default|limit|swap)\b|\bbailout\b|\bIMF\b|\bWorld Bank\b|\bausterity\b"
     r"|\bsubsid(?:y|ies)\b|\bnationali[sz](?:e|es|ed|ing|ation)\b(?!ed citizen)|\bprivati[sz]\w+"
     r"|\bcapital controls\b|\bdevalu\w+|\bcurrency (?:peg|crisis|intervention|board|reform)\b"
     r"|\bsovereign (?:default|debt|wealth|rating|bond)\w*|\bcredit rating\b|\bpension reform\b"
     r"|\b(?:corporate|wealth|windfall|income|carbon|fuel|sales|value[- ]added|digital services?)"
     r" tax(?:es)?\b|\btax (?:cuts?|reform|hikes?|bill|overhaul|breaks?)\b|\bminimum wage\b"
     r"|\bprice (?:caps?|controls?|freeze)\b|\bindustrial policy\b|\bmilitary spending\b"
     r"|\bdefen[cs]e spending\b|\beurobonds?\b|\breparations loan\b"
     r"|\b(?:rupee|yen|yuan|ruble|rouble|lira|won|peso|naira|cedi|euro|dollar)\b.{0,30}\b"
     r"(?:record low|record high|weakest|strongest|plung\w+|slides?|tumbl\w+|interven\w+)")),
    ("regulation",
     (r"\bantitrust\b|\bstate aid\b|\bcompetition (?:watchdog|authority|commission|regulator|probe|law)\b"
     r"|\bmerger (?:review|probe|control)\b|\b(?:EU|European Commission|regulators?|watchdog|FTC"
     r"|FCC|(?-i:SEC|FDA|EPA|DOJ)|Justice Department|lawmakers?|parliament|Senate|Congress|Supreme Court"
     r"|government|ministry)\b.{0,50}\b(?:fines?|fined|bans?|banned|probe\w*|investigat\w*|sues?"
     r"|blocks?|approves?|passes|passed|adopts?|adopted|new rules?|crackdown|rules? (?:against|that)"
     r"|strikes? down|overturn\w*|limits?|orders?|tighten\w*|eases?)\b"
     r"|\bAI (?:Act|law|regulation|rules)\b|\bDigital Markets Act\b|\bemissions? (?:rules?|"
     r"standards?|trading)\b|\bcarbon border\b|\bdata (?:privacy|protection) (?:law|act|rules)\b")),
    ("diplomacy",
     (r"\bsummit\b|\bpeace (?:talks?|deal|plan|process|agreement|proposal|treaty|summit|negotiat\w+"
     r"|framework|accord)\b|\bambassadors?\b|\bdiploma(?:t|ts|tic|cy)\b|\bforeign ministers?\b"
     r"|\bforeign ministry\b|\bbilateral\b|\btreaty\b|\benvoys?\b|\bSecurity Council\b"
     r"|\bnormali[sz]ation (?:of|deal|talks)\b|\bnegotiat\w+|\bNATO\b|\bUN (?:General|resolution|vote"
     r"|chief)\b|\bnuclear (?:deal|talks|program\w*|agreement)\b|\bstate visit\b|\bG(?:7|20)\b"
     r"|\bBRICS\b|\bASEAN\b|\bstrategic partnership\b|\bdefen[cs]e (?:pact|agreement|deal)\b"
     r"|\bprisoner (?:swap|exchange)\b|\bhostages?\b|\bterritorial\b|\bsovereignty\b"
     r"|\b(?:meets?|met|calls?|talks?) (?:with )?(?:Putin|Trump|Xi|Zelensk\w+|Netanyahu|Eisenkot)\b"
     r"|\bprovocation\b|\bultimatum\b")),
    ("corporate",
     (r"\b(?:acquires?|acquisition|merger|takeover|buyout)\b.{0,60}\b(?:billion|bn)\b"
     r"|\b(?:billion|bn)\b.{0,60}\b(?:acquisition|merger|takeover|buyout|deal)\b"
     r"|\bfiles? for (?:bankruptcy|chapter 11|insolvency)\b|\bbankruptcy (?:protection|filing)\b"
     r"|\b(?:to cut|cuts|cutting|slash\w*|axe\w*) .{0,15}\d[\d,]* jobs\b|\bmass layoffs\b"
     r"|\b(?:halts?|suspends?|stops?|pauses?) (?:production|output|operations|deliveries)\b"
     r"|\b(?:recalls?|recalling) .{0,20}(?:million|\d{3},\d{3})\b")),
]]

# Headlines that are not news about the world economy or politics, whatever words they use.
NOT_NEWS = _c(
    r"\b(?:football|soccer|cricket|rugby|NBA|NFL|NHL|MLB|NCAA|UFC|FIFA|Premier League|Champions"
    r" League|La Liga|Serie A|Bundesliga|Formula 1|F1|Olympi\w+|World Cup|Test match|quarterback"
    r"|touchdown|playoffs?|midfielder|striker|goalkeeper|innings|wicket\w*|coach|head-to-head"
    r"|tennis|golf|boxing|wrestl\w+|World Juniors|Super Bowl|grand prix|marathon|NPFL|AFCON"
    r"|box office|movie|film|trailer|season \d+|episode|Netflix|celebrity|actor|actress|singer"
    r"|rapper|album|song|concert|K-pop|Bollywood|Hollywood|Oscars?|Grammy|Emmy|Star Wars|Game of"
    r" Thrones|Marvel|anime|video ?games?|gamers?|gameplay|Xbox|PlayStation|Nintendo|Fortnite"
    r"|recipes?|horoscope|zodiac|astrolog\w+|lottery|jackpot|crossword|quiz|Wordle|obituar\w+"
    r"|wedding|divorce|dating|girlfriend|boyfriend|influencer|fashion|beauty|diet|weight loss"
    r"|travel guide|best (?:laptops?|phones?|deals?|high-yield)|high-yield savings|HELOC|home equity"
    r"|mortgage rates?|credit cards?|CD rates?|personal loans?|refinanc\w+|savings (?:account|rate)s?"
    r"|class action|shareholder alert|investor(?:s)? (?:alert|counsel|deadline)|lead plaintiff"
    r"|law (?:firm|offices)|DEADLINE:|LLP|own shares|buyback|transaction in|price target"
    r"|stocks? to (?:buy|watch)|should you (?:buy|sell)|dividend|net worth"
    r"|world war (?:I|II|1|2|one|two)|WWI+|civil war (?:era|re-?enact\w+)|\d+ years ago"
    r"|(?:\d+(?:th|st|nd|rd)|death|first|second) anniversary|on this day|flashback|throwback"
    r"|museum|book review|novel|author|podcast|documentary|exhibition|festival|carol"
    r"|student council|school board|county|city council|town council|village|township|borough"
    r"|sheriff|mayor(?:al)?|parish council|high school|alderm[ae]n|panchayat|municipal\w*|zilla"
    r"|civic poll\w*|local (?:body|bodies|elections?)|student union|union elections?|by-?election|hill council|LAHDC|mock (?:bomb|drills?)|gold rate"
    r"|bar association|press club|homecoming|Santa|reindeer|gift guide"
    r"|cruise ship|travell?ers?|commuters?|motorist|driver|shoppers?|supermarket|pub"
    r"|storm (?:the|out)|by storm|home invasion|invaded? .{0,30}homes?|archives|parish|see full results|flood of|flooded with|perfect storm|brainstorm|firestorm"
    r"|price war|culture war|war of words|tug of war|star-studded|coup de|bidding war|turf war"
    r"|peace of mind|rest in peace|troop of|scouts?|viral|meme|TikTok (?:star|trend)"
    r"|computer virus|landslide (?:win|victory)|power couple|trade (?:deadline|rumou?rs?|show|fair"
    r"|union|school|secretary general)|traded? (?:to|for) (?:the )?[A-Z]\w+s\b"
    r"|man|woman|teen\w*|boy|girl|mother|father|couple|toddler|husband|wife|ex-wife|family of)\b"
    r"|\bM[1-5]\.\d (?:earth)?quake|\b[1-5]\.\d[- ]magnitude|\bmagnitude (?:of )?[1-5]\.\d")

# Opinion, explainers, live pages and lists: they may add to an event but never start one.
COMMENTARY = _c(
    r"^(?:(?:asian?|european?|us|indian?|global|world|gulf|uk) )?(?:shares?|stocks?|markets?|equities)\b"
    r"|^(?:FTSE|Sensex|Nifty|Dow|S&P|Nasdaq|Wall (?:Street|St)|Stock market)\b"
    r"|^.{0,40}\b(?:stocks?|shares|gold|silver|bitcoin|dollar|rupee|yen|yields?|futures|metals)\b"
    r".{0,40}\b(?:end|ends|open|opens|steady|steadies|slips?|gains?|gained|rally|rallies|rebounds?"
    r"|rise|rises|rose|fall|falls|fell|sink|sinks|drops?|edges?|mixed|flat|holds?|hovers?|changed"
    r"|climbs?|strength|higher|lower|ahead of|slide|slides|surges?|jumps?|dips?|advances?)\b"
    r"|\boutlook:|\bFORECAST \d{4}\b"
    r"|^(?:opinion|editorial|analysis|commentary|column|letters?|explained?|explainer|fact[- ]check"
    r"|watch|video|photos?|gallery|in pictures|podcast|interview|review|op-ed|guest|perspective"
    r"|feature|timeline|factbox|q&a|vote|poll|cartoon|exclusive interview)\b\s*[:|]"
    r"|\| ?(?:opinion|editorial|column|letters?|commentary|analysis)\b|\bletters? to the editor\b"
    r"|^(?:why|how|what|(?-i:[Ww]ho)|when|where|is|are|can|could|will|would|should|does|do|did|has)\b"
    r"|\?(?:$| \|)|\b(?:explained|what to know|what we know|things to know|here'?s (?:what|why|how)"
    r"|takeaways|year in review|look back|looking back|lessons (?:from|of)|the case for|the myth"
    r"|(?:morning|evening|daily|news) (?:briefing|brief|roundup|digest|headlines|bulletin)"
    r"|live (?:updates?|blog)|as it happened|top (?:\d+|stories|headlines)|news in brief"
    r"|and other .{0,20}news|latest news|breaking news (?:today|live)|in \d{4}:|predictions?"
    r"|the biggest .{0,25} of 20\d\d|of the year|outlook for|front pages?|weekly|week in"
    r"|market (?:wrap|report|size|outlook|forecast)|share price|stocks? (?:market )?today"
    r"|gold (?:rate|price)s? today|price today|rates? today|petrol.{0,20}today|CAGR)\b"
    r"|^\d+ (?:things|reasons|ways|charts|takeaways)\b")

# Words that show a law, budget or vote of one place inside a country. Only for US state news.
US_STATE = _c(
    r"\b(?:Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Hawaii"
    r"|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan"
    r"|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico"
    r"|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island"
    r"|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Wisconsin|Wyoming|NJ|NYC"
    r"|Gov\.|statehouse|state (?:senate|house|legislature|lawmakers?|budget|senator|rep)"
    r"|Queensland|New South Wales|NSW|Victoria's|Tasmania\w*|Ontario|Quebec|Alberta|Manitoba"
    r"|Saskatchewan|Nova Scotia|British Columbia|B\.C\.|Punjab|Kerala|Keralam|Tamil Nadu|Karnataka"
    r"|Maharashtra|Gujarat|Bihar|Uttar Pradesh|UP|Telangana|Andhra|Odisha|Assam|West Bengal"
    r"|Rajasthan|Haryana|Jharkhand|Manipur|Meghalaya|Goa|Himachal|Uttarakhand|Chhattisgarh"
    r"|Lagos|Kano|Kaduna|Osun|Ekiti|Rivers|Sabah|Sarawak|Johor|Selangor)\b")

# ------------------------------------------------------------------------------------- technology

# A technology headline needs a subject (a firm or a thing) and an act: a rule or court case, large
# money, a factory, a shortage. Product news, share prices and advice are not events (NOT_TECH).
_TECH_FIRM = (
    r"(?-i:Nvidia|NVIDIA|TSMC|OpenAI|Anthropic|Google|Alphabet|Microsoft|Apple(?! (?:TV|Music|Pie|Cider))"
    r"|Meta|Facebook|Instagram|WhatsApp|Amazon(?! (?:rain|River|basin|forest|deals?|Prime Video|tribe))|AWS"
    r"|Tesla|Intel(?! (?:Core|Arc))|AMD|Qualcomm|Broadcom|Micron|Samsung|SK [Hh]ynix|ASML|Huawei|SMIC"
    r"|DeepSeek|ByteDance|TikTok|Oracle|Palantir|SpaceX|Starlink|xAI|CXMT|YMTC|Alibaba|Tencent|Foxconn"
    r"|Salesforce|CrowdStrike|Cloudflare|Arm Holdings|SoftBank|CoreWeave|Marvell|Applied Materials"
    r"|Lam Research|Mistral|Waymo|Twitter|YouTube|Uber|Ericsson|Nokia|Snap|Coinbase|Vodafone|Big Tech)")
_TECH_THING = (
    r"(?-i:AI|A\.I\.)|artificial intelligence|semiconductors?|chip ?mak(?:ers?|ing)"
    r"|(?:AI|computer|memory|advanced|computing|logic|DRAM) chips?"
    r"|chips? (?:export|ban|bill|curbs?|sales?|industry|plants?|makers?|factor\w+|smuggl\w+|shortage"
    r"|supply|theft|deal)\w*|chatbots?|data cent(?:er|re)s?|cloud (?:services?|computing|providers?)"
    r"|quantum comput\w+|social media|app stores?|smartphones?|robotaxis?|driverless|satellite internet"
    r"|tech (?:giants?|compan\w+|firms?|sector|industry)|online platforms?|facial recognition"
    r"|crypto\w*|stablecoins?")
_TECH_RULE = (
    r"antitrust|anti-?competitive|monopol\w+|fine[sd]?(?! (?:art|dining|print|tun))|penalt(?:y|ies)"
    r"|su(?:es?|ed|ing)|lawsuits?|settle[sd]?|settlement|court|judge|ruling|rules? (?:on|for|against)"
    r"|probes?|investigat\w+|bans?|banned|banning|block(?:s|ed|ing)?|curbs?|restrict\w*|exports?"
    r"|smuggl\w+|theft|stolen|stole|steals?"
    r"|(?:pass(?:es|ed)?|signs?|signed|approv\w+|adopt\w*|propos\w+|unveil\w*|draft|enact\w*|veto\w*)"
    r".{0,40}(?:bill|law|act|rules?|regulations?|order|package|guidelines)"
    r"|regulat(?:e|es|ed|ion|ions|ing|or|ors)|legislation|watchdog|moratorium|national security"
    r"|blacklist\w*|subpoena\w*|indict\w*|charged")
_TECH_MONEY = (
    r"[$\u20ac\u00a3\u00a5]\s?\d[\d.,]*\s?-?(?:billion|bn|trillion|tn|b)\b|\d[\d.,]* (?:billion|trillion|bn)\b"
    r"|\b(?:acquir\w+|acquisition|merger|takeover|buyout|(?:to|will) (?:buy|invest)|files? for"
    r"|public listing|lay-?offs?|(?:cut|cuts|cutting|slash\w*|axe\w*) .{0,20}jobs|bankrupt\w*"
    r"|(?:build|builds|building|open|opens|halts?|expand\w*|delays?|cancel\w*) .{0,40}"
    r"(?:factory|plant|fab|data cent(?:er|re)|campus|production)|supply (?:deal|agreement)|shortages?"
    r"|recall\w*|resigns?|steps? down|ousted|reinstat\w+|profit warning|cuts? (?:forecast|outlook))\b")
_CYBER = (r"\b(?:cyber[- ]?(?:attacks?|incidents?|events?|breach\w*|espionage)|ransomware|data breach\w*"
          r"|hack(?:ed|ers?|ing)|malware)\b")
_CYBER_ACT = (
    r"\b(?:hit|hits|disrupt\w*|shut\w*|steal\w*|stole|stolen|expos\w+|claim\w*|blam\w+|target\w*|affect\w*"
    r"|breach\w*|attack(?:ed|s)?|offline|outage|knock\w*|cripp\w+|confirm\w*|suffer\w*|after|accuse[sd]?"
    r"|charged?|linked|behind|nationwide|wave|compromis\w*|access\w*|emergency)\b")
_NETWORK = (
    r"\b(?:cloud|internet|AWS|Azure|Google|Microsoft|Cloudflare|CrowdStrike|payments?|banking|mobile|telecom"
    r"|network|(?-i:IT)|airlines?|flights|Starlink|ChatGPT|WhatsApp|Facebook|Instagram|undersea cable)\b")
NOT_TECH = _c(
    r"\b(?:stocks?|shares?|price target|dividend|portfolio|bullish|bearish|rally|Wall Street|Nasdaq|NDX"
    r"|S&P 500|Dow|analysts?|valuation|market (?:cap|value)|EQS-News|ETFs?|Zacks|price prediction|better buy"
    r"|for sale|unlocked|Galaxy|iPhone|Pixel|iPad|MacBook|AirPods|Ray-Ban Display|hands-on|review|reviewed"
    r"|vs\.?|versus|how to|what is|tips|guide|opinion|editorial|column|letters?|podcast|webinar|conference"
    r"|awards?|students?|schools?|colleges?|universit\w+|exam|homework|teachers?|church|pope|sermon|wedding"
    r"|sex\w*|astrolog\w+|girlfriend|boyfriend|murder\w*|rape|CSAM|scam\w*|traffic stop|parking|lottery"
    r"|crash(?:es|ed)?|biopic|singers?|on Google (?:Earth|Maps)|settle in|council|zoning"
    r"|planning commission|county|township|residents|neighbo\w+|village|CAGR|partners? with|partnership"
    r"|collaborat\w+|powered by|appoints?|unveils? new|launch(?:es|ed)? (?:new|AI))\b"
    r"|\bmarket (?:size|report|forecast|outlook|research|share)\b|\?\s*$|^\d+ |\bworth \$[\d.]+ trillion")
_TECH = _c(
    rf"^(?=.*\b(?:{_TECH_FIRM}|{_TECH_THING})\b)(?=.*(?:\b(?:{_TECH_RULE})\b|{_TECH_MONEY}))"
    rf"|^(?=.*{_CYBER})(?=.*{_CYBER_ACT})"
    rf"|^(?=.*\b(?:outages?|goes? down|went down|service disruption)\b)(?=.*{_NETWORK})")


def technology(title: str) -> bool:
    """Whether an English headline reports an event about technology."""
    return bool(_TECH.search(title)) and not NOT_TECH.search(title)


# ------------------------------------------------- words in other languages, as shared concepts

# Each concept is one idea, spelled as word starts in the main languages of the translated stream.
# A headline in any language becomes a set of concepts. That is how stories meet across languages.
_FORMS: dict[str, tuple[str, str]] = {
    # concept: (word starts for alphabetic languages, plain substrings for other scripts)
    "sanction": ((r"sanction|sancion(?!\w* (?:a |la |o |el )?(?:lei|ley|projeto|proyecto|reforma|decreto|pena))"
                 "|sanç|sanzion|sankt|sankcj|sankci|санкци|санкці|κυρώσε|yaptırım"
                 "|embargo|pakote sankc|trừng phạt|sancți|ембарго|εμπάργκο"),
                 "制裁|제재|عقوبات|תחריב|तिबंध"),
    "tariff": (("tariff|arancel|tarifaço|tarifa|dazi|zölle|strafzoll|strafzöll|zollstreit|us-zoll|droits de douane|пошлин"
               "|мит[ао] |δασμ|gümrük vergi|cła|cło|thuế quan|carina |carine |carinama|vám |vámok|invoerrecht|taxe vamale"
               "|taxas alfandeg"), "关税|關稅|関税|관세|رسوم جمركية|מכס|टैरिफ"),
    "export": ("export|esporta|ausfuhr|экспорт|експорт|εξαγωγ|ihracat|eksport|xuất khẩu|izvoz|ekspor",
               "出口|輸出|수출|صادرات|תצוא|निर्यात"),
    "ban": (("prohib|proíb|interdi|divieto|vieta|verbot|verbiet|запре|забор|απαγόρε|yasak|zakaz|cấm"
            "|zabran|verbod|interzi|larang"), "禁止|禁令|금지|حظر|איסור|रोक"),
    "missile": (("missil|misil(?!leme)|rakete|ракет(?!у-носи|а-носи|ы-носи|оноси|[а-я]* .?союз)"
                "|πύραυλ|πυραύλ|füze|rakiet|tên lửa|raket|rachet|mísse|míss"),
                "导弹|導彈|飞弹|飛彈|ミサイル|미사일|صاروخ|صواريخ|טיל|मिसाइल"),
    "drone": ("dron|drohne|беспилотн|безпілотн|бпла|дрон|dronów|máy bay không người lái|iha |siha",
              "无人机|無人機|ドローン|드론|무인기|مسيّر|مسيرة|طائرات مسيرة|רחפן|כטב|ड्रोन"),
    "attack": (("ataque|ataca|atac|attaqu|attacc|angriff|greift|атак|обстрел|обстріл|удар|επίθεσ|επιθέσ"
               "|πλήγμα|saldır|atak|tấn công|napad|aanval|sulm|frappe|bombard|bombarde|serang|raid"),
               "袭击|襲擊|攻击|攻擊|空袭|空襲|攻撃|공격|공습|هجوم|هجمات|غارة|غارات|قصف|תקיפה|תקף|हमल"),
    "war": (("guerra|guerre|krieg|войн|війн|πόλεμ|πολέμ|savaş|wojn|chiến tranh|rat |ratu |oorlog"
            "|război|perang|luftë|sodan|háború"), "战争|戰爭|戦争|전쟁|حرب|מלחמ|युद्ध|जंग"),
    "ceasefire": (("alto el fuego|tregua|cessar-fogo|cessez-le-feu|trêve|waffenruhe|waffenstillstand"
                  "|перемири|перемир'|прекращени[ея] огня|припинення вогню|εκεχειρί|κατάπαυση|ateşkes"
                  "|rozejm|zawieszeni[ea] broni|ngừng bắn|primirje|staakt|armistiți|încetare"
                  "|armëpush|gencatan"), "停火|停戦|휴전|هدنة|وقف إطلاق|הפסקת אש|युद्धविराम"),
    "army": (("ejército|exército|armée|esercito|armee|bundeswehr|арми[яию]|армі|войск|військ|στρατ"
             "|asker|ordu|wojsk|quân đội|vojsk|leger|armat|tropas|truppe|troupes|tentara|всу|зсу"
             "|militar|militär|militaire"), "军队|軍隊|军事|軍事|部队|군대|군사|جيش|عسكري|צבא|צה|सेना"),
    "airspace": (("espacio aéreo|espaço aéreo|espace aérien|spazio aereo|luftraum|воздушн\\w+ простр"
                 "|повітрян\\w+ прост|εναέρι|hava sahas|przestrze\\w+ powietrzn|không phận"
                 "|vazdušni prostor|zračni prostor|luchtruim|spațiul aerian|ilmatila"),
                 "领空|領空|영공|المجال الجوي|מרחב האווירי"),
    "blast": (("explosi|esplosi|explosão|взрыв|вибух|έκρηξ|εκρήξ|patlama|wybuch|eksploz|nổ |ontploff"
              "|explozi|shpërthim|räjähd|ledakan"), "爆炸|爆発|폭발|انفجار|פיצוץ|विस्फोट|धमाक"),
    "oil": (("petrol|petról|pétrol|erdöl|ölpreis|öl-|нефт|нафт|πετρέλαι|πετρελαί|ham petrol|ropa |ropy "
            "|dầu mỏ|dầu |naft|minyak|țiței|olie"), "石油|原油|석유|유가|نفط|נפט|तेल"),
    "gas": (("gas natur|gás natur|gaz |gazu|erdgas|газ[ауо]? |газопровод|φυσικ\\w+ αέρι|αερί|doğal ?gaz"
            "|khí đốt|gaze naturale|gasdotto|plin|lng"), "天然气|天然氣|天然ガス|가스|الغاز|גז|गैस"),
    "refinery": ("refiner|raffin|нпз|переробн|διυλιστ|rafineri|rafin|lọc dầu", ("炼油|煉油|製油所|정유"
                 "|مصفاة|मिल रिफाइनरी")),
    "energy": (("energ|енерг|энерг|ενέργει|ενεργει|enerji|năng lượng|électricité|strom|электр|електр"
               "|ηλεκτρ|elektr|apag[ãó]|corte de luz|blackout|điện"),
               "能源|电力|電力|エネルギー|에너지|전력|طاقة|كهرباء|אנרגי|חשמל|ऊर्जा|बिजली"),
    "ship": (("buque|petroler|navio|navire|pétrolier|petrolier|nave |navi |tanker|schiff|судн|судно"
             "|корабл|кораб|πλοί|τάνκερ|δεξαμενόπλοι|gemi|statek|statk|tàu |brod|schip|naviga"
             "|kapal|anija"), "船|油轮|油輪|タンカー|선박|유조선|سفينة|سفن|ناقلة|ספינ|जहाज"),
    "strait": (("estrecho|estreito|détroit|stretto|straße von|пролив|проток|στεν[άώ]|cieśnin"
               "|(?:istanbul|çanakkale|türk) boğaz|eo biển|moreuz|strâmtoare|selat|ormuz|hormuz|hürmüz|ормуз|ορμούζ"),
               "海峡|海峽|해협|호르무즈|مضيق|הורמוז|होर्मुज"),
    "blockade": (("bloqueo|bloqueio|blocus|blocco navale|blockade|блокад|αποκλεισμ|abluka|blokad"
                 "|phong tỏa|blocad"), "封锁|封鎖|봉쇄|حصار|מצור|नाकाबंदी"),
    "rate": (("tipos de interés|tasa[s]? de interés|juros|taux|tassi|leitzins|zins|ставк|επιτόκι"
             "|faiz|stopy procentowe|lãi suất|kamat|rente|dobând|suku bunga"),
             "利率|加息|降息|利上げ|利下げ|政策金利|금리|سعر الفائدة|أسعار الفائدة|ריבית|ब्याज"),
    "central_bank": (("banco central|banxico|bce |banque centrale|banca centrale|zentralbank|notenbank"
                     "|ezb|центробанк|цб |нацбанк|нбу|κεντρικ\\w+ τράπεζ|εκτ |merkez bankası|tcmb|nbp"
                     "|ngân hàng trung ương|centralna banka|centrale bank|bnr|bank sentral|fed |фрс"
                     "|bce$|reserva federal"),
                     "央行|人民银行|日銀|美联储|聯準會|한국은행|연준|البنك المركزي|בנק ישראל|रिजर्व बैंक"),
    "inflation": (("inflaci|inflação|inflation|inflazi|инфляц|інфляц|πληθωρισμ|enflasyon|inflacj"
                  "|lạm phát|inflaț|inflatie|inflasi"),
                  "通胀|通膨|通货膨胀|物価|인플레|물가|تضخم|אינפלציה|महंगाई"),
    "gdp": ("pib |pib$|bip |ввп|ввп$|αεπ|gsyh|pkb|gdp|bdp|bbp", "国内生产总值|GDP|국내총생산|الناتج المحلي"),
    "election": (("eleccion|elecç|eleiç|élection|elezion|wahl |wahlen|neuwahl|parlamentswahl|выбор"
                 "|вибор|εκλογ|seçim|wybor|bầu cử|izbor|verkiezing|alegeri|zgjedhj|pemilu|vaalit"
                 "|présidentielle"), "选举|選舉|大选|選挙|선거|대선|انتخابات|בחירות|चुनाव"),
    "resign": (("dimisi|dimite|renuncia|demiss|démission|dimission|rücktritt|отставк|відставк"
               "|παραίτησ|istifa|dymisj|từ chức|ostavk|ontslag|demisi|dorëheq|mundur"),
               "辞职|辭職|辞任|사임|사퇴|استقالة|התפטר|इस्तीफ"),
    "protest": (("protest|manifestaci|manifestation|proteste|протест|διαδήλωσ|διαμαρτυρ|biểu tình"
                "|prosved|demo "), "抗议|抗議|デモ|시위|احتجاج|مظاهرات|הפגנ|प्रदर्शन"),
    "coup": (("golpe de estado|putsch|coup d'état|colpo di stato|переворот|πραξικόπ|darbe |darbesi|darbeci|zamach stanu"
             "|đảo chính|lovitură de stat|kudeta"), "政变|政變|クーデター|쿠데타|انقلاب|הפיכה|तख्तापलट"),
    "trade": (("comercial|comerci|commercia|handel|торгов|торгів|εμπορικ|ticari|ticaret|thương mại"
               "|trgovin|perdagangan"), "贸易|貿易|무역|تجار|סחר|व्यापार"),
    "trade_deal": (("acuerdo comercial|libre comercio|mercosur|acordo comercial|accord commercial"
                   "|libre-échange|accordo commerciale|handelsabkommen|freihandel|торгов\\w+ соглаш"
                   "|торгов\\w+ угод|εμπορικ\\w+ συμφων|ticaret anlaşma|umow\\w+ handlow"
                   "|thỏa thuận thương mại|trgovinski sporazum|handelsakkoord|acord comercial"),
                   "贸易协定|貿易協定|贸易协议|自贸|무역협정|اتفاق تجاري|اتفاقية تجارية|הסכם סחר|व्यापार समझौत"),
    "peace_talks": (("negociaci|conversaciones|negociaç|négociation|pourparler|negoziat|verhandlung"
                    "|friedens|переговор|перемовин|διαπραγμάτευσ|ειρηνευτικ|müzakere|barış|negocjacj"
                    "|rozmow\\w+ pokojow|đàm phán|pregovor|onderhandel|negocier|bisedim|perundingan"),
                    "谈判|談判|和谈|協議|交渉|협상|평화|مفاوضات|محادثات|משא ומתן|वार्ता|बातचीत"),
    "earthquake": (("terremoto|sismo|séisme|erdbeben|землетрясен|землетрус|σεισμ|deprem|trzęsieni"
                   "|động đất|zemljotres|potres|aardbeving|cutremur|tërmet|gempa"),
                   "地震|지진|زلزال|רעידת אדמה|भूकंप"),
    "flood": (("inundaci|enchente|inondation|alluvion|überschwemm|hochwasser|наводнен|потоп|повін|πλημμύρ"
              "|sel felaket|sel ve|powód|lũ lụt|poplav|overstrom|inundaț|përmbytj|banjir"),
              "洪水|水灾|水災|홍수|فيضان|שיטפון|बाढ़"),
    "dead": (("muert|mort[oie]|morts|tote |tote$|todes|погиб|загинул|убит|вбит|νεκρ|ölü|öldü|hayatını"
             "|zabit|ofiar|thiệt mạng|poginul|ubijen|doden|morți|të vdekur|tewas"),
             "死亡|死者|遇难|身亡|사망|قتلى|مقتل|הרוגים|נהרג|मौत"),
    "nuclear": ("nuclear|nucléa|nuklear|atom|ядерн|атомн|πυρηνικ|nükleer|jądrow|hạt nhân|kernwap",
                "核武|核电|核電|核弾|원전|핵|نووي|גרעין|परमाणु"),
    "agreement": (("acuerdo|acordo|accord|accordo|abkommen|einigung|соглашени|угод|συμφωνί|anlaşma"
                  "|porozumien|thỏa thuận|sporazum|akkoord|acord|marrëveshj|kesepakatan"),
                  "协议|协定|合意|협정|합의|اتفاق|הסכם|समझौत"),
    "budget": (("presupuesto|orçamento|budget|bilancio|haushalt|бюджет|προϋπολογισμ|bütçe|budżet"
               "|ngân sách|budžet|proračun|begroting|buget|anggaran"), "预算|預算|予算|예산|ميزانية|תקציב|बजट"),
    "epidemic": (("ébola|ebola|epidemi|brote|surto|épidémie|seuche|эпидеми|епідемі|επιδημί|salgın"
                 "|dịch |эбол|virus|вирус|вірус"), "疫情|埃博拉|感染|エボラ|에볼라|وباء|إيبولا|מגפ|महामारी"),
    "cyber": (("ciberat|ciberata|cyberat|cyberangr|cyber-att|hacker|pirat\\w+ inform|кибератак|кібератак|хакер"
              "|κυβερνοεπ|χάκερ|siber saldır|cyberatak|tấn công mạng|sajber|kibernet|cyberaanval|atac cibernetic"
              "|serangan siber|dataintrång|ransomware|databreuk|datalek"),
              "网络攻击|網路攻擊|黑客|駭客|サイバー攻撃|不正アクセス|해킹|사이버 ?공격|هجوم إلكتروني|هجوم سيبراني|סייבר|साइबर हमल"),
    "tech_firm": (("nvidia|tsmc|openai|anthropic|google|alphabet|microsoft|apple |meta |tiktok|bytedance|huawei"
                  "|samsung|asml|deepseek|amazon |whatsapp|instagram|spacex|starlink|tesla|micron|halbleiter"
                  "|semiconduc|semicondut|полупроводник|напівпровідник|yarı iletken|chip |chips |künstliche intelligenz"
                  "|inteligencia artificial|inteligência artificial|intelligence artificielle|intelligenza artificiale"
                  "|искусственн\\w+ интеллект|yapay zek|sztuczn\\w+ inteligencj|trí tuệ nhân tạo"),
                  ("英伟达|輝達|台积电|台積電|华为|華為|芯片|晶片|半导体|半導體|人工智能|人工智慧|人工知能|エヌビディア|엔비디아|삼성전자|반도체"
                  "|인공지능|ذكاء اصطناعي|الذكاء الاصطناعي|בינה מלאכותית|कृत्रिम बुद्धि")),
    "fine": (("multa|amende|bußgeld|geldbuße|geldstrafe|штраф|πρόστιμ|para cezası|grzywn|kara dla|phạt |kazna|boete"
             "|amend[ăa]|gjob|denda"), "罚款|罰款|制裁金|과징금|벌금|غرامة|קנס|जुर्मान"),
    "minister": (("primer ministro|primeiro-ministro|premier ministre|primo ministro|kanzler|премьер"
                 "|прем'єр|πρωθυπουργ|başbakan|premier|thủ tướng|premijer|kryeminist"),
                 "首相|总理|總理|총리|رئيس الوزراء|ראש הממשלה|प्रधानमंत्री"),
}
CONCEPTS = [(name, re.compile(rf"(?:(?<!\w)(?:{starts}))|(?:{other})", re.IGNORECASE))
            for name, (starts, other) in _FORMS.items()]
# The same ideas in English, so that English headlines get concepts too.
_ENGLISH = {
    "sanction": r"sanction\w*|embargo", "tariff": r"tariffs?|import dut\w+", "export": r"exports?",
    "ban": r"bans?|banned|prohibit\w*|curbs?|restrict\w*", "missile": r"missiles?|rockets?",
    "drone": r"drones?|UAVs?", "attack": r"attack\w*|strikes?|struck|airstrikes?|shelling|raids?"
    r"|bomb\w*", "war": r"wars?|invasion|invade\w*", "ceasefire": r"cease-?fires?|truce",
    "army": r"army|troops|military|soldiers|forces", "airspace": r"airspace",
    "blast": r"blasts?|explo\w+", "oil": r"oil|crude|petroleum", "gas": r"gas|LNG",
    "refinery": r"refiner\w+", "energy": r"energy|power|electricity|blackouts?|grid",
    "ship": r"ships?|vessels?|tankers?|shipping", "strait": r"straits?|Hormuz",
    "blockade": r"blockade\w*", "rate": r"rates?|rate[- ](?:cut|hike)s?|basis points",
    "central_bank": r"central bank|Fed|Federal Reserve|ECB|BOJ|RBI|Bank of (?:Japan|England|Korea)",
    "inflation": r"inflation|consumer prices", "gdp": r"GDP|economic growth",
    "election": r"elections?|vote|polls|presidential race", "resign": r"resign\w*|steps? down|quits?",
    "protest": r"protest\w*|demonstrat\w*", "coup": r"coup|putsch",
    "trade": r"trade", "trade_deal": r"trade (?:deal|pact|agreement|talks)|free trade|Mercosur",
    "peace_talks": r"talks|negotiat\w+|peace", "earthquake": r"(?:earth)?quakes?",
    "flood": r"floods?|flooding", "dead": r"dead|deaths?|die[sd]?|kill\w*|toll",
    "nuclear": r"nuclear|atomic", "agreement": r"deals?|agreements?|accord|pact",
    "budget": r"budget", "epidemic": r"Ebola|epidemic|outbreak|virus|pandemic",
    "cyber": r"cyber ?-?(?:attack|incident|breach)\w*|hack(?:ed|ers?|ing)|ransomware|data breach\w*",
    "tech_firm": rf"{_TECH_FIRM}|AI|artificial intelligence|semiconductors?|chips?|chipmakers?",
    "fine": r"fine[sd]?|penalt(?:y|ies)", "minister": r"prime minister|premier|chancellor|PM"}
_ENGLISH_RE = [(name, _c(rf"\b(?:{words})\b")) for name, words in _ENGLISH.items()]

# Categories of a headline that is not in English, from its concepts. First full match counts.
FOREIGN: list[tuple[str, set[str]]] = [
    ("shipping", {"ship", "attack"}), ("shipping", {"ship", "blast"}),
    ("infrastructure_attack", {"attack", "refinery"}), ("infrastructure_attack", {"drone", "refinery"}),
    ("infrastructure_attack", {"attack", "energy"}), ("infrastructure_attack", {"attack", "oil"}),
    ("export_control", {"export", "ban"}),
    ("sanctions", {"sanction"}), ("trade_agreement", {"trade", "ceasefire"}),
    ("trade_agreement", {"tariff", "ceasefire"}), ("trade_agreement", {"trade_deal"}), ("tariff", {"tariff"}),
    ("shipping", {"strait"}), ("shipping", {"ship", "attack"}), ("shipping", {"ship", "blockade"}),
    ("shipping", {"ship", "oil"}),
    ("central_bank", {"central_bank", "rate"}), ("central_bank", {"central_bank", "inflation"}),
    ("politics", {"coup"}), ("politics", {"resign", "minister"}),
    ("conflict", {"missile"}), ("conflict", {"airspace"}), ("conflict", {"ceasefire"}),
    ("conflict", {"drone", "attack"}), ("conflict", {"war", "army"}), ("conflict", {"attack", "army"}),
    ("diplomacy", {"war", "peace_talks"}), ("diplomacy", {"nuclear", "peace_talks"}),
    ("diplomacy", {"war", "agreement"}), ("diplomacy", {"nuclear", "agreement"}),
    ("disaster", {"earthquake", "dead"}), ("disaster", {"flood", "dead"}),
    ("disaster", {"epidemic", "dead"}), ("disaster", {"blast", "dead"}),
    ("technology", {"cyber"}), ("technology", {"tech_firm", "fine"}), ("technology", {"tech_firm", "ban"}),
    ("macro_data", {"inflation"}), ("macro_data", {"gdp"}), ("resource_disruption", {"oil", "export"}),
    ("resource_disruption", {"gas", "export"}), ("election", {"election", "minister"}),
]
# In these languages a country name is needed too, because the words alone are often local news.
_NOT_FOREIGN_NEWS = _c(
    r"horóscopo|fútbol|futebol|calcio|fußball|football|футбол|хокке|ποδόσφαιρ|futbol|piłk|bóng đá"
    r"|fudbal|nogomet|fotbal|voetbal|liga |лига|film|фильм|filme|película|serie|сериал|фільм"
    r"|loter|лотере|рецепт|receta|recette|ricett|гороскоп|horoskop|oroscop|足球|电影|電影|明星|演员"
    r"|축구|영화|드라마|サッカー|映画|كرة|فيلم|फिल्म|क्रिकेट|star wars|krieg der sterne|gratis|altın"
    r"|benzin|spritpreis|gasolina|стиральн|weltkrieg|segunda guerra|втор\w+ миров|1945")


def concepts(title: str, language: str) -> set[str]:
    if language == "eng":
        return {name for name, rule in _ENGLISH_RE if rule.search(title)}
    return {name for name, rule in CONCEPTS if rule.search(title)}


def clean(title: str) -> str:
    """Unescape, straighten quotes, and drop tags and extra spaces."""
    text = html.unescape(html.unescape(title or ""))
    text = re.sub(r"<[^>]{1,40}>", " ", text)
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"')
    text = text.replace("\u201d", '"').replace("\u00a0", " ").replace("\u200b", "")
    return " ".join(text.split())


_TAIL = re.compile(r"\s+(?:[-\u2013\u2014|\u00bb\u00b7:]|::|//|--|l)\s+|\s*\|\s*|-(?=Xinhua$)")
_TAIL_WORDS = _c(r"\b(?:news|times|post|daily|herald|tribune|gazette|online|radio|tv|press|journal"
                 r"|world|today|business|politics|breaking|noticias|nachrichten|новости|haber\w*"
                 r"|national|international|economy|latest|media|network|fm|am|\d{2,3}\.\d)\b|\.\w{2,3}$")


def strip_site(title: str, domain: str) -> str:
    """Drop the site's own name and section words at the end of a page title."""
    letters = re.sub(r"[^a-z0-9]", "", domain.lower())
    first = re.match(r"([\w. ]{3,30}) [-|:] (?=\S.{20})", title)
    if first and re.sub(r"[^a-z0-9]", "", first[1].lower()) in letters:
        title = title[first.end():]
    for _ in range(4):
        parts = list(_TAIL.finditer(title))
        if not parts:
            break
        head, tail = title[:parts[-1].start()].strip(), title[parts[-1].end():].strip()
        plain = re.sub(r"[^a-z0-9]", "", tail.lower())
        words = tail.split()
        named = len(plain) > 2 and (plain in letters or letters[:max(5, len(plain) // 2)] in plain)
        short = len(words) <= 6 and len(head.split()) >= 4 and (
            _TAIL_WORDS.search(tail) or "|" in parts[-1].group() or len(words) <= 2)
        if len(head) < 12 or not (named or short or not tail):
            break
        title = head
    return title.strip(" -|\u2013\u00bb")


def category(title: str, language: str = "eng") -> str | None:
    """The category that the words of a headline show, or None."""
    if language != "eng":
        if _NOT_FOREIGN_NEWS.search(title):
            return None
        found = concepts(title, language)
        return next((name for name, need in FOREIGN if need <= found), None)
    found = next((name for name, rule in CATEGORIES if rule.search(title)), None)
    # Laws, deals and home affairs that are about technology are technology news. War, trade limits,
    # energy and central banks keep their own category.
    if found in (None, "politics", "regulation", "corporate", "economic_policy", "macro_data", "disaster",
                 "diplomacy") and technology(title):
        return "technology"
    return found


# ----------------------------------------------------------------------------- what a headline adds

NUMBER = re.compile(r"(?<![\w.])[$\u20ac\u00a3\u00a5]?(\d[\d,]*(?:\.\d+)?)(?![\w]*\w-)")
REVERSAL = _c(
    r"\b(?:revers(?:es|ed|al)|withdraws? (?:the )?(?:tariff|sanction|threat|plan|ban|bill|order)\w*"
    r"|lifts?|lifted|lifting|revok\w+|rescind\w*|scraps?|scrapped|suspends? .{0,25}(?:tariff|sanction"
    r"|ban|dut(?:y|ies)|curb|control)\w*|suspension of .{0,25}(?:tariff|sanction|ban|dut)\w*"
    r"|backs? down|backtrack\w*|u-turn|overturn\w*|strikes? down|struck down|annul\w*|drops? .{0,20}"
    r"(?:tariff|sanction|ban|plan|threat|case)\w*|delist\w*|removes? .{0,25}(?:from|tariff|sanction"
    r"|ban)\w*|reinstat\w+|calls? off|cancel(?:s|led)|reopens?|resum(?:e|es|ed))\b")
CONTRADICTION = _c(
    r"\b(?:denies|denied|denying|refut\w+|disput(?:es|ed)|rejects? (?:claims?|reports?|accusations?"
    r"|allegations?)|dismiss(?:es|ed) (?:claims?|reports?|accusations?)|no evidence|contradict\w*"
    r"|not (?:involved|responsible|behind)|false (?:claim|report)s?|casts? doubt|doubts?)\b")
HEDGE = _c(
    r"\b(?:reportedly|alleged\w*|may|might|could|likely|possible|possibly|suspected|unconfirmed"
    r"|rumou?r\w*|sources? says?|said to|claims?|claimed|accus\w+|considers?|considering|weighs?"
    r"|mulls?|plans?|proposes?|threat\w*|warns?|warning|expected|seeks?|eyes)\b")
OFFICIAL_WORDS = _c(r"\b(?:confirms?|confirmed|announces?|announced|signs|signed|statement)\b")

UP = _c(  # words of rising tension
    r"\b(?:attack\w*|strikes?|struck|kill\w*|invad\w*|invasion|missiles?|bomb\w*|shell(?:ed|ing)"
    r"|offensive|escalat\w*|retaliat\w*|threat\w*|warns?|ultimatum|deploy\w*|mobili[sz]\w*|blockade"
    r"|seiz\w+|expel\w*|violat\w*|breach\w*|collaps\w*|sanctions? (?:on|against)|impos(?:es|ed|ing)"
    r"|hikes?|raises? tariffs?|bans?|banned|curbs?|martial law|crackdown|end(?:s|ed)?(?= .{0,20}"
    r"(?:truce|cease))|(?:truce|cease-?fire) (?:ends?|collapses?|breaks?|expires?|violat\w*)"
    r"|provocation|annex\w*|toll (?:rises?|climbs?|surpass\w*|jumps?)|worsen\w*|surges?)\b")
DOWN = _c(  # words of falling tension
    r"\b(?:peace (?:deal|agreement|accord)|(?:agree|agrees|agreed) (?:to|on)|deal reached"
    r"|(?:reach|reaches|reached|sign|signs|signed) .{0,30}(?:deal|agreement|pact|truce|treaty)"
    r"|(?:truce|cease-?fire) (?:holds?|begins?|takes? effect|extended|agreed|deal)|withdraw\w*"
    r"|de-?escalat\w*|lifts?|lifted|eases?|eased|easing|resum\w+|reopen\w*|releas\w+|normali[sz]\w*"
    r"|suspends? (?:tariff|sanction|dut)\w*|calls? off|contained|free of|declared over|prisoner swap"
    r"|talks (?:resume|begin|start|progress))\b")
ENDED = _c(
    r"\b(?:peace (?:deal|treaty|agreement) signed|signs? peace|war (?:is )?over|declared over"
    r"|(?:declared|declares) .{0,20}(?:ebola|virus)?-?free|ebola-free|strike ends|ends? strike"
    r"|crisis (?:is )?over|fully (?:restored|contained|reopened))\b")

# ------------------------------------------------------------------- who publishes, and for whom

# Sites of one owner or one government count as one voice.
OWNER = {
    "state:CN": "news.cn xinhuanet.com people.cn people.com.cn peopledaily.com.cn cgtn.com cctv.com "
                "chinadaily.com.cn globaltimes.cn china.org.cn china.com.cn ecns.cn chinanews.com.cn "
                "gmw.cn cri.cn huanqiu.com shine.cn eastday.com chinanews.com bjnews.com.cn",
    "state:RU": "tass.com tass.ru ria.ru rt.com sputnikglobe.com sputniknews.com 1prime.ru rg.ru "
                "vesti.ru sputnik.by tvzvezda.ru iz.ru sputnik.ru life.ru",
    "state:IR": "irna.ir presstv.ir presstv.com tasnimnews.com mehrnews.com farsnews.ir isna.ir "
                "iribnews.ir tehrantimes.com",
    "state:SY": "sana.sy", "state:TR": "aa.com.tr trthaber.com trtworld.com",
    "state:CU": "granma.cu prensa-latina.cu cubadebate.cu", "state:KP": "kcna.kp",
    "state:VN": "vietnamplus.vn vov.vn nhandan.vn vnanet.vn baochinhphu.vn",
    "bignews": "bignewsnetwork.com israelherald.com californiatelegraph.com sandiegosun.com "
               "philippinetimes.com clevelandstar.com tennesseedaily.com newyorktelegraph.com "
               "chinanationalnews.com indiagazette.com northkoreatimes.com irannews.net "
               "russiaherald.com ukrainetimes.com arabherald.com africaleader.com asiapacificstar.com "
               "britainnews.net calcuttanews.net chinatimes.net europesun.com germansun.com "
               "iraqsun.com japanherald.com kenyastar.com malaysiasun.com pakistantelegraph.com "
               "taiwansun.com turkeytribune.com vietnamtribune.com zimbabwestar.com torontotelegraph.com "
               "washingtondcnews.net londonmercury.com singaporestar.com bangladeshsun.com "
               "beijingbulletin.com afghanistansun.com",
}
OWNERS = {site: owner for owner, sites in OWNER.items() for site in sites.split()}
_AGGREGATOR = (
    "yahoo.com msn.com aol.com aol.co.uk newsbreak.com flipboard.com smartnews.com headtopics.com "
    "prokerala.com allafrica.com freerepublic.com biztoc.com zazoom.it dailyhunt.in naslovi.net "
    "247wallst.com menafn.com urdupoint.com newsnow.co.uk ghanamma.com themarketsdaily.com "
    "baidu.com sohu.com sina.com.cn 163.com qq.com")
AGGREGATOR = set(_AGGREGATOR.split()) | set(OWNER["bignews"].split())
# Long-standing newsrooms with named editors and corrections. A help for wording, not a licence.
_ESTABLISHED = (
    "reuters.com apnews.com afp.com bbc.com bbc.co.uk nytimes.com ft.com wsj.com bloomberg.com "
    "theguardian.com washingtonpost.com economist.com cnbc.com npr.org pbs.org cbsnews.com nbcnews.com "
    "abcnews.go.com abcnews.com cnn.com politico.com politico.eu axios.com latimes.com usatoday.com "
    "cbc.ca theglobeandmail.com financialpost.com nationalpost.com abc.net.au smh.com.au theage.com.au "
    "afr.com rnz.co.nz nzherald.co.nz rte.ie irishtimes.com independent.co.uk telegraph.co.uk "
    "thetimes.co.uk thetimes.com sky.com aljazeera.com dw.com france24.com rfi.fr lemonde.fr lefigaro.fr "
    "liberation.fr lesechos.fr francetvinfo.fr franceinfo.fr spiegel.de zeit.de faz.net sueddeutsche.de "
    "tagesspiegel.de tagesschau.de handelsblatt.com welt.de derstandard.at nzz.ch srf.ch elpais.com "
    "elmundo.es expansion.com lavanguardia.com corriere.it repubblica.it ilsole24ore.com ansa.it "
    "nos.nl nrc.nl volkskrant.nl svt.se dn.se nrk.no yle.fi hs.fi dr.dk politiken.dk kathimerini.gr "
    "ekathimerini.com tovima.gr rp.pl wyborcza.pl kyivindependent.com pravda.com.ua ukrinform.net "
    "meduza.io themoscowtimes.com kommersant.ru interfax.ru haaretz.com timesofisrael.com ynet.co.il "
    "jpost.com arabnews.com thenationalnews.com asharq.com aawsat.com thehindu.com indianexpress.com "
    "hindustantimes.com business-standard.com livemint.com economictimes.com ndtv.com dawn.com "
    "thedailystar.net scmp.com hongkongfp.com channelnewsasia.com straitstimes.com nikkei.com "
    "japantimes.co.jp nhk.or.jp asahi.com mainichi.jp kyodonews.net koreaherald.com yna.co.kr "
    "koreatimes.co.kr taipeitimes.com focustaiwan.tw bangkokpost.com thejakartapost.com kompas.com "
    "inquirer.net philstar.com rappler.com vnexpress.net dailymaverick.co.za news24.com mg.co.za "
    "premiumtimesng.com nation.africa theeastafrican.co.ke folha.uol.com.br uol.com.br estadao.com.br "
    "globo.com valor.globo.com clarin.com lanacion.com.ar eluniversal.com.mx reforma.com "
    "eltiempo.com latercera.com elcomercio.pe euronews.com euractiv.com swissinfo.ch")
ESTABLISHED = set(_ESTABLISHED.split())


def publisher_group(domain: str) -> str:
    """The voice behind a site: its owner if we list it, else the site itself."""
    parts = domain.lower().split(".")
    for i in range(len(parts) - 1):
        if (site := ".".join(parts[i:])) in OWNERS:
            return OWNERS[site]
    return ".".join(parts[-3:]) if len(parts) > 2 and len(parts[-2]) <= 3 else ".".join(parts[-2:])


def publisher_kind(domain: str) -> str:
    """"state media", "aggregator", "established newsroom" or "other"."""
    names = {domain, publisher_group(domain)}
    if any(n.startswith("state:") for n in names):
        return "state media"
    if names & (AGGREGATOR | {"bignews"}):
        return "aggregator"
    return "established newsroom" if names & ESTABLISHED else "other"


# A word with a letter hidden, such as "Tr*mp". Sites that write so do not report plainly.
MASKED = re.compile(r"[^\W\d_]\*+[^\W\d_]")

# A headline that says that an attack happened, and words that make it a fear, a plan or a claim.
ATTACK_DONE = re.compile(
    r"\b(?:strikes?|struck|attack(?:s|ed)?|hits?|bomb(?:s|ed|ings?)?|airstrikes?|invad(?:es?|ed)"
    r"|invasion of|shell(?:s|ed)|raid(?:s|ed)?|launch(?:es|ed))\b", re.IGNORECASE)
ATTACK_NOT_DONE = re.compile(
    r"\b(?:could|may|might|would|will|should|if|possibl[ey]|potential\w*|fear\w*|threat\w*|weigh\w*"
    r"|consider\w*|plan\w*|prepar\w*|loom\w*|imminent|ahead of|speculat\w*|warn\w*|urg\w+|oppos\w+"
    r"|rul\w+ out|about to|ready|on edge|next|foil\w*|avert\w*|risks?|deals?|agreement|against any?"
    r"|drills?|exercis\w+|anniversary|accus\w*|claims?|alleg\w+|den(?:y|ies|ied)|suspect\w*|before"
    r"|cyber\w*|years? ago)\b|\?", re.IGNORECASE)
