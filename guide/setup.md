# Setting a client up, and what they sell

## A new client

As soon as the ad account is known, keep it alone: `openmax-meta setup --file FILE` with `{"account": "act_…", "language": "en"}` (and `console_url` once there is one). From the next morning on the client gets the console and its message, over every ad of the account, those they made themselves too, by the countries the money went to. Nothing is written to Meta, the hourly round stays idle, and no country, amount or yes is needed. Tell the client so, and go on below at their pace: `before_start` in the answer names what is still to be said before advertising starts, and `start` refuses until it is.

1. Find the numbers of the ad account, the Facebook page, the Instagram account and the pixel (ask the client for the names if there are several), and the brand as people see it, and the number of the shop's catalog in Commerce Manager (`catalog_id`, for the catalog ads).
2. Ask the client, one question at a time: which countries; from which of the shop's locations goods are sent to each ("Where goods are sent from"); how much a month in each; how many times the ad money the sales must bring back at the least (`stop_roas`: ads below it are stopped); which kinds of products may be advertised ("Which products may be advertised", in step 5: it needs the shop's data); when a product counts as out of stock ("When a product is out of stock"); who pays for the ads and who benefits from them in each country ("The verified advertiser"); whether the program should only tell them what to change or change it once they said yes ("Changing the level" in `guide/approve.md`); which language the console and the messages are to be in, English or Chinese (`language`); and where they put their own pictures and videos, if they have any.
3. Write the answers to a file and run `openmax-meta setup --file FILE --json`:

