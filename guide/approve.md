# Whether the program changes Meta itself, and the client's yes

Every shop is at one of two levels, which the client chooses when they are set up and may change with one sentence at any time:

- `suggest` ("Suggest only", 只给建议; what a new client has until they choose): the program reads, and lists what should change. It writes nothing on Meta. A yes brings the client the steps to click.
- `ask` ("Ask before acting", 花钱先问): what saves money is made first and told after; what costs more is asked first. Each change is read back.

A client whose ads ran before there were levels goes on as before ("Change automatically, as before", 照原来的方式自动改) until they say they want one of the two. Nobody can choose that way anew. `openmax-meta status` says which one it is (`level`).

## Changing the level

Ask once, in their words: "Shall I only tell you what to change, or shall I change it myself, and ask you before anything that costs more?" Before they choose `ask`, read them the three classes below. With no clear answer it stays `suggest`.

- `openmax-meta level ask --admin` / `openmax-meta level suggest --admin`: only an admin of the workspace changes it, not a member who may operate the module. It holds from the next round on and needs no reason.
- A shop that has been on `suggest` for two weeks is asked once, in the morning message, whether to go over to `ask`. No answer changes nothing.

## What is made first, and what is asked, with `ask`

| Class | What | How |
|---|---|---|
| made first, told after | stop an ad that wastes money, stop the ads of a product out of stock, stop the ads of a sale, lower a day's budget, change the products of the catalog ads, make a new ad (paused) | told at once by day or the next morning, with a number that takes it back |
| asked, and "always" may be said | raise the daily budget, turn new ads on for the first time, turn ads on again when goods are back | by number; the ads of a sale turn on by the plan the client agreed to |
| asked every time | a higher month's amount, a new country, the words, picture or link of an ad that runs | by number, or the client's own word |

Asked all the same: an ad whose return is too low; a stop that, with what was stopped already, takes half of the shop's spending of the day or more; new ads with a size or picture made by an agent, which the client looks at first; a class whose changes were taken back twice in a row. A shop that was at `ask` before there were classes hears them in a morning message first; until then everything is asked.

Not asked again: what the client said in so many words (stop a country, leave a product out, change these ads); the month's amount they named, written as the limit on Meta; the days' amounts of a week they said yes to; a sale they agreed to. Whatever goes beyond one of these is asked anew.

When a country's money for the month is used up, Meta stops it by itself at the limit. That needs no yes; the client is told.

## Carrying out the answer

What waits has a number, on the console, in the morning message and in `openmax-meta status`.

| They say | Run |
|---|---|
| yes to 1 and 3 / approve 1 and 3 / 批 1、3 | `openmax-meta approve 1 3` |
| not 2 / no to 2 / 2 不要 | `openmax-meta decline 2` |
| yes / 好, with one thing waiting | `openmax-meta approve N` |
| yes / 好, with more than one waiting | ask which numbers; never approve all because of one "yes" |

Then answer number by number with what `result` says:

- `done: true`: it is so on Meta, with what it was before.
- `done: false`: it was not made, and why. The reason may be gone, or the numbers have changed and it waits under a new number: tell the client the new one and wait for a new yes. When it could not be written, or only some of the ads were made, what is left still waits under the same number and may be approved again. When Meta gave no answer, nobody knows yet whether it was made: say so, and wait for the next round, which reads it back, before anything is approved again.
- With `suggest` there is `how`: send the client those steps as they are. Once a round reads on Meta that it is done, it no longer waits.

A number is good for the day it was sent. What is still unanswered the next morning comes with a new number. A yes to a number from an earlier day changes nothing, also when no morning message came: the answer has the new number and what it is for, so ask again with that; say so to a client who answers with an old one, and never guess which one they mean. What they said no to is not brought up again for seven days, unless much more money has gone for nothing since. No answer is not a yes: nothing is changed.

`openmax-meta round --dry` shows both: `would_change` is what the next round would write, `would_ask` what it would put before the client.

With `suggest`, the client's own orders (`stop`, `budget`, `exclude` and the others) are written down but not made on Meta: the answer has `by_hand`, the steps to send them. Never say that it is done.

## From now on, without asking

"3 以后都这样" / "always do it like 3" is a yes to 3 and a word for later. Run `openmax-meta approve 3`; then, when an admin of the workspace said it, one of these, and read the client what `always` in the answer says:

- a higher daily budget: `openmax-meta always on raise CC AMOUNT --admin`. AMOUNT is how much more a day, the one named with the ask; the month's amount stays the limit.
- new ads: `openmax-meta always on open CC --admin`, or `openmax-meta autoopen on --admin` for every country. Ads with a size or picture made by an agent still wait.
- ads of goods that are back: `openmax-meta always on back CC --admin`.

When another member said it, carry out the yes and say that "always" is for an admin to say. `openmax-meta always off raise|open|back CC` takes it back; anybody may. `openmax-meta always off stop|stock|less|catalog|build` has a class of the first kind asked first; `always on NAME --admin` undoes that. `openmax-meta status` shows both (`always`, `asked_first_again`).

## Taking a change back

`openmax-meta status` lists what can be taken back (`can_be_undone`, with its number); a change is in it for seven days. "撤销 2" / "undo 2" is `openmax-meta undo 2`. Answer with what `result` says:

- `done: true`: it is as it was, read back from Meta. It is not made or brought up again for seven days. Money that was spent does not come back, nor do the likes and comments of a post that was changed: say so.
- `done: false` because somebody changed it since, or because the month's money is used up: tell the client what `result` shows. Only when they still want it, `openmax-meta undo 2 --sure`.
- `done: false` because it would raise the month's limit: only on an admin's word, with `--admin`.

What a person changed in Ads Manager themselves is not taken back here: ask what it should be and run that order. After two of one class were taken back in a row, that class is asked first from then on: say so. An admin brings it back with `always on`.
