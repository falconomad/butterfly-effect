"""Headlines of our own that the reader must understand. None of them is in the labelled lists."""

from __future__ import annotations

import pytest

from globalintel.reader.frame import KINDS, STATES, Frame
from globalintel.reader.parse import Reader

REAL = {"happened", "ongoing", "ended", "decided"}
# title | kind | state, or "real" or "unreal" | actor | target | place. "*" is not checked.
CASES = """
Air Canada Jet Hits Air New Zealand Aircraft at Vancouver Airport | accident | happened | | | CA
Russian drone strikes on Ukraine's Kyiv kill one, three dead in other regions | attack | happened | RU | UA | UA
Crimea Bridge Re-Opens After Ukraine Strikes Damage, Say Russian Authorities | route_closed | ended | * | * | UA
Zimbabwe weighs delay to lithium export ban | export_control | planned | ZW | | *
Pakistan says 19 terrorists killed in strikes in Afghanistan | attack | happened | PK | AF | AF
Drone Attacks on Kuwait Were Launched from Iraqi Territory, Kuwait Foreign Ministry Says | attack | happened | IQ | KW | KW
UK Says Russia Targeted Its Energy Sector in Cyber Attack in June | cyber | happened | RU | GB | GB
One dead, two injured in Houthi attack on Jazan port | attack | happened | YE | SA | SA
Brazil sends humanitarian mission to Paraguay as floods kill more than 25 | aid | happened | BR | PY | *
Trump says he won't sign chip export control bill but will let it become law | export_control | decided | US | * | *
Light earthquake, 4.3 mag strikes near Minab in Iran | disaster | happened | * | * | IR
Homes lost as bushfires rage near Ballarat | disaster | real | * | * | AU
Chinese electric cars hit with extra tariff by EU | tariff | happened | * | * | *
EU sanctions target Russia's crypto and military complex | sanction | happened | * | RU | *
Seventeen hostages arrive in Egypt from Gaza | truce | happened | * | * | *
US launches military strike against Cuba | attack | happened | US | CU | CU
Indian family affected by Riyadh airport attack returns home after treatment | attack | past | * | SA | SA
Colombia announces U.S. trade agreement, ending some tariffs | trade_deal | real | CO | US | *
Jet hits aircraft at Sydney airport | accident | happened | | | AU
Israeli jets hit Beirut suburb | attack | happened | IL | LB | LB
Israel strikes Iran's Natanz nuclear site | attack | happened | IL | IR | IR
Iran could strike Israel within days, officials warn | threat | possible | IR | IL | *
Iran threatens to attack US bases if sanctions stay | threat | happened | IR | US | *
Russia denies striking hospital in Kharkiv | attack | denied | RU | UA | UA
Dockworkers strike shuts port of Montreal | route_closed | happened | * | * | CA
German rail workers go on strike over pay | unrest | happened | DE | * | DE
Teachers strike in Nairobi enters second week | unrest | real | KE | | KE
Lightning strike kills three farmers in Kenya | disaster | happened | | | KE
Powerful earthquake strikes off Japan's coast | disaster | happened | | | JP
Hurricane hits Florida, leaving two million without power | disaster | happened | | | US
Wildfire forces evacuations in Greece | disaster | happened | | | GR
Two trains collide in northern Egypt, killing 12 | accident | happened | | | EG
Explosion at chemical plant in Texas injures ten | accident | happened | | | US
Oil refinery fire in Kuwait put out | accident | * | | | KW
Suicide bombing at mosque in Peshawar kills 30 | attack | happened | | PK | PK
Gunmen kill 20 villagers in northern Nigeria | attack | happened | * | NG | NG
Saudi Arabia intercepts missiles launched by Houthis | attack | real | YE | SA | SA
US imposes 25% tariff on Indian steel | tariff | happened | US | IN | *
US considers tariffs on imported cars from Germany | tariff | planned | US | DE | *
EU delays retaliatory tariffs on American goods | tariff | unreal | EU | US | *
Trump threatens 50% tariffs on Brazil | tariff | threatened | US | BR | *
Court blocks Trump's tariffs on Canada | tariff | denied | US | CA | *
China bans rare earth exports to Japan | export_control | happened | CN | * | *
China lifts ban on gallium exports to US | export_control | ended | CN | * | *
Indonesia plans to restrict nickel exports | export_control | planned | ID | | *
Netherlands tightens chip export controls | export_control | happened | NL | | *
EU sanctions Chinese firms over Russia trade | sanction | happened | EU | CN | *
US lifts sanctions on Syria | sanction | ended | US | SY | *
UK weighs new sanctions against Georgia officials | sanction | planned | GB | * | *
Iran rejects US ceasefire proposal | truce | denied | IR | US | *
Russia and Ukraine agree to Christmas truce | truce | decided | * | * | *
Hamas releases four hostages | truce | happened | PS | * | *
Iran closes Strait of Hormuz to tankers | route_closed | happened | IR | * | *
Egypt reopens Rafah border crossing | route_closed | ended | EG | * | *
Poland shuts border with Belarus | route_closed | happened | PL | BY | *
OPEC+ agrees to raise oil output in February | supply | real | * | * | *
Chile's Escondida copper mine halts output after accident | supply | happened | * | * | CL
Libya resumes oil production at Sharara field | supply | ended | * | | LY
Oil prices jump after attack on Saudi pipeline | price | happened | | | *
Turkish lira falls to record low | price | happened | | | TR
Bank of Japan raises interest rates to 1% | central_bank | happened | JP | | *
Fed expected to cut rates in March | central_bank | unreal | US | | *
China launches military drills around Taiwan | military_move | happened | CN | TW | *
US sends aircraft carrier to Caribbean | military_move | happened | US | | *
Thousands protest in Paris against pension reform | unrest | happened | FR | | FR
Army seizes power in Mali coup | unrest | happened | ML | | ML
Cholera outbreak spreads in Sudan | outbreak | real | | | SD
Hackers hit German hospitals with ransomware | cyber | happened | | DE | DE
Nationwide blackout hits Cuba | accident | happened | | | CU
India and UK sign free trade agreement | trade_deal | decided | IN | GB | *
Mexico condemns US strike on Cuba | diplomacy | happened | MX | US | *
Turkey blames Israel for attack on aid ship | attack | happened | IL | TR | *
Japan's parliament passes record budget | policy | decided | JP | | *
Senate rejects defence spending bill | policy | denied | US | | *
Macron resigns as French president | politics | happened | FR | | *
IMF approves $3 billion loan for Pakistan | aid | decided | | PK | *
Microsoft opens new office in Seattle | other | * | US | | *
""".strip().splitlines()


