# Pictures and videos

When the client sends a picture or video:

1. Make sure which product and colour it is; ask when it is not clear. Words for the ad in the same message go on the product's page first (`guide/texts.md`). When they say to use their own file, use it, not a picture from the shop.
2. Agree its sizes with the client ("The sizes, agreed first"). For a file with `blocked`, tell the client what it has and what is needed (the text says both) and ask for a better file: it goes no further. Say pixels, shape and length apart, never just "not good enough". A file that can run but is small (an upright full-screen one under 1080×1920): say how many pixels it has, and ask for the original, sent as a file, since a video sent in the chat is squeezed. Do not wait for it. With no original, leave out the placements it does not fit and say why; never enlarge it or cut a longer video short. The original comes under a new name: under the old one it is taken for the same creative and nothing happens.
3. Put it into the client's Asset Library as `products/<handle>/finished/image/<a name>/` (or `video`), the two sizes of one picture under one name.
4. Tell the client that the next hourly round makes the ad, paused until a person turns it on unless they chose otherwise. Whoever turns it on looks at the previews in Ads Manager first. When it cannot wait, run `openmax-meta round --json`.

#### The sizes, agreed first

No ad is made of a creative unless its 4:5 and its 9:16 are each there: a file the client made in that size, or a verdict in a delivery note saying it was made (and how) or why it is not. The client settles this before any ad is made, not after.

**The size sheet.** `openmax-meta check FILE|FOLDER ... --json` takes files and whole folders; two sizes of one creative are one row. It reads only. Of each row:

- `places`: per group of placements `how` the file shows there: `whole`, `bars` (whole, with bars beside or above it), `cut` (Meta cuts it) or `off` (it is not shown there). `missing` names single placements Meta will not show it in, and why; the ad is still made.
- `lacks`: the sizes that still need an answer. `gains`: where each of them would show it better or at all. `can_make`: whether the file is big enough to make a missing size from; the capability may still say no. `decided`: what a delivery note already says.
- `ads`: the ads of this pack that show it already. A size made for it goes onto those ads ("A size for an ad that runs" below); no second ad is made.
- `blocked`: it cannot be an ad; ask for a better file. `read: false`: the file's size could not be read here; look at it yourself.

Give the client this as a short list in their words: what each piece can show in now, what it lacks, what the missing size would add. Many pieces with the same answer are one line. Then ask about the missing ones, once for all of them where they are alike:

- **We make it** (only where `can_make` is true): the three runs below. They look at the result before it is used.
- **They make it themselves**: wait for the file, and put it beside the first under the same name. Until then there is no ad of that piece.
- **Not wanted**: the three runs below, with `--without 4x5` or `--without 9x16` in runs 2 and 3. A piece with only a 9:16 then shows in Stories and Reels only: say so.

When they say to make what is missing from now on without asking, keep it: `openmax-meta setup --file FILE` with `{"make_sizes": true}` (only on their clear word; `false` takes it back). `check` gives it back as `make_sizes`: when it is true, go straight to making. They still look at every result.

**Making one.** With the capabilities `cap-image-edit` (pictures, `openmax-image-edit`) and `cap-video` (videos, `openmax-video`) on this host; without them ask the client for the missing size. Both give a delivery note by the same command, in three runs; their own SKILL says how to mark and what to look at. Keep the client's file in `products/<handle>/raw/` in the library, where it makes no ad of its own. DIR is `products/<handle>/ads/` in the library, the same every time, so a later delivery knows which one it replaces.

1. **Marks.** `export shelf.delivery/1 --fit FILE --product HANDLE --out DIR --json`. Open every picture in `views` and write down, shot by shot, what no cut may touch.
2. **Draft and look.** The same with `--marks MARKS.json`. Open every file in `check`. Something unmarked or cut: correct the marks and run again. Marked right and still not good: give that size up with `--refuse` in the next run.
3. **The client says yes, then accept.** Show the client the original beside the result and send the files themselves. Only when they clearly say it is good, run the same with `--accept FINGERPRINT --approved-by WHO`, WHO being who said it. Your own look is not their yes, and no answer is not a yes: never fill it in yourself. What they say is cut goes into the marks, and run 2 is done again; a size they do not want after all gets `--refuse`. When no size was made (both `whole` or `none`) there is nothing to say yes to, unless `--frame` or `--ground` was used. This run writes `DIR/FIT-…/` with the size files and the delivery note. Move and rename nothing in it, and never write a note by hand.

For pictures only, `openmax-image-edit` also takes `--frame` (the only part of the picture that may be used) and `--ground` (a plain colour behind the person or product).

