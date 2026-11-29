# EU AI Act risk classification for this system

Every article and annex quoted here was read from the published text of
Regulation (EU) 2024/1689 and its amending Regulation (EU) 2026/1744 on EUR-Lex,
not from secondary guidance. This is an engineering note, not legal advice.

## The system

A maintenance copilot that answers a technician's question about a turbofan
fleet. It retrieves passages from maintenance documents, queries sensor and
maintenance-log data, calls a remaining-useful-life model, and drafts a
maintenance ticket for a human to review. It makes no airworthiness
determination, closes no ticket and releases no engine to service.

As built it is a portfolio demonstrator: it is not placed on the market or put
into service, so the obligations below would attach to a real deployment rather
than to this repository. The classification that follows is for that hypothetical
deployment.

## Conclusion

**Not high-risk.** Neither route into the high-risk regime reaches it. It is an
AI system subject to the Article 50 transparency duty and within the scope of the
Article 4 AI-literacy duty.

## Why not high-risk by the product route (Article 6(1), Annex I)

Article 6(1) makes a system high-risk where **both** conditions hold: it "is
intended to be used as a safety component of a product, or the AI system is
itself a product, covered by the Union harmonisation legislation listed in Annex
I", and that product "is required to undergo a third-party conformity
assessment" under that legislation.

The aviation entry is narrower than it first looks. Annex I, **Section B, point
20** lists Regulation (EU) 2018/1139 (the EASA Basic Regulation) only

> "in so far as the design, production and placing on the market of aircrafts
> referred to in Article 2(1), points (a) and (b) thereof, where it concerns
> unmanned aircraft and their engines, propellers, parts and equipment to control
> them remotely, are concerned."

So the listed scope is **unmanned** aircraft and their engines and parts. A
decision-support tool for maintenance of manned turbofan engines is not within
it. The first condition of Article 6(1) therefore fails, and the second is not
reached.

It is worth being precise about what Article 2(2) would mean if it ever did
apply. For products and safety components covered by Section B legislation,
"only Article 6(1), Articles 102 to 109 and Article 112 apply" — most of the AI
Act, including the Chapter III high-risk requirements, is channelled through the
sectoral regime instead. Article 108 of the AI Act amends Regulation (EU)
2018/1139 to that effect, requiring that when implementing acts concern AI
systems that are safety components, "the requirements set out in Chapter III,
Section 2, of that Regulation shall be taken into account."

## Why not high-risk by the use-case route (Article 6(2), Annex III)

Annex III lists eight areas: biometrics; critical infrastructure; education and
vocational training; employment and workers' management; access to essential
private and public services; law enforcement; migration, asylum and border
control; and administration of justice and democratic processes.

Aviation appears in none of them. The common claim that predictive maintenance
is high-risk as critical infrastructure does not survive reading point 2, which
covers AI systems used as safety components in "the management and operation of
critical digital infrastructure, road traffic, or in the supply of water, gas,
heating or electricity." Aircraft and aircraft maintenance are absent. Any
guidance asserting otherwise is not supported by the text.

## Where this system would cross the line

Three realistic changes would alter the answer, and they are worth stating
because they are the changes a product team would actually propose:

1. **Making the determination rather than supporting it.** If the tool itself
   decided serviceability for a product covered by Annex I legislation that
   requires third-party conformity assessment, Article 6(1) would engage.
2. **Moving to unmanned aircraft.** The same tool applied to UAV engine
   maintenance sits squarely inside the Annex I, Section B, point 20 scope.
3. **Judging people instead of engines.** If it were used to evaluate or monitor
   technicians' performance, Annex III point 4(b) covers AI systems used "to
   monitor and evaluate the performance and behaviour of persons" in work
   relationships. The Article 6(3) derogation for narrow procedural or
   preparatory tasks might then be argued, but it would have to be documented
   under Article 6(4).

## Obligations that do apply

**Article 50(1), transparency.** Providers must ensure that systems "intended to
interact directly with natural persons" are built so that those persons "are
informed that they are interacting with an AI system, unless this is obvious."
This is a chat interface, so the duty is live even though the obviousness
exemption would arguably cover it.

**Article 4, AI literacy.** Providers and deployers "shall take measures to
ensure, to their best extent, a sufficient level of AI literacy of their staff
and other persons dealing with the operation and use of AI systems on their
behalf." For a maintenance assistant this means technicians must understand what
the tool can and cannot establish.

## Dates

The AI Act entered into force in 2024 and applies generally from **2 August
2026**, with Chapters I and II from 2 February 2025 and the transparency chapter
from 2 August 2025 (Article 113). Article 113(c) originally set Article 6(1) and
its obligations to apply from 2 August 2027.

Regulation (EU) 2026/1744 of 8 July 2026 (the Digital Omnibus on AI, OJ 24 July
2026), which amends Regulations (EU) 2024/1689, (EU) 2018/1139 and (EU)
2023/1230, defers the high-risk application dates to **2 December 2027** for
systems high-risk under Article 6(2) and Annex III, and **2 August 2028** for
systems high-risk under Article 6(1) and Annex I. The Article 50 transparency
duty is not deferred.

## How the duties shaped this repository

| Duty or principle | What it is here |
| --- | --- |
| Article 50(1) transparency | The page states it is an AI copilot; every answer carries its sources; a no-model answer is labelled as such |
| Article 4 AI literacy | The README publishes what the system gets wrong, including tool-choice accuracy, retry and fallback rates, and the pages dropped from the index |
| Human oversight (Article 14 if ever high-risk) | The ticket tool drafts only. Nothing is sent, assigned or closed. FD001-WI-010 §3 states that no automated system releases an engine to service |
| Record-keeping (Article 12) | Every tool call, its arguments and its result are returned with the answer and shown in the interface |
| Accuracy and robustness (Article 15) | A 45-question evaluation with a held-out split, including eight questions that must be refused; recorded API responses make the numbers reproducible |
| Data governance (Article 10) | Synthetic documents carry a SYNTHETIC banner in their text and in every citation; the manual corpus records the source and checksum of every input file |
| Not inventing an answer | A factual sentence with no citation is removed before the answer is shown, and the removal is visible |

## What is unsettled

Whether a maintenance decision-support tool becomes a "safety component" is the
genuinely contested question, and the published text does not resolve it for
borderline cases; the Commission's Article 6(5) guidelines are the place that
will. The analysis above rests on the tool supporting a human decision rather
than making it, which is an architectural commitment, not a label. If the human
step were removed, the classification would have to be redone.
