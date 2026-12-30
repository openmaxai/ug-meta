# 合约索引（生成，勿改）

由 `python3 tools/contract_check.py --write-index` 从 `contracts/*.schema.json` 的 `x-producer` / `x-consumers` 和 `contracts/packs.yaml` 生成；
`contract_check.py` 的 R6 守它和源一致。规则见协议第 12 节；状态和写法见 [README.md](README.md)。

名字后面带 `:planned` 的一方：今天没有用它。不带的：能力仓和已建的岗位仓是有岗位流程步骤用到它（直接或经能力动词）；还没建的岗位沿用旧仓树上读写它的记录，画流程时再核。

## 全部合约

已退役的不在这张表里，单列在下一节「已退役」。

| 合约 | 状态 | 格式 | 交出方 | 收入方 |
| --- | --- | --- | --- | --- |
| [`adcopy.check/1`](adcopy.check-1.schema.json) | draft | json | `geo` | `adcopy` |
| [`adcopy.findings/1`](adcopy.findings-1.schema.json) | draft | json | `adcopy` | `creative-strategist`, `geo`, `metaleads` |
| [`adcopy.proposals/1`](adcopy.proposals-1.schema.json) | draft | json | `adcopy` | `amazon-execute:planned`, `asset:planned`, `google:planned`, `meta`, `qianchuan:planned`, `tencent:planned` |
| [`adcopy.request/1`](adcopy.request-1.schema.json) | draft | json | `amazon-execute:planned`, `google:planned`, `image-creative:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned`, `video-creative:planned` | `adcopy` |
| [`adcopy.review/1`](adcopy.review-1.schema.json) | draft | json | `meta:planned` | `adcopy:planned`, `video-creative` |
| [`adcut.delivery/1`](adcut.delivery-1.schema.json) | draft | json | `video` | `meta:planned` |
| [`ads.capabilities/1`](ads.capabilities-1.schema.json) | draft | json | `amazon-execute:planned`, `google:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` | `shared:planned` |
| [`ads.changes/1`](ads.changes-1.schema.json) | draft | json | `amazon-execute:planned`, `google:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` | `measurement:planned`, `shared:planned` |
| [`ads.creatives/1`](ads.creatives-1.schema.json) | in-use | tsv | `video` | `meta:planned`, `qianchuan`, `tencent` |
| [`ads.demand/1`](ads.demand-1.schema.json) | agreed | json | `amazon-execute:planned`, `google:planned`, `meta:planned`, `metaleads:planned`, `qianchuan`, `tencent` | `asset`, `creative-strategist`, `image`, `image-creative`, `video-creative` |
| [`ads.library/1`](ads.library-1.schema.json) | draft | json | `ad-lib-meta` | `adcopy:planned`, `competitive-analyst:planned`, `competitor-research:planned`, `creative-strategist`, `image-recipes:planned`, `image:planned`, `meta:planned`, `video-recipes:planned`, `video:planned` |
| [`ads.results/2`](ads.results-2.schema.json) | agreed | tsv | `amazon-execute:planned`, `google:planned`, `meta`, `metaleads`, `qianchuan`, `tencent` | `adcopy`, `creative-strategist`, `image`, `image-creative:planned`, `measurement:planned`, `partnerships:planned`, `shared:planned`, `video`, `video-creative` |
| [`ads.spend/1`](ads.spend-1.schema.json) | draft | json | `amazon-execute:planned`, `google:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` | `amazon-execute:planned`, `google:planned`, `measurement:planned`, `meta:planned`, `qianchuan:planned`, `shared:planned`, `tencent:planned` |
| [`ads.status/1`](ads.status-1.schema.json) | draft | json | `amazon-execute:planned`, `google:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` | `shared:planned` |
| [`ads.style_signals/1`](ads.style_signals-1.schema.json) | draft | json | `meta:planned` | `shopify:planned` |
| [`ai.answers/1`](ai.answers-1.schema.json) | draft | json | `ai-answers` | `geo:planned` |
| [`amazon.ads/1`](amazon.ads-1.schema.json) | draft | json | `amazon-api` | `amazon-consult`, `amazon-execute` |
| [`amazon.advice/1`](amazon.advice-1.schema.json) | draft | json | `amazon-consult:planned` | `amazon-execute` |
| [`amazon.changes/1`](amazon.changes-1.schema.json) | draft | json | `amazon-execute` | `amazon-ads-write` |
| [`amazon.fees/1`](amazon.fees-1.schema.json) | draft | json | `amazon-store` | `amazon-consult` |
| [`amazon.search_terms/1`](amazon.search_terms-1.schema.json) | draft | json | `amazon-store` | `amazon-consult` |
| [`beats/1`](beats-1.schema.json) | draft | json | `creative-strategist`, `video-creative` | `video`, `video-recipes:planned` |
| [`brand.dealers/1`](brand.dealers-1.schema.json) | draft | json | `company-research` | `competitive-analyst:planned`, `inbound:planned`, `outbound:planned` |
| [`brochure.delivery/1`](brochure.delivery-1.schema.json) | draft | json | `catalog` | `outbound:planned` |
| [`brochure.order/1`](brochure.order-1.schema.json) | draft | json | `catalog` | `brochure` |
| [`brochure.result/1`](brochure.result-1.schema.json) | draft | json | `brochure` | `catalog` |
| [`catalog/1`](catalog-1.schema.json) | agreed | json | `amazon-store`, `shopee-store:planned`, `shopify` | `amazon-consult`, `asset:planned`, `google:planned`, `image:planned`, `measurement:planned`, `meta`, `product-selection:planned`, `qianchuan:planned`, `seo:planned`, `support`, `tencent:planned`, `video:planned` |
| [`channels/1`](channels-1.schema.json) | agreed | json | `amazon-execute:planned`, `google:planned`, `meta`, `qianchuan:planned`, `tencent:planned` | `adcopy`, `asset`, `image`, `image-recipes:planned`, `video` |
| [`client.facts/1`](client.facts-1.schema.json) | draft | json | `amazon-consult:planned`, `amazon-execute:planned`, `catalog`, `competitive-analyst:planned`, `creative-strategist:planned`, `douyin-video:planned`, `geo`, `google:planned`, `image-creative:planned`, `inbound:planned`, `kb`, `meta:planned`, `metaleads:planned`, `outbound:planned`, `partnerships:planned`, `product-selection:planned`, `qianchuan:planned`, `rednote:planned`, `seo`, `shorts-video:planned`, `support:planned`, `tencent-video:planned`, `tencent:planned`, `tiktok-video:planned`, `tiktok:planned`, `userinsight:planned`, `video-creative`, `website:planned` | `amazon-consult:planned`, `amazon-execute`, `asset:planned`, `competitive-analyst:planned`, `kb`, `measurement:planned`, `seo:planned`, `shopify:planned`, `video-creative` |
| [`company.lookup/1`](company.lookup-1.schema.json) | draft | json | `inbound`, `outbound` | `company-research` |
| [`company.profile/1`](company.profile-1.schema.json) | draft | json | `company-research`, `inbound:planned`, `leads:planned` | `inbound`, `leads:planned`, `outbound` |
| [`competitor.asins/1`](competitor.asins-1.schema.json) | draft | json | `amazon-market`, `competitor-research` | `amazon-consult` |
| [`competitors.list/1`](competitors.list-1.schema.json) | agreed | json | `competitor-research` | `ad-lib-meta:planned`, `creative-strategist`, `geo:planned`, `outbound:planned`, `seo` |
| [`console.page/1`](console.page-1.schema.json) | draft | json | `inbound:planned`, `meta:planned`, `metaleads:planned`, `product-selection:planned` | `kb:planned`, `shared:planned` |
| [`creative.breakdown/1`](creative.breakdown-1.schema.json) | draft | json | `video-recipes` | `creative-strategist` |
| [`creative.brief/1`](creative.brief-1.schema.json) | draft | json | `creative-strategist` | `image-creative:planned`, `image-edit:planned`, `metaleads:planned`, `video-creative` |
| [`creative.learnings/1`](creative.learnings-1.schema.json) | draft | json | `amazon-execute:planned`, `google:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` | `image`, `video`, `video-creative` |
| [`creative.order/1`](creative.order-1.schema.json) | draft | json | `image-creative:planned`, `video-creative` | `image:planned`, `video` |
| [`creative.score/1`](creative.score-1.schema.json) | draft | json | `measurement:planned` |  |
| [`customer.value/1`](customer.value-1.schema.json) | draft | json | `measurement` | `meta:planned` |
| [`form.sends/1`](form.sends-1.schema.json) | draft | json | `outbound:planned` | `web-form:planned` |
| [`handoff.batch/1`](handoff.batch-1.schema.json) | agreed | json | `asset`, `meta:planned` | `adcopy`, `amazon-execute:planned`, `creative-strategist`, `google:planned`, `meta:planned`, `metaleads:planned`, `qianchuan:planned`, `tencent:planned` |
| [`handoff.coverage/1`](handoff.coverage-1.schema.json) | agreed | json | `asset` | `catalog`, `meta:planned`, `outbound:planned`, `seo`, `website:planned` |
| [`handoff.crops/1`](handoff.crops-1.schema.json) | draft | json | `asset:planned` | `image:planned` |
| [`handoff.ideas/1`](handoff.ideas-1.schema.json) | draft | json | `asset:planned` | `image:planned` |
| [`handoff.inputs/1`](handoff.inputs-1.schema.json) | draft | json | `asset` | `adcopy:planned`, `image-creative:planned`, `image:planned`, `meta:planned`, `video-creative:planned`, `video:planned` |
| [`handoff.needs/1`](handoff.needs-1.schema.json) | agreed | json | `catalog`, `geo:planned`, `kb:planned`, `seo`, `video-creative:planned`, `video:planned` | `asset` |
| [`handoff.originals/1`](handoff.originals-1.schema.json) | agreed | json | `asset` | `amazon-execute:planned`, `catalog`, `google:planned`, `image-creative:planned`, `image:planned`, `meta:planned`, `qianchuan:planned`, `shopify:planned`, `tencent:planned`, `video-creative:planned`, `video:planned` |
| [`handoff.scenes/1`](handoff.scenes-1.schema.json) | draft | json | `asset:planned` | `asset:planned`, `image:planned` |
| [`image.edit_order/1`](image.edit_order-1.schema.json) | draft | json | `catalog`, `image-creative:planned`, `video-creative` | `image`, `image-edit` |
| [`image.edit_result/1`](image.edit_result-1.schema.json) | draft | json | `image`, `image-edit` | `catalog`, `video-creative`, `video:planned` |
| [`image.recipe/1`](image.recipe-1.schema.json) | draft | json | `image`, `image-recipes` | `adcopy:planned`, `creative-strategist`, `image-creative:planned`, `meta:planned` |
| [`inquiries/1`](inquiries-1.schema.json) | draft | json | `metaleads`, `website` | `inbound`, `leads` |
| [`inquiry.event/1`](inquiry.event-1.schema.json) | draft | json | `website-astro` | `seo`, `website` |
| [`kb.changes/1`](kb.changes-1.schema.json) | draft | json | `kb:planned` | `meta:planned`, `seo`, `video-creative` |
| [`kb.receipts/1`](kb.receipts-1.schema.json) | draft | json | `kb:planned` | `adcopy:planned`, `image-creative:planned`, `meta:planned`, `video-creative` |
| [`kb.writes/1`](kb.writes-1.schema.json) | draft | json | `adcopy:planned`, `image-creative:planned`, `meta:planned`, `metaleads:planned`, `product-selection:planned`, `seo`, `video-creative` | `kb` |
| [`lead.feedback/1`](lead.feedback-1.schema.json) | draft | json | `inbound:planned`, `leads:planned` | `inbound:planned`, `leads:planned` |
| [`lead.progress/1`](lead.progress-1.schema.json) | draft | json | `inbound:planned`, `leads:planned` | `inbound:planned`, `leads:planned` |
| [`lead.stages/1`](lead.stages-1.schema.json) | draft | json | `leads` | `metaleads` |
| [`lead.verdict/1`](lead.verdict-1.schema.json) | draft | json | `inbound`, `leads` | `inbound`, `leads` |
| [`lifecycle.orders/1`](lifecycle.orders-1.schema.json) | draft | json | `measurement:planned` | `meta:planned` |
| [`lifecycle.sends/1`](lifecycle.sends-1.schema.json) | draft | json | `measurement:planned` | `meta:planned` |
| [`mail.replies/1`](mail.replies-1.schema.json) | draft | json | `mail:planned` | `inbound:planned`, `outbound:planned` |
| [`mail.sends/1`](mail.sends-1.schema.json) | draft | json | `inbound:planned`, `outbound:planned` | `mail:planned` |
| [`market.items/1`](market.items-1.schema.json) | draft | json | `shopee-market:planned`, `tiktok-shop-market:planned` | `product-selection:planned` |
| [`market.reviews/1`](market.reviews-1.schema.json) | draft | json | `shopee-market:planned`, `tiktok-shop-market:planned` | `product-selection:planned` |
| [`market.words/1`](market.words-1.schema.json) | draft | json | `shopee-market:planned` | `product-selection:planned` |
| [`markets.map/1`](markets.map-1.schema.json) | draft | json | `meta:planned`, `shopify:planned` | `shared:planned` |
| [`markets/1`](markets-1.schema.json) | draft | json | `meta:planned` | `google:planned`, `meta:planned`, `shopify:planned` |
| [`media.order_action/1`](media.order_action-1.schema.json) | draft | json | `geo:planned` | `media-placement:planned` |
| [`media.orders/1`](media.orders-1.schema.json) | draft | json | `media-placement:planned` | `geo:planned` |
| [`media.placement/1`](media.placement-1.schema.json) | draft | json | `geo:planned` | `media-placement:planned` |
| [`media.rates/1`](media.rates-1.schema.json) | draft | json | `media-placement:planned` | `geo:planned` |
| [`motion.cards/1`](motion.cards-1.schema.json) | draft | json | `video:planned` | `video-creative:planned` |
| [`offering/1`](offering-1.schema.json) | agreed | json | `kb` | `asset`, `catalog`, `competitive-analyst`, `competitor-research:planned`, `creative-strategist`, `geo`, `outbound:planned`, `seo`, `shopify:planned`, `website` |
| [`offers/1`](offers-1.schema.json) | draft | json | `shopify:planned` | `adcopy:planned` |
| [`onboard.reads/1`](onboard.reads-1.schema.json) | draft | json | `shopify` | `meta:planned`, `shared:planned` |
| [`overlay.elements/1`](overlay.elements-1.schema.json) | draft | json | `video-overlay` | `video-creative` |
| [`overlay.order/1`](overlay.order-1.schema.json) | draft | json | `video-creative` | `video-overlay` |
| [`overlay.result/1`](overlay.result-1.schema.json) | draft | json | `video-overlay` | `video-creative` |
| [`posts.library/1`](posts.library-1.schema.json) | draft | json | `competitor-research:planned`, `social-lib-instagram` | `competitive-analyst:planned`, `creative-strategist`, `image-recipes:planned`, `video-recipes:planned` |
| [`promo.calendar/1`](promo.calendar-1.schema.json) | draft | json | `shopify` | `adcopy:planned`, `google:planned`, `image:planned`, `meta:planned`, `video:planned` |
| [`prospect.list/1`](prospect.list-1.schema.json) | draft | json | `company-research:planned` | `outbound:planned` |
| [`prospect.request/1`](prospect.request-1.schema.json) | draft | json | `outbound:planned` | `company-research:planned` |
| [`questions.set/1`](questions.set-1.schema.json) | draft | json | `geo:planned` | `ai-answers`, `seo:planned` |
| [`recipe.library/1`](recipe.library-1.schema.json) | draft | json | `creative-strategist` | `video-creative` |
| [`recipe.slots/1`](recipe.slots-1.schema.json) | draft | json | `video:planned` | `video-creative:planned` |
| [`recipe/1`](recipe-1.schema.json) | draft | json | `video:planned` | `adcopy:planned`, `meta:planned`, `video-creative:planned`, `video:planned` |
| [`recipe/2`](recipe-2.schema.json) | draft | json | `video`, `video-recipes` | `creative-strategist`, `meta:planned`, `video-creative` |
| [`reference.handoff/1`](reference.handoff-1.schema.json) | draft | json | `competitor-research:planned` | `asset:planned` |
| [`remake.brief/1`](remake.brief-1.schema.json) | agreed | json | `video` | `meta:planned`, `video-creative` |
| [`scoring.choices/1`](scoring.choices-1.schema.json) | draft | json | `inbound:planned`, `leads:planned` | `inbound:planned`, `leads:planned` |
| [`scoring.rules/1`](scoring.rules-1.schema.json) | draft | json | `inbound` | `leads` |
| [`search.ranked/1`](search.ranked-1.schema.json) | draft | json | `competitor-research`, `search-market:planned` | `competitive-analyst:planned`, `seo` |
| [`selection.picks/1`](selection.picks-1.schema.json) | draft | json | `product-selection:planned` |  |
| [`shelf.delivery/1`](shelf.delivery-1.schema.json) | agreed | json | `image`, `image-creative`, `image-edit`, `video`, `video-creative` | `amazon-execute:planned`, `asset`, `creative-strategist`, `google:planned`, `image-creative:planned`, `meta`, `metaleads:planned`, `qianchuan:planned`, `tencent:planned`, `video-creative` |
| [`shop.cohorts/1`](shop.cohorts-1.schema.json) | agreed | json | `shopify` | `measurement` |
| [`shop.connection/1`](shop.connection-1.schema.json) | draft | json | `shopify` | `meta:planned` |
| [`shop.costs/1`](shop.costs-1.schema.json) | draft | json | `shopify:planned` | `measurement:planned`, `meta:planned` |
| [`shop.fees/1`](shop.fees-1.schema.json) | draft | json | `shopee-store:planned` | `product-selection:planned` |
| [`shop.funnel/1`](shop.funnel-1.schema.json) | draft | json | `shopify` | `meta:planned` |
| [`shop.item_metrics/1`](shop.item_metrics-1.schema.json) | draft | json | `shopee-store:planned` | `product-selection:planned` |
| [`shop.orders/1`](shop.orders-1.schema.json) | draft | json | `amazon-store`, `shopify` | `amazon-consult`, `google:planned`, `measurement:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned`, `website:planned` |
| [`site.changes/1`](site.changes-1.schema.json) | draft | json | `website` | `website-astro` |
| [`site.content/1`](site.content-1.schema.json) | draft | json | `website-shopify:planned` | `seo:planned`, `website:planned` |
| [`site.edits/1`](site.edits-1.schema.json) | draft | json | `seo:planned`, `website:planned` | `website-shopify:planned`, `website:planned` |
| [`site.index_status/1`](site.index_status-1.schema.json) | draft | json | `seo` | `geo` |
| [`site.page_result/1`](site.page_result-1.schema.json) | draft | json | `website` | `geo:planned`, `seo` |
| [`site.page_task/1`](site.page_task-1.schema.json) | draft | json | `geo`, `seo` | `website` |
| [`site.pages/1`](site.pages-1.schema.json) | draft | json | `website-astro` | `website` |
| [`site.status/1`](site.status-1.schema.json) | draft | json | `website` | `geo:planned`, `seo` |
| [`social.accounts/1`](social.accounts-1.schema.json) | draft | json | `competitor-research` | `competitive-analyst:planned`, `meta:planned` |
| [`social.comment_digest/1`](social.comment_digest-1.schema.json) | draft | json | `competitor-research:planned` | `meta:planned`, `video:planned` |
| [`social.post_comments/1`](social.post_comments-1.schema.json) | draft | json | `social-comments` | `meta:planned`, `support:planned`, `video:planned` |
| [`source.files/1`](source.files-1.schema.json) | draft | json | `catalog:planned` | `asset:planned`, `kb:planned` |
| [`source.reads/1`](source.reads-1.schema.json) | draft | json | `kb` | `catalog`, `geo:planned`, `seo:planned` |
| [`spend.grant/1`](spend.grant-1.schema.json) | draft | json | `competitive-analyst:planned`, `meta:planned`, `metaleads:planned`, `seo`, `video-creative` | `competitor-research`, `image`, `image-creative:planned`, `search-market:planned`, `video`, `video-creative`, `voice:planned` |
| [`spend.quote/1`](spend.quote-1.schema.json) | draft | json | `image`, `video`, `voice:planned` | `image-creative:planned`, `video-creative` |
| [`stock.verdict/1`](stock.verdict-1.schema.json) | draft | json | `amazon-store:planned`, `shopify` | `google:planned`, `meta:planned` |
| [`supply.offers/1`](supply.offers-1.schema.json) | draft | json | `sourcing-1688:planned` | `product-selection:planned` |
| [`trade.imports/1`](trade.imports-1.schema.json) | draft | json | `company-research:planned` | `outbound:planned` |
| [`truth/1`](truth-1.schema.json) | draft | json | `measurement:planned` | `amazon-execute:planned`, `google:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` |
| [`unit.economics/1`](unit.economics-1.schema.json) | draft | json | `measurement:planned` | `product-selection:planned` |
| [`unit.inputs/1`](unit.inputs-1.schema.json) | draft | json | `product-selection:planned` | `measurement:planned` |
| [`video.reuse_order/1`](video.reuse_order-1.schema.json) | draft | json | `video-creative` | `video` |
| [`video.reuse_result/1`](video.reuse_result-1.schema.json) | draft | json | `video` | `video-creative` |
| [`voice.catalog/1`](voice.catalog-1.schema.json) | draft | json | `voice:planned` | `video-creative`, `video:planned` |
| [`voice.clone_order/1`](voice.clone_order-1.schema.json) | draft | json | `video-creative` | `voice` |
| [`voice.clone_result/1`](voice.clone_result-1.schema.json) | draft | json | `voice:planned` | `video-creative` |
| [`voice.order/1`](voice.order-1.schema.json) | draft | json | `video-creative` | `voice` |
| [`voice.result/1`](voice.result-1.schema.json) | draft | json | `voice:planned` | `video-creative`, `video:planned` |
| [`vrec.dissect/1`](vrec.dissect-1.schema.json) | agreed | json | `video` | `meta:planned`, `video-creative` |
| [`vrec.elements/1`](vrec.elements-1.schema.json) | agreed | json | `video` | `meta:planned`, `video-creative` |
| [`vrec.sentences/1`](vrec.sentences-1.schema.json) | draft | json | `video:planned` | `video-creative:planned` |

