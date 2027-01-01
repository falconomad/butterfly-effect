# Buy and sell labels

appu chose on 1 January 2027 to show them on the public page, marked as unproven. They have no measured edge:
`study/signals/RESULTS.md`. They are apart from the score, and no world event is part of them.

    python study/signals/fetch.py FOLDER --again          # new accounts, about 25 minutes
    python study/signals/trial.py FOLDER                  # once a month: labels of the last stored session
    python study/signals/trial.py FOLDER export BY.json   # writes data/signals.json, then commit it

`BY.json` holds `name`, `role` and `holdings` of the person who stands for the labels. The page shows nothing
without a name and a word on holdings, and nothing older than 45 days (`network_page.labels`).

Why a name: a public "buy" or "sell" on a share counts as an investment recommendation in the EU, whoever makes it.
It must name the person, give date and time, keep facts and opinions apart and state conflicts of interest
([ESMA warning](https://www.esma.europa.eu/sites/default/files/2024-02/ESMA74-1103241886-912_Warnings_on_Social_Media_and_Investment_Recommendations.pdf),
[rules](https://eur-lex.europa.eu/eli/reg_del/2016/958/oj)). In Germany, whoever does it in a profession or business
must tell BaFin before ([section 86 WpHG](https://www.gesetze-im-internet.de/wphg/__86.html)). This is our reading,
not legal advice.

The file holds labels and ranks of signs, never prices.
