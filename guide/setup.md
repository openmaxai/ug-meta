# Setting a client up, and what they sell

## A new client

1. Find the numbers of the ad account, the Facebook page, the Instagram account and the pixel (ask the client for the names if there are several), and the brand as people see it, and the number of the shop's catalog in Commerce Manager (`catalog_id`, for the catalog ads).
2. Ask the client, one question at a time: which countries; from which of the shop's locations goods are sent to each ("Where goods are sent from"); how much a month in each; how many times the ad money the sales must bring back at the least (`stop_roas`: ads below it are stopped); which products not to advertise; when a product counts as out of stock ("When a product is out of stock"); and where they put their own pictures and videos, if they have any.
3. Write the answers to a file and run `openmax-meta setup --file FILE --json`:

```json
{"account": "act_…", "page_id": "…", "instagram_id": "…", "pixel_id": "…", "catalog_id": "…", "brand": "…", "creatives": "/path/to/creatives", "library": "/path/to/library", "stop_roas": "…", "console_url": "https://…",
 "countries": {"SG": {"monthly": "…", "path": "/en-sg"}}, "excluded": {"a-product-handle": ["*"]},
 "rules": {"key_variants": {"Size": ["S"]}}}
```

   `library` is the folder the client's Asset Library is synced to on this host, the same as `ASSET_SHELF_DIR` of `cap-kb` and `cap-asset` (both must be installed, and their hourly tasks run). It is the one way pictures and videos come in; `creatives` only holds what an earlier pack left (an empty folder for a new client).
   `path` is the shop's address for that country, when it has one. `extra` in a country holds ad set fields Meta asks for there (for example who pays for the ad, where the law wants it shown). Amounts are in the ad account's currency, written `5000` or `5,000.50`. When the client gives an amount without a currency, ask first whether it is that amount in the ad account's currency (the one `setup` returns), and only on a yes run `setup` or `budget`.
   `console_url` is optional: the address of the client's console page, only `https://` (see `guide/console.md`). `stop_roas` is written `"2"` or `"1.75"`. `target_roas` is optional and never below `stop_roas`: the return each country's daily money goes up and down by (2 when not given, or `stop_roas` when that is higher). From it and from what an order brings in this account the pack works out when to stop an ad: in one day, once it has spent what an order may cost (never more than half a day's money of the country) with nothing added to cart; and over the last 14 days, once it has spent three orders' worth and one order more would still leave it below. A country may have its own amount for the one day, `"stop_loss": "…"`, which goes before.
   To change a setting later, run `setup` again with only what is new: the rest stays. It only adds products to leave out, and never takes a country away: for those use `include` and `stop`.
4. `openmax-meta doctor --live --json`. Each line with `ok: false` is something the client still has to connect or click, or the texts you write next; tell them which, in their words, and run it again.
5. Agree the sizes of every picture and video they already have ("The sizes, agreed first" in `guide/pictures.md`), and the ad texts (`guide/texts.md`): ask whether the client has texts of their own and put those on the pages first; then write a general set under the item `default`, and a set for each product that deserves its own.
6. Show the client the settings as `setup` gave them back, and the texts. **Only after they say yes** run `openmax-meta start --json`, then `openmax-meta round --json`.
7. Give the client their console (`guide/console.md`) and put its address into the settings.
8. Everything is made paused. Ask the client (or the person who looks after their ads) to look at the ads in Ads Manager and turn on the campaign and the ads.
9. New ads stay paused for a person later too. Ask the client once: should new ads from now on turn on by themselves? Only on a clear yes run `openmax-meta autoopen on`; with no answer they stay paused.

## A client whose account ads-launch runs

Do this in place of steps 1 to 6 above. The ads stay the same ads: nothing is made again or renamed. The two packs never run at the same time.

1. Leave ads-launch on. Make sure it is written down which locations send to each country ("Where goods are sent from"), and that the client said so. Ask the client how much a month in each country and how many times the ad money the sales must bring back at the least. Put it in a file: `{"stop_roas": "…", "library": "/path/to/library", "countries": {"SG": {"monthly": "…"}}}`. Everything else comes from ads-launch; what the file says goes before it. Ask when a product counts as out of stock ("When a product is out of stock").
2. `openmax-meta adopt --from FOLDER --file FILE --json`, FOLDER being the data folder of ads-launch. It only reads. `left_alone` lists what could not be told: the pack never touches it. When a command answers `adopt_again`, ads-launch ran after this: stop it, move this pack's data folder aside, then `adopt` again; ads this pack made since are known by their names.
3. Put the ad texts on the pages (`guide/texts.md`), the client's own first: those of ads-launch are not taken over, and the ads that run keep theirs. Then `openmax-meta round --dry --json`: what the first round would change (`would_change`), with nothing changed. Read it for an ad set that would be paused or an ad that would be made although it is there; on either, stop here and report it. Else show the client the settings, the texts and what would change.
4. **Only after they say yes:** `openmax-adlaunch stop`, wait until no run of it is going, then 2 and 3 once more (ads-launch may have changed something), then `openmax-meta start --json` and `openmax-meta round --json`.
5. To go back: `openmax-meta stop all` pauses the campaigns, so do not use it for this. Pause this pack's three tasks on the host, then `openmax-adlaunch start`. This pack refuses to run while ads-launch is on.

`round --dry` also works later, whenever somebody asks what the next round would do.

## The Asset Library is not connected

`doctor` and the round's problems say so. Until it is, nothing the client puts into the library becomes an ad.

1. `cap-kb` and `cap-asset` on this host, both with the same `ASSET_SHELF_DIR`; let one hourly sync go by, then `openmax-asset pull shelf --export handoff.batch/1 --json`.
2. On a host that already runs: when new ads turn on by themselves, `openmax-meta autoopen off` first, so that nothing old starts to spend before the client has looked.
3. `openmax-meta setup --file FILE` with `{"library": "…"}`, `openmax-meta doctor --json`, then `openmax-meta round --dry --json`: what would be made of all that lies in the library.
4. New files that lie in the creatives folder go into the library, as in `guide/pictures.md`. A file that has its ad gets no second one in the same ad set, whatever its name or folder.
5. Show the client what would be made. The next round makes it, paused; they turn on what they want. What they never want again leaves `finished/` for `archive/`. Then put `autoopen` back as it was.

## When a product is out of stock

A product is in stock in a country when any one of its variants can be bought there. Ask the client whether some variant matters on its own, in their words ("no S left means the dress is gone"): the option and the value, written as the shop's product page writes them, `"rules": {"key_variants": {"Size": ["S"]}}`. Any option works (size, colour, capacity, model); several values or options may be given, and each one that a product has must be in stock. Nothing said: write no rule. A word no product in the shop has changes nothing and shows in `problems`: correct it.

The client changes it by telling you: run `setup` with the new `rules` (`{}` for none), then `openmax-meta sync --json` and tell them what changed.

## Where goods are sent from

Ads are for the country the goods go to; the goods may lie somewhere else. Whether a product can be sold in a country is counted over the locations that send there, so never guess them: ask the client when you set them up, by the names of the locations, for every country they advertise in. A shop that lists one location needs no question, nor does one whose delivery settings can be read and name the country.

The answer is kept once, in the shop pack (`cap-shopify`), as `SHOPIFY_SERVE`: `SG=ID+ID;AU=ID`. The numbers and names of the locations are in `stock_by_location` of the newest file under `exchange/catalog/1/shopify/`; before there is one, `openmax-shopify pull shop --no-orders --export catalog/1 --json` lists them under `known` when it asks for the setting.

The client changes it by telling you. Say back the whole new list by name, every country, and on a yes:

1. in the folder of the shop pack's program (`~/zylos/.claude/skills/cap-shopify`): `echo '{"SHOPIFY_SERVE": "SG=ID+ID;AU=ID"}' | node hooks/configure.js`. It replaces the whole setting, so write every country;
2. `openmax-shopify pull shop --no-orders --export catalog/1 --export stock.verdict/1 --json`;
3. `openmax-meta round --dry --json`, and tell the client which products would stop or come back. The hourly round does it.

A country nobody answered for is left as it is, and the round says so in `problems`: ask, then do the same.
