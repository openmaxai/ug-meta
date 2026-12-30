# A sale

A sale (11.11, a holiday, a discount week) runs inside the country's own campaign: its own creatives, its own money for its days, and afterwards everything goes back by itself. The morning message asks about a sale that may be coming, once, about three weeks ahead. No answer means no sale: do nothing.

1. Ask what is missing: which countries, the first and the last day, the offer, which products. One sale per country. When it begins or ends by the country's own clock, write START and END with the hour and the offset, like `2026-05-01T00:00+10:00`; a bare date is a day of the ad account's time zone.
2. `openmax-meta promo plan SG START END --json` says what earlier sales did and what this one may cost. Pass it on as it is: with `basis` saying only one sale is known, call it a rough idea; with none, say it cannot be estimated and ask for an amount. If they ran sales before that `past_sales` does not list, keep each first: `openmax-meta promo past SG START END --note NAME`. Promise no result. It also gives `suggested_target` and `best_hours`, when orders came more easily: both are hints, and no money is moved by the hours.
3. The client names the total, and whether it comes out of the month's amount (`within`) or on top of it (`extra`). Ask when they did not say which. For `extra`, say the month's new cap (`months` in the answer). Ask three more things in the same message:
   - what the sale is to bring: at least so much back for each 1 spent (`--set roas=3`) or at most so much for an order (`--set cost=40`). Say how it is counted: orders within a day of a click, as Meta sees them. Without a target results change no money; with few orders a day even a target can hardly tell, and only the total protects them;
   - whether the sale's ads may start and stop by themselves at those times;
   - whether the pack may pause the country when people click but a step on the way to an order has stopped working (`--set stop=yes`). Not said means no: they are only told.

   When they do not want the ads to start and stop by themselves, set no sale: this pack has none that a person starts by hand.

   Only on their yes `openmax-meta promo set SG START END TOTAL within|extra CREATIVE ... --note NAME --set roas=3 --set stop=no`. Said again with other days, money or wishes, it changes the same sale; what is not said again stays.
4. Ask for the creatives by `creatives_due`. They go the same way as any other (`guide/pictures.md`), **but name them to the sale first**: `openmax-meta promo add ID CREATIVE ...`, then put them on the shelf. CREATIVE is the name of the creative's folder, as the delivery note or the library has it. Otherwise, where new ads turn on by themselves, the ad would run before the sale. Creatives the console calls worn out do not count.
5. The ads are made paused and marked with the sale. Nobody opens them: from the day before on they are switched on with the sale's start and end written on each ad, once Meta has passed it, so Meta shows them only in those hours. A product that comes back in stock does not open them either. What is ready starts; the rest follows. With no ad of the sale passed, no money is added and the client is told. The morning message says what is still missing on the day the creatives are due and on the day before.

At the level `ask` the sale the client agreed to is carried out without asking again; what goes beyond it waits for a yes. At `suggest` nothing below is written on Meta: the client gets the steps, by number, and makes the changes themselves (`guide/approve.md`).

Meta gives out the day's money by itself. The day before, the pack lays down at Meta how much more than the ordinary daily budget each day gets; Meta adds it and takes it away again. An account that cannot have this gets the day's amount written once a day. During the sale the campaign's own spending limit is what was spent before plus the total.

The pack looks every three hours. It changes the money only in the morning, from the results of the days that are over: when the target would be missed, the days left get less, the ads go on and the rest is not forced out; when results recover, it comes back. When the sale does clearly better than the target it proposes a higher total, once; no answer means the old total. More is the client's word: `promo set` again with the new total. A stretch somebody removes in Ads Manager stays removed until the client says something new, and an amount set by hand holds for that day. Once the total is spent the country keeps only the smallest daily amount Meta takes until the sale is over.

When people click but nobody gets past a step any more, the client is told at once, at night too. Meta's numbers cannot tell a broken shop from broken counting: ask them to place an order themselves. With their leave the country is paused, and stays so after the sale as well, until they say it is mended: `openmax-meta promo fixed SG`. Without it, "Stop SG" is theirs to say. Everything else out of the ordinary is told once, by day.

After the end the sale's ads are stopped (not those a person opened) and the ordinary budget and limit are back; the next morning's message says what it came to, and a week later the result in `promo status` is brought up to date with late orders. A person who opens a sale's ad again must also clear its end time in Ads Manager.

`openmax-meta promo end ID` ends it now, `promo no ID` calls it off, `promo status` shows how far each creative is, what is laid down and the last forecast. When one answers `not_in_effect`, say so; the next run goes on trying.
