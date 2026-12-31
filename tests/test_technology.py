"""Technology events: what is collected, and what they say about one company."""

import pytest

from globalintel import event_rules as rules
from globalintel import named

NAMES = {"Google": "GOOGL", "Meta": "META", "Nvidia": "NVDA", "Coinbase": "COIN", "AT&T": "T",
         "Johnson & Johnson": "JNJ", "Boeing": "BA", "Tesla": "TSLA", "Facebook": "META"}
FIND = named.finder(NAMES)


@pytest.mark.parametrize("title", [
    "European Commission fines TikTok a record 1.91 billion euros for addictive design",
    "Google system breached by hacker who stole Gemini AI code",
    "Wyoming declares emergency after cyberattacks",
    "Four states sue AI companies over 'high-risk' models",
    "Micron to invest $25 billion in HBM packaging site in New York",
    "Microsoft outage cripples hospitals and government services",
    "Authorities recover $200 million in stolen Nvidia chips"])
def test_technology_events_are_kept(title):
    assert rules.category(title) == "technology"


@pytest.mark.parametrize("title", [
    "Nvidia stock climbs as AI chip sales reach $50 billion",
    "Deals: Samsung Galaxy S26 Ultra is on sale, 27% off",
    "AI is changing life on college campuses",
    "Adobe launches AI agent to help brands sell via shopping bots",
    "Is AI worth $1 trillion?"])
def test_product_news_and_share_prices_are_not(title):
    assert rules.category(title) != "technology"


def test_war_and_trade_limits_keep_their_category():
    assert rules.category("US bans exports of advanced AI chips to China") == "export_control"
    assert rules.category("Russian missiles hit a data center in Kyiv") in ("conflict", "infrastructure_attack")


def test_other_languages():
    assert rules.category("Google confirma ciberataque y robo de código de Gemini", "spa") == "technology"
    assert rules.category("谷歌承认两款模型代码遭黑客窃取", "zho") == "technology"


@pytest.mark.parametrize(("title", "ticker", "kind"), [
    ("Google agrees to $1 billion FTC settlement over Gemini, children", "GOOGL", "fine"),
    ("French competition watchdog fines Meta 275 million euros", "META", "fine"),
    ("Coinbase confirms attackers hacked its systems", "COIN", "hack"),
    ("Dutch court orders Meta to halt sales of smart glasses", "META", "ban"),
    ("New York attorney general is investigating Nvidia", "NVDA", "probe")])
def test_what_happens_to_a_company(title, ticker, kind):
    assert named.of_title(title, NAMES, FIND) == {ticker: kind}


@pytest.mark.parametrize("title", [
    "UPS orders 20 Boeing aircraft to boost cargo capacity",
    "Google sues scammers over data breach",
    "Meta could be fined $2 billion by the EU",
    "Meta says outages weren't caused by a cyberattack",
    "Police probe Facebook post on protest",
    "Google researchers warn of ransomware"])
def test_what_does_not_happen_to_it(title):
    assert named.of_title(title, NAMES, FIND) == {}


def test_an_amount_counts_only_when_headlines_agree():
    titles = ["Google to pay $1 billion to settle FTC case", "Google agrees to $1 billion FTC settlement",
              "Google will pay $1 billion to settle with FTC"]
    (said,) = named.read(titles, NAMES, FIND)
    assert (said["kind"], said["amount_musd"], said["headlines"]) == ("fine", 1000.0, 3)
    assert named.read(titles[:1], NAMES, FIND) == []
    (said,) = named.read(["Google to pay $1 billion to settle case", "Google to pay $4 billion to settle case"],
                         NAMES, FIND)
    assert said["amount_musd"] is None


def test_a_one_off_cost_is_spread():
    low, middle, high = named.cost_pct(1000, 400e9)
    assert (round(low, 4), round(middle, 4), round(high, 4)) == (0.025, 0.05, 0.25)


def test_a_settlement_over_a_breach_is_the_fine_and_not_the_breach():
    titles = ["AT&T to pay $59M settlement over data breaches", "Kentucky joins $59 million AT&T data breach settlement",
              "AT&T says data breach affected 40 million", "AT&T confirms data breach", "AT&T suffers data breach"]
    (said,) = named.read(titles, NAMES, FIND)
    assert (said["kind"], said["amount_musd"]) == ("fine", 59.0)
    assert named.of_title("This browser extension blocks Google's AI overviews for good", NAMES, FIND) == {}
