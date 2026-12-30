# LitFund Pakistan

A decision-support prototype for commercial litigation funding in Pakistan. An investment seeker submits a claim, the
law firm **MAB Law Associate** checks it, and investors analyse the approved claims on a single page.

Built with Python, Streamlit and SQLite. It is a research prototype: not legal advice, not investment advice, and no
real money is moved.

## Start

Python 3.10 or newer.

```bash
pip install -r requirements.txt
```

```bash
streamlit run app.py
```

**First start:** open the *Law Firm Setup* tab, type the setup code that is printed in the terminal, and choose a
password. This creates the only law firm account. Investors and investment seekers use *Sign Up*.

The database is created in `data/litfund.db`. It is not part of Git, because it holds accounts, KYC records and documents.

## Roles

| Role | Can do |
|---|---|
| **Investment Seeker** | Submit a claim, complete KYC, follow the analysis and the case file. Sees only their own claims. |
| **Investor** | See approved claims, their KYC result and full analysis on one page; the Capital Market page; ask to invest. Names and documents stay hidden until the law firm gives full access. |
| **Law Firm (Admin)** | One account only. Reviews claims and KYC, gives the expert assessment, decides investor requests, and has every analysis tool and the audit trail. |

## Demonstration

1. Sign in as the law firm, open **Admin Dashboard → Demo Data**, choose a password and load the data.
2. Sign in as `demo_seeker` in a second browser window (private mode) and as `demo_investor` in a third.
3. As the seeker, open **Submit Claim** and upload `samples/sample_steel_claim.pdf`. The form fills itself.
4. As the law firm, open **Claim Reviews**, rate the claim and save. The page shows how much the AI matches the firm.
   Approve the claim. (KYC of the demo seekers is already verified.)
5. As the investor, open **Claim Analysis**, then **Capital Market**, and send an offer.
6. As the law firm, open **Investor Requests**, give access and record the funding. Then use **Case File** to complete
   stages: funding is released 20 / 20 / 30 / 20 / 10 %.

*Reset demo data* puts everything back to the start. Demo ratings are marked as demo; they are not real opinions of the
firm. Use sample identity details only, never a real CNIC.

## How the main numbers are made

- **LFRS score (0-100):** eight factors from 0 to 10, multiplied by weights of 25, 15, 15, 15, 10, 10, 5 and 5 %.
  Bands: 80 low risk, 65 moderate, 50 conditional, below 50 high risk. The AHP page can replace the weights.
- **Which ratings count:** the seeker's values give a preliminary score. The law firm's ratings then become official.
- **AI document analysis:** keyword rules plus spaCy (`en_core_web_sm`). Each suggestion shows its reason. It is not a
  trained model, does not predict who wins, and does not read scanned images.
- **Match:** 100 − difference ÷ largest possible difference × 100, averaged over the factors both sides rated.
- **Investor's return:** the capital is repaid first, then the investor takes a share (30 % by default) of the rest.
- **Share price impact:** if a claim succeeds, the change is (1 − p) × A ÷ N, and if it fails −p × A ÷ N, where A is
  the amount at stake for the company and N the number of shares. Prices are typed by hand; no live data is used.

## Files

| Files | Purpose |
|---|---|
| `app.py`, `config.py`, `theme.py`, `ui.py` | Entry point, settings, look, shared page parts |
| `auth.py`, `access.py`, `workflow.py` | Accounts, who may see what, what each role may do |
| `database.py`, `seed_claims.json` | SQLite storage; the claims of the first version |
| `risk_engine.py`, `financial_model.py`, `monte_carlo.py`, `market_model.py`, `matching_engine.py`, `ahp.py`, `document_analyzer.py`, `report_generator.py` | Calculations, document analysis, PDF report |
| `*_page.py` | One file for each page or group of pages |
| `demo_data.py`, `samples/` | Demo data and sample PDFs |
| `tests/` | Automatic tests |

## Tests

```bash
pip install pytest
```

```bash
pytest -q
```

The tests use a temporary database and cover the scoring, the money split, the privacy rules, the full journey of a claim,
and every page of all three roles.
