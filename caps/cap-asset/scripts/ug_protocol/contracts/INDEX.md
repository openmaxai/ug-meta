# 合约索引（生成，勿改）

由 `python3 tools/contract_check.py --write-index` 从 `contracts/*.schema.json` 的 `x-producer` / `x-consumers` 和 `contracts/packs.yaml` 生成；
`contract_check.py` 的 R6 守它和源一致。规则见协议第 12 节；状态和写法见 [README.md](README.md)。

名字后面带 `:planned` 的一方：今天没有用它。不带的：能力仓和已建的岗位仓是有岗位流程步骤用到它（直接或经能力动词；正在清的例外见 #43）；还没建的岗位沿用旧仓树上读写它的记录，画流程时再核。

## 全部合约

已退役的不在这张表里，单列在下一节「已退役」。

| 合约 | 状态 | 格式 | 交出方 | 收入方 |
| --- | --- | --- | --- | --- |
| [`adcopy.check/1`](adcopy.check-1.schema.json) | draft | json | `geo` | `adcopy` |
| [`adcopy.findings/1`](adcopy.findings-1.schema.json) | draft | json | `adcopy` | `geo` |
| [`adcopy.proposals/1`](adcopy.proposals-1.schema.json) | draft | json | `adcopy` | `amazon:planned`, `asset:planned`, `google:planned`, `meta`, `qianchuan:planned`, `tencent:planned` |
| [`adcopy.request/1`](adcopy.request-1.schema.json) | draft | json | `amazon:planned`, `google:planned`, `image-creative:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned`, `video-creative:planned` | `adcopy` |
| [`adcopy.review/1`](adcopy.review-1.schema.json) | draft | json | `meta:planned` | `adcopy:planned`, `video-creative:planned` |
| [`adcut.delivery/1`](adcut.delivery-1.schema.json) | draft | json | `video` | `meta:planned` |
| [`ads.capabilities/1`](ads.capabilities-1.schema.json) | draft | json | `amazon:planned`, `google:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` | `shared:planned` |
| [`ads.changes/1`](ads.changes-1.schema.json) | draft | json | `amazon:planned`, `google:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` | `measurement:planned`, `shared:planned` |
| [`ads.creatives/1`](ads.creatives-1.schema.json) | in-use | tsv | `video` | `meta:planned`, `qianchuan`, `tencent` |
| [`ads.demand/1`](ads.demand-1.schema.json) | agreed | json | `amazon:planned`, `google:planned`, `meta:planned`, `metaleads:planned`, `qianchuan`, `tencent` | `asset`, `creative-strategist:planned`, `image`, `image-creative`, `video-creative` |
| [`ads.library/1`](ads.library-1.schema.json) | draft | json | `ad-lib-meta:planned`, `ad-library` | `adcopy:planned`, `competitor-research:planned`, `competitor:planned`, `creative-strategist:planned`, `image-recipes:planned`, `image:planned`, `meta:planned`, `video-recipes:planned`, `video:planned` |
| [`ads.results/2`](ads.results-2.schema.json) | agreed | tsv | `amazon:planned`, `google:planned`, `meta`, `qianchuan`, `tencent` | `adcopy`, `creative-strategist:planned`, `image`, `image-creative:planned`, `measurement:planned`, `partnerships:planned`, `shared:planned`, `video`, `video-creative` |
| [`ads.spend/1`](ads.spend-1.schema.json) | draft | json | `amazon:planned`, `google:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` | `amazon:planned`, `google:planned`, `measurement:planned`, `meta:planned`, `qianchuan:planned`, `shared:planned`, `tencent:planned` |
| [`ads.status/1`](ads.status-1.schema.json) | draft | json | `amazon:planned`, `google:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` | `shared:planned` |
| [`ads.style_signals/1`](ads.style_signals-1.schema.json) | draft | json | `meta:planned` | `shopify:planned` |
| [`ai.answers/1`](ai.answers-1.schema.json) | draft | json | `ai-answers` | `geo:planned` |
| [`amazon.ads/1`](amazon.ads-1.schema.json) | draft | json | `amazon-api:planned` | `amazon:planned` |
| [`amazon.changes/1`](amazon.changes-1.schema.json) | draft | json | `amazon:planned` | `amazon-api:planned` |
| [`amazon.fees/1`](amazon.fees-1.schema.json) | draft | json | `amazon-store:planned` | `amazon:planned` |
| [`amazon.search_terms/1`](amazon.search_terms-1.schema.json) | draft | json | `amazon-store:planned` | `amazon:planned` |
| [`beats/1`](beats-1.schema.json) | draft | json | `creative-strategist:planned`, `video-creative` | `video`, `video-recipes:planned` |
| [`brand.dealers/1`](brand.dealers-1.schema.json) | draft | json | `company-research` | `competitor:planned`, `inbound:planned`, `outbound:planned` |
| [`brochure.delivery/1`](brochure.delivery-1.schema.json) | draft | json | `catalog` | `outbound:planned` |
| [`brochure.order/1`](brochure.order-1.schema.json) | draft | json | `catalog` | `brochure` |
| [`brochure.result/1`](brochure.result-1.schema.json) | draft | json | `brochure` | `catalog` |
| [`catalog/1`](catalog-1.schema.json) | agreed | json | `amazon-store:planned`, `shopify` | `amazon:planned`, `asset:planned`, `google:planned`, `image:planned`, `meta`, `qianchuan:planned`, `seo:planned`, `support`, `tencent:planned`, `video:planned` |
| [`channels/1`](channels-1.schema.json) | draft | json | `amazon:planned`, `google:planned`, `meta`, `qianchuan:planned`, `tencent:planned` | `adcopy`, `asset`, `image`, `image-recipes:planned`, `video` |
| [`client.facts/1`](client.facts-1.schema.json) | draft | json | `amazon:planned`, `catalog`, `competitor:planned`, `creative-strategist:planned`, `douyin-video:planned`, `geo`, `google:planned`, `image-creative:planned`, `inbound:planned`, `meta:planned`, `metaleads:planned`, `outbound:planned`, `partnerships:planned`, `product-selection:planned`, `qianchuan:planned`, `rednote:planned`, `seo`, `shorts-video:planned`, `support:planned`, `tencent-video:planned`, `tencent:planned`, `tiktok-video:planned`, `tiktok:planned`, `video-creative`, `website:planned` | `asset:planned`, `kb`, `measurement:planned`, `shopify:planned`, `video-creative` |
| [`company.lookup/1`](company.lookup-1.schema.json) | draft | json | `inbound`, `outbound` | `company-research` |
| [`company.profile/1`](company.profile-1.schema.json) | draft | json | `company-research`, `inbound:planned`, `leads:planned` | `inbound`, `leads:planned`, `outbound` |
| [`competitor.asins/1`](competitor.asins-1.schema.json) | draft | json | `competitor-research:planned` | `amazon:planned` |
| [`competitors.list/1`](competitors.list-1.schema.json) | draft | json | `competitor-research:planned` | `ad-lib-meta:planned`, `ad-library:planned`, `creative-strategist:planned`, `geo:planned`, `outbound:planned`, `seo:planned` |
| [`console.page/1`](console.page-1.schema.json) | draft | json | `meta:planned`, `metaleads:planned` | `kb:planned`, `shared:planned` |
| [`creative.breakdown/1`](creative.breakdown-1.schema.json) | draft | json | `video-recipes:planned` | `creative-strategist:planned` |
| [`creative.brief/1`](creative.brief-1.schema.json) | draft | json | `creative-strategist:planned` | `image-creative:planned`, `metaleads:planned`, `video-creative:planned` |
| [`creative.learnings/1`](creative.learnings-1.schema.json) | draft | json | `amazon:planned`, `google:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` | `image`, `video`, `video-creative` |
| [`creative.order/1`](creative.order-1.schema.json) | draft | json | `image-creative:planned`, `video-creative` | `image:planned`, `video`, `white-board:planned` |
| [`creative.score/1`](creative.score-1.schema.json) | draft | json | `measurement:planned` | `video-creative:planned` |
| [`customer.value/1`](customer.value-1.schema.json) | draft | json | `measurement` | `meta:planned` |
| [`gpu.lease/1`](gpu.lease-1.schema.json) | draft | json | `gpu:planned` | `image:planned`, `video-creative`, `video:planned`, `voice:planned` |
| [`gpu.order/1`](gpu.order-1.schema.json) | draft | json | `video-creative` | `gpu` |
| [`handoff.batch/1`](handoff.batch-1.schema.json) | agreed | json | `asset`, `meta:planned` | `adcopy`, `amazon:planned`, `creative-strategist:planned`, `google:planned`, `meta:planned`, `metaleads:planned`, `qianchuan:planned`, `tencent:planned` |
| [`handoff.coverage/1`](handoff.coverage-1.schema.json) | agreed | json | `asset` | `catalog`, `meta:planned`, `outbound:planned`, `seo`, `website:planned` |
| [`handoff.crops/1`](handoff.crops-1.schema.json) | draft | json | `asset:planned` | `image:planned` |
| [`handoff.ideas/1`](handoff.ideas-1.schema.json) | draft | json | `asset:planned` | `image:planned` |
| [`handoff.inputs/1`](handoff.inputs-1.schema.json) | draft | json | `asset` | `adcopy:planned`, `image-creative:planned`, `image:planned`, `meta:planned`, `video-creative:planned`, `video:planned` |
| [`handoff.needs/1`](handoff.needs-1.schema.json) | agreed | json | `catalog`, `geo:planned`, `kb:planned`, `seo`, `video-creative:planned`, `video:planned` | `asset` |
| [`handoff.originals/1`](handoff.originals-1.schema.json) | agreed | json | `asset` | `amazon:planned`, `catalog`, `google:planned`, `image-creative:planned`, `image:planned`, `meta:planned`, `qianchuan:planned`, `shopify:planned`, `tencent:planned`, `video-creative:planned`, `video:planned` |
| [`handoff.scenes/1`](handoff.scenes-1.schema.json) | draft | json | `asset:planned` | `asset:planned`, `image:planned` |
| [`image.edit_order/1`](image.edit_order-1.schema.json) | draft | json | `catalog`, `image-creative:planned`, `video-creative`, `white-board:planned` | `image`, `image-edit:planned` |
| [`image.edit_result/1`](image.edit_result-1.schema.json) | draft | json | `image-edit:planned`, `image:planned` | `catalog`, `video-creative`, `video:planned`, `white-board:planned` |
| [`image.recipe/1`](image.recipe-1.schema.json) | draft | json | `image`, `image-recipes:planned` | `adcopy:planned`, `creative-strategist:planned`, `image-creative:planned`, `meta:planned` |
| [`inquiries/1`](inquiries-1.schema.json) | draft | json | `metaleads:planned`, `seo:planned` | `inbound:planned`, `leads:planned` |
| [`inquiry.event/1`](inquiry.event-1.schema.json) | draft | json | `website-astro` | `seo`, `website:planned` |
| [`kb.changes/1`](kb.changes-1.schema.json) | draft | json | `kb:planned` | `meta:planned` |
| [`kb.receipts/1`](kb.receipts-1.schema.json) | draft | json | `kb:planned` | `image-creative:planned`, `meta:planned` |
| [`kb.writes/1`](kb.writes-1.schema.json) | draft | json | `image-creative:planned`, `meta:planned`, `metaleads:planned`, `seo:planned` | `kb:planned` |
| [`lead.feedback/1`](lead.feedback-1.schema.json) | draft | json | `inbound:planned`, `leads:planned` | `inbound:planned`, `leads:planned` |
| [`lead.progress/1`](lead.progress-1.schema.json) | draft | json | `inbound:planned`, `leads:planned` | `inbound:planned`, `leads:planned` |
| [`lead.stages/1`](lead.stages-1.schema.json) | draft | json | `leads:planned` | `metaleads:planned` |
| [`lead.verdict/1`](lead.verdict-1.schema.json) | draft | json | `inbound`, `leads` | `inbound`, `leads` |
| [`lifecycle.orders/1`](lifecycle.orders-1.schema.json) | draft | json | `measurement:planned` | `meta:planned` |
| [`lifecycle.sends/1`](lifecycle.sends-1.schema.json) | draft | json | `measurement:planned` | `meta:planned` |
| [`mail.replies/1`](mail.replies-1.schema.json) | draft | json | `mail:planned` | `inbound:planned` |
| [`mail.sends/1`](mail.sends-1.schema.json) | draft | json | `inbound:planned`, `outbound:planned` | `mail:planned` |
| [`markets.map/1`](markets.map-1.schema.json) | draft | json | `meta:planned`, `shopify:planned` | `shared:planned` |
| [`markets/1`](markets-1.schema.json) | draft | json | `meta:planned` | `google:planned`, `meta:planned`, `shopify:planned` |
| [`offering/1`](offering-1.schema.json) | agreed | json | `kb` | `asset`, `catalog`, `competitor-research:planned`, `competitor:planned`, `creative-strategist:planned`, `geo`, `outbound:planned`, `seo`, `shopify:planned`, `website:planned` |
| [`offers/1`](offers-1.schema.json) | draft | json | `shopify:planned` | `adcopy:planned` |
| [`onboard.reads/1`](onboard.reads-1.schema.json) | draft | json | `shopify` | `meta:planned`, `shared:planned` |
| [`posts.library/1`](posts.library-1.schema.json) | draft | json | `social-lib-instagram:planned` | `creative-strategist:planned`, `image-recipes:planned`, `video-recipes:planned` |
| [`promo.calendar/1`](promo.calendar-1.schema.json) | draft | json | `shopify` | `adcopy:planned`, `google:planned`, `image:planned`, `meta:planned`, `video:planned` |
| [`prospect.list/1`](prospect.list-1.schema.json) | draft | json | `company-research:planned` | `outbound:planned` |
| [`prospect.request/1`](prospect.request-1.schema.json) | draft | json | `outbound:planned` | `company-research:planned` |
| [`questions.set/1`](questions.set-1.schema.json) | draft | json | `geo:planned` | `ai-answers`, `seo:planned` |
| [`recipe.library/1`](recipe.library-1.schema.json) | draft | json | `creative-strategist:planned` | `video-creative:planned` |
| [`recipe.slots/1`](recipe.slots-1.schema.json) | draft | json | `video:planned` | `video-creative:planned` |
| [`recipe/1`](recipe-1.schema.json) | draft | json | `video:planned` | `adcopy:planned`, `meta:planned`, `video-creative:planned`, `video:planned` |
| [`recipe/2`](recipe-2.schema.json) | draft | json | `video`, `video-recipes:planned` | `creative-strategist:planned`, `meta:planned`, `video-creative` |
| [`reference.handoff/1`](reference.handoff-1.schema.json) | draft | json | `competitor-research:planned` | `asset:planned` |
| [`remake.brief/1`](remake.brief-1.schema.json) | agreed | json | `video` | `meta:planned`, `video-creative` |
| [`scoring.rules/1`](scoring.rules-1.schema.json) | draft | json | `inbound` | `leads` |
| [`search.ranked/1`](search.ranked-1.schema.json) | draft | json | `competitor-research:planned` | `competitor:planned`, `seo:planned` |
| [`shelf.delivery/1`](shelf.delivery-1.schema.json) | agreed | json | `image`, `image-creative`, `image-edit`, `video`, `video-creative`, `white-board:planned` | `amazon:planned`, `asset`, `creative-strategist:planned`, `google:planned`, `image-creative:planned`, `meta`, `metaleads:planned`, `qianchuan:planned`, `tencent:planned`, `video-creative` |
| [`shop.cohorts/1`](shop.cohorts-1.schema.json) | agreed | json | `shopify` | `measurement` |
| [`shop.connection/1`](shop.connection-1.schema.json) | draft | json | `shopify` | `meta:planned` |
| [`shop.costs/1`](shop.costs-1.schema.json) | draft | json | `shopify:planned` | `meta:planned` |
| [`shop.funnel/1`](shop.funnel-1.schema.json) | draft | json | `shopify` | `meta:planned` |
| [`shop.orders/1`](shop.orders-1.schema.json) | draft | json | `amazon-store:planned`, `shopify` | `amazon:planned`, `google:planned`, `measurement:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` |
| [`site.changes/1`](site.changes-1.schema.json) | draft | json | `website:planned` | `website-astro:planned` |
| [`site.index_status/1`](site.index_status-1.schema.json) | draft | json | `seo` | `geo` |
| [`site.page_result/1`](site.page_result-1.schema.json) | draft | json | `website:planned` | `geo:planned`, `seo:planned` |
| [`site.page_task/1`](site.page_task-1.schema.json) | draft | json | `geo`, `seo:planned` | `website:planned` |
| [`site.pages/1`](site.pages-1.schema.json) | draft | json | `website-astro:planned` | `website:planned` |
| [`site.status/1`](site.status-1.schema.json) | draft | json | `website:planned` | `geo:planned`, `seo:planned` |
| [`social.accounts/1`](social.accounts-1.schema.json) | draft | json | `competitor-research` | `competitor:planned`, `meta:planned` |
| [`social.comment_digest/1`](social.comment_digest-1.schema.json) | draft | json | `competitor-research:planned` | `meta:planned`, `video:planned` |
| [`social.post_comments/1`](social.post_comments-1.schema.json) | agreed | json | `competitor-research` | `meta:planned`, `support`, `video:planned` |
| [`source.files/1`](source.files-1.schema.json) | draft | json | `catalog:planned` | `asset:planned`, `kb:planned` |
| [`source.reads/1`](source.reads-1.schema.json) | draft | json | `kb:planned` | `catalog`, `geo:planned`, `seo:planned` |
| [`spend.grant/1`](spend.grant-1.schema.json) | draft | json | `competitor:planned`, `meta:planned`, `metaleads:planned`, `seo:planned`, `video-creative` | `competitor-research:planned`, `gpu:planned`, `image-creative:planned`, `image:planned`, `video-creative`, `video:planned`, `voice:planned` |
| [`spend.quote/1`](spend.quote-1.schema.json) | draft | json | `gpu:planned`, `image:planned`, `video`, `voice:planned` | `image-creative:planned`, `video-creative` |
| [`stock.verdict/1`](stock.verdict-1.schema.json) | draft | json | `amazon-store:planned`, `shopify` | `amazon:planned`, `google:planned`, `meta:planned` |
| [`trade.imports/1`](trade.imports-1.schema.json) | draft | json | `company-research:planned` | `outbound:planned` |
| [`truth/1`](truth-1.schema.json) | draft | json | `measurement:planned` | `amazon:planned`, `google:planned`, `meta:planned`, `qianchuan:planned`, `tencent:planned` |
| [`video.reuse_order/1`](video.reuse_order-1.schema.json) | draft | json | `video-creative` | `video` |
| [`video.reuse_result/1`](video.reuse_result-1.schema.json) | draft | json | `video` | `video-creative` |
| [`voice.catalog/1`](voice.catalog-1.schema.json) | draft | json | `voice:planned` | `video-creative`, `video:planned`, `white-board:planned` |
| [`voice.clone_order/1`](voice.clone_order-1.schema.json) | draft | json | `video-creative` | `voice` |
| [`voice.clone_result/1`](voice.clone_result-1.schema.json) | draft | json | `voice:planned` | `video-creative` |
| [`voice.order/1`](voice.order-1.schema.json) | draft | json | `video-creative` | `voice` |
| [`voice.result/1`](voice.result-1.schema.json) | draft | json | `voice:planned` | `video-creative`, `video:planned`, `white-board:planned` |
| [`vrec.dissect/1`](vrec.dissect-1.schema.json) | agreed | json | `video` | `meta:planned`, `video-creative` |
| [`vrec.elements/1`](vrec.elements-1.schema.json) | agreed | json | `video` | `meta:planned`, `video-creative` |
| [`vrec.sentences/1`](vrec.sentences-1.schema.json) | draft | json | `video:planned` | `video-creative:planned` |
| [`whiteboard.recipe/1`](whiteboard.recipe-1.schema.json) | draft | json | `video-creative:planned` | `white-board:planned` |

