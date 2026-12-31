# Changing ads that run

## When the client names ads to change

Only these can be changed: pause or turn on (`status=PAUSED` / `ACTIVE`), the website pixel (`pixel=N`), the landing link (`link=URL`), the link's parameters (`url_tags=TEXT`), and the size it lacks, once the client said yes to it, added to the ad that runs (`tall=true` for the 9:16; `feed=true` for the 4:5, on an ad of one 9:16), and its words (`texts=true`: those on the pages, so put them there first). One of these three at a time, with nothing else. A different picture or video goes through the creatives; money through `budget`.

1. Get the ad numbers (Ads Manager's ad ID). When it is not clear which ads they mean, ask.
2. `openmax-meta edit AD ... --set KEY=VALUE ... --dry`. It reads each ad and changes nothing. Tell the client, ad by ad, what it is now and what it becomes. Where `cannot` is set, that ad cannot be changed so: say why. Where `new_post` is true, the ad gets a new post: its likes and comments stay with the old one, and Meta looks at it again. An ad that runs a post of the page keeps that post when the link's parameters change (`new_post` is false); its link, words and sizes are the post's, so `cannot` is set for them. Where `adds_website_only` is true, a click on the ad goes to the website only from then on, as on every ad this program makes.
3. Wait for the client's yes. With no answer, change nothing. Pausing one ad the client named clearly is its own yes.
4. When the answer has `by_hand`, the shop is at `suggest` and the program changes nothing: send the client, ad by ad, what to click. Else run the same command without `--dry`. Each ad is kept as it was before anything is written. The first ad goes alone. The others follow only when it reads back right and Meta has nothing against it. After a new post, `waiting` says to run the same command again once Meta has passed the first ad; ads already done answer `same`.
5. Answer with what came back, ad by ad. `done` and `same` mean it is so on Meta. `restored` means it read back wrong and was put back. `stuck` means a person has to look at it in Ads Manager. `left` lists the ads not tried yet: say so.

The answer has a number (`no`): within seven days the client can take the change back by it ("Taking a change back" in `guide/approve.md`).

An ad the client paused this way stays paused: no round turns it on again, also when its product is back in stock. The hourly round never changes an ad's link, pixel or post back.