## 已退役

没有任何包读写；schema 留作记录，名字不再用，哪个提交停的见它的 `$comment`。不许出现在任何包的 `provides` / `accepts` 里（P4）。

- [`account.evidence/1`](account.evidence-1.schema.json)
- [`audience.lenses/1`](audience.lenses-1.schema.json)
- [`gpu.lease/1`](gpu.lease-1.schema.json)
- [`gpu.order/1`](gpu.order-1.schema.json)
- [`handoff.orders/1`](handoff.orders-1.schema.json)
- [`messages/1`](messages-1.schema.json)
- [`scene.brief/1`](scene.brief-1.schema.json)
- [`whiteboard.recipe/1`](whiteboard.recipe-1.schema.json)

## 按岗位：从哪个能力收什么、交给哪个能力什么

只列岗位 ↔ 能力的边（D7）；岗位 ↔ 岗位、能力 ↔ 能力的边见上表。

### amazon-consult（Amazon 投放顾问（只读）。看广告和店铺数据、找竞品，给客户建议和周总结，由客户自己改；和 amazon-execute 成对，写入归它）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| amazon-api | `amazon.ads/1` | — |
| amazon-market | `competitor.asins/1` | — |
| amazon-store | `amazon.fees/1`、`amazon.search_terms/1`、`catalog/1`、`shop.orders/1` | — |
| asset | — | `client.facts/1`（planned） |
| competitor-research | `competitor.asins/1` | — |
| kb | `client.facts/1`（planned） | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopee-store | `catalog/1`（planned） | — |
| shopify | `catalog/1`、`shop.orders/1` | `client.facts/1`（planned） |

