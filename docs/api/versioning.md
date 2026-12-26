# Versions

The version is in the address: `/api/v1`. The exact contract version is in `openapi/v1.json`, now `1.0.0-preview.1`.

**It is a preview.** While `meta.release_stage` is `preview`, the method behind the numbers can change at any time. The shape follows the rules below.

## What may change in version 1

| May change | May not change |
| --- | --- |
| A new address | An address goes away |
| A new field in an answer | A field goes away, or changes its type or meaning |
| A new optional parameter | A new required parameter |
| **A new word in a fixed list**, such as a new `status` | A word goes away |
| A wider limit | A tighter limit, another default |
| Text in `message`, `why`, `notice` and other sentences | The meaning of a `code` |
| The numbers, through new data or a better method | The permission that an address needs |

So your program must:

- ignore fields that it does not know,
- treat an unknown word as "I do not know this", never as an error and never as a good sign,
- not read meaning out of sentences.

A breaking change needs `/api/v2`. Then `v1` stays for at least 90 days.

## How we notice a break

- `openapi/v1.json` is what the server does. A test compares them.
- `openapi/v1.published.json` is what readers were promised.
- `python -m globalintel.webapi openapi` compares the two and names each break. The test `tests/test_contract.py` does the same, so a break fails the tests.
- `openapi --write` updates the first file. `openapi --publish` updates both, and refuses if something breaks.

It finds: a removed address, parameter, field, answer or word; a new required parameter; another type, default or form; a tighter limit; another permission. It does **not** find a changed meaning of a field that keeps its name. That needs a reader, and an entry in the [changelog](changelog.md).

## Other versions in an answer

| Field | Changes when |
| --- | --- |
| `meta.data_version` | any data changed |
| `meta.model_version` | the program that made the data changed |
| `assessment_version` | the figures, assumptions or status of this event changed |
| `method.version` of a scorecard | the formula of the score changed. Scores of two versions should not be compared |