```json
{"account": "act_…", "page_id": "…", "instagram_id": "…", "pixel_id": "…", "catalog_id": "…", "brand": "…", "creatives": "/path/to/creatives", "library": "/path/to/library", "stop_roas": "…", "console_url": "https://…",
 "countries": {"SG": {"monthly": "…", "path": "/en-sg"}}, "excluded": {"a-product-handle": ["*"]},
 "rules": {"key_variants": {"Size": ["S"]}}, "level": "ask", "language": "en"}
```

   For workbench cards, fill `shop_id` with the permanent `*.myshopify.com` address from the connected Shopify shop. Run `openmax-meta doctor --json` to check the setting.
   `language` is `en` (also when left out) or `zh`. A shop set up before there was a choice stays in Chinese until its settings say `en`.
   `library` is the folder the client's Asset Library is synced to on this host, the same as `ASSET_SHELF_DIR` of `cap-kb` and `cap-asset` (both must be installed, and their hourly tasks run). It is the one way pictures and videos come in; `creatives` only holds what an earlier pack left (an empty folder for a new client).
   `path` is the shop's address for that country, when it has one. `extra` in a country holds ad set fields Meta asks for there (for example who pays for the ad, where the law wants it shown). Amounts are in the ad account's currency, written `5000` or `5,000.50`. When the client gives an amount without a currency, ask first whether it is that amount in the ad account's currency (the one `setup` returns), and only on a yes run `setup` or `budget`.
   `level` is `"suggest"`, `"ask"` or `"act"`; not said, a new client is at `suggest`. With `"act"`, `"a_day": {"SG": "30"}` is how much more a day it may add in each country without asking (`guide/approve.md`).
   `console_url` is optional: the address of the client's console page, only `https://` (see `guide/console.md`). `stop_roas` is written `"2"` or `"1.75"`. `target_roas` is optional and never below `stop_roas`: the return each country's daily money goes up and down by (2 when not given, or `stop_roas` when that is higher). From it and from what an order brings in this account the pack works out when to stop an ad: in one day, once it has spent what an order may cost (never more than half a day's money of the country) with nothing added to cart; and over the last 14 days, once it has spent three orders' worth and one order more would still leave it below. A country may have its own amount for the one day, `"stop_loss": "…"`, which goes before.
   A country may have its own `stop_roas` and `target_roas`, written in `countries` next to `monthly`: `"SG": {"monthly": "…", "stop_roas": "3"}`. What it does not say is the account's, so the account's `stop_roas` is needed too; `null` takes a country's own away again. Ask for one only when the client says a country costs more or less to sell to. When they want less than the return at which they lose nothing, say first what each order would lose; if they stay with it, write what they say.
   To change a setting later, run `setup` again with only what is new: the rest stays. Once a `level` was chosen, another one or another `a_day` needs an admin's word, `--admin`, also before `start`; once the client has started, so do more money a month and one more country at `ask` and `act`. It only adds products to leave out, and never takes a country away: for those use `include` and `stop`.
4. `openmax-meta doctor --live --json`. A line that says "needed only before advertising starts" can wait. Each line with `ok: false` is something the client still has to connect or click, or the texts you write next; tell them which, in their words, and run it again.
   `core` not ok: the budget service has no key here or refuses it; daily budgets stay as they are (caps and pauses go on) and the console says that nothing was judged. Ask whoever installed the pack for the key, never copy one from another host, and set it in the pack's folder: `python3 scripts/host.py connections set UG_MCP_KEY_META --stdin`. `verdicts` not ok while `core` is ok: only the console goes without good and bad; tell whoever installed the pack.
   Once it is all ok, `openmax-meta checkup --json`: what is wrong with the account now, the worst first, each finding with its words in `text`. Tell the client in those words and go on with the next step whatever it finds: it holds nothing back, and fixing is theirs to decide. With nothing spent lately it says it could not look at the ads; that is not a clean bill.
5. Agree which kinds of products may be advertised ("Which products may be advertised"): `start` refuses before that.
6. Agree the sizes of every picture and video they already have ("The sizes, agreed first" in `guide/pictures.md`), and the ad texts (`guide/texts.md`): ask whether the client has texts of their own and put those on the pages first; then write a general set under the item `default`, and a set for each product that deserves its own.
7. Show the client the settings as `setup` gave them back, and the texts. **Only after they say yes** run `openmax-meta start --json`, then `openmax-meta round --json`. That yes also covers the first campaigns and ads: with `ask` and `act` they are made without another. With `suggest` nothing is made: what waits (`openmax-meta status`) says for every country the campaign, the money, and which picture, text and link each ad takes. It is a proposal: whether they build it is theirs to decide. What they make under the names given there the rounds recognise.
8. Give the client their console (`guide/console.md`) and put its address into the settings.
9. Everything the program makes is made paused. Ask the client (or the person who looks after their ads) to look at the ads in Ads Manager and turn on the campaign and the ads.
10. New ads stay paused for a person later too. Ask the client once: should new ads from now on turn on by themselves? Only on a clear yes run `openmax-meta autoopen on`; at `ask`, and at `suggest` once started, it must be an admin's yes, and the command takes `--admin`. With no answer they stay paused; at `ask` the client is asked, by number, before they turn on for the first time. At `act` do not ask: once a person has turned on the first ads of a country, later ones turn on by themselves; `openmax-meta autoopen off` stops that.

## What the next round would do

`openmax-meta round --dry --json` says what the next round would change (`would_change`) and what it would put before the client for a yes (`would_ask`), with nothing changed. Use it whenever somebody asks what the next round would do.

## Which products may be advertised

The client says it once by kind, not product by product. What comes new into the shop is then sorted by itself.

1. `openmax-meta kinds --json`: a first proposal from the shop's own types and tags, each with how many products and some examples; wholesale, subscriptions, gifts, courses and the like are proposed as `"on": false`. A product with two such signs counts in both. `unclear` lists what fits nothing. `not_read` above 0: the shop pack on this host does not hand over types and tags yet; upgrade it, or sort by words of the name.
2. Go through the kinds with the client, one question at a time, in their words: is this advertised? Join, split or rename kinds as they say. Never decide one for them.
3. Write the whole list to a file:

```json
{"kinds": [{"name": "Coffee beans", "on": true, "match": {"types": ["Coffee"]}}, {"name": "Wholesale", "on": false, "match": {"tags": ["wholesale"], "words": ["wholesale"]}}]}
```

   A product is in a kind when its type or one of its tags is the same as one written there, or one of the words is in its name. One that fits a kind that is on and one that is off is not advertised.
4. `openmax-meta kinds --file FILE --dry --json`: `stops`, `starts` and `unclear` name the products. `stay` names products that are advertised although their kind is off, because the client once said yes to that one: ask whether that still holds (`exclude HANDLE` when not). Read them to the client; on a yes run it again without `--dry`. For a client whose ads run already this is a must: until the kinds are kept, everything goes on as before.
5. What stays `unclear` is not advertised. The client answers with one word for each: "yes" is `openmax-meta include HANDLE`, "no" is `openmax-meta exclude HANDLE`, "that is a grinder" is `openmax-meta kinds put HANDLE NAME`. When many are unclear for one reason, add a kind or a word instead.

Later a new product of a kind that is on goes into the catalog ads by itself, and the morning message says so once; one that fits nothing is asked about once and stays on the console until answered.

## The verified advertiser

Some countries only let an ad set run when it names who benefits from the ad and who pays for it, both as identities verified in Meta (Business settings, verified identities). Without it Meta refuses, and `doctor --live` says which country, once that country has a campaign.

Ask once: who benefits from the ads and who pays for them (often the same company), and whether that company is verified in Meta. Look at what is already kept first: an account taken over carries it in the `extra` of the countries whose ad sets had it. Never put a name the client did not give. Keep it in the country's `extra`, and do not ask again:

```json
"countries": {"SG": {"extra": {"regional_regulated_categories": ["SINGAPORE_UNIVERSAL"], "regional_regulation_identities": {"singapore_universal_beneficiary": "ID", "singapore_universal_payer": "ID"}}}}
```

Singapore is `SINGAPORE_UNIVERSAL` with `singapore_universal_beneficiary` and `singapore_universal_payer`; Taiwan is `TAIWAN_UNIVERSAL` with `taiwan_universal_beneficiary` and `taiwan_universal_payer`. Both always ask for it. Australia (`AUSTRALIA_UNIVERSAL`), Thailand (`THAILAND_UNIVERSAL`), Malaysia (`MALAYSIA_UNIVERSAL`) and Brazil (`BRAZIL_REGULATION`) take `universal_beneficiary` and `universal_payer`, and only when `doctor` says so. `ID` is the identity's number in Meta, the same for both when one company is both. `setup` replaces a country's `extra` whole, so write in it what is there already too (`settings.json` in the data folder). Then run `setup` with the file and `doctor --live` again. An ad set that already exists is not changed by this: say so to whoever looks after the ads.

## The Asset Library is not connected

`doctor` and the round's problems say so. Until it is, nothing the client puts into the library becomes an ad.

1. `cap-kb` and `cap-asset` on this host, both with the same `ASSET_SHELF_DIR`; let one hourly sync go by, then `openmax-asset pull shelf --export handoff.batch/1 --json`.
2. On a host that already runs: when new ads turn on by themselves, `openmax-meta autoopen off` first, so that nothing old starts to spend before the client has looked.
3. `openmax-meta setup --file FILE` with `{"library": "…"}`, `openmax-meta doctor --json`, then `openmax-meta round --dry --json`: what would be made of all that lies in the library.
4. New files that lie in the creatives folder go into the library, as in `guide/pictures.md`. A file that has its ad gets no second one in the same ad set, whatever its name or folder.
5. Show the client what would be made. The next round makes it, paused; they turn on what they want. What they never want again leaves `finished/` for `archive/`. Then put `autoopen` back as it was (at `ask` and `act`, and at `suggest` once started, `on` needs `--admin`, on an admin's word).

## When a product is out of stock

A product is in stock in a country when any one of its variants can be bought there. Ask the client whether some variant matters on its own, in their words ("no S left means the dress is gone"): the option and the value, written as the shop's product page writes them, `"rules": {"key_variants": {"Size": ["S"]}}`. Any option works (size, colour, capacity, model); several values or options may be given, and each one that a product has must be in stock. Nothing said: write no rule. A word no product in the shop has changes nothing and shows in `problems`: correct it.

Ask also how many of it must be left in the country's locations before a product's ads are made or opened again (`"open_units"`, a whole number from 1; 1 when not said, which is as before: advertised while any is left, stopped at none). A client may raise it, say to 5: then a running product stops only at 1 left or none, and one stopped comes back at 5, so that one or two coming back do not switch it on and off; the console shows the number. Without key variants the whole product counts. No answer: write nothing (`R50`).

The client changes either by telling you: run `setup` with the whole new `rules`, both parts (`{}` for none), then `openmax-meta sync --json` and tell them what changed.

## Where goods are sent from

Ads are for the country the goods go to; the goods may lie somewhere else. Whether a product can be sold in a country is counted over the locations that send there, so never guess them: ask the client when you set them up, by the names of the locations, for every country they advertise in. A shop that lists one location needs no question, nor does one whose delivery settings can be read and name the country.

The answer is kept once, in the shop pack (`cap-shopify`), as `SHOPIFY_SERVE`: `SG=ID+ID;AU=ID`. The numbers and names of the locations are in `stock_by_location` of the newest file under `exchange/catalog/1/shopify/`; before there is one, `openmax-shopify pull shop --no-orders --export catalog/1 --json` lists them under `known` when it asks for the setting.

The client changes it by telling you. Say back the whole new list by name, every country, and on a yes:

1. in the folder of the shop pack's program (`~/zylos/.claude/skills/cap-shopify`): `echo '{"SHOPIFY_SERVE": "SG=ID+ID;AU=ID"}' | node hooks/configure.js`. It replaces the whole setting, so write every country;
2. `openmax-shopify pull shop --no-orders --export catalog/1 --export stock.verdict/1 --json`;
3. `openmax-meta round --dry --json`, and tell the client which products would stop or come back. The hourly round does it.

A country nobody answered for is left as it is, and the round says so in `problems`: ask, then do the same.

## The language

The console, the messages and what the commands say to people are in the language of the settings: `en` or `zh`. Speak it to the client, and take their words in either. To change it, run `openmax-meta setup --file FILE` with `{"language": "en"}`; what is said from then on follows, the console from the next morning. A sentence written down before, such as an entry of the log or this week's reason of a budget, stays as it was until it is written anew. Ads, their texts and the names in Ads Manager do not change.