### amazon-execute（Amazon 投放执行（2026-12-24 前叫 amazon，不留别名）。照 amazon-consult 的建议改广告：客户同意自动的自动改，其余等客户点编号）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| adcopy | `adcopy.proposals/1`（planned） | `adcopy.request/1`（planned）、`ads.results/2`（planned）、`channels/1`（planned） |
| amazon-ads-write | — | `amazon.changes/1` |
| amazon-api | `amazon.ads/1` | — |
| asset | `handoff.batch/1`（planned）、`handoff.originals/1`（planned） | `ads.demand/1`（planned）、`channels/1`（planned）、`client.facts/1`（planned） |
| image | `shelf.delivery/1`（planned） | `ads.demand/1`（planned）、`ads.results/2`（planned）、`channels/1`（planned）、`creative.learnings/1`（planned） |
| image-edit | `shelf.delivery/1`（planned） | — |
| image-recipes | — | `channels/1`（planned） |
| kb | `client.facts/1` | `client.facts/1`（planned） |
| measurement | `truth/1`（planned） | `ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`client.facts/1`（planned） |
| shared | — | `ads.capabilities/1`（planned）、`ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`ads.status/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| video | `shelf.delivery/1`（planned） | `ads.results/2`（planned）、`channels/1`（planned）、`creative.learnings/1`（planned） |

### catalog（产品目录专员（销售用：找客户、收素材和产品事实、制作、交付））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | `handoff.coverage/1`、`handoff.originals/1` | `client.facts/1`（planned）、`handoff.needs/1`、`source.files/1`（planned） |
| brochure | `brochure.result/1` | `brochure.order/1` |
| image | `image.edit_result/1` | `image.edit_order/1` |
| image-edit | `image.edit_result/1` | `image.edit_order/1` |
| kb | `offering/1`、`source.reads/1` | `client.facts/1`、`source.files/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### competitive-analyst（竞品调研专员（短名、仓名、安装名用职位名，v0.9.11 前叫 competitor，从没发过版，不留别名；找竞争对手、看他们在投的广告、交出对手名单；挑创意归创意策略）。由它调用 competitor-research，计划从 ad-lib-meta 收 Meta 广告；人每周存，先不做定时抓取）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| ad-lib-meta | `ads.library/1`（planned） | — |
| asset | — | `client.facts/1`（planned） |
| company-research | `brand.dealers/1`（planned） | — |
| competitor-research | `posts.library/1`（planned）、`search.ranked/1`（planned）、`social.accounts/1`（planned） | `spend.grant/1`（planned） |
| image | — | `spend.grant/1`（planned） |
| kb | `client.facts/1`（planned）、`offering/1` | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| search-market | `search.ranked/1`（planned） | `spend.grant/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| social-lib-instagram | `posts.library/1`（planned） | — |
| video | — | `spend.grant/1`（planned） |
| voice | — | `spend.grant/1`（planned） |

### creative-strategist（创意策略专员（看对手在投什么、拆打法、写简报给 image-creative 和 video-creative、复盘））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| ad-lib-meta | `ads.library/1` | — |
| adcopy | `adcopy.findings/1` | — |
| asset | `handoff.batch/1` | `client.facts/1`（planned） |
| competitor-research | `competitors.list/1`、`posts.library/1`（planned） | — |
| image | `image.recipe/1`、`shelf.delivery/1` | — |
| image-edit | `shelf.delivery/1` | `creative.brief/1`（planned） |
| image-recipes | `image.recipe/1` | — |
| kb | `offering/1` | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| social-lib-instagram | `posts.library/1` | — |
| video | `recipe/2`、`shelf.delivery/1` | `beats/1` |
| video-recipes | `creative.breakdown/1`、`recipe/2` | `beats/1`（planned） |

### douyin-video（抖音内容岗位（有流程再开工））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### geo（GEO 专员）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| adcopy | `adcopy.findings/1` | `adcopy.check/1` |
| ai-answers | `ai.answers/1`（planned） | `questions.set/1`（planned） |
| asset | — | `client.facts/1`（planned）、`handoff.needs/1`（planned） |
| competitor-research | `competitors.list/1`（planned） | — |
| kb | `offering/1`、`source.reads/1`（planned） | `client.facts/1` |
| measurement | — | `client.facts/1`（planned） |
| media-placement | `media.orders/1`（planned）、`media.rates/1`（planned） | `media.order_action/1`（planned）、`media.placement/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### google（Google 投放专员）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| adcopy | `adcopy.proposals/1`（planned） | `adcopy.request/1`（planned）、`ads.results/2`（planned）、`channels/1`（planned） |
| amazon-store | `catalog/1`（planned）、`shop.orders/1`（planned）、`stock.verdict/1`（planned） | — |
| asset | `handoff.batch/1`（planned）、`handoff.originals/1`（planned） | `ads.demand/1`（planned）、`channels/1`（planned）、`client.facts/1`（planned） |
| image | `shelf.delivery/1`（planned） | `ads.demand/1`（planned）、`ads.results/2`（planned）、`channels/1`（planned）、`creative.learnings/1`（planned） |
| image-edit | `shelf.delivery/1`（planned） | — |
| image-recipes | — | `channels/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | `truth/1`（planned） | `ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`client.facts/1`（planned） |
| shared | — | `ads.capabilities/1`（planned）、`ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`ads.status/1`（planned） |
| shopee-store | `catalog/1`（planned） | — |
| shopify | `catalog/1`（planned）、`promo.calendar/1`（planned）、`shop.orders/1`（planned）、`stock.verdict/1`（planned） | `client.facts/1`（planned） |
| video | `shelf.delivery/1`（planned） | `ads.results/2`（planned）、`channels/1`（planned）、`creative.learnings/1`（planned） |

### image-creative（图片创意专员（image-creatives 里的岗位部分））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| adcopy | — | `adcopy.request/1`（planned） |
| asset | `handoff.inputs/1`（planned）、`handoff.originals/1`（planned） | `client.facts/1`（planned）、`shelf.delivery/1` |
| image | `image.recipe/1`（planned）、`shelf.delivery/1`（planned）、`spend.quote/1`（planned） | `creative.order/1`（planned）、`image.edit_order/1`（planned） |
| image-edit | `shelf.delivery/1`（planned） | `image.edit_order/1`（planned） |
| image-recipes | `image.recipe/1`（planned） | — |
| kb | `kb.receipts/1`（planned） | `client.facts/1`（planned）、`kb.writes/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| video | `shelf.delivery/1`（planned）、`spend.quote/1`（planned） | `creative.order/1`（planned） |
| voice | `spend.quote/1`（planned） | — |

