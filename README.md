# LitFund Pakistan

A decision-support website for commercial litigation funding in Pakistan. An investment seeker submits a claim, the
law firm **MAB Law Associate** checks it, and investors analyse the approved claims on a single page.

Built with Python, Streamlit and SQLite. This is a research prototype: it is not legal or investment advice, it does
not predict who wins a case, and it moves no real money.

![Sign-in page](docs/screenshots/login.jpg)

**Contents:** [Roles](#roles) · [Features](#features) · [Screens](#screens) · [Install and run](#install-and-run) ·
[Demonstration](#demonstration) · [How the numbers are made](#how-the-main-numbers-are-made) · [Files](#files) ·
[Tests](#tests) · [Problems and fixes](#problems-and-fixes) · [Limits](#limits)

## Roles

| Role | Can do |
|---|---|
| **Investment Seeker** | Submits claims, completes KYC, and follows the analysis and the case file. Sees only their own claims. |
| **Investor** | Sees approved claims with the KYC result and full analysis on one page, uses the Capital Market page, and asks to invest. Names and documents stay hidden until the law firm gives full access. |
| **Law Firm (Admin)** | One account only, for MAB Law Associate. Checks KYC, rates claims, decides investor requests, and has every analysis tool and the audit trail. |

How a claim moves: **submit → KYC check → expert assessment → approval → investor request → funding → case file stages**.

## Features

**Investment Seeker**

- **Submit Claim:** upload the case PDF and the form fills itself. Each suggestion shows the words it came from, and
  every value can be changed.
- **KYC Verification:** identity details and documents, checked by the law firm.
- **Claim Analysis, My Claims and Case File:** score, status, funding stages and a private document room.

**Investor**

- **Claim Analysis:** KYC result, risk score, expert assessment, AI match, recovery scenarios and chance of loss on one page.
- **Capital Market:** share price impact of a judgment, claims compared with the stock market, and diversification.
- **My Preferences:** budget, risk level and time limit. Claims are ranked by how well they fit.

**Law Firm (Admin)**

- **Claim Reviews:** the expert legal assessment, with the percentage by which the AI and the seeker match it.
- **KYC Approvals and Investor Requests:** who is verified, who gets full access, and who funds a claim.
- **Analysis tools:** risk score with its uncertainty, funding assessment, Monte Carlo, sensitivity, case simulation,
  AHP weights, validation and portfolio analytics.
- **Control:** regulatory checklist, redacted summary, user accounts, audit trail and demo data.

## Screens

All names, claims and ratings in these pictures are sample data. They are not real opinions of the law firm.

**Investment Seeker: Submit Claim, filled from the uploaded PDF**

![Submit Claim page](docs/screenshots/submit-claim.jpg)

**Law Firm: Claim Reviews, with the AI match percentage**

![Claim Reviews page](docs/screenshots/claim-review.jpg)

**Investor: Claim Analysis on one page, names hidden**

![Investor claim analysis page](docs/screenshots/investor-analysis.jpg)

**Investor: Capital Market**

![Capital Market page](docs/screenshots/capital-market.jpg)

<details>
<summary>More screens: seeker home, case file, law firm home</summary>

![Investment Seeker home page](docs/screenshots/seeker-home.jpg)

![Case File page](docs/screenshots/case-file.jpg)

![Law Firm home page](docs/screenshots/law-firm-home.jpg)

</details>

## Install and run

You need Python 3.10 or newer, and an internet connection for the first installation.

1. Download the project and open its folder:

```bash
git clone https://github.com/ghulambackup6-cmyk/litfund-pakistan.git
```

```bash
cd litfund-pakistan
```

2. Install the libraries:

```bash
pip install -r requirements.txt
```

3. Start the app. It opens in your browser, normally at `http://localhost:8501`. Press `Ctrl+C` in the terminal to stop it.

```bash
streamlit run app.py
```

4. **Only on the first start:** open the **Law Firm Setup** tab, type the setup code printed in the terminal, and choose
   a password. This creates the only law firm account. Investors and investment seekers use **Sign Up**.

### Data

The database is created in `data/litfund.db`. It is not part of Git, because it holds accounts, KYC records and
documents. Copy this file to make a backup.

The claims of the first version are included. To bring over its investor and claimant accounts too, put the old
`litfund.db` in the project folder **before the first start**. Old Admin and Lawyer accounts are not brought over.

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
| `docs/screenshots/` | Pictures used in this README |

## Tests

```bash
pip install pytest
```

```bash
pytest -q
```

The tests use a temporary database and cover the scoring, the money split, the privacy rules, the full journey of a claim,
and every page of all three roles.

## Problems and fixes

| Problem | What to do |
|---|---|
| The setup code is not accepted | Use the code from the terminal that is running now. A new code is made each time the app starts. |
| The *Law Firm Setup* tab is missing | The law firm account already exists. Use **Login**. |
| The account is locked | After five wrong passwords it is locked for 10 minutes. Wait, then try again. |
| The spaCy language model does not install | It is downloaded from GitHub, so check the connection. Without the two spaCy lines in `requirements.txt` the app still runs, using keyword rules only. |
| The form is not filled from a PDF | The PDF is probably a scan. Use one with selectable text, or fill in the form by hand. |
| `streamlit` is not found | Run `python -m streamlit run app.py`. |

## Limits

- KYC is checked by a person. The app is not connected to NADRA or SECP.
- The scoring weights and simulation settings are assumptions. They are not calibrated on real Pakistani cases, and the
  Validation page shows synthetic data until real past cases are uploaded.
- Share prices and market rates are typed by hand. No live market data is used.
- Funding stages are only recorded. No payment is made.
- Tested on Linux with Python 3.13 and Streamlit 1.69. Not yet tested on Windows.