@pytest.fixture(scope="module")
def reader() -> Reader:
    return Reader()


@pytest.fixture(scope="module")
def frames(reader: Reader) -> dict:
    titles = [line.split(" | ")[0] for line in CASES]
    return dict(zip(titles, reader.read(titles), strict=True))


@pytest.mark.parametrize("line", CASES, ids=lambda line: line.split(" | ")[0][:60])
def test_headline(line: str, frames: dict) -> None:
    title, kind, state, *sides = [part.strip() for part in line.split("|")]
    frame = frames[title][0]
    assert frame.kind == kind
    if state in ("real", "unreal"):
        assert (frame.state in REAL) == (state == "real"), frame.state
    elif state != "*":
        assert frame.state == state
    for name, want in zip(("actor", "target", "place"), sides, strict=True):
        if want != "*":
            assert ",".join(getattr(frame, name)) == want, (name, frame)


def test_details(reader: Reader) -> None:
    def read(title: str) -> Frame:
        return reader.read([title])[0][0]

    assert read("One dead, two injured in Houthi attack on Jazan port").dead == 1
    assert read("One dead, two injured in Houthi attack on Jazan port").site == "port"
    assert read("Pakistan says 19 terrorists killed in strikes in Afghanistan").dead == 19
    assert read("US imposes 25% tariff on Indian steel").rate == 25
    assert read("US imposes 25% tariff on Indian steel").goods == ("steel",)
    assert read("Iran closes Strait of Hormuz to tankers").route == "hormuz"
    assert "BA" in read("Boeing halts output at Seattle factory").firms


def test_form_and_order(reader: Reader) -> None:
    titles = [line.split(" | ")[0] for line in CASES[:20]] + [
        "",
        "?!",
        "x",
        "Привет мир",
        "TRUMP HITS IRAN",
    ]
    once, again = reader.read(titles), reader.read(list(reversed(titles)))[::-1]
    assert once == again  # the same answer in any order and company
    for found in once:
        assert found
        for frame in found:
            assert frame.kind in KINDS and frame.state in STATES
            assert 0 <= frame.confidence <= 1
            assert list(frame.place) == sorted(frame.place)