### inbound（Inbound 接线索：查清公司、判断、分给销售；官网询盘由 website 交来）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| company-research | `brand.dealers/1`（planned）、`company.profile/1` | `company.lookup/1` |
| kb | — | `client.facts/1`（planned）、`console.page/1`（planned） |
| leads | `company.profile/1`（planned）、`lead.feedback/1`（planned）、`lead.progress/1`（planned）、`lead.verdict/1`、`scoring.choices/1`（planned） | `company.profile/1`（planned）、`lead.feedback/1`（planned）、`lead.progress/1`（planned）、`lead.verdict/1`、`scoring.choices/1`（planned）、`scoring.rules/1` |
| mail | `mail.replies/1`（planned） | `mail.sends/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shared | — | `console.page/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### meta（Meta 投放专员（最小版，安装名 meta）。国家 = 系列、商品 = 组、素材 = 广告，只做投放、停投、报告、客户指令；原来占这个路径的旧仓停用，在 ug/parked/meta）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| ad-lib-meta | `ads.library/1`（planned） | — |
| adcopy | `adcopy.proposals/1` | `adcopy.request/1`（planned）、`adcopy.review/1`（planned）、`ads.results/2`、`channels/1`、`handoff.batch/1`（planned） |
| amazon-store | `catalog/1`、`shop.orders/1`（planned）、`stock.verdict/1`（planned） | — |
| asset | `handoff.batch/1`（planned）、`handoff.coverage/1`（planned）、`handoff.inputs/1`（planned）、`handoff.originals/1`（planned） | `ads.demand/1`（planned）、`channels/1`、`client.facts/1`（planned） |
| competitor-research | `social.accounts/1`（planned）、`social.comment_digest/1`（planned） | `spend.grant/1`（planned） |
| image | `image.recipe/1`（planned）、`shelf.delivery/1` | `ads.demand/1`（planned）、`ads.results/2`、`channels/1`、`creative.learnings/1`（planned）、`spend.grant/1`（planned） |
| image-edit | `shelf.delivery/1` | — |
| image-recipes | `image.recipe/1`（planned） | `channels/1`（planned） |
| kb | `kb.changes/1`（planned）、`kb.receipts/1`（planned） | `client.facts/1`（planned）、`console.page/1`（planned）、`kb.writes/1`（planned） |
| measurement | `customer.value/1`（planned）、`lifecycle.orders/1`（planned）、`lifecycle.sends/1`（planned）、`truth/1`（planned） | `ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`client.facts/1`（planned） |
| search-market | — | `spend.grant/1`（planned） |
| shared | — | `ads.capabilities/1`（planned）、`ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`ads.status/1`（planned）、`console.page/1`（planned）、`markets.map/1`（planned） |
| shopee-store | `catalog/1`（planned） | — |
| shopify | `catalog/1`、`onboard.reads/1`（planned）、`promo.calendar/1`（planned）、`shop.connection/1`（planned）、`shop.costs/1`（planned）、`shop.funnel/1`（planned）、`shop.orders/1`（planned）、`stock.verdict/1`（planned） | `ads.style_signals/1`（planned）、`client.facts/1`（planned）、`markets/1`（planned） |
| social-comments | `social.post_comments/1`（planned） | — |
| video | `adcut.delivery/1`（planned）、`ads.creatives/1`（planned）、`recipe/1`（planned）、`recipe/2`（planned）、`remake.brief/1`（planned）、`shelf.delivery/1`、`vrec.dissect/1`（planned）、`vrec.elements/1`（planned） | `ads.results/2`、`channels/1`、`creative.learnings/1`（planned）、`spend.grant/1`（planned） |
| video-recipes | `recipe/2`（planned） | — |
| voice | — | `spend.grant/1`（planned） |

