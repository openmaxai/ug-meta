# Whether the program changes Meta itself, and the client's yes

Every shop is at one of three levels, which the client chooses when they are set up and an admin may change with one sentence at any time:

- `suggest` ("Suggest only", 只给建议; what a new client has until they choose): the program reads, and lists what should change. It writes nothing on Meta and gives no steps to click. The client changes what they want themselves and says "done", or "not needed".
- `ask` ("Ask before acting", 花钱先问): what saves money is made first and told after; what costs more is asked first. Each change is read back.
- `act` ("Act without asking", 直接做): what `ask` asks about is made too, within what the client allowed, and told in the same round. What is asked every time is still asked.

A client whose ads ran before there were levels goes on as before ("Change automatically, as before", 照原来的方式自动改) until they say they want one of the three. Nobody can choose that way anew. `openmax-meta status` says which one it is (`level`); the console says it too.

## Changing the level

Ask once, in their words: "Shall I only tell you what to change; or change it myself, and ask you before anything that costs more; or change that too, without asking?" Before they choose `ask` or `act`, read them the three classes below. With no clear answer it stays `suggest`.

- `openmax-meta level suggest|ask|act --admin`: only an admin of the workspace changes it, not a member who may operate the module. It holds from the next round on and needs no reason.
- With `act`, ask how much more a day it may add in each country, above what the day has now: `openmax-meta level act SG=30 MY=20 --admin`. A country with no amount is still asked about more money a day, and so is a raise over the amount. Say another amount the same way; `SG=0` takes it away. The month's amount stays the limit whatever the level.
- A shop that has been on `suggest` for two weeks is asked once, in the morning message, whether to go over to `ask` or `act`. No answer changes nothing.

## What is made first, and what is asked

| Class | What | `ask` | `act` |
|---|---|---|---|
| saves money | stop an ad that wastes money, stop the ads of a product out of stock, stop the ads of a sale, lower a day's budget, change the products of the catalog ads, make a new ad (paused) | made first, told after | the same |
| may cost more | raise the daily budget, turn new ads on for the first time, turn ads on again when goods are back | asked, by number; the ads of a sale turn on by the plan the client agreed to | made, and told; a raise only up to the amount for the country |
| asked every time | a higher month's amount, a new country, the words, picture or link of an ad that runs | by number, or the client's own word | the same |

What was made is told in the same round, all of it in one message, each with a number that takes it back, and is listed once more the next morning.

Asked at both levels all the same: an ad whose return is too low; a stop that, with what was stopped already, takes half of the shop's spending of the day or more; the first ads of a country, which a person looks at and turns on; new ads with a size or picture made by an agent, which the client looks at first; a class whose changes were taken back twice in a row. A shop that was at `ask` before there were classes hears them in a morning message first; until then everything is asked.

Not asked again: what the client said in so many words (stop a country, leave a product out, change these ads); the month's amount they named, written as the limit on Meta; the days' amounts of a week they said yes to; a sale they agreed to. Whatever goes beyond one of these is asked anew.

When a country's money for the month is used up, Meta usually stops it by itself at the limit; where Meta cannot, the program stops it. Neither needs a yes; the client is told. At `suggest` the client is told to stop it themselves.

## Carrying out the answer

What waits has a number, on the console, in the morning message and in `openmax-meta status`.

| They say | Run |
|---|---|
| yes to 1 and 3 / approve 1 and 3 / 批 1、3 | `openmax-meta approve 1 3` |
| not 2 / no to 2 / 2 is not needed / 2 不要 / 2 不需要 | `openmax-meta decline 2` |
| 1 is done, I changed it myself / 1 做好了 | `openmax-meta done 1` |
| yes / 好, with one thing waiting | `openmax-meta approve N` |
| yes / 好, with more than one waiting | ask which numbers; never approve all because of one "yes" |

Then answer number by number with what `result` says:

- `done: true`: it is so on Meta, with what it was before.
- `done: false`: it was not made, and why. The reason may be gone, or the numbers have changed and it waits under a new number: tell the client the new one and wait for a new yes. When it could not be written, or only some of the ads were made, what is left still waits under the same number and may be approved again. When Meta gave no answer, nobody knows yet whether it was made: say so, and wait for the next round, which reads it back, before anything is approved again.
- With `suggest` a yes changes nothing, and `result` says so: the client changes it themselves. Do not write steps to click for them; say what should change and why, with what `status` has under `detail` (the files, words and link of an ad to be made).
- After `done`: `done: true` when Meta reads so, and it no longer waits. `done: false` with how it is now when it does not: it stays under its number. A campaign or an ad the client made under a name of their own cannot be recognised: their word is written down as theirs, and it is not brought up again.
- Without a word from the client, the next round takes off the list what it reads as changed.

A number is good for the day it was sent. What is still unanswered the next morning comes with a new number. A yes to a number from an earlier day changes nothing, also when no morning message came: the answer has the new number and what it is for, so ask again with that; say so to a client who answers with an old one, and never guess which one they mean. What they said no to is not brought up again for seven days, unless much more money has gone for nothing since. No answer is not a yes: nothing is changed.

`openmax-meta round --dry` shows both: `would_change` is what the next round would write, `would_ask` what it would put before the client.

With `suggest`, the client's own orders (`stop`, `budget`, `exclude` and the others) are written down but not made on Meta: the answer has `suggested`, what should change there. Tell them that the ads are as they were. Never say that it is done.

## From now on, without asking

"3 以后都这样" / "always do it like 3" is a yes to 3: run `openmax-meta approve 3`. No new word of that kind is kept. Tell them that for the changes that may cost more there is the level `act`, for all three together, and that an admin chooses it.

What a client said so before stays as it was said, at `ask`, and is on the console and in `openmax-meta status` (`always`); at `act` the level goes before it. `openmax-meta always off raise|open|back CC` takes one back; anybody may. For new ads there is `openmax-meta autoopen on --admin` / `off`, for every country. Ads with a size or picture made by an agent still wait.

`openmax-meta always off stop|stock|less|catalog|build` has a class of the first kind asked first; at `act` also `raise`, `open` and `back`, without a country. `always on NAME --admin` undoes that. `status` shows them (`asked_first_again`).

## Taking a change back

`openmax-meta status` lists what can be taken back (`can_be_undone`, with its number); a change is in it for seven days. "撤销 2" / "undo 2" is `openmax-meta undo 2`. Answer with what `result` says:

- `done: true`: it is as it was, read back from Meta. It is not made or brought up again for seven days. Money that was spent does not come back, nor do the likes and comments of a post that was changed: say so.
- `done: false` because somebody changed it since, or because the month's money is used up: tell the client what `result` shows. Only when they still want it, `openmax-meta undo 2 --sure`.
- `done: false` because it would raise the month's limit: only on an admin's word, with `--admin`.

What a person changed in Ads Manager themselves is not taken back here: ask what it should be and run that order. After two of one class were taken back in a row, that class is asked first from then on: say so. An admin brings it back with `always on`.
