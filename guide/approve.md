# Whether the program changes Meta itself, and the client's yes

Every shop is at one of two levels, which the client chooses when they are set up and may change with one sentence at any time:

- `suggest` ("Suggest only", 只给建议; what a new client has until they choose): the program reads, and lists what should change. It writes nothing on Meta. A yes brings the client the steps to click.
- `ask` ("Approve first", 批了才改): each change is made once the client said yes to it, and is read back afterwards.

A client whose ads ran before there were levels goes on as before ("Change automatically, as before", 照原来的方式自动改) until they say they want one of the two. Nobody can choose that way anew. `openmax-meta status` says which one it is (`level`).

## Changing the level

Ask once, in their words: "Shall I only tell you what to change, or shall I change it myself once you have said yes to it?" With no clear answer it stays `suggest`.

- `openmax-meta level ask` / `openmax-meta level suggest`. It holds from the next round on. Taking it back needs no reason.
- With `ask`, one more question: should ads that waste money and products out of stock be stopped first and told afterwards? Only on a clear yes `openmax-meta stopfirst on`; `off` takes it back. Without it these wait for a yes too, but are told at once by day instead of the next morning. Ads whose return is too low always wait for the yes.
- A shop that has been on `suggest` for two weeks is asked once, in the morning message, whether to go over to `ask`. No answer changes nothing.

## What needs a yes, and what does not

Not asked again, with `ask`: what the client said in so many words (stop a country, leave a product out, change these ads); the month's amount they named, written as the limit on Meta; the days' amounts of a week they said yes to; a sale they agreed to. Whatever goes beyond one of these is asked anew. More money is always asked.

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