### metaleads（Meta 线索广告专员（按线索目标投广告：线索数、单条线索成本；meta 的姊妹岗位，meta 管销售目标）。现为脚手架加调研；短名 metaleads，仓名 meta-leads）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| adcopy | `adcopy.findings/1` | `ads.results/2` |
| asset | `handoff.batch/1`（planned） | `ads.demand/1`（planned）、`client.facts/1`（planned） |
| competitor-research | — | `spend.grant/1`（planned） |
| image | `shelf.delivery/1`（planned） | `ads.demand/1`（planned）、`ads.results/2`、`spend.grant/1`（planned） |
| image-edit | `shelf.delivery/1`（planned） | — |
| kb | — | `client.facts/1`（planned）、`console.page/1`（planned）、`kb.writes/1`（planned） |
| leads | `lead.stages/1` | `inquiries/1` |
| measurement | — | `ads.results/2`（planned）、`client.facts/1`（planned） |
| search-market | — | `spend.grant/1`（planned） |
| shared | — | `ads.results/2`（planned）、`console.page/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| video | `shelf.delivery/1`（planned） | `ads.results/2`、`spend.grant/1`（planned） |
| voice | — | `spend.grant/1`（planned） |

### outbound（Outbound 开发客户（原短名 sdr）；官网询盘不归它，归 inbound）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | `handoff.coverage/1`（planned） | `client.facts/1`（planned） |
| company-research | `brand.dealers/1`（planned）、`company.profile/1`、`prospect.list/1`（planned）、`trade.imports/1`（planned） | `company.lookup/1`、`prospect.request/1`（planned） |
| competitor-research | `competitors.list/1`（planned） | — |
| kb | `offering/1`（planned） | `client.facts/1`（planned） |
| leads | `company.profile/1`（planned） | — |
| mail | `mail.replies/1`（planned） | `mail.sends/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| web-form | — | `form.sends/1`（planned） |

