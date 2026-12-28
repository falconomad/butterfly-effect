# Which GDELT data sets we use, and why not the others

Checked with real files on 28 December 2026.

| Data set | State | Use |
|---|---|---|
| Global Knowledge Graph 2, mentions, events (`gdeltv2`) | alive | **used**: headlines, places, themes and copies of pages |
| Global Relationship Graph (`gdeltv3/grg`) | alive, pilot | **used** to confirm headlines, `docs/attention.md` |
| Outlets by country (list of May 2018) | fixed list | **used** for the home of a publisher |
| Event codes (CAMEO) | alive | hint only. The first code for force was right in 17 of 33 cases, and 31 of 51 trade measures had no code |
| Global Geographic Graph (`gdeltv3/ggg`) | alive, daily | **not used**, see below |
| Frontpage Graph | empty files since at least December 2025 | cannot be used. Number of publishers takes its place |
| Visual GKG, TV GKG | ended 2022 and 2023 | cannot be used |
| DOC API | not tested | not needed: we read the raw files |

## Why not the Geographic Graph

It gives the text around each place name. We looked at 26 and 27 December: 819 of our pages were in it,
and we searched for a town near words such as port, refinery or mine and a word for damage. Real cases
came up (the Los Bronces copper mine, the port of Jeddah), but most were wrong: "Moscow, factory" was
an explosion in Serbia, "Washington, strait" was a comment on Hormuz, and "Port Douglas" is a town in
Australia that was placed on the Isle of Man. The reader already finds a site and its good in the
headline (`site` and `goods` of the reading), so the data set would add errors and 17 MB a day.
Look at it again if a table of the output of single mines, ports and refineries exists.
