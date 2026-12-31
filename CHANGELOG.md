# Changelog

## [0.38.0] - 2026-12-31

- The workbench can read waiting changes, their reasons, estimated impact and expiry. Cards expire at midnight in the ad account's time zone.
- The shape of `approvals --json` changes in the next version; do not build on it yet.

Host action: Set `shop_id` to the connected Shopify shop's permanent address. After an upgrade, fetching waiting cards returns an error until the first round refreshes any still-valid cards from the previous version. Keep the previous snapshot when the command returns an error.

## [0.37.2] - 2026-12-31

- A country may have its own lowest return and its own target: `stop_roas` and `target_roas` in `countries`, next to `monthly`. Its ads are stopped, its budget is moved and its sales are planned by its own; what it does not say is the account's, so the account's `stop_roas` stays needed. A shop that writes none is judged as before (F5).
- On the console a product or creative that runs in several countries is held to each country's line by what was spent there. The advice to stop a product names the countries it is meant for (`exclude HANDLE CC`), and none only when it is meant for every country of the settings. Before, it never named one and so stopped the product everywhere.

Host action: before a country gets its own `stop_roas`, have the operator confirm that the core service this host asks runs v0.19.0 or later: an older one refuses it, and then the console judges nothing. Otherwise none beyond the upgrade.

## [0.37.1] - 2026-12-31

- 0.37.0 was tagged and never published: the release check found internal web addresses in the bundled capability `measurement` 0.7.0. This release brings `measurement` 0.8.1 without them; everything under 0.37.0 below arrives with it.

Host action: the steps under 0.37.0 below, which was never published.

## [0.37.0] - 2026-12-31

- Every morning the purchases Meta reports for the whole account are held against the shop's own orders, over the seven days that ended the day before yesterday. When they are far apart, the console says so under "for you to decide", with both numbers and what to look at first: more than the shop took online, most likely one order counted twice; fewer than the orders that carry the mark of a Meta ad's link, most likely orders that did not reach Meta (F48, R61).
- While Meta reports too many, the daily budget check raises no country and asks for no higher month's amount; it still lowers. Too few changes nothing but the reminder. No ad is stopped for it, and nothing of the account or the shop is changed.
- When the two could not be compared, the morning message says why; for a shop that has not started it stays silent. Too few orders to tell is not said to fit.
- The capability `measurement` counts the orders and judges; it comes with this pack. The core service is 0.19.0.

Host action: 1. have the operator register this install with the core service for the module `measurement` and the role `meta`; 2. store the key it gives in the folder of the capability `measurement` (paste it, Enter; it is not shown): `read -rs K; [ -n "$K" ] && printf %s "$K" | python3 scripts/host.py connections set UG_MCP_KEY_MEASUREMENT --stdin; unset K`; 3. `openmax-measurement doctor --json` no longer warns `core_key_missing`. Without the key only this comparison is left out, and the morning message says so.

## [0.35.1] - 2026-12-31

- A country whose month's money is used up now stops where Meta does not stop it. Meta takes no spending cap under its own smallest one (about 100 US dollars), so when a campaign was made again in the middle of a month with less than that left, its cap was higher than what was left: at the levels `ask` and `act` the client was told that Meta had stopped while the ads went on, by one smallest cap at most. Where somebody had taken the cap off, the stop waited for a yes. The round now pauses that country itself, without asking (R62: the end of a month needs no yes), tells the client once that it did, and only when Meta reads so, and turns the country on again on the 1st. At `suggest` nothing is written: the client is told that the ads still run and should be stopped. Where Meta's own cap stops the country, nothing changes, nor for clients from before the levels.
- `budget` with less than the month has already spent stops the country before the command answers, as the guide says; it waited for a yes at `ask` and `act`.

Host action: none beyond the upgrade.

## [0.35.0] - 2026-12-31

- A third level, `act`, "Act without asking" (直接做): what may cost more is made too, and told at once: a higher daily budget, new ads turned on for the first time, ads turned on again when goods are back. `level act SG=30 --admin` says how much more a day it may add in a country; where nothing was said, or for more than that, a raise is still asked about. A higher month's amount, a new country and the content of an ad that runs are asked about at every level, and so is a stop of half of the shop's spending of the day. The first ads of a country are still turned on by a person, and an ad set that somebody paused while the shop was at `suggest` is asked about before it goes on again. `autoopen off` has new ads wait at `act` too (F27).
- At `suggest` no steps to click are given any more, only what should change and why. The client changes it and says so: `done N` reads it on Meta and takes it off the list, or says how it is now; it writes nothing, at any level. In the answers `by_hand` is now `suggested`, and `edit` says `not_changed`.
- What was made without asking is told in the same round, all of a round in one message, and is listed once more the next morning. Before, only a stopped ad was told at once.
- "Always" is no longer taken for one class of changes: `always on` answers that there is the level `act`. What was said before holds at `ask` as it was, and `always off` takes it back. `always on NAME --admin` only lets a class go on that was taken back twice in a row. `autoopen on` is as before.
- The console and the morning message say at which level the shop is, how much more a day it may add, and what was said "always" to. A shop at `suggest` for two weeks is asked once about both other levels.
- The settings take `"level": "act"` and `"a_day": {"SG": "30"}`; once a level was chosen, a change of either needs an admin's word, also before the start.

Host action: none beyond the upgrade; no shop changes its level by it. Tell the people of a shop at `suggest` that the steps are gone and that "1 is done" is the answer, and those of a shop at `ask` that they hear of each change in the round it is made.

## [0.34.0] - 2026-12-31

- The morning console and its message come as soon as the settings name the ad account; no country, amount or yes is needed. They cover every ad of the account, also those the client made, by the countries the money went to; the eight most spent in have a page of their own. Whether Meta's count of purchases can be believed is judged for the account as a whole, by the pixel most of the ad sets that run count by. Nothing is written to Meta and the hourly round stays idle until the client has started.
- `setup` takes the ad account alone; `before_start` in its answer names what is still to be said. `start`, and `round --dry` before the start, refuse and name all of it at once: page, pixel, the folder of the creatives, countries. A shop that has started cannot take these back.
- `doctor` says of what is needed only before the start that it can wait, and does not count it as missing. Once everything else is said, missing ad texts count as missing, as before.
- `stop`, `resume`, `budget` and `keep` say so when no country is named yet.