Then tell the client which sizes were not made and why (for one too small, what original would do). An ad with a made size the client said yes to opens as new ads do for this client; with no yes in the note it stays paused until a person has looked at it, and so does one that replaces another. Where a size is not made, Meta may not crop or widen the file either. A file that runs as an ad already gets no second ad this way.

**A size for an ad that runs.** Where `check` gives `ads` for a file and `9x16` or `4x5` in `lacks`, start with the few that spend most, never all at once.

1. Make the size with the three runs above. When you ask for the client's yes (run 3), say in the same message which ads it goes on, and what that costs: the likes and comments people see start again from nothing, Meta reviews the ad again, and the ad set may go back to learning. The numbers in Ads Manager stay. For a 4:5, say also that the ad, so far in Stories and Reels only, then runs in the feeds as well. Promise no better results. Their yes covers both the picture and putting it on those ads.
2. `openmax-meta edit AD ... --set tall=true --dry` for a 9:16, `--set feed=true --dry` for a 4:5; one of them at a time. `to.tall` or `to.feed` is the file each ad gets. It must be the one they saw. `drops_descriptions` above 0: beside two sizes Meta takes one description only, so the ad loses that many; tell the client before you go on.
3. The same without `--dry`, as in `guide/edit.md`, step 4: one ad first; run it again when Meta has passed that one. A video Meta is still working on answers `untouched`; run it again after a few minutes.

`no_size` means nothing was changed: that ad has no such size the client said yes to, or the file is not that size, or `feed` was asked of an ad that is not one 9:16; the text says which. `cannot` (or `why` with `untouched`) for a size: `other_file`, the ad no longer shows the file the size was made of, somebody changed it, so ask which picture is right; `sized`, it has two sizes already; `one_file`, it is not made of one picture or video; `kind`, a picture for a video or the other way round. Such an ad stays as it is: take it out of the list and go on with the others. An ad a person paused gets the size and stays paused.

**New files from the client.** Unless they say it replaces something, it is one more ad and the old ones go on. Unless they name a country, it is for every country in the settings that sells the product.

**The client turns down a made size, or a creative is to be swapped for another.** Run the three again (with `--without` for the size they do not want; where that is all, use their original file). The new note says which creative it `replaces`. When that one is an ad, or its made size is on one, the next round makes a new ad beside it, paused; when it never was on any ad, the ad of the client's own file goes on and no new one is made. The old ad is not touched: when the client has looked at the new one, do both on their word as one thing: `openmax-meta edit NEW --set status=ACTIVE`, and only when that answered `done` and Meta shows the new ad running, `openmax-meta edit OLD --set status=PAUSED`. When the new one does not run, the old one goes on.

**Never make an ad by hand**, neither in Ads Manager nor with Meta's API, also when it is urgent: the pack does not know that ad and makes a second one of the same picture.

Finished ones come from the client's Asset Library, whoever made them: people put theirs in `products/<handle>/finished/image/<a name>/` (or `video`), with no note needed when the 4:5 and the 9:16 are both there (else first "The sizes, agreed first"); it takes up to two hours until the ad is there, paused. What is not ready is said in the round's problems; the reason is in `openmax-asset show files`.

Put nothing new into the creatives folder on this host: it holds what an earlier pack left, which is still read. Two sizes of one picture have the same name but for the size, `4x5` or `9x16`, set off by `_`, `-` or a space (`a_4x5.jpg` and `a_9x16.jpg`; `a_feed_4x5_1080x1350.jpg` and `a_story_9x16_1080x1920.jpg` too).

## New pictures on order

Off until the client turns it on; never turn it on for them. While it is off, the client puts their own pictures into the Asset Library and they are advertised as before. When they ask for new pictures while it is off, say it can be turned on.

- `openmax-meta creative on`, or `creative on AMOUNT CURRENCY` with the most a month the client names for AI-drawn scenes (never name an amount for them). It needs the picture-making role on this host and `library` in the settings; say what is missing. Tell the client what `note` says.
- `openmax-meta creative order HANDLE COUNT YYYY-MM-DD [COUNTRY] [--note "..."]`: only when the client asks. Which product, how many and by which day are the client's words: ask for what is missing, and order nothing without all three. A country and a note only when the client said them; whom the pictures speak to goes into the note.
- `openmax-meta creative status` lists the orders; `creative cancel ID` takes one back; `creative off` takes back everything not made yet.
- Ads of ordered pictures are made paused, also with `autoopen on`. The morning message says what came and what did not.
- Pictures only: videos cannot be ordered here yet. The client's own videos are advertised as before.
- A picture whose scene was drawn by AI is not advertised yet; the round says so.