## 已退役

没有任何包读写；schema 留作记录，名字不再用，哪个提交停的见它的 `$comment`。不许出现在任何包的 `provides` / `accepts` 里（P4）。

- [`account.evidence/1`](account.evidence-1.schema.json)
- [`audience.lenses/1`](audience.lenses-1.schema.json)
- [`handoff.orders/1`](handoff.orders-1.schema.json)
- [`messages/1`](messages-1.schema.json)
- [`scene.brief/1`](scene.brief-1.schema.json)

## 按岗位：从哪个能力收什么、交给哪个能力什么

只列岗位 ↔ 能力的边（D7）；岗位 ↔ 岗位、能力 ↔ 能力的边见上表。

### amazon（Amazon 投放专员）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| adcopy | `adcopy.proposals/1`（planned） | `adcopy.request/1`（planned）、`ads.results/2`（planned）、`channels/1`（planned） |
| amazon-api | `amazon.ads/1`（planned） | `amazon.changes/1`（planned） |
| amazon-store | `amazon.fees/1`（planned）、`amazon.search_terms/1`（planned）、`catalog/1`（planned）、`shop.orders/1`（planned）、`stock.verdict/1`（planned） | — |
| asset | `handoff.batch/1`（planned）、`handoff.originals/1`（planned） | `ads.demand/1`（planned）、`channels/1`（planned）、`client.facts/1`（planned） |
| competitor-research | `competitor.asins/1`（planned） | — |
| image | `shelf.delivery/1`（planned） | `ads.demand/1`（planned）、`ads.results/2`（planned）、`channels/1`（planned）、`creative.learnings/1`（planned） |
| image-edit | `shelf.delivery/1`（planned） | — |
| image-recipes | — | `channels/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | `truth/1`（planned） | `ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`client.facts/1`（planned） |
| shared | — | `ads.capabilities/1`（planned）、`ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`ads.status/1`（planned） |
| shopify | `catalog/1`（planned）、`shop.orders/1`（planned）、`stock.verdict/1`（planned） | `client.facts/1`（planned） |
| video | `shelf.delivery/1`（planned） | `ads.results/2`（planned）、`channels/1`（planned）、`creative.learnings/1`（planned） |
| white-board | `shelf.delivery/1`（planned） | — |

### catalog（产品目录专员（销售用：找客户、收素材和产品事实、制作、交付）（达太 12-08 定为岗位，不归能力层，协议仓裁决 R1））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | `handoff.coverage/1`、`handoff.originals/1` | `client.facts/1`（planned）、`handoff.needs/1`、`source.files/1`（planned） |
| brochure | `brochure.result/1` | `brochure.order/1` |
| image | `image.edit_result/1`（planned） | `image.edit_order/1` |
| image-edit | `image.edit_result/1`（planned） | `image.edit_order/1`（planned） |
| kb | `offering/1`、`source.reads/1`（planned） | `client.facts/1`、`source.files/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### competitor（竞品调研专员（找竞争对手、看他们在投的广告、交出对手名单；挑创意归创意策略；2026-12-12 负责人定为岗位）。能力 ad-library、competitor-research 由它用；人每周存，先不做定时抓取）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| ad-lib-meta | `ads.library/1`（planned） | — |
| ad-library | `ads.library/1`（planned） | — |
| asset | — | `client.facts/1`（planned） |
| company-research | `brand.dealers/1`（planned） | — |
| competitor-research | `search.ranked/1`（planned）、`social.accounts/1`（planned） | `spend.grant/1`（planned） |
| gpu | — | `spend.grant/1`（planned） |
| image | — | `spend.grant/1`（planned） |
| kb | `offering/1`（planned） | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| video | — | `spend.grant/1`（planned） |
| voice | — | `spend.grant/1`（planned） |