### partnerships（达人合作）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### product-selection（选品岗位（仓目前只有 README））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| amazon-store | `catalog/1`（planned） | — |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned）、`console.page/1`（planned）、`kb.writes/1`（planned） |
| measurement | `unit.economics/1`（planned） | `client.facts/1`（planned）、`unit.inputs/1`（planned） |
| shared | — | `console.page/1`（planned） |
| shopee-market | `market.items/1`（planned）、`market.reviews/1`（planned）、`market.words/1`（planned） | — |
| shopee-store | `catalog/1`（planned）、`shop.fees/1`（planned）、`shop.item_metrics/1`（planned） | — |
| shopify | `catalog/1`（planned） | `client.facts/1`（planned） |
| sourcing-1688 | `supply.offers/1`（planned） | — |
| tiktok-shop-market | `market.items/1`（planned）、`market.reviews/1`（planned） | — |

### qianchuan（千川投放（参考包））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| adcopy | `adcopy.proposals/1`（planned） | `adcopy.request/1`（planned）、`ads.results/2`、`channels/1`（planned） |
| amazon-store | `catalog/1`（planned）、`shop.orders/1`（planned） | — |
| asset | `handoff.batch/1`（planned）、`handoff.originals/1`（planned） | `ads.demand/1`、`channels/1`（planned）、`client.facts/1`（planned） |
| image | `shelf.delivery/1`（planned） | `ads.demand/1`、`ads.results/2`、`channels/1`（planned）、`creative.learnings/1`（planned） |
| image-edit | `shelf.delivery/1`（planned） | — |
| image-recipes | — | `channels/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | `truth/1`（planned） | `ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`client.facts/1`（planned） |
| shared | — | `ads.capabilities/1`（planned）、`ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`ads.status/1`（planned） |
| shopee-store | `catalog/1`（planned） | — |
| shopify | `catalog/1`（planned）、`shop.orders/1`（planned） | `client.facts/1`（planned） |
| video | `ads.creatives/1`、`shelf.delivery/1`（planned） | `ads.results/2`、`channels/1`（planned）、`creative.learnings/1`（planned） |

### rednote（小红书内容岗位（有流程再开工））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### seo（SEO 专员）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| amazon-store | `catalog/1`（planned） | — |
| asset | `handoff.coverage/1` | `client.facts/1`（planned）、`handoff.needs/1` |
| competitor-research | `competitors.list/1`、`search.ranked/1` | `spend.grant/1` |
| image | — | `spend.grant/1` |
| kb | `client.facts/1`（planned）、`kb.changes/1`（planned）、`offering/1`、`source.reads/1`（planned） | `client.facts/1`、`kb.writes/1` |
| measurement | — | `client.facts/1`（planned） |
| search-market | `search.ranked/1`（planned） | `spend.grant/1`（planned） |
| shopee-store | `catalog/1`（planned） | — |
| shopify | `catalog/1`（planned） | `client.facts/1`（planned） |
| video | — | `spend.grant/1` |
| voice | — | `spend.grant/1`（planned） |
| website-astro | `inquiry.event/1` | — |
| website-shopify | `site.content/1`（planned） | `site.edits/1`（planned） |

### shorts-video（YouTube Shorts 内容岗位（有流程再开工））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### support（客服）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| amazon-store | `catalog/1` | — |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopee-store | `catalog/1`（planned） | — |
| shopify | `catalog/1` | `client.facts/1`（planned） |
| social-comments | `social.post_comments/1`（planned） | — |

### tencent（腾讯投放（参考包））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| adcopy | `adcopy.proposals/1`（planned） | `adcopy.request/1`（planned）、`ads.results/2`、`channels/1`（planned） |
| amazon-store | `catalog/1`（planned）、`shop.orders/1`（planned） | — |
| asset | `handoff.batch/1`（planned）、`handoff.originals/1`（planned） | `ads.demand/1`、`channels/1`（planned）、`client.facts/1`（planned） |
| image | `shelf.delivery/1`（planned） | `ads.demand/1`、`ads.results/2`、`channels/1`（planned）、`creative.learnings/1`（planned） |
| image-edit | `shelf.delivery/1`（planned） | — |
| image-recipes | — | `channels/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | `truth/1`（planned） | `ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`client.facts/1`（planned） |
| shared | — | `ads.capabilities/1`（planned）、`ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`ads.status/1`（planned） |
| shopee-store | `catalog/1`（planned） | — |
| shopify | `catalog/1`（planned）、`shop.orders/1`（planned） | `client.facts/1`（planned） |
| video | `ads.creatives/1`、`shelf.delivery/1`（planned） | `ads.results/2`、`channels/1`（planned）、`creative.learnings/1`（planned） |

