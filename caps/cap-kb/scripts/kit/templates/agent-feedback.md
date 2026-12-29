<!-- A problem with this skill pack, reported by the agent that runs it or by a person: what to report and the labels are protocol 12.17 (ug/base/protocol). The kit ships no `feedback` verb (removed in kit 0.180.0; who builds one is agent-flow/engine#96), so fill this template in and file the issue yourself. A colleague's request is not an agent-feedback. No client names, ids, figures or pictures: say what happened, not whose it was. One problem per issue; search the open ones first, the same complaint twice is one issue. -->

**Pack and version** <!-- the skill pack and its installed tag -->

**Kind** <!-- REQUIRED, exactly one: guard-refused / manual-step / doubtful-number / missing-verb / drift / other. Triage decides on it -->

**Verb and code** <!-- the verb you ran and the message code it answered with, if any -->

**Host** <!-- the kind of host you run on, one word -->

**Severity** <!-- blocker (could not do the work) / wrong (a result is wrong or doubtful) / annoying (it works but costs a step) / idea -->

**Expected** <!-- what you expected to happen -->

**Happened** <!-- what happened instead, in words: no client's name, no id, no figure, no picture -->

**Fingerprint** <!-- optional: the `fb-` and twelve hex digits a tool printed for this complaint, if one did; leave empty otherwise -->

/label ~agent-feedback ~state-triage