### creative-strategist（创意策略专员（看对手在投什么、拆打法、写简报给 image-creative 和 video-creative、复盘）。流程达太 12-15 批准（该仓裁决 R1））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| ad-lib-meta | `ads.library/1`（planned） | — |
| ad-library | `ads.library/1`（planned） | — |
| asset | `handoff.batch/1`（planned） | `client.facts/1`（planned） |
| competitor-research | `competitors.list/1`（planned） | — |
| image | `image.recipe/1`（planned）、`shelf.delivery/1`（planned） | — |
| image-edit | `shelf.delivery/1`（planned） | — |
| image-recipes | `image.recipe/1`（planned） | — |
| kb | `offering/1`（planned） | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| social-lib-instagram | `posts.library/1`（planned） | — |
| video | `recipe/2`（planned）、`shelf.delivery/1`（planned） | `beats/1`（planned） |
| video-recipes | `creative.breakdown/1`（planned）、`recipe/2`（planned） | `beats/1`（planned） |
| white-board | `shelf.delivery/1`（planned） | — |

### douyin-video（抖音内容岗位（达太 12-08 建仓；有流程再开工））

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
| shopify | `catalog/1`（planned）、`promo.calendar/1`（planned）、`shop.orders/1`（planned）、`stock.verdict/1`（planned） | `client.facts/1`（planned） |
| video | `shelf.delivery/1`（planned） | `ads.results/2`（planned）、`channels/1`（planned）、`creative.learnings/1`（planned） |
| white-board | `shelf.delivery/1`（planned） | — |

