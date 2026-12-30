"""Sample accounts and claims for a presentation. All names and documents are invented."""
import io
import os

from fpdf import FPDF

import auth
import config as cfg
import database as db
import document_analyzer as da
import kyc_page
import workflow

ACCOUNTS = ["demo_seeker", "demo_seeker2", "demo_investor", "demo_investor2"]
SAMPLES_DIR = os.path.join(cfg.BASE_DIR, "samples")

DOCS = {
    "steel": """IN THE HIGH COURT OF SINDH AT KARACHI
(Sample document for demonstration. All names are invented.)

Indus Steel Mills (Private) Limited ........ Plaintiff
VERSUS
Ravi Construction Company Limited ........ Defendant

SUIT FOR RECOVERY OF RS. 10 CRORE

1. By a supply agreement dated 5 March 2024 the Plaintiff supplied steel goods to the Defendant. Under clause 7.2 the price was payable within 30 days of each invoice.
2. The Plaintiff issued invoices and holds a signed delivery receipt for every consignment. Invoices of Rs. 8,50,00,000 remain unpaid since 14 August 2024.
3. By email of 03.09.2024 the Defendant admitted the debt and issued a cheque, which was returned by the bank.
4. The Defendant is in breach of the agreement, has defaulted on two payment plans and is liable for the price, together with damages of Rs. 1.5 crore.
5. A legal notice was served at Karachi on 20 October 2024. The Defendant did not reply. The affidavit of the Plaintiff's finance manager is attached.
""",
    "building": """BEFORE THE SOLE ARBITRATOR AT LAHORE
(Sample document for demonstration. All names are invented.)

Claimant: Margalla Builders (Private) Limited
Respondent: Chenab Housing Projects

STATEMENT OF CLAIM

1. Under a construction contract dated 12 January 2023 the Claimant, as contractor, completed the building works of Phase II at Lahore for the Respondent.
2. The Respondent has failed to pay interim payment certificates for a total of PKR 80 million. The amount is disputed by the Respondent.
3. The matter was referred to arbitration under clause 20.6 of the contract. The Respondent raised an objection to the jurisdiction of the arbitrator.
4. The Claimant relies on the contract, the payment certificates and the correspondence between the parties, and claims damages for delay.
5. The Respondent has filed a counterclaim of PKR 12 million for alleged defects.
""",
    "loan": """IN THE COURT OF THE CIVIL JUDGE AT PESHAWAR
(Sample document for demonstration. All names are invented.)

Claimant: Khyber Agro Traders
Defendant: Swat Fruit Exports

1. The Claimant gave a loan of PKR 120 million to the Defendant on 2 February 2021. The repayment was due on 2 February 2022.
2. There is no written agreement. The Defendant has denied the debt and says that the claim is time-barred.
3. An earlier suit was dismissed and an appeal is pending in the High Court. The Defendant has asked for a stay.
4. Winding up proceedings against the Defendant were started in 2023 before the liquidator.
""",
}


def make_pdf(text):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "", 11)
    pdf.multi_cell(0, 7, text)
    return bytes(pdf.output())


def write_samples():
    """Write the sample PDFs into the samples folder (they can be uploaded by hand in a live demonstration)."""
    os.makedirs(SAMPLES_DIR, exist_ok=True)
    for name, text in DOCS.items():
        with open(os.path.join(SAMPLES_DIR, f"sample_{name}_claim.pdf"), "wb") as f:
            f.write(make_pdf(text))


def _r(merits, evidence, solvency, chance, months, econ, cost, proc, reg):
    return dict(legal_merits=merits, evidence_strength=evidence, defendant_solvency=solvency,
                probability_of_recovery=chance, estimated_duration=months, claim_economics=econ, cost_risk=cost,
                procedural_risk=proc, regulatory_risk=reg)


# owner, document, claim details, claimant's ratings, demo law firm ratings, opinion, target status
CLAIMS = [
    dict(owner=0, doc="steel", claimant="Indus Steel Mills (Private) Limited",
         defendant="Ravi Construction Company Limited", kind="Supply-Chain Dispute", city="Karachi", province="Sindh",
         value=100e6, funding=15e6, stage="Filed in court", summary="Unpaid steel deliveries; the debt was admitted by email.",
         seeker=_r(9, "Strong", "High", 75, 24, 8, 7, 7, 8), firm=_r(8, "Strong", "High", 70, 24, 8, 7, 7, 7),
         note="Demo opinion: the written admission and the returned cheque make the debt easy to prove.", to="open"),
    dict(owner=1, doc="building", claimant="Margalla Builders (Private) Limited", defendant="Chenab Housing Projects",
         kind="Construction Dispute", city="Lahore", province="Punjab", value=80e6, funding=20e6, stage="In arbitration",
         summary="Unpaid payment certificates for finished building works; a counterclaim is pending.",
         seeker=_r(7, "Moderate", "Medium", 60, 36, 6, 6, 6, 6), firm=_r(6, "Moderate", "Medium", 50, 42, 6, 5, 5, 5),
         note="Demo opinion: a fair claim, but the counterclaim and the jurisdiction objection add delay.", to="open"),
    dict(owner=0, doc=None, claimant="Indus Steel Mills (Private) Limited", defendant="Bolan Power Services Limited",
         kind="Contractual Dispute", city="Quetta", province="Balochistan", value=60e6, funding=9e6,
         stage="Evidence stage", summary="Early termination of a five-year maintenance contract.",
         seeker=_r(8, "Strong", "High", 70, 20, 8, 7, 7, 7), firm=_r(8, "Strong", "Medium", 70, 24, 7, 7, 6, 7),
         note="Demo opinion: the termination clause was not followed.", to="running"),
    dict(owner=1, doc="loan", claimant="Margalla Builders (Private) Limited", defendant="Swat Fruit Exports",
         kind="Commercial Debt Claim", city="Peshawar", province="Khyber Pakhtunkhwa", value=120e6, funding=30e6,
         stage="Under appeal", summary="Repayment of an undocumented loan.",
         seeker=_r(5, "Moderate", "Medium", 40, 48, 5, 4, 5, 5), firm=_r(3, "Weak", "Low", 25, 54, 4, 3, 4, 4),
         note="Demo opinion: no written agreement, a limitation problem and an insolvent defendant.", to="rejected"),
    dict(owner=0, doc=None, claimant="Indus Steel Mills (Private) Limited", defendant="Makran Shipping Agency",
         kind="Commercial Arbitration", city="Gwadar", province="Balochistan", value=45e6, funding=8e6,
         stage="Legal notice sent", summary="Goods damaged in storage before shipment.",
         seeker=_r(7, "Moderate", "Medium", 60, 30, 7, 6, 6, 7), firm=None, note="", to="new"),
]


