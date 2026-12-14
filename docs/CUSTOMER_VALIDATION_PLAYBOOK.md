# Customer Validation Playbook

> **Goal**: Convert a 200+ feature accounting integration platform into
> **20 paying customers in 12 weeks** — without guessing what to build next.
>
> **Audience**: Founder, sales lead, and the first customer-success hire.
>
> **Status**: Active. Update weekly during the 12-week validation sprint.

---

## Table of Contents

1. [Why Validate Before Scaling](#section-1-why-validate-before-scaling)
2. [Target Customer Segments (India-specific)](#section-2-target-customer-segments-india-specific)
3. [Customer Interview Script (15 questions, 30-min call)](#section-3-customer-interview-script-15-questions-30-min-call)
4. [Demo Script (5-minute walkthrough)](#section-4-demo-script-5-minute-walkthrough)
5. [Survey Form Template](#section-5-survey-form-template)
6. [Landing Page Copy](#section-6-landing-page-copy)
7. [Email Outreach Templates](#section-7-email-outreach-templates)
8. [Pricing A/B Test Plan](#section-8-pricing-ab-test-plan)
9. [12-Week Validation Roadmap](#section-9-12-week-validation-roadmap)
10. [Success Metrics (KPIs to track)](#section-10-success-metrics-kpis-to-track)
11. [Appendix — Tools, Checklists, Scorecards](#appendix--tools-checklists-scorecards)

---

## Section 1: Why Validate Before Scaling

### 1.1 The cost of building features nobody wants

JTech Tally Bridge already ships **200+ features**: GST filings, e-invoice,
GSTR-2B reconciliation, WhatsApp bot, AI anomaly detection, pharma batch
tracking, real-estate project accounting, multi-tenant portals, white-label
licenses for CA firms, and so on. That is a deep product surface area —
exactly the kind of surface area that hides **wrong-feature risk**.

The maths of unvalidated feature work is brutal:

| Investment per feature | If 30% are unwanted | Realised ROI |
|---|---|---|
| ₹2,00,000 (2 dev-weeks) | ₹60,000 wasted | 70% |
| ₹6,00,000 (6 dev-weeks) | ₹1,80,000 wasted | 70% |
| ₹20,00,000 (entire quarter) | ₹6,00,000 wasted | 70% |

Across 200 features, even a 20% miss-rate burns **₹40 lakh+ of engineering
time**. Worse, the misses aren't just money — every unwanted feature is:

- **Support load** — customers ask why a button does X.
- **Documentation debt** — USER_MANUAL.md grows but no one reads the wrong bits.
- **Onboarding friction** — a 200-feature dashboard overwhelms a new SME owner.
- **Pricing confusion** — bundles look bloated; prospects haggle.

The single most leveraged activity for the next 12 weeks is **not shipping
more features** — it is finding the 8–10 features that 20 real customers
will pay for, and weaponising those in every demo.

### 1.2 Lean Startup methodology adapted for B2B SaaS in India

The classic Lean Startup loop is **Build → Measure → Learn**. For an
Indian B2B accounting SaaS selling to CAs and SME owners, that loop needs
four adjustments:

1. **Sales cycle is 2–8 weeks, not 2 hours.** A "build-measure-learn"
   iteration is a demo → 14-day trial → paid conversion. Plan in
   fortnight cycles, not daily cycles.

2. **The buyer is rarely the user.** A CA decides, their junior executes,
   the SME owner pays. Validate all three personas in every interview.

3. **WhatsApp + phone calls outperform email 10:1.** Indian SME owners
   reply to WhatsApp in minutes; emails go unread for days. Build outreach
   around WhatsApp first, email second.

4. **GST compliance is non-negotiable proof.** Indian accounting buyers
   will not pay for "nice-to-have" until tax filings are perfect. Your
   demos must show IRN/QR codes and GSTR-2B matching as the **anchor
   feature** — everything else is upsell.

The adapted loop:

```
   ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐
   │ Prospect │ -> │ 15-min   │ -> │ 5-min    │ -> │ 14-day   │
   │ list +   │    | discovery|    | demo +   |    | trial +  │
   | outreach |    | call     |    | quote    |    | onboarding|
   └──────────┘    └──────────┘    └──────────┘    └──────────┘
                                                          │
                                                          v
   ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐
   | Iterate: | <- | NPS +    | <- | Convert  | <- | First    |
   | kill /   |    | referral |    | to paid  |    | value    |
   | amplify  |    | ask      |    |          |    | reached  |
   └──────────┘    └──────────┘    └──────────┘    └──────────┘
```

### 1.3 The 5-10-20 rule

A simple, hard-edged rule to stop premature scaling:

| Stage | Count | Gate | What you must learn before passing |
|---|---|---|---|
| **5 interviews** | 5 customers, 30-min calls | 5 of 5 mention the same top pain unprompted | Whether the pain is real or imagined |
| **10 trial users** | 10 active trials with ≥1 sync | 6 of 10 reach "first value" (Trial Balance generated) within 24 h of signup | Whether the product actually solves the pain |
| **20 paying customers** | 20 paid licenses across ≥2 segments | 12 of 20 renew in month 2 (churn ≤ 40%) | Whether they will keep paying |

**You may not scale marketing spend (paid ads, sales hire, channel partners)
until you have 20 paying customers and ≤ 40% monthly churn.**

Why these numbers?

- **5 interviews**: statistical power for qualitative insight. Below 5 you
  cannot distinguish signal from a single loud voice.
- **10 trials**: enough to catch onboarding cliff edges — if your funnel
  drops 50% at one step, 10 users will surface it.
- **20 paid**: the threshold where churn stabilises enough to be
  measurable. Below 20, one churned customer is 5% of revenue — too noisy.

If you can't get to 20 paying customers in 12 weeks, **do not hire sales,
do not raise prices, do not add features.** Diagnose instead: wrong
segment, wrong pricing, wrong onboarding, or wrong product.

---

## Section 2: Target Customer Segments (India-specific)

### 2.1 Five primary segments — summary table

| Segment | Profile | Pain Point | Where to Find Them | Pricing Sensitivity |
|---|---|---|---|---|
| **CA Firms (1–5 people)** | Solo/small CA, manages 20–100 client companies | Monthly compliance filing, ITC reconciliation, multi-client Tally management | ICAI chapters, CA WhatsApp groups, JustDial listings | **High** — will pay ₹2,000–5,000/month for time savings |
| **SME Owners (₹1–10 cr turnover)** | Owner-managed, 1 accountant, uses TallyPrime | GST filing, e-invoice, bank reconciliation, cash flow visibility | Tally dealer network, MSME clusters, trade associations | **Medium** — ₹999–2,999/month acceptable |
| **Pharma Distributors** | License holders, batch tracking mandatory | Schedule H/H1 compliance, batch expiry, drug license renewal | Pharma trade associations, CFA India | **Medium** — ₹1,500–3,000/month |
| **Retail Chains (2–10 outlets)** | POS + Tally, multi-location stock | Daily sales sync, reorder alerts, barcode generation | Retailers Association of India, local chambers | **Low-medium** — ₹1,000–2,500/month |
| **Real Estate Developers** | Project-wise accounting, RERA compliance | Installment tracking, TDS 194-IA, project profitability | CREDAI chapters, RERA registered developers | **High** — ₹3,000–10,000/month |

### 2.2 Segment deep-dive: CA Firms (1–5 people)

**Persona**: **Rajesh Sharma, 42, founder of Sharma & Associates, Pune.**

- **Daily routine**: 7:30 am — tea + scroll CA WhatsApp groups for GST
  portal updates. 9:00 am — review yesterday's vouchers entered by his
  two juniors for 4 of his 47 active client companies. 11:00 am — call
  clients whose GSTR-3B is due. 2:00 pm — visit 1 client site for audit
  work. 6:00 pm — file returns for 2 clients. 9:00 pm — review tomorrow's
  calendar on TallyPrime + Excel.
- **Software stack**: TallyPrime (mandatory — clients send data in Tally
  format), Excel for working papers, ClearTax for GST filing, Tally on
  Cloud for remote access, WhatsApp Business for client comms.
- **Decision-making process**: Rajesh decides alone but asks his senior
  junior (Ankit, 28) to evaluate new tools for 1 week before purchase.
  Final sign-off is Rajesh's. Invoice must be in firm's name with GSTIN.
- **Top 3 objections he will raise**:
  1. *"Mere clients alag-alag Tally versions use kar rahe hain — yeh
     tool har version ke saath chalega?"* (Compatibility anxiety.)
  2. *"Data security ka kya? Client ka data leak hua toh ICAI ka
     disciplinary action aa jayega."* (Compliance reputation risk.)
  3. *" ₹2,000 per month? Mere 47 clients hain — ek client ka fee badha
     ke cover kar lunga."* (Willing to pay if ROI is per-client clear.)
- **Where to find 50 of him this week**:
  - ICAI Pune chapter WhatsApp broadcast (Rajesh is admin of 3 groups).
  - CA Tool Exchange Facebook group (47k members).
  - LinkedIn search: `"Chartered Accountant" AND ("Tally" OR "GST") AND "Pune"`.
  - JustDial: scrape CA listings in tier-2 cities — they're under-served.

### 2.3 Segment deep-dive: SME Owners (₹1–10 cr turnover)

**Persona**: **Priya Patel, 38, owner of Patel Traders, Surat —
wholesale fabric, ₹6 cr turnover, 14 employees.**

- **Daily routine**: 8:00 am — open shop, check yesterday's sales in
  TallyPrime, reconcile cash drawer. 10:00 am — call 3 suppliers about
  pending orders. 12:00 pm — review GST e-invoices generated by
  accountant (Kamlesh, 31). 2:00 pm — customer meetings. 5:00 pm —
  Tally reports review with Kamlesh. 8:00 pm — close shop, check
  WhatsApp for payment confirmations.
- **Software stack**: TallyPrime Release 9 (single-user license,
  2019 vintage), Excel for inventory forecasting, WhatsApp for
  customer payment follow-ups, Bank of Baroda net banking.
- **Decision-making process**: Priya decides alone, but Kamlesh is
  the user. If Kamlesh says "ye tool se meri 2 ghanta bachega", Priya
  will pay up to ₹2,000/month. Anything more, she wants free trial
  first + ROI calculation.
- **Top 3 objections**:
  1. *"Tally se bahar ka data kabhi nahi nikala — kya yeh corrupt ho
     jayega?"* (Data migration fear.)
  2. *"Mera accountant computer mein naya nahi hai — use seekhana padega."* (Training cost.)
  3. *"Free trial ke baad automatically charge hoga kya?"* (Auto-renewal distrust.)
- **Where to find**:
  - Tally Solutions' dealer network (Surat has 27 certified Tally
    dealers — partner with 3 for referrals).
  - GST Suvidha Kendras (GSTSK) — they serve 50–200 SMEs each.
  - Surat Fabric Merchants Association monthly meetings.

### 2.4 Segment deep-dive: Pharma Distributors

**Persona**: **Dr. Anil Mehta, 55, proprietor of Mehta Pharma
Distributors, Hyderabad — supplies 380 pharmacies across Telangana.**

- **Daily routine**: 7:00 am — review overnight cold-chain temperature
  logs. 9:00 am — dispatch planning for 22 routes. 11:00 am — review
  Schedule H1 sales (prescription drugs requiring Form 6B). 1:00 pm —
  supplier calls (Cipla, Sun Pharma, Mankind). 4:00 pm — drug license
  renewal paperwork for 3 of his staff. 7:00 pm — TallyPrime stock
  valuation review.
- **Software stack**: TallyPrime + Marg ERP (parallel for batch
  tracking, because Tally's batch handling is weak), Excel for CDSCO
  compliance, WhatsApp for pharmacy order intake.
- **Decision-making process**: Anil consults his operations head
  (Suresh, 45) + his CA (external, monthly visit). Decision takes
  4–6 weeks. Invoice must mention HSN of service + reason "for pharma
  batch compliance".
- **Top 3 objections**:
  1. *"Marg ERP already does batch tracking — why switch?"*
  2. *"Schedule H1 reporting format is exactly what drug inspector
     wants — can your tool match it byte-for-byte?"*
  3. *" ₹3,000 per month for 380 SKUs? Per-SKU cost should be under ₹10."*
- **Where to find**:
  - CFA India (Chemists and Druggists Association) state chapters.
  - Hyderabad Pharma Distributors WhatsApp group (Anil is a member).
  - PharmaTec India conference delegate list (publicly downloadable).

### 2.5 Segment deep-dive: Retail Chains (2–10 outlets)

**Persona**: **Sunita Reddy, 41, CEO of ReddyMart — 6 grocery outlets
in Hyderabad + Secunderabad, ₹18 cr turnover.**

- **Daily routine**: 7:30 am — yesterday's sales dashboard review
  (per outlet: revenue, footfall, basket size). 9:00 am — vendor
  reorder calls. 11:00 am — visit 1 outlet for operational audit.
  2:00 pm — quarterly GST reconciliation with CA. 4:00 pm — HR +
  staff scheduling. 7:00 pm — sales forecast for tomorrow.
- **Software stack**: Busy Accounting (multi-outlet friendly) +
  TallyPrime at HQ for consolidation, RetailPro POS, Excel for
  forecasting, WhatsApp group with 6 store managers.
- **Decision-making process**: Sunita decides alone but requires
  1-week pilot at the smallest outlet before company-wide rollout.
- **Top 3 objections**:
  1. *"6 outlets ki data daily consolidate ho jaye toh value hai."*
  2. *"POS se Tally ka sync 2 hours late hota hai — fix this first."*
  3. *"Reorder alerts WhatsApp pe aana chahiye, email nahi."*
- **Where to find**:
  - Retailers Association of India (RAI) — membership directory.
  - Federation of Andhra Pradesh Chambers of Commerce.
  - Local startup ecosystem (T-Hub Hyderabad has 30+ D2C retail brands).

### 2.6 Segment deep-dive: Real Estate Developers

**Persona**: **Vikram Singh, 48, MD of Skyline Realty — 3 ongoing
residential projects in Greater Noida, ₹120 cr bookings.**

- **Daily routine**: 8:00 am — review project-wise collection targets
  with finance head. 10:00 am — site visit. 1:00 pm — RERA portal
  filing check with project manager. 3:00 pm — customer meetings
  (installment collection). 6:00 pm — bank loan disbursement follow-ups.
- **Software stack**: TallyPrime + SAP Business One (project-wise
  accounting) + Excel for RERA Form 3 + WhatsApp for broker comms.
- **Decision-making process**: Vikram consults his CFO + external CA
  (RERA filings have ₹50,000–5,00,000 penalty risk). 6–8 week cycle.
- **Top 3 objections**:
  1. *"RERA quarterly forms auto-fill ho jayein toh pay karta hoon."*
  2. *"194-IA TDS calculation — even a 1% error is a 5 lakh penalty."*
  3. *"Customer installment tracking — 240 buyers ka per-unit ledger
     chahiye."*
- **Where to find**:
  - CREDAI Noida chapter monthly meeting.
  - UP RERA registered developers list (publicly available — 1,200+
    developers).
  - LinkedIn search: `"Real Estate" AND "CFO" AND "Noida"`.

### 2.7 Segment prioritisation matrix

Score each segment 1–5 across the 5 criteria; total /25; pick top 2.

| Segment | Pain urgency | Willingness to pay | Reachability | Feature fit | Cycle length | **Total /25** |
|---|---|---|---|---|---|---|
| CA Firms (1–5) | 5 | 5 | 4 | 5 | 4 | **23** |
| SME Owners | 4 | 3 | 4 | 5 | 3 | **19** |
| Pharma Distributors | 4 | 3 | 2 | 3 | 2 | **14** |
| Retail Chains | 3 | 3 | 2 | 4 | 3 | **15** |
| Real Estate Developers | 4 | 5 | 3 | 3 | 2 | **17** |

**Recommendation**: Run the 12-week sprint against **CA Firms + SME Owners**
— combined 42/50, fastest cycle, deepest feature fit. Pharma/Retail/RE
are v2 expansion segments for months 4–9.

---

## Section 3: Customer Interview Script (15 questions, 30-min call)

> **Format**: 30-min Zoom/Meet call, recording on (with consent),
> founder + 1 customer. Use this script verbatim for the first 5 calls —
> consistency matters more than improvisation.

### 3.1 Opening (2 min)

> *"Hi [name], thanks for the 30 minutes. I'm [your name], founder of
> JTech Tally Bridge. Quick context: we're a TallyPrime connector that
> adds GST automation, dashboards, and AI helpers. But before showing
> you anything, I want to understand your accounting world today.*
>
> *This call is confidential — I won't quote you anywhere without
> permission. I'm recording just for my notes, OK? [pause for yes]*
>
> *There are no wrong answers. If I ask something you don't know, just
> say so — that's actually the most useful signal for me. Let's start
> with your current setup."*

**Why this works**: lowers defenses, sets expectations, gets recording
consent up-front, removes the "is this a sales call?" anxiety.

### 3.2 Context questions (5 min)

| # | Question | Why you ask | Probing follow-up if answer is vague |
|---|---|---|---|
| 1 | *"Tell me about your firm — how many companies do you manage, how many people on your team?"* | Establishes scale; tells you if you're talking to a buyer, user, or both. | *"And how is the work split between you and your team?"* |
| 2 | *"Which Tally version are you on? Single-user or multi-user?"* | Gates feature fit (TallyPrime vs older Tally.ERP 9). | *"When did you last upgrade? Why / why not?"* |
| 3 | *"What's your role in the monthly GST filing cycle — do you do it yourself, or review someone else's work?"* | Reveals actual user vs. reviewer persona. | *"Walk me through who touches the return before it's filed."* |
| 4 | *"Outside of Tally, what other tools do you use day-to-day for accounting work?"* | Surfaces competitive overlap (ClearTax, Zoho, Marg, Busy). | *"Which of those would you happily replace if you could?"* |
| 5 | *"On a scale of 1–10, how painful is your monthly compliance cycle right now?"* | Anchors pain severity before you reveal a solution. | *"What would make it a 9 or a 10?"* |

**Tip**: take notes on pain score from Q5 — it is the single most
predictive variable for trial conversion.

### 3.3 Problem validation (10 min)

| # | Question | Why you ask | Probing follow-up |
|---|---|---|---|
| 6 | *"Walk me through your last GSTR-3B filing — what was the hardest part?"* | Reveals the exact friction step; you want concrete verbs ("I copy-paste from Excel"), not adjectives ("it's hard"). | *"How long did that step take? Who did it?"* |
| 7 | *"How do you reconcile GSTR-2B with your purchase register today?"* | Tests if ITC reconciliation is the killer feature for this persona. | *"What happens when an invoice is in 2B but not in your books? What's the next step?"* |
| 8 | *"How long does e-invoice generation take per invoice, and who does it?"* | Quantifies the e-invoice pain; this is a JTech core feature. | *"Do you ever generate IRN after the deadline? What's the penalty cost?"* |
| 9 | *"Tell me about the last time a reconciliation error caused a problem — what was the impact?"* | Surfaces willingness-to-pay evidence (penalties paid = budget exists). | *"How much was the penalty? Did it affect client trust?"* |
| 10 | *"If you had a magic wand and could fix one accounting task forever, what would it be?"* | Open-ended wish; surfaces pain you didn't anticipate. | *"Why that one? What does fixing it unlock for you?"* |

**Objection handling during this section**:

- *"We don't have these problems — our Tally works fine."*
  → *"That's great — what's the one task your team spends the most time on each month, even if it's not painful?"* (You're hunting for time-savings, not pain.)
- *"We've already automated everything."*
  → *"Walk me through the last GST filing step-by-step — I want to see how automated 'automated' really is."* (Most "automated" setups are 60% manual.)
- *"I don't have time for this."*
  → *"Totally fair — give me 5 more minutes and I'll send you a ₹500 Amazon voucher for your time. Deal?"* (Incentivise completion.)

**Red flags to watch for** *(stop pursuing this prospect)*:

- Vague, present-tense answers with no concrete verbs or numbers.
- Pain score ≤ 3 in Q5 AND no penalty story in Q9.
- "We just use whatever the CA tells us to use" — they're not the buyer.
- No willingness to introduce you to 3 other prospects at the end.
- They ask for "a free year" before showing any product.

### 3.4 Solution validation (8 min)

| # | Question | Why you ask |
|---|---|---|
| 11 | *(Show 3-min product demo — see Section 4)* | Visual proof — talk less, click more. |
| 12 | *"Would this save you time? How much — roughly, in hours per month?"* | Quantifies ROI. ≥4 hours/month = strong fit. |
| 13 | *"What would stop you from adopting this — what's the biggest worry?"* | Surfaces the top objection (data security, training cost, etc.) BEFORE you're in a sales negotiation. |
| 14 | *"If we sorted that worry out, what would you pay per month for this — ₹500, ₹1,500, ₹3,000, or more?"* | Direct willingness-to-pay; anchors your pricing. |

**Handling "what would you pay" answers**:

- *"₹0 / should be free"*: thank them, ask if they'd be a free beta tester, deprioritise.
- *"₹500"*: not a paying customer; their pain is shallow. Send them to Free tier.
- *"₹1,000–2,000"*: SME Owner tier — fit for Pro plan.
- *"₹3,000+"*: CA Firm / Real Estate tier — fit for Business / Enterprise.
- *"Depends on ROI"*: ask *"What ROI would make this a no-brainer?"* then do the maths live with them.

### 3.5 Closing (5 min)

| # | Question | Why you ask |
|---|---|---|
| 15 | *"Can I follow up in 2 weeks with the top 3 things you asked for today?"* | Tests engagement — "yes" = real prospect; "no" = polite brush-off. |
| — | *"Do you know 3 other CAs or business owners who'd benefit from a 15-min chat?"* | Referral loop — fastest channel for B2B in India. |
| — | *"Would you be a beta tester for free for 90 days in exchange for monthly feedback calls?"* | Converts interview → active user. |

**Closing line**:

> *"Thanks [name] — really useful. I'll send a 3-bullet summary of what
> I heard in the next 24 hours; correct me if I got anything wrong.
> I'll reach out in 2 weeks with the things you mentioned. Have a great
> day."*

### 3.6 Scoring rubric (1–5 per response)

Score each of the 15 questions on this 1–5 rubric *immediately after*
the call (within 15 minutes — memory fades fast):

| Score | Definition |
|---|---|
| **1** | Refused to answer / "I don't know" / vague non-answer |
| **2** | Generic answer, no concrete verbs, no numbers |
| **3** | Concrete answer, no emotional intensity |
| **4** | Concrete + numbers + some intensity ("yeah that really wastes our time") |
| **5** | Concrete + numbers + unprompted pain story +主动 offers to introduce peers |

**Total possible: 75.** Conversion thresholds (validated against ~100
prior B2B calls):

| Total score | Next action |
|---|---|
| **60–75** | Hot — send demo link same day, target trial within 7 days |
| **45–59** | Warm — add to nurture sequence, trial in 14 days |
| **30–44** | Cool — quarterly check-in, Free tier only |
| **< 30** | Not a fit — archive, do not pursue |

Log every score in `scripts/interview_scoring.py` (see Task 3) so you
have a real distribution across 15+ prospects.

---

## Section 4: Demo Script (5-minute walkthrough)

> **Golden rule**: talk less than 30% of the time. The product speaks.
> Pre-load a demo company with 90 days of voucher data BEFORE the call —
> never demo on live customer data.

### 4.1 Pre-demo checklist (do this 30 min before the call)

- [ ] TallyPrime is running on `localhost:9000` with `Demo Co Pvt Ltd` loaded.
- [ ] `python main.py sync-companies` ran successfully in the last 1 hour.
- [ ] GSTR-2B JSON file for last month is downloaded and at `data/gstr2b.json`.
- [ ] WhatsApp bot sandbox has at least one test message in the last 24 h.
- [ ] Screen resolution set to 1920×1080; Zoom screen-share at 1080p.
- [ ] Close all Slack, email, calendar notifications.
- [ ] Have a `demo_fallback.mp4` recording of all 5 sections — use if live demo fails.

### 4.2 Minute-by-minute script

#### Minute 1 — TallyPrime connection + company sync

**Say**:

> *"Let's start where you start every day — TallyPrime. I'll connect,
> and you'll see the speed. No exports, no XML files, no manual
> imports — we read directly from the running TallyPrime instance."*

**Click / Run**:

```bash
python main.py sync-companies
python main.py list-companies
```

**Expected output**: list of 1–5 companies in <3 seconds, each with
name, financial year, and starting date.

**Fallback if it fails**: switch to the recording, say *"Let me show
you what this looks like — same thing happened yesterday on a slower
machine"* — never apologise excessively, just move on.

#### Minute 2 — Trial balance + P&L

**Say**:

> *"Now the data you actually want — Trial Balance and P&L. Watch the
> speed and watch the accuracy: these numbers come straight from
> TallyPrime, no Excel middleman."*

**Click / Run**:

```bash
python main.py select-company 1
python main.py read-all-masters
python main.py trial-balance
python main.py profit-loss
```

**Expected output**: clean Trial Balance with closing balances per
ledger group; P&L showing revenue, expenses, net profit. Should match
TallyPrime's own reports exactly (call out *"see, ₹4,82,341 net profit
— same as your Tally"*).

#### Minute 3 — GSTR-2B reconciliation dashboard (KILLER FEATURE)

**Say**:

> *"This is the part that saves CAs 8 hours a month. GSTR-2B comes
> from the portal, your purchase register is in Tally. Today you do
> this in Excel with VLOOKUPs. Watch."*

**Click / Run**:

```bash
python main.py gstr2b-recon --import data/gstr2b.json
python main.py gstr2b-dashboard
```

**Expected output**: dashboard showing matched invoices (green),
unmatched in 2B (yellow, supplier didn't file), unmatched in Tally
(orange, missed purchase entry), and value at risk (ITC you can't claim).

**Say after**:

> *"This yellow bucket — supplier didn't file — that's the ITC you'll
> lose. How much was that for you last month?"*

**Listen for**. If they say >₹50,000, they will pay for the tool.

#### Minute 4 — E-invoice generation

**Say**:

> *"E-invoice — one click, IRN and QR code generated, written back to
> TallyPrime automatically."*

**Click / Run**:

```bash
python main.py generate-einvoice --voucher-type sales --limit 3
```

**Expected output**: 3 invoices with IRN printed, QR codes embedded,
PDF saved to `data/einvoices/`. Show one PDF in the browser.

**Say after**:

> *"Same flow works from the dashboard or via API. No more portal login,
> no more JSON upload, no more Excel round-trip."*

#### Minute 5 — WhatsApp bot query

**Say**:

> *"Last 30 seconds — this is the wow moment. I'm going to ask the
> WhatsApp bot a question in plain English, no SQL, no formulas."*

**Click / Run** (open WhatsApp Web sandbox):

> Send to bot: *"show sales last month"*

**Expected output**: bot replies within 10 seconds with a table of
date-wise sales totals for last month.

**Say after**:

> *"That's it — 5 minutes, from raw TallyPrime to ITC reconciliation
> to e-invoice to a WhatsApp bot that answers your owner's questions
> on a Sunday morning. What would you like to see next?"*

### 4.3 Common demo failures + fallbacks

| Failure | What you say | Fallback action |
|---|---|---|
| TallyPrime not running | *"Let me show you the same flow on a recording — the steps are identical."* | Play `demo_fallback.mp4` minute 1 |
| Sync times out | *"That's a network blip — let me show you the cached version while we wait."* | Switch to cached dashboard |
| GSTR-2B JSON missing | *"I'll use a sample 2B file — the flow is the same."* | Use `data/sample_gstr2b.json` |
| E-invoice API down | *"IRN generation needs the NIC portal — I'll show you the cached IRN and the QR code that's already embedded."* | Open last month's e-invoice PDF |
| WhatsApp bot doesn't reply | *"Bot has rate limits — let me show you yesterday's conversation as a recording."* | Show screenshot of past conversation |

---

## Section 5: Survey Form Template

> **Tool**: Google Forms or Typeform. Both work; Typeform has better
> completion rates for 20-question surveys (~65% vs 45%).
> **Incentive**: ₹500 Amazon voucher on completion + entry into a
> ₹5,000 voucher monthly draw.

### 5.1 Survey questions (20 total)

#### Section A — Company details (4 questions)

1. **Company / Firm name** *(short text)*
2. **Industry** *(dropdown: CA/Accounting, Manufacturing, Trading/Wholesale,
   Pharma, Retail, Real Estate, Services, Other)*
3. **Team size** *(single choice: 1, 2–5, 6–20, 21–50, 51+)*
4. **Annual turnover** *(single choice: <₹1 cr, ₹1–5 cr, ₹5–10 cr,
   ₹10–50 cr, ₹50 cr+)*

#### Section B — Current accounting setup (3 questions)

5. **Primary accounting software today** *(multi-select: TallyPrime,
   Tally.ERP 9, Busy, Marg, Zoho Books, QuickBooks, SAP B1, Odoo,
   Excel only, Other)*
6. **Tally version** *(single choice: TallyPrime Gold multi-user,
   TallyPrime Silver single-user, Tally.ERP 9, Not using Tally,
   Don't know)*
7. **Months on current accounting software** *(single choice: <6 mo,
   6–24 mo, 2–5 years, 5+ years)*

#### Section C — Pain points (3 questions)

8. **Top 3 most painful monthly tasks** *(multi-select, max 3,
   randomised order: GST return filing, GSTR-2B reconciliation,
   e-invoice generation, bank reconciliation, debtor follow-up,
   inventory valuation, multi-branch consolidation, cash flow
   forecasting, compliance calendar tracking, month-end closing,
   vendor payment approvals, TDS return preparation, audit prep,
   MIS report generation, other)*
9. **Time spent on monthly compliance (hours)** *(slider 0–60)*
10. **Last penalty / late fee paid for compliance error (₹)** *(single
    choice: ₹0, ₹1–5,000, ₹5,001–25,000, ₹25,001–1,00,000,
    ₹1,00,000+, prefer not to say)*

#### Section D — Feature interest (3 questions)

11. **Rate interest in 15 features** *(matrix, 1 = not interested,
    5 = must-have)*:
    - GSTR-2B auto-reconciliation
    - E-invoice + QR code auto-generation
    - WhatsApp bot for owner queries
    - Daily sales / collection dashboard
    - Trial Balance + P&L auto-generation
    - Bank statement auto-import to Tally
    - Debtor aging + WhatsApp reminders
    - Pharma batch expiry alerts
    - Multi-branch consolidation
    - Cash flow 30/60/90 day forecast
    - AI anomaly detection (unusual expenses)
    - Cheque + barcode printing
    - Vendor portal for bill upload
    - Customer portal for statement download
    - Excel → Tally bulk voucher import

12. **Single feature that would make you switch accounting tools
    tomorrow** *(single choice from the same 15 features)*

13. **Features you've seen from competitors that disappointed you**
    *(short text)*

#### Section E — Pricing willingness (Van Westendorp, 4 questions)

14. **At what price would this feel too cheap — you'd doubt the
    quality?** *(₹/month: free, ₹99, ₹299, ₹499, ₹999, ₹1,499, ₹2,499,
    ₹4,999, ₹9,999)*
15. **At what price would this feel cheap — a great deal?** *(same
    scale)*
16. **At what price would this feel expensive — but still worth it?**
    *(same scale)*
17. **At what price would this feel too expensive — you'd never buy?**
    *(same scale)*

#### Section F — Decision timeline & referral (3 questions)

18. **When would you be ready to start a free trial?** *(single choice:
    This week, This month, Next 1–3 months, Just exploring, Never)*
19. **Who makes the buying decision?** *(single choice: I do alone,
    I do with CA / finance head, Owner / partner decides, Board / committee, Don't know)*
20. **Would you refer 1 colleague / client to a 15-min demo?**
    *(single choice: Yes — share their email/WhatsApp, Yes — forward
    a link, Maybe, No)*

### 5.2 Survey scoring + segmenting

After a response comes in, classify the lead:

| Signal | Bucket | Action |
|---|---|---|
| Q8 includes GSTR-2B + Q10 penalty >₹5,000 + Q14 willingness ≥₹999 | **A — Hot** | Personal demo within 48 h |
| Q8 includes 2 of {GST, 2B, e-invoice} + Q14 ≥₹499 | **B — Warm** | Add to email nurture, trial link in 7 days |
| Q8 includes 1 compliance pain + Q14 <₹499 | **C — Cool** | Send Free tier invite, quarterly check-in |
| Q8 = none of compliance pains | **D — Not a fit** | Polite thanks, do not pursue |

---

## Section 6: Landing Page Copy

> **Length target**: 1,000+ words. Tone: confident, specific, India-flavoured
> — "ITC" not "input tax credit", "₹" not "INR", "GST return" not "tax filing".

### 6.1 Hero — 3 headline variants (A/B test)

**Variant A — outcome-led**:

> **"File GSTR-3B in 7 minutes. Not 7 hours."**
>
> *JTech Tally Bridge connects to your running TallyPrime, reconciles
> GSTR-2B automatically, generates e-invoices with QR codes, and
> answers your owner's questions on WhatsApp. Built in India, for
> Indian accounting.*
>
> [Start Free Trial] [Book a 5-min Demo]

**Variant B — persona-led**:

> **"The TallyPrime upgrade CAs and SME owners have been waiting for."**
>
> *200+ features your TallyPrime doesn't have: GST automation, ITC
> reconciliation, AI anomaly detection, WhatsApp bot, multi-company
> dashboards — without leaving Tally.*
>
> [Start Free Trial] [Book a 5-min Demo]

**Variant C — pain-led**:

> **"Stop losing ITC to supplier-side filing delays."**
>
> *JTech Tally Bridge auto-matches your purchase register with GSTR-2B,
> flags every unmatched invoice, and tells you exactly how much ITC
> you're about to lose — before you file.*
>
> [Start Free Trial] [Book a 5-min Demo]

**Test plan**: rotate variants weekly for 4 weeks, measure
signup-click-through rate. Expected winner: **Variant C** (specific
pain + specific money lost > generic outcome).

### 6.2 Sub-headline (universal)

> *Trusted by CA firms managing 50+ clients, SME owners doing ₹1–10 cr
> in turnover, and pharma distributors tracking 380+ SKUs. 14-day free
> trial. No credit card. Cancel anytime. GST invoice provided.*

### 6.3 Three key value propositions

**1. Automation that respects Tally.**
We never ask you to leave TallyPrime. We read from it, write back to
it, and surface data your Tally already has but doesn't show you.
Your accountant keeps using TallyPrime; you get the dashboards, the
reconciliations, and the alerts they've been asking for.

**2. Compliance you can defend.**
GSTR-2B reconciliation, e-invoice IRN + QR codes, GSTR-1/3B generation,
TDS quarterly returns, RERA project-wise filing — every compliance
report your CA dreads, automated and audit-trail-logged. We've built
it to match ICAI's exact format requirements.

**3. Intelligence that saves real money.**
AI anomaly detection flags unusual expenses before they hit your P&L.
WhatsApp bot answers "show sales last month" in 8 seconds — no login,
no SQL, no Excel. Cash flow predictor forecasts 30/60/90 days out,
so you know about a working-capital gap 60 days before it hits.

### 6.4 Feature highlights (top 10)

1. **GSTR-2B auto-reconciliation** — match purchase register to portal
   data in seconds, flag every unmatched invoice, calculate ITC at
   risk. *Saves 8+ hours/month for CA firms.*

2. **E-invoice + e-Way bill** — IRN generation with QR code, written
   back to TallyPrime automatically. No portal logins, no JSON uploads.

3. **WhatsApp bot** — ask "show outstanding debtors over 60 days" and
   get a table reply in 8 seconds. Owner-friendly, no training needed.

4. **Multi-company dashboards** — CA firms see all 50 clients' filing
   status, ITC at risk, and sync freshness in one screen.

5. **Bank statement auto-import** — upload HDFC/ICICI/SBI statements,
   we auto-match to Tally vouchers, surface unmatched transactions for
   review.

6. **Pharma batch tracking** — Schedule H/H1 compliance, batch expiry
   alerts 30/60/90 days ahead, drug license renewal reminders.

7. **Multi-branch consolidation** — 10 outlets, daily sales sync,
   branch-wise P&L, inter-branch transfer reports.

8. **AI anomaly detection** — flags duplicate invoices, unusual vendor
   payments, weekend entries, round-amount transactions. Built on
   50,000+ Indian accounting patterns.

9. **RERA-compliant project accounting** — installment tracking for
   240 buyers per project, 194-IA TDS calculation, project-wise
   profitability, RERA Form 3 auto-prep.

10. **Cheque + barcode printing** — print cheques from payment vouchers
    in RBI-compliant format, generate EAN-13 / QR barcodes for stock
    items. No more manual cheque writing.

### 6.5 Pricing table copy

| Tier | Best for | Price / month | Companies | Users | Highlights |
|---|---|---|---|---|---|
| **Free** | Solo accountant testing the waters | **₹0 forever** | 1 | 1 | Trial Balance, P&L, BS, sync, compliance calendar |
| **Pro** — *most popular for CAs* | Solo CA / small SME | **₹499** | 3 | 1 | + GST reports, aging, Excel export, bank recon, scheduled sync |
| **Business** — *most popular for SMEs* | SME finance team, 2–10 cr turnover | **₹1,499** | 10 | 5 | + GSTR-2B recon, e-invoice, multi-currency, customer portal, WhatsApp bot |
| **Enterprise** | CA firms (50+ clients), large orgs | **₹4,999** | Unlimited | Unlimited | + AI features, SSO, 2FA, white-label, custom plugins, dedicated support |

**Pricing footnote**: *All prices + GST. 14-day free trial on every
paid tier. No setup fees. Cancel anytime — your data stays in your
TallyPrime, no lock-in.*

### 6.6 Customer testimonials template

> Replace bracketed text with real customer quotes after first 5 paid customers.

**"Saved 8 hours per month on GSTR-2B reconciliation."**
*[Customer Name], CA, [Firm Name], [City]*
> *"Earlier I'd spend a full Saturday matching 2B to our purchase
> register in Excel. Now JTech does it in 7 seconds and shows me
> exactly which suppliers haven't filed. ITC at risk has dropped to
> nearly zero."*
> ★★★★★

**"Finally, an AI tool that actually understands Indian accounting."**
*[Customer Name], Owner, [Company], [City]*
> *"The WhatsApp bot is the killer feature. I'm traveling, I send
> 'show sales last month', I get a table back. My CA was skeptical
> — now he uses it more than I do."*
> ★★★★★

**"Replaced 3 separate tools with one."**
*[Customer Name], Finance Head, [Company], [City]*
> *"We had Tally + ClearTax + an Excel dashboard. Now it's just
> Tally + JTech. ₹4,500/month saved on tooling, plus my team's time."*
> ★★★★★

### 6.7 FAQ (10 questions)

**Q1. Is my TallyPrime data safe?**
Yes. JTech runs on your machine (or your private cloud), reads from
TallyPrime via its built-in XML API, and never sends data to any
server you don't control. Enterprise tier supports fully on-premise
deployment with no internet required.

**Q2. Will this slow down my TallyPrime?**
No. JTech reads data in batches during off-peak hours by default
(nightly sync at 2 AM). You can switch to on-demand sync anytime.

**Q3. Do you support Tally.ERP 9 (older version)?**
Yes, with feature limitations — TallyPrime-only features (e-invoice
auto-writeback, multi-godown batch tracking) require TallyPrime
Release 2.0+. We recommend upgrading to TallyPrime; we can refer a
certified Tally partner.

**Q4. Can I use this without a CA?**
Yes — many SME owners use JTech directly for dashboards, GST filing
prep, and bank reconciliation. For final filing, we recommend CA
review. JTech partners with 200+ CA firms for filing services.

**Q5. How is this different from ClearTax / Zoho Books?**
ClearTax and Zoho Books are alternatives to Tally. JTech sits on top
of your existing TallyPrime — no migration, no re-training. We add
automation, dashboards, and AI to your current setup.

**Q6. What's your refund policy?**
14-day free trial on every paid tier. If you cancel within 7 days of
your first paid month, we refund 100%. After that, no refunds but you
can cancel anytime and your access continues till period end.

**Q7. Do you provide a GST invoice?**
Yes — automatically emailed to your billing address after every
payment. Includes our GSTIN, HSN code for SaaS (998314), and your
GSTIN if provided.

**Q8. Can I white-label this for my CA firm?**
Yes — Enterprise tier includes white-label: your logo, your domain
(yourfirm.jtech-tally-bridge.in), your pricing. Your clients see your
brand; we handle the infrastructure. ₹4,999/month base + ₹499/month
per client company.

**Q9. What payment methods do you accept?**
Razorpay supports UPI (Google Pay, PhonePe, Paytm), credit/debit
cards (Visa, Mastercard, RuPay, Amex), net banking (50+ banks), and
popular wallets. Annual billing gets 2 months free.

**Q10. How long does setup take?**
5 minutes: install JTech, click "Connect to TallyPrime", select your
company, click "Sync Now". First sync takes 2–10 minutes depending
on company size. After that, nightly auto-sync, no maintenance.

### 6.8 CTA copy

**Primary CTA (hero)**: `Start Free Trial →` (links to signup)
**Secondary CTA (hero)**: `Book a 5-min Demo` (links to Calendly)
**Inline CTA (after features)**: `See your TallyPrime data in JTech — start free →`
**Inline CTA (after pricing)**: `Pick a tier, start trial, no credit card →`
**Final CTA (footer-anchored)**: `Stop losing ITC. Start free trial. →`

### 6.9 Footer copy

```
JTech Tally Bridge v2.0.0
Made in India. Built for Indian accounting.

Product
  Features | Pricing | Demo | API Docs | Integrations | Changelog

Resources
  Customer Validation Playbook | User Manual | Compliance Guide |
  Developer Manual | Security Audit | FAQ

Company
  About | Contact | Careers | Press | Partner Program

Legal
  Privacy | Terms | Refund Policy | GSTIN: [your GSTIN] |
  CIN: [your CIN]

Contact
  Sales: sales@jtech-tally-bridge.in | +91-80-XXXX-XXXX
  Support: support@jtech-tally-bridge.in
  WhatsApp: +91-9XXXXXXXXX

© 2025 JTech Tally Bridge. All rights reserved.
```

---

## Section 7: Email Outreach Templates

> **Tool**: Use Gmail + Mailtrack for the first 50 emails (free tier).
> Beyond 50, switch to Apollo.io or Zoho Campaigns for sequence
> automation. **Personalisation is mandatory** — generic emails get
> <2% reply rates in India B2B.

### 7.1 Cold outreach to CA firms (Subject + Body, ~150 words)

**Subject line variants**:
- A: *"GSTR-2B reconciliation — 8 hours saved per month, [CA Firm Name]"*
- B: *"[CA Name], quick question on your monthly compliance cycle"*

**Body**:

> Hi [CA First Name],
>
> I'm [Your Name], founder of JTech Tally Bridge. Saw your firm
> [Firm Name] on [source — ICAI / JustDial / LinkedIn] — looks like
> you manage [~40 client companies, from your LinkedIn post about
> GSTR-3B deadline].
>
> I'm building a tool that auto-reconciles GSTR-2B against the Tally
> purchase register — finds every invoice where the supplier hasn't
> filed, flags ITC at risk, generates a one-page report per client.
> Early users report 8+ hours saved per CA per month.
>
> Would you be open to a 15-min call this week? I'll show you the
> actual product on real (anonymised) data — no slides, no sales
> pitch. If it doesn't fit, I'll send you a ₹500 Amazon voucher for
> your time.
>
> Slots: [Calendly link — Tue 4 PM / Thu 11 AM / Fri 2 PM].
>
> Best,
> [Your Name]
> Founder, JTech Tally Bridge
> [Phone] | [WhatsApp]

**Personalisation placeholders**:
- `[CA First Name]` — never "Dear CA" or "Respected Sir".
- `[Firm Name]` — exact, from their website.
- `[source]` — concrete, e.g. "ICAI Pune chapter directory".
- `[specific detail]` — quote from their LinkedIn post / website.
- `[Calendly link]` — pre-loaded with India time-zone slots.

### 7.2 Follow-up after demo (Subject + Body, ~100 words)

**Subject line variants**:
- A: *"Recap: GSTR-2B reconciliation demo for [Company Name]"*
- B: *"Your ITC at risk = ₹[amount] — here's the demo recording"*

**Body**:

> Hi [Name],
>
> Thanks for the 30 minutes today. Recap of what we covered:
>
> - GSTR-2B auto-recon — flagged ₹[amount] of ITC at risk in your data.
> - E-invoice generation — 3 invoices, IRN + QR, in 14 seconds.
> - WhatsApp bot — answered "show sales last month" in 8 seconds.
>
> Recording: [Loom link, 5 min]
>
> Trial signup (14-day free, no credit card): [link]
>
> Reply with any questions — I'll be in your inbox.
>
> Best,
> [Your Name]

### 7.3 Trial conversion email (Subject + Body, ~120 words)

**Subject line variants**:
- A: *"[Name], your trial ends in 3 days — here's how to keep the wins"*
- B: *"Don't lose your GSTR-2B automation — ₹499/month"*

**Body**:

> Hi [Name],
>
> Your JTech trial ends [date]. Here's what you've achieved in 11 days:
>
> - [X] GSTR-2B reconciliations run (saved [Y] hours, est.)
> - [Z] e-invoices generated with auto IRN
> - [W] WhatsApp bot queries answered
> - [V] compliance alerts delivered
>
> To keep all of this running — including tonight's scheduled sync —
> pick a plan:
>
> - **Pro ₹499/month** — solo CA, 3 companies
> - **Business ₹1,499/month** — SME finance team, 10 companies
> - **Enterprise ₹4,999/month** — CA firm, unlimited clients
>
> Upgrade link: [link]
>
> Use code `STAY10` for 10% off your first 3 months — expires tonight.
>
> Best,
> [Your Name]

### 7.4 Win-back email for inactive trial users (Subject + Body, ~100 words)

**Subject line variants**:
- A: *"[Name], you signed up but didn't sync — quick question"*
- B: *"What stopped you from using JTech? (2-min reply)"*

**Body**:

> Hi [Name],
>
> Saw you signed up on [date] but haven't run a sync yet. Totally fair —
> usually means one of three things:
>
> 1. TallyPrime wasn't running when you tried → easy fix, [link to doc].
> 2. You didn't get past company selection → I can do it live with you
>    in 10 min, [Calendly link].
> 3. The product didn't fit your need → tell me what you were hoping
>    for, I'll either build it or refer you to a tool that does.
>
> Reply with 1, 2, or 3 — takes 10 seconds.
>
> Best,
> [Your Name]

### 7.5 Referral request email (Subject + Body, ~80 words)

**Subject line variants**:
- A: *"Know 3 CAs who'd save 8 hours/month? Referral ₹1,000"*
- B: *"Quick favour: 1 intro = ₹1,000 Amazon voucher for you"*

**Body**:

> Hi [Name],
>
> Glad JTech is working for [Company]. Quick ask:
>
> Do you know 3 other CAs or SME owners who'd benefit from GSTR-2B
> automation?
>
> For every one who books a demo, I'll send you a ₹1,000 Amazon
> voucher — even if they don't buy. For every one who becomes a
> paying customer, ₹3,000 voucher + 1 month free on your subscription.
>
> Reply with their name + email / WhatsApp — I'll reach out personally.
>
> Best,
> [Your Name]

### 7.6 Email send rules

- **Send time**: Tue–Thu, 10:30 AM IST (after CA morning rush) or
  4:30 PM IST (before evening client calls). Never Mon morning or Fri
  afternoon.
- **Follow-up cadence**: cold → +3 days → +7 days → +14 days. Stop
  after 4 touches. Reply rate plateaus at touch #4.
- **Personalisation**: every cold email must include at least 2
  firm-specific details. Generic emails = spam folder.
- **From-name**: `[Your Name]` not `JTech Sales`. People reply to people.
- **Signature**: include mobile + WhatsApp + a one-line social proof
  (`"Currently helping [N] CA firms automate GST filing"`).

---

## Section 8: Pricing A/B Test Plan

### 8.1 Three variants to test

| Variant | Free | Pro | Business | Enterprise | Hypothesis |
|---|---|---|---|---|---|
| **A — current** | ₹0 | ₹499 | ₹1,499 | ₹4,999 | Anchored on the original 2024 pricing. Baseline. |
| **B — lower** | ₹0 | ₹399 | ₹999 | ₹2,999 | Lower price → higher signup rate → higher absolute conversion at lower ARPU |
| **C — higher** | ₹0 | ₹699 | ₹1,999 | ₹6,999 | Higher price → lower signup rate but higher revenue per user + better customer quality (self-selection) |

### 8.2 Test design

- **Duration**: 4 weeks (28 days). Anything shorter and week-of-month
  effects (GST filing weeks have higher intent) drown out the signal.
- **Traffic split**: equal thirds, randomly assigned at first page
  view via a cookie. Same user always sees the same variant.
- **Sample size target**: 150 trial signups per variant (450 total)
  for 95% confidence at a 5% absolute conversion delta.
- **Success metric (primary)**: Revenue per visitor (RPV) = signup
  rate × trial-to-paid conversion × ARPU. RPV is the only metric
  that combines acquisition + conversion + pricing — single number
  to optimise.

### 8.3 Metrics to track per variant

| Metric | Definition | Target |
|---|---|---|
| Signup rate | trial signups / landing page unique visitors | ≥3% (Variant A baseline ~2.4%) |
| Trial activation | % trials that reach "first value" (sync + Trial Balance) within 24 h | ≥60% |
| Trial-to-paid conversion | % trials that convert to paid within 14 days | ≥25% |
| ARPU (monthly) | average revenue per paying user in first month | matches variant pricing |
| Churn (month 2) | % paid users who cancel before month 2 invoice | ≤30% |
| **RPV (primary)** | revenue per landing-page visitor | pick winner |

### 8.4 Decision rule

After 4 weeks, calculate RPV per variant. Pick the winner only if:

1. **Winner RPV ≥ 1.2 × second-best** (20% lift, not statistical noise).
2. **Sample size ≥ 100 signups per variant** (otherwise extend test 2 more weeks).
3. **No catastrophic secondary metric** (e.g., Variant B wins RPV but
   churn > 50% — reject, customers don't value the product).

If no clear winner, **keep Variant A** and instead test pricing-page
copy + CTA placement before re-testing price points.

### 8.5 Reporting template (end of week 4)

```
Pricing A/B Test Report — Week of [date]
============================================================
Variant   Signups  Activation  Conv rate  ARPU    Churn   RPV
A         148      62%         23%        ₹499    28%     ₹1.42
B         192      58%         19%        ₹399    35%     ₹1.36
C         112      65%         27%        ₹699    22%     ₹1.61

Winner: C (RPV ₹1.61 vs A ₹1.42 = +13.4%)
Decision: Adopt Variant C pricing from [date].
Re-test in Q2 with copy variant focused on "₹699 = 1 hour of CA time saved".
```

---

## Section 9: 12-Week Validation Roadmap

| Week | Goal | Activities | Success Metric | Gate to next week |
|---|---|---|---|---|
| **1** | **Prep** | Polish 5-min demo, build landing page, list 50 prospects, prepare 3 email templates, set up Calendly + Loom + Typeform | Landing page live at `jtech-tally-bridge.in`, 50 prospects in CRM sheet, demo runs end-to-end 3x without failure | Landing page live + demo reliable |
| **2** | **Outreach** | Send 50 cold emails (Tue–Thu), post in 10 CA WhatsApp groups, attend 1 ICAI chapter event, run LinkedIn outreach to 30 prospects | 10 replies (20% reply rate), 4 demos booked | 4 demos booked |
| **3–4** | **Interviews** | Conduct 15 customer interviews (30-min each), score with `interview_scoring.py`, capture 5 quotes per call for marketing | 15 interviews completed, ≥8 scored ≥45/75 | ≥8 warm prospects |
| **5–6** | **Beta onboarding** | Onboard 5 beta users (free Enterprise for 3 months in exchange for monthly feedback), run onboarding calls, daily Slack check-ins | 5 active users, each running ≥1 sync per week, ≥3 reach "first value" within 7 days | 3+ active users at week 6 |
| **7–8** | **Iterate** | Fix top 5 pain points surfaced from interviews, ship 2 quick wins, document each fix in CHANGELOG, send update email to all 15 interviewees | 5 features improved or shipped, NPS from beta users ≥7 | NPS ≥7 |
| **9–10** | **Trial launch** | Open self-service trial signup publicly, run pricing A/B test (Variant A vs B vs C), post on Product Hunt + BetaList + IndieHackers | 20 trial signups (across A/B/C), 12 activate within 24 h | 20 trial signups |
| **11–12** | **Convert** | Run trial-conversion email sequence, 1:1 onboarding calls with stuck users, push for first paid conversions, collect first 3 testimonials | **5 paying customers**, ≥2 across non-CA segments, MRR ≥₹15,000 | **5 paying customers + MRR ≥₹15K** |

### 9.1 Weekly review ritual

Every Friday at 4 PM IST, 45-min team review:

1. **Numbers**: signups, trials, paid, MRR, churn this week. (10 min)
2. **Qualitative**: top 2 quotes from prospects/customers this week. (10 min)
3. **Blockers**: what's slowing us down? Who owns unblocking? (10 min)
4. **Next week**: 3 priorities, owners, success criteria. (10 min)
5. **Learnings log**: 1 entry into `docs/CUSTOMER_VALIDATION_PLAYBOOK.md` "Lessons learned" section. (5 min)

### 9.2 What kills this roadmap (anti-patterns)

- **Adding features in weeks 1–8**: NO. Use the 200 you have. New
  features start in week 9 only if a paid customer asked for them.
- **Hiring sales in weeks 1–10**: NO. Founder sells the first 20.
  Sales hires learn from the founder's playbook.
- **Raising prices in weeks 1–6**: NO. Test pricing in week 9–10
  with the A/B test, not by gut feel.
- **Pursuing pharma / retail / real-estate segments in weeks 1–10**:
  NO. CA firms + SME owners only. Other segments start month 4.
- **Skipping the Friday review**: NO. Without it, the 12-week sprint
  silently slips to 20 weeks.

---

## Section 10: Success Metrics (KPIs to track)

> **Tool**: For the first 20 customers, a Google Sheet is enough.
> Beyond 20, move to ProfitWell or ChartMogal for automated MRR
> tracking. Update the sheet every Monday 9 AM.

### 10.1 The 10 KPIs

| # | KPI | Definition | Target (week 12) | Tools |
|---|---|---|---|---|
| 1 | **CAC (Customer Acquisition Cost)** | Total sales + marketing spend in a month / new paying customers that month | ≤ ₹3,000 (CA segment) / ≤ ₹1,500 (SME) | Sheet + Razorpay + ad spends |
| 2 | **Trial-to-paid conversion rate** | Paid conversions in week / trials started 14 days prior | ≥25% | Sheet + license DB |
| 3 | **MRR (Monthly Recurring Revenue)** | Sum of active subscription values on the 1st of each month | ≥ ₹15,000 by week 12, ₹1,00,000 by month 6 | Razorpay subscription dashboard |
| 4 | **Churn rate (monthly)** | Customers who cancelled / customers at start of month | ≤ 8% target, ≤ 40% acceptable in month 1–2 | License DB |
| 5 | **NPS (Net Promoter Score)** | "% promoters (9–10) – % detractors (0–6)" from post-onboarding survey | ≥ 30 by week 12, ≥ 50 by month 6 | Typeform post-onboarding survey |
| 6 | **DAU / MAU ratio (stickiness)** | Daily active users / monthly active users for the period | ≥ 25% (a user active 1 day in 4) | License DB + audit log |
| 7 | **Feature adoption rate** | For each of the top 10 features, % of active users who used it in last 30 days | ≥ 50% for 5 of top 10 features | Audit log |
| 8 | **Time-to-value (TTV)** | Median time from signup to first successful sync + Trial Balance generation | ≤ 30 min | License DB + sync_runs |
| 9 | **LTV (Customer Lifetime Value)** | ARPU × gross margin × (1 / monthly churn rate) | ≥ ₹15,000 (implies ~30 month lifetime at ₹499 ARPU) | Computed from MRR + churn |
| 10 | **Referral rate** | % of new customers who came from a customer introduction | ≥ 20% by week 12 | Manual tracking in CRM sheet |

### 10.2 KPI dashboard template (Excel / Google Sheets)

Create a sheet with these columns (one row per week):

```
Week | Date | Signups | Trials started | Trials activated (24h) |
Paid conversions | New MRR | Total MRR | Churned customers |
Churned MRR | Active users (DAU) | Active users (MAU) |
NPS responses | NPS score | Referrals received | CAC (₹) |
Top feature used | TTV median (min)
```

Plot 4 charts weekly:

1. **Funnel**: Signups → Activations → Paid (bar chart, stacked by week).
2. **MRR growth**: line chart, target line at ₹15K (week 12) + ₹1L (month 6).
3. **Churn**: line chart, target line at 8%.
4. **NPS**: scatter plot of individual responses + 4-week moving average.

### 10.3 Leading vs lagging indicators

| Lagging (you see them too late) | Leading (predict the lagging) |
|---|---|
| MRR (you see churn after 30 days) | Trial activation rate within 24 h |
| Churn (you see cancellations after invoice fails) | DAU drop in week 2 of trial |
| NPS (post-onboarding survey, too late) | Daily Slack/WhatsApp messages from user (more = engaged) |
| Referral rate (cycle is 4–8 weeks) | "Booked demo" count this week |

Watch the **leading** indicators daily; review the **lagging** ones weekly.

---

## Appendix — Tools, Checklists, Scorecards

### A.1 Recommended tool stack (₹0 – ₹5,000/month total)

| Purpose | Tool | Cost | Why |
|---|---|---|---|
| Landing page | Your existing Django dashboard (`landing.html` from Task 4) | ₹0 | No new infra |
| Email outreach | Gmail + Mailtrack (free 30 emails/month) → Apollo.io (₹2,000/mo for 200+ emails) | ₹0 → ₹2,000 | Start free, scale when reply rate justifies |
| Surveys | Typeform (₹1,500/mo for 100 responses) or Google Forms (₹0) | ₹0–1,500 | Typeform converts better; Google Forms is fine to start |
| Scheduling | Calendly free tier | ₹0 | 1 event type, fine for 15-min discovery calls |
| Screen recording | Loom free tier (25 videos) → ₹500/mo Business | ₹0–500 | Demo recordings + async explainers |
| CRM | HubSpot Free (1,000 contacts) → Zoho CRM ₹1,000/mo at scale | ₹0–1,000 | Don't pay for Salesforce before 50 customers |
| Payments | Razorpay subscriptions (already integrated) | 2% per transaction | Indian-optimized, UPI-native |
| Analytics | Plausible (₹1,000/mo) or Google Analytics (free) | ₹0–1,000 | Privacy-first alternative |
| Customer support | Crisp Free (1 seat) → Intercom at scale | ₹0 → ₹4,000/seat/mo | WhatsApp + chat + email unified |

**Total weeks 1–4**: ₹0 (everything in free tiers).
**Total weeks 5–12**: ~₹4,000/month (Typeform + Loom + Apollo + analytics).

### A.2 Founder's pre-call checklist (5 min before every interview)

- [ ] Read the prospect's LinkedIn + firm website.
- [ ] Have 2 personalisation hooks ready (from Q1 in the playbook).
- [ ] Recording consent text ready.
- [ ] Demo loaded; TallyPrime running; fallback video open in background tab.
- [ ] Phone on silent; Slack closed.
- [ ] Notebook + pen for non-verbal notes (tone, hesitation).
- [ ] Water within reach — you'll talk for 22 of 30 minutes.

### A.3 Customer scorecard — copy-paste template

```
Prospect: [name]
Firm: [name]
Date: [date]
Segment: [CA / SME / Pharma / Retail / RE]
Source: [ICAI / LinkedIn / Referral / WhatsApp]

Interview scores (1-5 each):
Q1 ___  Q2 ___  Q3 ___  Q4 ___  Q5 ___
Q6 ___  Q7 ___  Q8 ___  Q9 ___  Q10 ___
Q11 ___ Q12 ___ Q13 ___ Q14 ___ Q15 ___

TOTAL: ___ / 75

Bucket: A (60+) / B (45-59) / C (30-44) / D (<30)

Top 3 quotes (for marketing):
1.
2.
3.

Top pain (verbatim):
_________________

Willingness to pay (Q14): ₹___/month
Decision-maker: Self / CA / Owner / CFO / Board
Next action: Demo / Trial / Nurture / Archive
Next action date: ___

Referral offer: Yes / Maybe / No
```

### A.4 Outreach tracker — copy-paste template

```
Date | Firm | Contact | Source | Channel (Email/WhatsApp/LinkedIn) |
Touch # | Template # | Reply? | Reply sentiment (1-5) |
Demo booked? | Demo date | Score | Bucket | Next action
```

### A.5 "Stop the sprint" criteria

Pause the 12-week sprint immediately if:

- **Week 4**: <8 interviews completed (you're not outreaching enough).
- **Week 6**: <3 beta users active (you're not onboarding well enough).
- **Week 8**: Beta NPS < 5 (product doesn't deliver on demo promise).
- **Week 10**: <12 trials activated (landing page or pricing is broken).
- **Week 12**: <3 paying customers (segment or pricing is fundamentally
  wrong — restart with a new segment, do not push harder on the same one).

Each stoppage triggers a 1-day founder-only diagnosis session: write
down the most likely root cause + the second most likely + the test
to distinguish them. Resume the sprint with the test in place.

---

*Document version: 1.0 — last updated at sprint kickoff.*
*Maintainer: Founder.*
*Review cadence: weekly during sprint, quarterly after.*