### image-creative（图片创意专员（image-creatives 里的岗位部分））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| adcopy | — | `adcopy.request/1`（planned） |
| asset | `handoff.inputs/1`（planned）、`handoff.originals/1`（planned） | `client.facts/1`（planned）、`shelf.delivery/1` |
| gpu | `spend.quote/1`（planned） | — |
| image | `image.recipe/1`（planned）、`shelf.delivery/1`（planned）、`spend.quote/1`（planned） | `creative.order/1`（planned）、`image.edit_order/1`（planned） |
| image-edit | `shelf.delivery/1`（planned） | `image.edit_order/1`（planned） |
| image-recipes | `image.recipe/1`（planned） | — |
| kb | `kb.receipts/1`（planned） | `client.facts/1`（planned）、`kb.writes/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| video | `shelf.delivery/1`（planned）、`spend.quote/1`（planned） | `creative.order/1`（planned） |
| voice | `spend.quote/1`（planned） | — |
| white-board | `shelf.delivery/1`（planned） | `creative.order/1`（planned） |

### inbound（Inbound 接线索：查清公司、判断、分给销售（裁决 R13、R17；七条流程负责人 2026-12-19 批准，该仓裁决 R6））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| company-research | `brand.dealers/1`（planned）、`company.profile/1` | `company.lookup/1` |
| kb | — | `client.facts/1`（planned） |
| leads | `company.profile/1`（planned）、`lead.feedback/1`（planned）、`lead.progress/1`（planned）、`lead.verdict/1` | `company.profile/1`（planned）、`lead.feedback/1`（planned）、`lead.progress/1`（planned）、`lead.verdict/1`、`scoring.rules/1` |
| mail | `mail.replies/1`（planned） | `mail.sends/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### meta（Meta 投放专员（最小版，安装名 meta）。2026-12-12 负责人定重建：国家 = 系列、商品 = 组、素材 = 广告，只做投放、停投、报告、客户指令；原来占这个路径的旧仓停用，在 ug/parked/meta）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| ad-lib-meta | `ads.library/1`（planned） | — |
| ad-library | `ads.library/1`（planned） | — |
| adcopy | `adcopy.proposals/1` | `adcopy.request/1`（planned）、`adcopy.review/1`（planned）、`ads.results/2`、`channels/1`、`handoff.batch/1`（planned） |
| amazon-store | `catalog/1`（planned）、`shop.orders/1`（planned）、`stock.verdict/1`（planned） | — |
| asset | `handoff.batch/1`（planned）、`handoff.coverage/1`（planned）、`handoff.inputs/1`（planned）、`handoff.originals/1`（planned） | `ads.demand/1`（planned）、`channels/1`、`client.facts/1`（planned） |
| competitor-research | `social.accounts/1`（planned）、`social.comment_digest/1`（planned）、`social.post_comments/1`（planned） | `spend.grant/1`（planned） |
| gpu | — | `spend.grant/1`（planned） |
| image | `image.recipe/1`（planned）、`shelf.delivery/1` | `ads.demand/1`（planned）、`ads.results/2`、`channels/1`、`creative.learnings/1`（planned）、`spend.grant/1`（planned） |
| image-edit | `shelf.delivery/1` | — |
| image-recipes | `image.recipe/1`（planned） | `channels/1`（planned） |
| kb | `kb.changes/1`（planned）、`kb.receipts/1`（planned） | `client.facts/1`（planned）、`console.page/1`（planned）、`kb.writes/1`（planned） |
| measurement | `customer.value/1`（planned）、`lifecycle.orders/1`（planned）、`lifecycle.sends/1`（planned）、`truth/1`（planned） | `ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`client.facts/1`（planned） |
| shared | — | `ads.capabilities/1`（planned）、`ads.changes/1`（planned）、`ads.results/2`（planned）、`ads.spend/1`（planned）、`ads.status/1`（planned）、`console.page/1`（planned）、`markets.map/1`（planned） |
| shopify | `catalog/1`、`onboard.reads/1`（planned）、`promo.calendar/1`（planned）、`shop.connection/1`（planned）、`shop.costs/1`（planned）、`shop.funnel/1`（planned）、`shop.orders/1`（planned）、`stock.verdict/1`（planned） | `ads.style_signals/1`（planned）、`client.facts/1`（planned）、`markets/1`（planned） |
| video | `adcut.delivery/1`（planned）、`ads.creatives/1`（planned）、`recipe/1`（planned）、`recipe/2`（planned）、`remake.brief/1`（planned）、`shelf.delivery/1`、`vrec.dissect/1`（planned）、`vrec.elements/1`（planned） | `ads.results/2`、`channels/1`、`creative.learnings/1`（planned）、`spend.grant/1`（planned） |
| video-recipes | `recipe/2`（planned） | — |
| voice | — | `spend.grant/1`（planned） |
| white-board | `shelf.delivery/1`（planned） | — |

### metaleads（Meta 线索广告专员（按线索目标投广告：线索数、单条线索成本；meta 的姊妹岗位，meta 管销售目标）。达太 12-14 定，现为脚手架加调研；短名 metaleads，仓名 meta-leads）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | `handoff.batch/1`（planned） | `ads.demand/1`（planned）、`client.facts/1`（planned） |
| competitor-research | — | `spend.grant/1`（planned） |
| gpu | — | `spend.grant/1`（planned） |
| image | `shelf.delivery/1`（planned） | `ads.demand/1`（planned）、`spend.grant/1`（planned） |
| image-edit | `shelf.delivery/1`（planned） | — |
| kb | — | `client.facts/1`（planned）、`console.page/1`（planned）、`kb.writes/1`（planned） |
| leads | `lead.stages/1`（planned） | `inquiries/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shared | — | `console.page/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| video | `shelf.delivery/1`（planned） | `spend.grant/1`（planned） |
| voice | — | `spend.grant/1`（planned） |
| white-board | `shelf.delivery/1`（planned） | — |

### outbound（Outbound 开发客户（原短名 sdr，2026-12-09 改名）；官网询盘不归它，等以后的 inbound 岗位（裁决 R13））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | `handoff.coverage/1`（planned） | `client.facts/1`（planned） |
| company-research | `brand.dealers/1`（planned）、`company.profile/1`、`prospect.list/1`（planned）、`trade.imports/1`（planned） | `company.lookup/1`、`prospect.request/1`（planned） |
| competitor-research | `competitors.list/1`（planned） | — |
| kb | `offering/1`（planned） | `client.facts/1`（planned） |
| leads | `company.profile/1`（planned） | — |
| mail | — | `mail.sends/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### partnerships（达人合作）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### product-selection（选品岗位（仓目前只有 README；达太 12-14 定登记为 planned））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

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
| shopify | `catalog/1`（planned）、`shop.orders/1`（planned） | `client.facts/1`（planned） |
| video | `ads.creatives/1`、`shelf.delivery/1`（planned） | `ads.results/2`、`channels/1`（planned）、`creative.learnings/1`（planned） |
| white-board | `shelf.delivery/1`（planned） | — |