### tencent-video（视频号内容岗位（有流程再开工））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### tiktok（TikTok 投放专员（planned，有流程再开工））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### tiktok-video（TikTok 内容岗位（有流程再开工））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### userinsight（用户洞察专员。把买家自己说的话收到一处、归好类、数清几个人说过，交一张表给创意策略、SEO、GEO 和各投放岗位；不定卖点、不写文案。短名不带横线：user-insight 是已停用能力的短名，不再用）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### video-creative（视频创意专员（video-creatives 里的岗位部分））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| adcopy | — | `adcopy.request/1`（planned） |
| asset | `handoff.inputs/1`（planned）、`handoff.originals/1`（planned） | `client.facts/1`（planned）、`handoff.needs/1`（planned）、`shelf.delivery/1` |
| competitor-research | — | `spend.grant/1` |
| image | `image.edit_result/1`、`shelf.delivery/1`、`spend.quote/1` | `creative.order/1`（planned）、`image.edit_order/1`、`spend.grant/1` |
| image-edit | `image.edit_result/1`、`shelf.delivery/1` | `image.edit_order/1` |
| kb | `client.facts/1`、`kb.changes/1`（planned）、`kb.receipts/1`（planned） | `client.facts/1`、`kb.writes/1` |
| measurement | — | `client.facts/1`（planned） |
| search-market | — | `spend.grant/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| video | `motion.cards/1`（planned）、`recipe.slots/1`（planned）、`recipe/1`（planned）、`recipe/2`、`remake.brief/1`、`shelf.delivery/1`、`spend.quote/1`、`video.reuse_result/1`、`vrec.dissect/1`、`vrec.elements/1`、`vrec.sentences/1`（planned） | `beats/1`、`creative.order/1`、`spend.grant/1`、`video.reuse_order/1` |
| video-overlay | `overlay.elements/1`、`overlay.result/1` | `overlay.order/1` |
| video-recipes | `recipe/2` | `beats/1`（planned） |
| voice | `spend.quote/1`（planned）、`voice.catalog/1`（planned）、`voice.clone_result/1`（planned）、`voice.result/1`（planned） | `spend.grant/1`（planned）、`voice.clone_order/1`、`voice.order/1` |

### website（网站专员（建站后的维护：接站、改站、每日巡检；客户站只由它写，seo、geo 用 site.page_task/1 向它提需求）。Astro 读站能力的短名是 website-astro）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| amazon-store | `shop.orders/1`（planned） | — |
| asset | `handoff.coverage/1`（planned） | `client.facts/1`（planned） |
| kb | `offering/1` | `client.facts/1`（planned） |
| leads | — | `inquiries/1` |
| measurement | — | `client.facts/1`（planned） |
| shopify | `shop.orders/1`（planned） | `client.facts/1`（planned） |
| website-astro | `inquiry.event/1`、`site.pages/1` | `site.changes/1` |
| website-shopify | `site.content/1`（planned） | `site.edits/1`（planned） |

## 按能力：收/交清单（D7：第二个岗位用它之前，这一行必须写好）

| 能力 | 交出 | 收入 | 用它的岗位 |
| --- | --- | --- | --- |
| ad-lib-meta | `ads.library/1` | `competitors.list/1` | competitive-analyst、creative-strategist、meta |
| adcopy | `adcopy.findings/1`、`adcopy.proposals/1`、`kb.writes/1` | `adcopy.check/1`、`adcopy.request/1`、`adcopy.review/1`、`ads.library/1`、`ads.results/2`、`channels/1`、`handoff.batch/1`、`handoff.inputs/1`、`image.recipe/1`、`kb.receipts/1`、`offers/1`、`promo.calendar/1`、`recipe/1` | amazon-execute、creative-strategist、geo、google、image-creative、meta、metaleads、qianchuan、tencent、video-creative |
| ai-answers | `ai.answers/1` | `questions.set/1` | geo |
| amazon-ads-write | — | `amazon.changes/1` | amazon-execute |
| amazon-api | `amazon.ads/1` | — | amazon-consult、amazon-execute |
| amazon-market | `competitor.asins/1` | — | amazon-consult |
| amazon-store | `amazon.fees/1`、`amazon.search_terms/1`、`catalog/1`、`shop.orders/1`、`stock.verdict/1` | — | amazon-consult、google、meta、product-selection、qianchuan、seo、support、tencent、website |
| asset | `handoff.batch/1`、`handoff.coverage/1`、`handoff.crops/1`、`handoff.ideas/1`、`handoff.inputs/1`、`handoff.originals/1`、`handoff.scenes/1` | `adcopy.proposals/1`、`ads.demand/1`、`catalog/1`、`channels/1`、`client.facts/1`、`handoff.needs/1`、`handoff.scenes/1`、`offering/1`、`reference.handoff/1`、`shelf.delivery/1`、`source.files/1` | amazon-consult、amazon-execute、catalog、competitive-analyst、creative-strategist、douyin-video、geo、google、image-creative、inbound、meta、metaleads、outbound、partnerships、product-selection、qianchuan、rednote、seo、shorts-video、support、tencent、tencent-video、tiktok、tiktok-video、userinsight、video-creative、website |
| brochure | `brochure.result/1` | `brochure.order/1` | catalog |
| company-research | `brand.dealers/1`、`company.profile/1`、`prospect.list/1`、`trade.imports/1` | `company.lookup/1`、`prospect.request/1` | competitive-analyst、inbound、outbound |
| competitor-research | `competitor.asins/1`、`competitors.list/1`、`posts.library/1`、`reference.handoff/1`、`search.ranked/1`、`social.accounts/1`、`social.comment_digest/1` | `ads.library/1`、`offering/1`、`spend.grant/1` | amazon-consult、competitive-analyst、creative-strategist、geo、meta、metaleads、outbound、seo、video-creative |
| image | `image.edit_result/1`、`image.recipe/1`、`shelf.delivery/1`、`spend.quote/1` | `ads.demand/1`、`ads.library/1`、`ads.results/2`、`catalog/1`、`channels/1`、`creative.learnings/1`、`creative.order/1`、`handoff.crops/1`、`handoff.ideas/1`、`handoff.inputs/1`、`handoff.originals/1`、`handoff.scenes/1`、`image.edit_order/1`、`promo.calendar/1`、`spend.grant/1` | amazon-execute、catalog、competitive-analyst、creative-strategist、google、image-creative、meta、metaleads、qianchuan、seo、tencent、video-creative |
| image-edit | `image.edit_result/1`、`shelf.delivery/1` | `creative.brief/1`、`image.edit_order/1` | amazon-execute、catalog、creative-strategist、google、image-creative、meta、metaleads、qianchuan、tencent、video-creative |
| image-recipes | `image.recipe/1` | `ads.library/1`、`channels/1`、`posts.library/1` | amazon-execute、creative-strategist、google、image-creative、meta、qianchuan、tencent |
| kb | `client.facts/1`、`handoff.needs/1`、`kb.changes/1`、`kb.receipts/1`、`offering/1`、`source.reads/1` | `client.facts/1`、`console.page/1`、`kb.writes/1`、`source.files/1` | amazon-consult、amazon-execute、catalog、competitive-analyst、creative-strategist、douyin-video、geo、google、image-creative、inbound、meta、metaleads、outbound、partnerships、product-selection、qianchuan、rednote、seo、shorts-video、support、tencent、tencent-video、tiktok、tiktok-video、userinsight、video-creative、website |
| leads | `company.profile/1`、`lead.feedback/1`、`lead.progress/1`、`lead.stages/1`、`lead.verdict/1`、`scoring.choices/1` | `company.profile/1`、`inquiries/1`、`lead.feedback/1`、`lead.progress/1`、`lead.verdict/1`、`scoring.choices/1`、`scoring.rules/1` | inbound、metaleads、outbound、website |
| mail | `mail.replies/1` | `mail.sends/1` | inbound、outbound |
| measurement | `creative.score/1`、`customer.value/1`、`lifecycle.orders/1`、`lifecycle.sends/1`、`truth/1`、`unit.economics/1` | `ads.changes/1`、`ads.results/2`、`ads.spend/1`、`catalog/1`、`client.facts/1`、`shop.cohorts/1`、`shop.costs/1`、`shop.orders/1`、`unit.inputs/1` | amazon-consult、amazon-execute、catalog、competitive-analyst、creative-strategist、douyin-video、geo、google、image-creative、inbound、meta、metaleads、outbound、partnerships、product-selection、qianchuan、rednote、seo、shorts-video、support、tencent、tencent-video、tiktok、tiktok-video、userinsight、video-creative、website |
| media-placement | `media.orders/1`、`media.rates/1` | `media.order_action/1`、`media.placement/1` | geo |
| search-market | `search.ranked/1` | `spend.grant/1` | competitive-analyst、meta、metaleads、seo、video-creative |
| shared | — | `ads.capabilities/1`、`ads.changes/1`、`ads.results/2`、`ads.spend/1`、`ads.status/1`、`console.page/1`、`markets.map/1`、`onboard.reads/1` | amazon-execute、google、inbound、meta、metaleads、product-selection、qianchuan、tencent |
| shopee-market | `market.items/1`、`market.reviews/1`、`market.words/1` | — | product-selection |
| shopee-store | `catalog/1`、`shop.fees/1`、`shop.item_metrics/1` | — | amazon-consult、google、meta、product-selection、qianchuan、seo、support、tencent |
| shopify | `catalog/1`、`markets.map/1`、`offers/1`、`onboard.reads/1`、`promo.calendar/1`、`shop.cohorts/1`、`shop.connection/1`、`shop.costs/1`、`shop.funnel/1`、`shop.orders/1`、`stock.verdict/1` | `ads.style_signals/1`、`client.facts/1`、`handoff.originals/1`、`markets/1`、`offering/1` | amazon-consult、amazon-execute、catalog、competitive-analyst、creative-strategist、douyin-video、geo、google、image-creative、inbound、meta、metaleads、outbound、partnerships、product-selection、qianchuan、rednote、seo、shorts-video、support、tencent、tencent-video、tiktok、tiktok-video、userinsight、video-creative、website |
| social-comments | `social.post_comments/1` | — | meta、support |
| social-lib-instagram | `posts.library/1` | — | competitive-analyst、creative-strategist |
| sourcing-1688 | `supply.offers/1` | — | product-selection |
| tiktok-shop-market | `market.items/1`、`market.reviews/1` | — | product-selection |
| video | `adcut.delivery/1`、`ads.creatives/1`、`handoff.needs/1`、`motion.cards/1`、`recipe.slots/1`、`recipe/1`、`recipe/2`、`remake.brief/1`、`shelf.delivery/1`、`spend.quote/1`、`video.reuse_result/1`、`vrec.dissect/1`、`vrec.elements/1`、`vrec.sentences/1` | `ads.library/1`、`ads.results/2`、`beats/1`、`catalog/1`、`channels/1`、`creative.learnings/1`、`creative.order/1`、`handoff.inputs/1`、`handoff.originals/1`、`image.edit_result/1`、`promo.calendar/1`、`recipe/1`、`social.comment_digest/1`、`social.post_comments/1`、`spend.grant/1`、`video.reuse_order/1`、`voice.catalog/1`、`voice.result/1` | amazon-execute、competitive-analyst、creative-strategist、google、image-creative、meta、metaleads、qianchuan、seo、tencent、video-creative |
| video-overlay | `overlay.elements/1`、`overlay.result/1` | `overlay.order/1` | video-creative |
| video-recipes | `creative.breakdown/1`、`recipe/2` | `ads.library/1`、`beats/1`、`posts.library/1` | creative-strategist、meta、video-creative |
| voice | `spend.quote/1`、`voice.catalog/1`、`voice.clone_result/1`、`voice.result/1` | `spend.grant/1`、`voice.clone_order/1`、`voice.order/1` | competitive-analyst、image-creative、meta、metaleads、seo、video-creative |
| web-form | — | `form.sends/1` | outbound |
| website-astro | `inquiry.event/1`、`site.pages/1` | `site.changes/1` | seo、website |
| website-shopify | `site.content/1` | `site.edits/1` | seo、website |