Host action: none beyond the upgrade. A host that was set up and has not started gets the morning console and message from the next morning on; one that has started sees no change.

## [0.33.0] - 2026-12-31

- The level `ask` is now called "Ask before acting" (花钱先问) and has three classes. Made first and told after: stop an ad that wastes money, the ads of a product out of stock and of a sale, lower a day's budget, change the products of the catalog ads, make new ads (paused). Asked first, and the client may say "always": raise the daily budget, turn new ads on for the first time, turn ads on again when goods are back. The ads of a sale are turned on by the plan the client said yes to. Asked every time: a higher month's amount, a new country, the content of an ad that runs. A stop that takes half of the shop's spending of the day or more is asked first (F27).
- What was made without asking is told as done only after Meta reads so. What Meta took but did not do is said as a problem and tried again in the next round; what could not be read back is read again before the next round, and told then.
- `always on|off` keeps the client's "always" for a class and a country, for a higher budget up to an amount a day. `stopfirst` and the setting `stop_first` are gone; a settings file that still has it is accepted and it is dropped.
- New ads are asked about once Meta has passed them; a yes turns them on with their campaign. Ads with a size or picture made by an agent are asked apart, every time. "Always" is for ads made afterwards; those that wait already keep their number (F17).
- `undo N` takes a change back within seven days and reads it back. What somebody changed since is shown first and not written over. Two of one class taken back in a row, made without asking: that class is asked first from then on; for new ads that were turned on at once, that ends too. An undo that would raise a month's cap needs `--admin` (F52).
- Once a client has started, only an admin's word (`--admin`) changes the level and, at `ask`, raises a month's amount (`budget`, `keep`, `setup`, a sale's `extra`), adds a country or says "always" (`always on`, `autoopen on`; `autoopen on` at `suggest` too). The program cannot check who said it: the agent adds `--admin` only then.
- A shop already at `ask` hears the three classes in its next morning message; until then everything is asked as before. At `suggest`, and for a client whose ads ran before there were levels, nothing changes but `undo`.

Host action: none beyond the upgrade. Tell the people of a shop at `ask` that some changes are made first from the first round after the first morning message on.

## [0.32.1] - 2026-12-31

- The demonstration (`demo`) has numbers for every day: the totals and the chart on top of the products are those of the products under them, in every range and country, and are compared with the time before. They said 0 (F37). A real account was never affected.

Host action: none beyond the upgrade.

## [0.32.0] - 2026-12-31

- `edit` no longer takes `website_only=true` (F18). An ad of a shop on Shopify leads to its website only, and the ads this program makes always did; it is not a choice of the client. An ad that says nothing of where a click goes gets it with the next change that makes a new post; `--dry` says so (`adds_website_only`).
- Changing an ad's link, the link's parameters or its words, or adding the size it lacks, makes a new post, as Ads Manager does: the public likes and comments start from zero. An ad that runs a post of the page is the exception: only its link's parameters can be changed, and it keeps its post; its link, words and sizes are the post's and cannot be changed. That is as it was; `features.yml`, `README.md` and `guide/edit.md` now say it of all four.
- `openmax-meta export ads.week_reads/1` gives the facts of last week, Monday to Sunday, with the week before and the four weeks before: countries, audiences, campaigns, ad sets, ads and what was changed. When a day is missing, or the ads do not add up to the account, it gives nothing and says what is missing. It only reads. The weekly report made from it is not there yet: the client sees nothing new.
- Meta is reached through meta-api 0.23.0. What the hourly round and the morning report send to Meta is unchanged.

Host action: none beyond the upgrade.

## [0.31.1] - 2026-12-31

- The words the console page itself puts there (menu, copy, range, preview, no preview) are in the language of the shop too, so an English shop reads them in English (F49). What the shop wrote, such as the names of products, files and sales, stays as it is, Chinese or not. The console of a Chinese shop says what it said before.
- On a phone, opening a folded table no longer makes the whole page wider: only the table scrolls sideways.

Host action: none beyond the upgrade. The console changes with the next morning's report.

## [0.31.0] - 2026-12-31

- What the client reads (the console, the morning message, what they are asked to settle, what a command says) comes in English or in Chinese, by `language` in the settings: `en` or `zh`. A shop set up from now on that does not say gets English. A shop that was running before keeps Chinese, word for word (F49).
- The names of products, files and sales stay as the shop wrote them. The names of campaigns and ads on Meta do not change with the language. Sentences written down before a switch keep their language until they are written again.
- `guide/daily-en.md` is the client's guide in English. The demonstration speaks the language of the shop set up on the host, or English when none is; `demo --language en|zh` names another.
- A few words the page itself puts on the console (copy, range, no preview) are still Chinese in English consoles.

Host action: none beyond the upgrade. If a client who is already running wants English, keep `{"language": "en"}` with `openmax-meta setup --file`.

## [0.30.2] - 2026-12-31

- The capabilities it brings are newer: asset 0.6.0, kb 0.7.0. The ideas a client put into the `点子` folder are handed over by the asset shelf, and no longer reported as pictures of no product.
- Meta is reached through meta-api 0.19.0. What is sent to Meta by this pack is unchanged.

Host action: none beyond the upgrade. The asset shelf copies its library before it adds one table to it.

## [0.30.1] - 2026-12-31

- When the creatives folder of the settings is not there, the pictures and videos of the Asset Library go through the same rules as ever: one the client or a role stopped, or that was replaced, gets no new ad, and the same file gets one ad only. Before, such an ad was made, paused, while the round said that none was. The round now says that only the library was used.
- When the folder is there but cannot be read, no new ad is made, of the library neither, as the round says.
- `README.md` no longer links to a page hosts cannot open. 0.30.0 was never published because of it; what it brings comes with this version.

Host action: none beyond the upgrade, and what 0.29.0 and 0.30.0 say below. If the round ever said "素材文件夹读不到", look in Ads Manager for paused ads of a creative that was stopped, and tell the client which.

## [0.30.0] - 2026-12-30

- Which products may be advertised is chosen by kind. `openmax-meta kinds` proposes kinds from the shop's own types and tags, with what looks like wholesale, subscriptions or gifts proposed as off; the client says for each whether it is advertised. A new product of a kind that is on goes into the catalog ads by itself and the morning message says so once. One of a kind that is off never does. One that fits no kind is not advertised: the client is asked once, and the question stays on the console.
- `openmax-meta kinds on|off NAME` switches a whole kind, `kinds put HANDLE NAME` says which kind a product is, and `--dry` lists the products it would stop or let in. `include HANDLE` also lets in one product its kind keeps out.
- When the shop files its products under other types or tags: at `ask`, stopping or opening ads for it waits for the yes; when more than half of what may be advertised would go at once, the round waits for the next one to say the same.
- When nothing may be advertised any more, Meta keeps the last products in the catalog ad, as it takes no empty set: the pack says which, and that the ad must be turned off in Ads Manager.
- `openmax-meta start` refuses a new client until the kinds are kept.
- When the shop's data does not carry types and tags, nothing that runs is changed by it: new products wait, and the round reports it.

Host action: none beyond the upgrade. Running clients go on as before until their products are sorted: go through "Which products may be advertised" in `guide/setup.md` with them, and show them what `--dry` would stop before you keep it. Sorting by type or tag needs a cap-shopify that hands them over (0.9.0 or newer).

## [0.29.0] - 2026-12-30

- Each shop is at one of two levels. `suggest` (the default for a new client): nothing is written on Meta; what should change is listed with a number, and a yes brings the steps to click. `ask`: each change is made once the client said yes to it, worked out anew from the numbers of that moment, read back afterwards, and answered with what it was before. `openmax-meta level suggest|ask` changes it from the next round on.
- `openmax-meta approve N ...` and `openmax-meta decline N ...` carry out the client's answer. A yes holds only for what the client was shown: when the change would cost more or touch more than that, it waits again under a new number. What was declined is not asked again for seven days, unless much more was spent for nothing. What has no answer by the next morning gets a new number.
- What waits for a yes comes first on the console and in the morning message. Stopping an ad that wastes money, or a product out of stock, is told at once by day. `openmax-meta stopfirst on` lets these two be stopped first and told after; it is off until the client asks for it.
- Not asked again at `ask`: the client's own orders, the month's amount they named, a week's daily budgets they said yes to, and a sale they agreed to. When the month's money is used up, Meta stops the country at its limit, and the client is told.
- `openmax-meta round --dry` also lists what would be put before the client (`would_ask`), and `openmax-meta status` shows the level and what waits.
- A client whose ads already ran before this version goes on as before, until they say they want one of the two levels.

Host action: none beyond the upgrade. Running clients keep the automatic way; ask them whether they want `level ask` or `level suggest`.

## [0.28.0] - 2026-12-30

- `openmax-meta demo [--out FOLDER]`: a demonstration without a Meta account or a shop. It invents a shop and an account, draws the console and writes the morning message into a folder of its own; nothing is read from or written to Meta or the shop.
- Countries where Meta wants to know who pays for the ads and who they are for (the advertiser identity) are asked about at setup and kept in the settings. `openmax-meta doctor --live` names the countries where it is still missing, before an ad there is refused for it.
- Every morning the pack checks whether the purchases Meta counts can be trusted (match quality, coverage and deduplication of the purchase event, whether the pixel received events lately, checkouts and purchases per campaign). When they are broken, the console says how to fix them, and until they are fixed no ad is stopped and no budget is moved by Meta's numbers; caps and the stop of out-of-stock products go on. A broken judgement holds for two days even when the next day cannot be read.
- `openmax-meta checkup`: before a client is set up, the pack reads the last four weeks of their ad account and says what is wrong with it, the worst first (for example money spent in ad sets that judge by purchases without one order). It only reads and never stops the setup; ad sets that drive traffic, leads or awareness are not blamed for having no orders. The budget it counts leaves out ad sets under a stopped campaign.
- The console's "products" part ends with a list of all products, one per country: stock of the key size, total stock, about how many days it lasts, whether it runs and why not. The list is folded until opened. A variant that matches several of the client's rules is counted once.

Host action: none beyond the upgrade.

## [0.27.0] - 2026-12-29

- `openmax-meta adopt` is gone: the pack no longer takes over a running account of the old pack ads-launch, which is parked. Onboarding goes from where the ads run and what they may spend straight to the ad texts, and no round or client command checks any more whether ads-launch is stopped. A host that took over from ads-launch before keeps its `adopted.json`: it is still read, never written, so that after a lost state file the ads that were there are known again and not made twice.
- When the console shows all countries, the stock of each country is written apart instead of added up: two countries sent from one warehouse were counted twice.

Host action: none beyond the upgrade.

## [0.26.2] - 2026-12-25

- An ad that runs can be sent to the website only, or get its missing size or new texts, also where Meta puts a product tag of its own in the middle of the new picture. Before, `edit` took that tag for a wrong copy, answered `untouched` and left the ad as it was. Tags a person placed stay as they are.

Host action: none

## [0.26.1] - 2026-12-25

- A new ad, also a catalog ad, is read back from Meta once after it is made. Where it is not set up the way it should be (it leads to an app or the Meta shop, a wrong button, no tracking), the client is told which ad and what. Nothing is stopped or made again for it.
- The console's table of how ads are set up now also counts an ad that does not say "the web only": Ads Manager shows "App" as where such an ad leads. `edit AD ... --set website_only=true` puts them right; before, it answered `same` for some of them.
- When a country has too few orders to tell the weekdays apart, the console says so. It used to say the days were set by past results.
- The picture and video packs that come with this one work once installed. In 0.26.0 they do not start, though the installation says it went well.
- The shop pack that comes with this one can read the shop through the host's own connection, without files of another pack.

Host action: none

## [0.26.0] - 2026-12-23

- Sales (`openmax-meta promo`). Three weeks ahead the morning message asks whether the client runs one. The pack says what earlier sales did and what this one may cost, and the client names the total and, if they want, a target. Nothing opens and no money is added without the client's yes.
- How the money of a sale moves: the day before, the pack lays down at Meta how much more than the ordinary budget each day gets, and writes the sale's start and end on its ads. Meta adds the money, takes it away again and stops the ads by itself. Only in the morning, from the days that are over, the days left are worked out anew; the run every three hours adds what is missing and changes no amount. An account that cannot have this gets the day's amount written once a day.
- Ad texts: the client's own words come first, word for word, then those we wrote and the client said yes to, up to the five bodies, five titles and five descriptions Meta takes. The page of each product in the client's knowledge base is the one place they are kept; the client may change it. A text may be for some countries only, or until a day. The pack keeps no copy of its own: `openmax-meta import adcopy.proposals/1` is gone, and an old `texts.json` is no longer read.
- Ads that run can get the texts their product has now: `openmax-meta edit AD ... --set texts=true`, on the client's yes. Number, picture, link and switch stay; the post is new.
- One product without a usable text no longer keeps the ads of the others from being made. A text of the client's that no ad can carry is asked about on the console.
- During a sale the campaign's own spending limit is what was spent before it plus the total. Without an ad of the sale that passed review, no money is added.
- When people click but a step on the way to an order stopped working, the client is told at once. The country is paused only where they allowed that beforehand, and goes on when they say it is mended (`promo fixed`).
- The client is told by day when a country suddenly spends very fast, stops spending, or spends several orders' worth without one order. Nothing is stopped for it.
- The console lists creatives people have seen too often, and the products Meta refuses in the catalog with its reasons. Both only inform.
- When Meta takes an ad but leaves out its 9:16, the console says so.
- A note in the client's library that asks for a creative to stop holds for good, also after the creative it came with was replaced, and also in an hour when the library's list cannot be read.
- `export channels/1` names its file by the day here, not by the UTC day.
- `SKILL.md`: ask for the original of a file that is too small; the old ad stops only once the new one runs; fetch the shop's data again before saying it does not have a product.
- `SKILL.md` is a quarter as long: the longer procedures (setting up, pictures, texts, changing ads, sales, the console) are in `guide/`, one file each, read only when needed. No procedure changed.
- The client's Asset Library is the one way pictures and videos come in. `doctor` is not ready while it is not connected (`library` in the settings), and the round says so; before, files waited there and nobody was told. The rest of the round goes on. What an earlier pack left in the creatives folder is still read.
- A creative of the Asset Library whose note (`sources.json`) names another creative is left out and reported, as one in the creatives folder already was. Before, its ad was made without what the note says, such as that AI made the picture.
- Creative delivery notes with the wrong contract mark are reported as unreadable. Asset Library creatives with unreadable notes are skipped when creating ads. Notes with the correct mark and older notes without a mark can still be read.
- What the console says of products, creatives and ad texts (good, bad, too early, people want it, worth a try) and which of these it asks the client about is now judged by the service the budgets already use. The pack sends numbers only, no names, and carries the words. The same results give the same verdicts as before.
- When the service does not answer, the console shows the numbers with 没判 where a verdict would be, never good or bad, and the morning message does not say that there is nothing to decide. Budgets, monthly caps and stopped ads do not depend on it.
- The notes on the console, `SKILL.md` and older entries of this file say what is looked at, no longer the numbers behind it.
- `doctor --live` also asks the service for a verdict (`verdicts`), so it shows when the budgets are answered and the console is not.
- Releases use engine v0.13.0, always check for internal Git addresses, and ship without `pyproject.toml` or `uv.lock`.

Host action: before upgrading, run `openmax-meta texts --json` and keep what it prints: after it, that command reads the pages. Upgrade, with `cap-adcopy` 0.9.0 and `cap-kb` 0.6.1. Then, also on a host that did it before, `openmax-meta export channels/1 --json` and `openmax-adcopy import channels/1 PATH --json`: the new file says how long a text of the client's own may be; with the old one adcopy refuses theirs at the shorter length of ours. Then the texts kept go on the pages once, as `SKILL.md` of `cap-adcopy` says; until `openmax-adcopy export adcopy.proposals/1 --agreed` hands them over, no new ad is made and everything else goes on. Let the host read `host.json` again: there is a third scheduled task, `promo`, every three hours, day and night. It does nothing while no sale is set. A host whose settings have no `library`: `doctor` is no longer ready and the operator gets one message; connect it as `guide/setup.md`, "The Asset Library is not connected", says, after `autoopen off` where new ads open by themselves. Last, `openmax-meta doctor --live`: `core` and `verdicts` are to be ok. If `verdicts` is not, the console says 没判 and everything else runs on: report what it says. If it says that the key of the budget service is missing, set it in the pack's folder: `python3 scripts/host.py connections set UG_MCP_KEY_META --stdin`.

## [0.25.0] - 2026-12-23

- 升级引擎和随包能力，安装名改为 `ug-meta`，声明旧安装名 `meta` 用于迁移。

Host action: 新主机直接安装 `ug-meta`。已经装着 `meta` 的主机先别装 `ug-meta`，否则两个组件会各自运行。换装另行安排。

## [0.24.2] - 2026-12-23

- When a stock rule names an option other than size or colour, stock verdicts older than 26 hours are no longer used: that round neither stops nor opens anything and says so, as it already did for an old product list.
- The console no longer says a product is not running when only an ad made by hand runs in its ad set.
- `SKILL.md`: how to answer who paused something, and open the console link once as the client would before it is sent.

Host action: none beyond the upgrade.

## [0.24.1] - 2026-12-23

- Releases now go to GitHub `openmaxai/ug-meta` only; `zylos-ug/meta` stays at 0.24.0. Nothing in the pack itself changes: commands, settings, install name and data folder are the same.

Host action: none. An installed pack keeps running.

## [0.24.0] - 2026-12-23

- An ad made of one 9:16 alone, which shows in Stories and Reels only, can now be given the 4:5 the client said yes to: `openmax-meta edit AD ... --set feed=true`. The feeds then show the 4:5, Stories and Reels go on with the 9:16. Same rules as for adding a 9:16: only an accepted file, one ad first, a paused ad stays paused, no second ad is made of it.
- A video ad whose cover Meta stores again under its own number is no longer taken for a failed change.

Host action: none beyond the upgrade. Nothing changes on running ads by itself.

## [0.23.0] - 2026-12-23

- A missing 9:16 is now added to the ad that already runs, instead of a second ad beside it: `openmax-meta edit AD ... --set tall=true`. Only a file the client said yes to is used. The ad keeps its number, texts, link and results in Ads Manager; it gets a new post, so public likes and comments start again and Meta reviews it. One ad first, the others when that one runs again. An ad a person paused stays paused.
- `openmax-meta check` says which ads already show a file (`ads`).
- New files from the client are one more ad unless the client says they replace one, in every country that sells the product unless the client names one.

Host action: none beyond the upgrade. Nothing changes on running ads by itself.

## [0.22.0] - 2026-12-22

- New, off until the client turns it on: the client names a product and asks for new pictures, and the pack orders them from the picture-making role (`creative` verb). It follows each order: the morning message says how many came, how many will not come and why. Ads of ordered pictures are made paused, also when new ads turn on by themselves. Pictures only.
- A picture whose scene was drawn by AI is not made into an ad, and no spending on drawn scenes is authorized, until it is settled what such an ad has to be labelled with. Ads that exist stay as they are.
- Runs on engine 0.11.0. The installed folder now carries only what the pack reads at run time: the flow drawings (`processes/`) are no longer in it, `CHANGELOG.md` is. No verb, contract or amount changes with this.

Host action: none. To use ordering, the host needs `image-creative`, and `library` set in this pack's settings.

## [0.21.0] - 2026-12-21

- The rules that split the month's money over the days, move a country's daily budget a step, and decide when the client is asked about the month's money are now asked of the budget service on every round (R35). The pack carries only the readings, the writes to Meta and the words. The same results give the same amounts as before, with one exception: after a month that ended with nothing left, a new month starts from the lowest step and climbs, instead of jumping to the full amount.
- When the service does not answer, the daily budget on Meta stays as it is and the round reports it. Monthly caps, pauses and stopped ads do not depend on the service.
- A month's amount the client changes while the service is away is capped at once, and the answer says that today's budget has not changed yet.
- `doctor` says when the key is missing; `doctor --live` asks the service once.

Host action: BEFORE upgrading, set this install's own key in the pack's folder: `python3 scripts/host.py connections set UG_MCP_KEY_META --stdin`. Without it the daily budgets stop moving. After upgrading run `openmax-meta doctor --live` and check that `core` is ok.

## [0.20.1] - 2026-12-21

- Runs on engine 0.9.0: an upgrade copies the data folder first, so a bad one can be rolled back with the data as it was, and `doctor` names files of the install folder that were changed by hand.
- Core entry on mcp-server v0.8.2. No change to verbs, contracts or amounts.

Host action: none beyond the upgrade.

## [0.20.0] - 2026-12-20

- Sizes are agreed with the client before any ad is made. `openmax-meta check` takes files and whole folders and gives a size sheet: where each picture or video shows now, which of 4:5 and 9:16 it lacks, what the missing one would add and whether it can be made. The client says per size: we make it, they make it, or not wanted. `make_sizes` in the settings keeps "make them from now on without asking".
- Every ad needs each of the two sizes as a file or as a verdict in a delivery note. A creative with neither gets no ad, and the round says which size is open.
- A size made here is used only after the client said yes to it, and the delivery note says who and when. Such an ad opens as new ads do for this client. Without that yes it stays paused, and so does an ad that replaces another.
- A creative with only a 9:16 file shows in Stories and Reels only, instead of being cut in the feeds.
- Uses `ug-meta-api` 0.11.0.

Host action: for pictures install `cap-image-edit` 0.2.0 or later, for videos upgrade `cap-video` to 0.9.0 or later. Run `openmax-meta check` over the client's finished files and agree the open sizes with them. Ads that exist stay as they are.

## [0.19.1] - 2026-12-19

- Core entry upgraded to mcp-server v0.7.1 (module `meta` 0.5.15). No change to verbs or contracts.

Host action: none beyond the upgrade.

## [0.19.0] - 2026-12-18

- Flow 4 can change the ads the client names (R29): `openmax-meta edit AD ... --set KEY=VALUE`, for ads of the client's own account only. It can pause or turn on an ad, and change its website pixel, landing link, link parameters, or website only. `--dry` reads each ad and says what it is now and what it becomes, changing nothing. Each ad is kept as it was before anything is written. The first ad goes alone, and the others follow only when it reads back right and Meta has nothing against it. Something that reads back wrong is put back. No round changes these back, and an ad the client paused stays paused when its ad set is turned on again.
- Uses `ug-meta-api` 0.10.0. Three platform loops (finding an ad that already shows a file, waiting for a video's cover, adding up spans of results) moved there, with no change in behaviour.
- Writing to an ad has not yet run on a real account: the first use on a client's account is one paused ad, changed and put back.

Host action: none beyond the upgrade.

## [0.18.1] - 2026-12-18

- A product the shop gives no category is not held up: its top category is told from its title, description and pictures, with the reason kept; the client is asked only when it could be two. Flow 11 and R32 say so.

Host action: none beyond the upgrade.

## [0.18.0] - 2026-12-18

- The formulas of ad texts follow `cap-adcopy` 0.5.0: three groups that fit every kind of product, and by default the ones that fit the product's category (read from the shop; asked when not found). The console names them 卖点、好处、细节、场景、解决麻烦、打消顾虑、新品、优惠、真人评价; texts kept as 面料触感 count as 卖点.

Host action: upgrade `cap-adcopy` to 0.5.0 or later together with this. Texts and ads that exist stay as they are.

## [0.17.0] - 2026-12-17

- Ad texts are written by formula: nine of them, as many as five on one ad. Each says what it needs first, and an offer or a review is written only from what the client gave. `cap-adcopy` writes and checks them; `import adcopy.proposals/1` keeps the ones the client said yes to, by product. `texts` now only shows what is kept; its `--file` is gone. Texts kept before still work.
- An ad in two sizes carries all its bodies and titles, with one description; before, one of each was left. Every new ad states twice that it goes to the client's own website only.
- The console has a new view, 文案和配置: the one way our ads are set up and which running ads differ from it, and what each formula spent and brought in 28 days, bodies and titles apart. It says so where there is too little to tell. Nothing is stopped or changed by it.
- An offer is not used on new ads after its last day, and the console asks about running ads that still carry one.
- `adopt` no longer takes over the texts of ads-launch; its file has no `texts`.

Host action: install or upgrade `cap-adcopy` to 0.4.0 or later. Ads that exist stay as they are.

## [0.16.0] - 2026-12-17

- The console's creatives view shows carts and checkouts next to orders: for all ads together on top, and on every creative, how many and what each one cost. A creative that gets them cheaply is worth making more of even before it has orders enough: enough carts or checkouts in the last 28 days, each at no more than the country's average and than the lowest return allows.
- The creatives stand in groups that say what to do: 已经赚钱，照着多做; 有人想买、单还少，也照着多做; 有人想买，钱没回来 (look at the product page, the price and the shipping first); 换掉; 还看不出. 最好的创意 on the first page and the comparison of video and picture go by the same groups. Catalog ads are with the products, no longer among the creatives.
- A shop that is new: before there are 20 orders, what an order is worth is taken from the prices of the advertised products. While the whole account has no order in 28 days, nothing is called bad and the console asks for one thing, a test order, to see whether orders are counted at all.
- The tables in the log have carts and checkouts too.
- Reading results from Meta moved into the library `ug-meta-api` 0.5.0, and the page is drawn by `ug-console` 0.5.0. Which ads are stopped or opened and every budget are decided as before.

Host action: none beyond the upgrade. The page shows this from the next morning report; until then `report --dry` has no console to show. The ranges of 3 to 12 months come back over the next mornings, because the older months are read again with their carts.

## [0.15.0] - 2026-12-16

- Every morning each country's daily money goes one step up, one step down, or stays, by the return of its last days against the target. It never goes far from the normal amount, and rests for some days after a move. The morning report decides and the day's first round writes it. This replaces the Tuesday check, which only offered a raise.
- The month's amount is still changed by the client only. When what is left does not last, it is spread over the days that are left, so the ads run to the last day. The client is asked for more, at most once a month and country, only when a good country is held back by it; or whether to stop a country that has been on the lowest step for long and is still under the lowest return.
- New optional setting `target_roas`: the return the money goes up and down by. Without it: 2, or `stop_roas` when that is higher. `stop_roas` stays the line ads are stopped at; the console now calls it 最低回报, and the target 目标.
- The console's countries view shows for each country today's amount and why, the step it is on, the week, the month and the last moves.

Host action: none beyond the upgrade. No move comes before the month's amount is three days old; after that the first morning may already move a country one step.

## [0.14.3] - 2026-12-16

- New ads, catalog ads too, say that a click goes to the client's own website and never to the shop page on Facebook or Instagram. An ad that says nothing may be given Meta's own default, "website and shop". Ads that exist already stay as they are.

Host action: none beyond the upgrade.

## [0.14.2] - 2026-12-16

- The advice on top of the products no longer tells to put money on "what is in no product table" (old and hand-made ads), nor calls a product worth a try that is sold out. Their rows stay.
- A picture or video that the library hands over under its hash is shown as "素材" and six signs, not as 64 signs.

Host action: none beyond the upgrade. The page shows it from the next morning report.

## [0.14.1] - 2026-12-16

- The console's products view opens on the totals of the ad account (spend, orders, sales, what 1 spent brings, what an order costs) and the chart day by day. Since 0.13.0 they were in the log, where nobody looked for them. The numbers, the ranges and the choice of country are the same.
- Good, bad or too early is now always told by the last 28 days, on products and on creatives, whatever range is chosen; the range changes the numbers only. Before, one day could say "stop" of a product that the week called good. What had no spend and no sale in the 28 days gets no verdict. No ad is stopped or opened by this, as before.
- A product that is stopped already is no longer named in "stop these". The catalog ads show "—" for shop sales instead of 0.

Host action: none beyond the upgrade. The page shows it from the next morning report.

## [0.14.0] - 2026-12-16

- The 4:5 and the 9:16 file of one picture or video become one ad wherever in the name the size is written (`a_feed_4x5_1080x1350` with `a_story_9x16_1080x1920`); before, only a size at the very end was seen and each file became an ad of its own. Ads that exist already stay as they are.
- `check` gives `lacks` for each file, and the change log says of each new ad: the sizes (4:5, 9:16) there is no file for.
- New ads let Meta fit the picture or video to each placement: crop and widen it, and for an ad that is made paused also widen it by AI (Meta asks that such an ad is looked at before it runs). Ads that open by themselves get no AI widening. Ads that exist already and catalog ads stay as they are.
- When the client's file lacks the 4:5 or the 9:16, the agent makes it with the image or video capability (SKILL.md, "The size that is not there"). An ad with such a file is always made paused, also when new ads open by themselves, and the change log says so; a file that runs already is not made into a second ad.

Host action: to have missing sizes made, install `cap-image` 0.5.0 and `cap-video` 0.5.0 (which needs ffmpeg) beside this pack. Without them everything else works and the client is asked for the missing size.

## [0.13.0] - 2026-12-14

- The console is now drawn by the library `ug-console` (capability `shared`, 0.1.0) from data this pack prepares: five views (what you must decide, products, creatives, countries and budget, log), one line of good, bad or too early on every product and creative, and six kinds of questions with the words to answer. The old page and its menu code are gone.
- The console is written once a day, by the morning `report`; the hourly round still records state and reports new problems but no longer writes a page. The daily report text is gone: the morning sends one short message with what must be decided, the console's link and what could not be read. When the numbers cannot be read the message says so and the old console stays.
- The Tuesday check is kept in the state and shown on the console, as a question to raise a month when it applies.
- New optional setting `console_url` (https): the console's address for the message. Without it the message says the console is updated and the address is not set.
- `exclude` and `include` also take a product's name as the console writes it; when two products share it the agent asks which. Shop sales are shown in the shop's currency.
- The requests to Meta are the same as in 0.12.1.

Host action: after the upgrade register the folder `console` (under the data folder) with the host's `pages` skill as `meta/week` if it is not yet, and put the address into the settings as `console_url` (see SKILL.md). Hold any task held by hand again after the upgrade.

## [0.12.1] - 2026-12-14

- Nothing the client sees changes: the same calls go to Meta in the same order. The code that talks to Meta now comes from the library `meta-api` 0.2.0.
- Built on engine 0.8.0: `doctor` warns when a task of this pack ran late by more than one interval, and says why. It can say so once the host's runner `agent-flow` is 0.8.0 too; with 0.7.1 everything else works as before.
- The pack names the host's runner (`agent-flow`) as what it needs, so the runner is not uninstalled while this pack is there.

Host action: before the upgrade, look whether a task is held by hand: an upgrade puts it back, and the runner may run it at once. Hold it again right after if it must stay held.

## [0.12.0] - 2026-12-14

- Every picture and video is checked against where Meta shows ads before an ad is made of it. One that is too small, too long or the wrong shape to run is not sent to Meta; the round says why. One that only misses some placements is advertised, and the change log names them.
- The hourly round now runs from 9:35 to 20:35 by the host's clock, no longer at night. Between 20:35 and 9:35 nothing is stopped or opened for stock or waste; Meta still holds the daily budget and the campaign's cap.
- `check FILE ...` answers the same for a file the client has just sent.
- New process 9 (taking in the client's pictures and videos): check, put into the Asset Library, let the hourly round make the ad. No ad is made by hand.
- An ad somebody made by hand is recognized: when an ad of a product's set, not made by the pack, already shows the same picture or video, no second ad is made of it, and the change log says so.
- The agent asks each client once whether new ads should turn on by themselves (they stay paused until the client says yes), and never turns on what a person paused.

Host action: none beyond the upgrade.

## [0.11.1] - 2026-12-14

- Far fewer calls to Meta. The hourly round and `round --dry` no longer read the console's past; 0.11.0 read all of it in every round until it had succeeded once.
- The morning report reads the near days anew and the older months only once, at most three of them a morning: up to 3 months on the first, then 6, 9 and 12. The ranges 「最近 90 天」 and 「最近 365 天」 are now 「近 3／6／9／12 个月」, by calendar month, and a button appears when its months are read.

Host action: none beyond the upgrade. The page keeps what it shows until the next morning report.

## [0.11.0] - 2026-12-14

- The console's first page goes by country and then by product: what the shop sold of it, what the ads spent and brought, what is left and what now, with those out, running out or spending for too little first. A product opens on its creatives with a preview picture each. The tiles of the other views are gone from it.
- Reads the shop's orders (`shop.orders/1`, which `cap-shopify` already writes every night) for that page only; no order and no person is kept, only sums by country and product.

Host action: none beyond the upgrade. After it, check that the first page shows the products of each country and that 「店里卖了」 has numbers; without them `cap-shopify`'s nightly `pull-shop` task is the thing to look at.

## [0.10.0] - 2026-12-14

- The client's console reaches back a year: two new ranges, the last 90 and 365 days, with a chart by week or month. A change against the time before is shown only when that time is all there.
- Creatives are those of every ad of the account, the client's own and archived ones too, with a small picture each. A new card shows the spend by campaign. Products are still only those of the ads this pack runs.
- Until the new numbers are read, the page stays as it was. The morning report gives this read 15 minutes at most and goes out all the same.

Host action: none beyond the upgrade. The first round after it reads the year again (a few minutes longer than usual); then check that the page shows the 365-day range and pictures.

## [0.9.0] - 2026-12-14

- Every Tuesday the morning report shows each country's last 14 days: spend against plan, orders, return, carts and checkouts, and the month so far.
- It offers to raise a country's month only when there are orders enough, the sales are well over the spend, the plan was really spent, and the amount has been unchanged for some time. The client's yes is the usual `budget` order; the pack changes nothing by itself and never offers a cut.

Host action: none beyond the upgrade. The check is part of Tuesday's report. No raise is offered in the first 14 days after the upgrade: since when each amount has held is only counted from then.

## [0.8.0] - 2026-12-14

- When a product is out of stock is the client's rule on any option of its variants (`rules.key_variants`, for example `{"Size": ["S"]}`); without one, a product is in stock when any variant is. A word the shop does not use changes nothing and is reported. `rules.size` still works.
- A variant the client named counts as gone at 0 units, also where the shop sells it on at 0.
- The two rules taken over from the old pack are gone: fewer than 10 units in all, and on sale. Products they kept out are advertised again.
- The catalog ads are brought up to date once a day, and at once on `openmax-meta sync`, `exclude` and `include`. The products' own ad sets are still stopped and reopened every hour.

Host action: run `openmax-meta round --dry` after the upgrade: it lists the ad sets that would open again (the two rules that are gone, agreed by the owner) or stop. No settings file needs changing.

## [0.7.0] - 2026-12-14

- Catalog ads (DPA): each country's campaign gets one catalog ad in an ad set of its own, `<CC> catalog`, when it has none. Paused until a person opens it, unless the client said new ads open by themselves. A catalog ad the account has already is left as it is.
- A new campaign is made for the shop's catalog (`catalog_id`), so that it can hold that ad.
- `include catalog CC` makes one again after a person deleted it.

Host action: run `openmax-meta round --dry` after the upgrade and look at what it would make. A country added later needs `catalog_id` in the settings when no product set is known: `openmax-meta setup --file FILE` with `{"catalog_id": "…"}`.

## [0.6.0] - 2026-12-13

- The client may say that new ads open by themselves: `autoopen on` / `off`. Only ads made afterwards; without it every new ad waits for a person, as before.
- An ad set somebody deleted in Ads Manager: the catalog ads stop showing that product, the report and the page say so, and `include HANDLE` brings it back (the next round makes it anew).
- Every morning the page is handed to the knowledge base pack (`kb.writes/1`), which keeps the latest at `campaigns/meta/meta-console.html`.
- The process diagrams show the campaign of a country and the ad set of a product.

Host action: install cap-kb, register the client's knowledge base as `main` and set `KB_ALLOW_WRITES=1`; register the console page and send the client the link if that was not done. Run `openmax-meta round --dry` after the upgrade.

## [0.5.1] - 2026-12-13

- A country is judged by the stock of the locations that send there, and by nothing else. Where the shop counts stock by country and nobody said what is sent to this one, its ad sets stay as they are, no ad is made, and the round reports it. Until now the stock of the whole shop stood in for it.
- The guide says to ask the client from which locations goods go to each country, and how to change it when they say so.

Host action: none when every country the client advertises in is in `SHOPIFY_SERVE` of cap-shopify. Otherwise ask the client and add it ("Where goods are sent from" in SKILL.md).

## [0.5.0] - 2026-12-13

- `stop_roas` in the settings: how many times the ad money the sales must bring back at the least. From it and from what an order brings in this account the pack works out by itself when an ad is stopped. In one day: it has spent what an order may cost, or half the country's day if that is less, and nothing was added to cart. Over the last 14 days, looked at once a day: it has spent three orders' worth, and one order more would still leave it below.
- With no purchase in the whole account for 7 days no ad is stopped for its return: the tracking is probably broken, and that is reported.
- `stop_loss` in a country is no longer needed next to `stop_roas`; where it is written it goes before, for the one day.

Host action: none, and nothing changes until `stop_roas` is set: `openmax-meta setup --file FILE` with `{"stop_roas": "…"}`, after asking the client. A country's `stop_loss` stays in force until `setup` is given `"stop_loss": null` for it.

## [0.4.0] - 2026-12-13

- Finished creatives come from the client's Asset Library, as the asset pack lists them (`handoff.batch/1`): what people made and what a role made alike. `library` in the settings turns it on. Only what the list calls ready for Meta is taken; with no clear list no new ad is made that round, and everything else goes on.
- One file is one ad of a product: filed under another name or in another folder, it is not made again.
- The protocol is v0.8.2: the pack lists the capabilities its flows name.

Host action: to use it, install the kb (0.4.0 or newer) and asset (0.5.0 or newer) packs, let asset hand over its list once, then run `setup --file` with `{"library": "<the same folder as ASSET_SHELF_DIR>"}`. Without it nothing changes.

## [0.3.0] - 2026-12-13

- The client's page is the whole console again, smaller: results of the account and by product, the month and this week's budget, where each product stands between shop and running ad, creatives that sell and products without any, what was done in the last seven days, and what the client has to decide. Same look and menu as before, with range and market to choose; no script in it.
- Names that come from the shop or from Meta can no longer be read as code by the page.

Host action: none. The page keeps its place and its link; the first round after the upgrade reads the last two months once.

## [0.2.0] - 2026-12-13

- `adopt --from FOLDER --file FILE` takes over the account that ads-launch runs: its campaigns, ad sets and ads are known by their numbers, none is made again, renamed or switched for it. It only reads. The two packs never run together: this one neither starts nor runs a round while ads-launch is on.
- `round --dry` lists what the next round would change, and changes nothing.
- A daily budget somebody sets in Ads Manager holds for that day, and the client is asked whether it stays: `keep CC` spreads the week and the month by it; with no yes the plan is back the next day. Until now it stayed to the month's end and nobody was asked.
- `rules` in the settings: no products on sale, only those with a given size, only those with enough pieces. `folders`: creative folders named otherwise than the product.
- The product set the catalog ads draw from follows what may be advertised (`catalog_set` in a country).

Host action: none for a client that runs 0.1.0. To take over from ads-launch: install, then follow "A client whose account ads-launch runs" in SKILL.md; leave ads-launch on until the client has said yes to the rehearsal.

## [0.1.0] - 2026-12-13

The pack's first version: one campaign per country, one ad set per product, one ad per creative, made paused.

- Every hour: the month's cap and the day's amount on each campaign, ads that spend with nobody adding to cart stopped, sold-out products paused and turned on again when they are back, missing ads made.
- Every Tuesday: what each day gets until next Monday, by what each weekday left over in the whole account's past weeks in that country, whoever made those ads; few weeks or few orders move the days less, and even days only where no whole week has run. A sale counts within one day of the click, everywhere: the ad sets, the stops, the reports. The week's days, what is spent and why are on one page for the client (`console/index.html` in the data folder), written anew every round.
- Every morning: a report to the client and the operator, and the results file for the makers of pictures and videos.
- The client's orders: stop, resume, budget, exclude, include, each read back from Meta.

Host action: install; set META_ACCESS_TOKEN; map the words `operator` and `client`; the Shopify pack must deliver its catalogue every hour. To give the client the page, register `console/index.html` with the host's pages component once. This pack never takes over an ad account another pack still writes to.