### rednote（小红书内容岗位（达太 12-08 建仓；有流程再开工））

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
| competitor-research | `competitors.list/1`（planned）、`search.ranked/1`（planned） | `spend.grant/1`（planned） |
| gpu | — | `spend.grant/1`（planned） |
| image | — | `spend.grant/1`（planned） |
| kb | `offering/1`、`source.reads/1`（planned） | `client.facts/1`、`kb.writes/1`（planned） |
| leads | — | `inquiries/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | `catalog/1`（planned） | `client.facts/1`（planned） |
| video | — | `spend.grant/1`（planned） |
| voice | — | `spend.grant/1`（planned） |
| website-astro | `inquiry.event/1` | — |

### shorts-video（YouTube Shorts 内容岗位（达太 12-08 建仓；有流程再开工））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### support（客服）

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| amazon-store | `catalog/1`（planned） | — |
| asset | — | `client.facts/1`（planned） |
| competitor-research | `social.post_comments/1` | — |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | `catalog/1` | `client.facts/1`（planned） |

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
| shopify | `catalog/1`（planned）、`shop.orders/1`（planned） | `client.facts/1`（planned） |
| video | `ads.creatives/1`、`shelf.delivery/1`（planned） | `ads.results/2`、`channels/1`（planned）、`creative.learnings/1`（planned） |
| white-board | `shelf.delivery/1`（planned） | — |

### tencent-video（视频号内容岗位（达太 12-08 建仓；有流程再开工））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### tiktok（TikTok 投放专员（达太 12-08 定为计划中的岗位，#45 A；有流程再开工））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | — | `client.facts/1`（planned） |
| kb | — | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |

### tiktok-video（TikTok 内容岗位（达太 12-08 建仓；有流程再开工））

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
| competitor-research | — | `spend.grant/1`（planned） |
| gpu | `gpu.lease/1`（planned）、`spend.quote/1`（planned） | `gpu.order/1`、`spend.grant/1`（planned） |
| image | `image.edit_result/1`（planned）、`shelf.delivery/1`、`spend.quote/1`（planned） | `creative.order/1`（planned）、`image.edit_order/1`、`spend.grant/1`（planned） |
| image-edit | `image.edit_result/1`（planned）、`shelf.delivery/1` | `image.edit_order/1`（planned） |
| kb | — | `client.facts/1` |
| measurement | `creative.score/1`（planned） | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| video | `recipe.slots/1`（planned）、`recipe/1`（planned）、`recipe/2`、`remake.brief/1`、`shelf.delivery/1`、`spend.quote/1`、`video.reuse_result/1`、`vrec.dissect/1`、`vrec.elements/1`、`vrec.sentences/1`（planned） | `beats/1`、`creative.order/1`、`spend.grant/1`（planned）、`video.reuse_order/1` |
| video-recipes | `recipe/2`（planned） | `beats/1`（planned） |
| voice | `spend.quote/1`（planned）、`voice.catalog/1`（planned）、`voice.clone_result/1`（planned）、`voice.result/1`（planned） | `spend.grant/1`（planned）、`voice.clone_order/1`、`voice.order/1` |
| white-board | `shelf.delivery/1`（planned） | `creative.order/1`（planned）、`whiteboard.recipe/1`（planned） |

### website（网站专员（建站后的维护：接站、改站、每日巡检；客户站只由它写，seo、geo 用 site.page_task/1 向它提需求）。达太 12-15 定。短名以前是能力 website，现在叫 website-astro（#185））

| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |
| --- | --- | --- |
| asset | `handoff.coverage/1`（planned） | `client.facts/1`（planned） |
| kb | `offering/1`（planned） | `client.facts/1`（planned） |
| measurement | — | `client.facts/1`（planned） |
| shopify | — | `client.facts/1`（planned） |
| website-astro | `inquiry.event/1`（planned）、`site.pages/1`（planned） | `site.changes/1`（planned） |

## 按能力：收/交清单（D7：第二个岗位用它之前，这一行必须写好）

| 能力 | 交出 | 收入 | 用它的岗位 |
| --- | --- | --- | --- |
| ad-lib-meta | `ads.library/1` | `competitors.list/1` | competitor、creative-strategist、meta |
| ad-library | `ads.library/1` | `competitors.list/1` | competitor、creative-strategist、meta |
| adcopy | `adcopy.findings/1`、`adcopy.proposals/1` | `adcopy.check/1`、`adcopy.request/1`、`adcopy.review/1`、`ads.library/1`、`ads.results/2`、`channels/1`、`handoff.batch/1`、`handoff.inputs/1`、`image.recipe/1`、`offers/1`、`promo.calendar/1`、`recipe/1` | amazon、geo、google、image-creative、meta、qianchuan、tencent、video-creative |
| ai-answers | `ai.answers/1` | `questions.set/1` | geo |
| amazon-api | `amazon.ads/1` | `amazon.changes/1` | amazon |
| amazon-store | `amazon.fees/1`、`amazon.search_terms/1`、`catalog/1`、`shop.orders/1`、`stock.verdict/1` | — | amazon、google、meta、qianchuan、seo、support、tencent |
| asset | `handoff.batch/1`、`handoff.coverage/1`、`handoff.crops/1`、`handoff.ideas/1`、`handoff.inputs/1`、`handoff.originals/1`、`handoff.scenes/1` | `adcopy.proposals/1`、`ads.demand/1`、`catalog/1`、`channels/1`、`client.facts/1`、`handoff.needs/1`、`handoff.scenes/1`、`offering/1`、`reference.handoff/1`、`shelf.delivery/1`、`source.files/1` | amazon、catalog、competitor、creative-strategist、douyin-video、geo、google、image-creative、inbound、meta、metaleads、outbound、partnerships、product-selection、qianchuan、rednote、seo、shorts-video、support、tencent、tencent-video、tiktok、tiktok-video、video-creative、website |
| brochure | `brochure.result/1` | `brochure.order/1` | catalog |
| company-research | `brand.dealers/1`、`company.profile/1`、`prospect.list/1`、`trade.imports/1` | `company.lookup/1`、`prospect.request/1` | competitor、inbound、outbound |
| competitor-research | `competitor.asins/1`、`competitors.list/1`、`reference.handoff/1`、`search.ranked/1`、`social.accounts/1`、`social.comment_digest/1`、`social.post_comments/1` | `ads.library/1`、`offering/1`、`spend.grant/1` | amazon、competitor、creative-strategist、geo、meta、metaleads、outbound、seo、support、video-creative |
| gpu | `gpu.lease/1`、`spend.quote/1` | `gpu.order/1`、`spend.grant/1` | competitor、image-creative、meta、metaleads、seo、video-creative |
| image | `image.edit_result/1`、`image.recipe/1`、`shelf.delivery/1`、`spend.quote/1` | `ads.demand/1`、`ads.library/1`、`ads.results/2`、`catalog/1`、`channels/1`、`creative.learnings/1`、`creative.order/1`、`gpu.lease/1`、`handoff.crops/1`、`handoff.ideas/1`、`handoff.inputs/1`、`handoff.originals/1`、`handoff.scenes/1`、`image.edit_order/1`、`promo.calendar/1`、`spend.grant/1` | amazon、catalog、competitor、creative-strategist、google、image-creative、meta、metaleads、qianchuan、seo、tencent、video-creative |
| image-edit | `image.edit_result/1`、`shelf.delivery/1` | `image.edit_order/1` | amazon、catalog、creative-strategist、google、image-creative、meta、metaleads、qianchuan、tencent、video-creative |
| image-recipes | `image.recipe/1` | `ads.library/1`、`channels/1`、`posts.library/1` | amazon、creative-strategist、google、image-creative、meta、qianchuan、tencent |
| kb | `handoff.needs/1`、`kb.changes/1`、`kb.receipts/1`、`offering/1`、`source.reads/1` | `client.facts/1`、`console.page/1`、`kb.writes/1`、`source.files/1` | amazon、catalog、competitor、creative-strategist、douyin-video、geo、google、image-creative、inbound、meta、metaleads、outbound、partnerships、product-selection、qianchuan、rednote、seo、shorts-video、support、tencent、tencent-video、tiktok、tiktok-video、video-creative、website |
| leads | `company.profile/1`、`lead.feedback/1`、`lead.progress/1`、`lead.stages/1`、`lead.verdict/1` | `company.profile/1`、`inquiries/1`、`lead.feedback/1`、`lead.progress/1`、`lead.verdict/1`、`scoring.rules/1` | inbound、metaleads、outbound、seo |
| mail | `mail.replies/1` | `mail.sends/1` | inbound、outbound |
| measurement | `creative.score/1`、`customer.value/1`、`lifecycle.orders/1`、`lifecycle.sends/1`、`truth/1` | `ads.changes/1`、`ads.results/2`、`ads.spend/1`、`client.facts/1`、`shop.cohorts/1`、`shop.orders/1` | amazon、catalog、competitor、creative-strategist、douyin-video、geo、google、image-creative、inbound、meta、metaleads、outbound、partnerships、product-selection、qianchuan、rednote、seo、shorts-video、support、tencent、tencent-video、tiktok、tiktok-video、video-creative、website |
| shared | — | `ads.capabilities/1`、`ads.changes/1`、`ads.results/2`、`ads.spend/1`、`ads.status/1`、`console.page/1`、`markets.map/1`、`onboard.reads/1` | amazon、google、meta、metaleads、qianchuan、tencent |
| shopify | `catalog/1`、`markets.map/1`、`offers/1`、`onboard.reads/1`、`promo.calendar/1`、`shop.cohorts/1`、`shop.connection/1`、`shop.costs/1`、`shop.funnel/1`、`shop.orders/1`、`stock.verdict/1` | `ads.style_signals/1`、`client.facts/1`、`handoff.originals/1`、`markets/1`、`offering/1` | amazon、catalog、competitor、creative-strategist、douyin-video、geo、google、image-creative、inbound、meta、metaleads、outbound、partnerships、product-selection、qianchuan、rednote、seo、shorts-video、support、tencent、tencent-video、tiktok、tiktok-video、video-creative、website |
| social-lib-instagram | `posts.library/1` | — | creative-strategist |
| video | `adcut.delivery/1`、`ads.creatives/1`、`handoff.needs/1`、`recipe.slots/1`、`recipe/1`、`recipe/2`、`remake.brief/1`、`shelf.delivery/1`、`spend.quote/1`、`video.reuse_result/1`、`vrec.dissect/1`、`vrec.elements/1`、`vrec.sentences/1` | `ads.library/1`、`ads.results/2`、`beats/1`、`catalog/1`、`channels/1`、`creative.learnings/1`、`creative.order/1`、`gpu.lease/1`、`handoff.inputs/1`、`handoff.originals/1`、`image.edit_result/1`、`promo.calendar/1`、`recipe/1`、`social.comment_digest/1`、`social.post_comments/1`、`spend.grant/1`、`video.reuse_order/1`、`voice.catalog/1`、`voice.result/1` | amazon、competitor、creative-strategist、google、image-creative、meta、metaleads、qianchuan、seo、tencent、video-creative |
| video-recipes | `creative.breakdown/1`、`recipe/2` | `ads.library/1`、`beats/1`、`posts.library/1` | creative-strategist、meta、video-creative |
| voice | `spend.quote/1`、`voice.catalog/1`、`voice.clone_result/1`、`voice.result/1` | `gpu.lease/1`、`spend.grant/1`、`voice.clone_order/1`、`voice.order/1` | competitor、image-creative、meta、metaleads、seo、video-creative |
| website-astro | `inquiry.event/1`、`site.pages/1` | `site.changes/1` | seo、website |
| white-board | `image.edit_order/1`、`shelf.delivery/1` | `creative.order/1`、`image.edit_result/1`、`voice.catalog/1`、`voice.result/1`、`whiteboard.recipe/1` | amazon、creative-strategist、google、image-creative、meta、metaleads、qianchuan、tencent、video-creative |