def load(password):
    """Remove old demo data and create it again, using the same rules as real users."""
    db.clear_demo()
    hashed = auth.hash_password(password)
    people = [("demo_seeker", "Sana Demo", cfg.ROLE_SEEKER), ("demo_seeker2", "Bilal Demo", cfg.ROLE_SEEKER),
              ("demo_investor", "Hamza Demo", cfg.ROLE_INVESTOR), ("demo_investor2", "Ayesha Demo", cfg.ROLE_INVESTOR)]
    for username, name, role in people:
        if not db.insert_user(username, hashed, name, role, is_demo=1):
            raise RuntimeError(f"The username {username} is used by a real account.")
    seekers = [{"username": u, "role": cfg.ROLE_SEEKER} for u in ACCOUNTS[:2]]
    investors = [{"username": u, "role": cfg.ROLE_INVESTOR} for u in ACCOUNTS[2:]]
    # Reviews below are sample data. They are recorded as "demo setup", never as the law firm itself.
    setup = {"username": "demo setup", "role": cfg.ROLE_FIRM}

    paper = make_pdf("Sample identity document for demonstration.\nNot a real document.")
    for s, name, number, city in ((seekers[0], "Indus Steel Mills (Private) Limited", "DEMO-0012345", "Karachi"),
                                  (seekers[1], "Margalla Builders (Private) Limited", "DEMO-0067890", "Islamabad")):
        for title in (kyc_page.DOC_ID, kyc_page.DOC_ADDRESS):
            workflow.add_document(s, title, "sample.pdf", paper, kyc=True)
        db.save_kyc(s["username"], dict(party_type="Company", legal_name=name, id_number=number, phone="0300 0000000",
                                        address="Sample address", city=city, source_of_funds="Trading", is_pep=0))
        workflow.review_kyc(setup, s["username"], approve=True, note="Sample check")

    db.save_investor_profile(ACCOUNTS[2], "Hamza Demo Capital", 25_000_000, "Moderate", "Any", 48)
    db.save_investor_profile(ACCOUNTS[3], "Ayesha Demo Ventures", 10_000_000, "Low", "Supply-Chain Dispute", 24)

    for x in CLAIMS:
        ai, pdf = None, None
        if x["doc"]:
            pdf = make_pdf(DOCS[x["doc"]])
            s = da.analyze_document(io.BytesIO(pdf))["suggestions"]
            ai = {"factors": {k: v["value"] for k, v in s.items() if k in db.FACTOR_FIELDS},
                  "evidence": {k: {"reason": v["reason"], "evidence": v["evidence"]} for k, v in s.items()}}
        owner = seekers[x["owner"]]
        form = dict(claimant_name=x["claimant"], defendant_name=x["defendant"], claimant_residence=x["city"],
                    defendant_residence=x["city"], dispute_nature="Commercial", country="Pakistan",
                    province=x["province"], city=x["city"], case_stage=x["stage"], summary=x["summary"],
                    claim_type=x["kind"], claim_value=x["value"], funding_required=x["funding"], **x["seeker"])
        cid, _ = workflow.submit_claim(owner, form, ai=ai, is_demo=1)
        if pdf:
            doc = workflow.add_document(owner, "Case document", f"sample_{x['doc']}_claim.pdf", pdf, claim_id=cid)
            if x["to"] == "open":
                workflow.share_document(setup, doc, cfg.VIS_INVESTOR)
        if x["firm"]:
            workflow.save_firm_assessment(setup, cid, x["firm"], x["note"], rated_by="Demo rating (sample data)",
                                          is_demo=1)
        if x["to"] == "rejected":
            workflow.change_status(setup, cid, cfg.ST_REJECTED, "Demo decision: the risk is too high for funding.")
        elif x["to"] in ("open", "running"):
            workflow.change_status(setup, cid, cfg.ST_APPROVED)
        if x["to"] == "open" and x["doc"] == "steel":
            workflow.show_interest(investors[0], cid, 15_000_000, "Can we see the invoices?")
        if x["to"] == "running":
            workflow.show_interest(investors[0], cid, x["funding"])
            workflow.decide_interest(setup, cid, investors[0]["username"], True, "Sample access")
            workflow.fund_claim(setup, cid, investors[0]["username"])
            workflow.complete_milestone(setup, cid, 0)
            workflow.complete_milestone(setup, cid, 1)


if __name__ == "__main__":
    write_samples()
    print(f"Sample PDFs written to {SAMPLES_DIR}")
