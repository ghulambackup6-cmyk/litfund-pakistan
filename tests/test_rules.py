import json
import os

import pytest

import access
import ahp
import auth
import config as cfg
import demo_data
import document_analyzer as da
import financial_model as fm
import kyc_page
import market_model as mm
import monte_carlo as mc
import risk_engine as risk
import workflow

FACTORS = dict(legal_merits=8, evidence_strength="Strong", defendant_solvency="High", probability_of_recovery=75,
               estimated_duration=24, claim_economics=8, cost_risk=7, procedural_risk=7, regulatory_risk=6)


def user(db, name):
    return auth.current_user({"username": name})


def form(**change):
    return {**dict(claimant_name="Test Mills", defendant_name="Other Party", claimant_residence="Karachi",
                   defendant_residence="Lahore", dispute_nature="Commercial", country="Pakistan", province="Sindh",
                   city="Karachi", case_stage="Filed in court", summary="Secret summary", amount_parts=None,
                   claim_type="Contractual Dispute", claim_value=100e6, funding_required=15e6), **FACTORS, **change}


# ---------------- scoring and money ----------------
def test_lfrs_bands_and_weights():
    assert risk.score_claim(FACTORS)["lfrs_score"] == 78.0
    assert abs(sum(risk.WEIGHTS.values()) - 1) < 1e-9
    assert [risk.classify_lfrs(x) for x in (80, 65, 50, 49.9)] == [
        "Low Risk / High Suitability", "Moderate Risk", "Conditional", "High Risk"]


def test_scenarios_follow_the_claim():
    assert [s["probability_of_recovery"] for s in fm.scenario_analysis(100, 10, 50).values()] == [80, 50, 25]
    a, b = fm.scenario_analysis(100e6, 15e6, 75), fm.scenario_analysis(100e6, 15e6, 25)
    assert a["Base"]["expected_recovery"] == 75e6 and b["Base"]["expected_recovery"] == 25e6


def test_waterfall_matches_the_hand_calculation_in_the_report():
    w = fm.waterfall(80e6, 15e6, 0.30)
    assert w["funder_net"] == 19.5e6 and w["claimant"] == 45.5e6
    assert fm.waterfall(10e6, 15e6, 0.30) == {"capital_repaid": 10e6, "funder_profit": 0, "funder": 10e6,
                                              "claimant": 0, "funder_net": -5e6}


def test_monte_carlo_matches_the_report():
    s = mc.run_simulation(100e6, 15e6, 0.75, 24, "High", 0.30, n=10_000, seed=42)["summary"]
    assert round(s["mean_net"] / 1e6, 2) == 13.36 and round(s["prob_loss"], 3) == 0.244


def test_shared_risk_makes_a_portfolio_riskier():
    rows = [(100e6, 15e6, 0.6, 24, "Medium")] * 6
    a, b = mc.simulate_portfolio(rows), mc.simulate_portfolio(rows, correlation=0.6)
    assert b["std"] > a["std"] * 1.3 and abs(a["mean"] - b["mean"]) < 0.1 * a["mean"]


def test_share_price_impact_formula():
    r = mm.share_price_impact("claimant", 100, 50e6, 100e6, 0.60, 0.30)          # A = 70M, A/N = 1.40
    assert r["succeeds"]["change"] == pytest.approx(0.56) and r["fails"]["change"] == pytest.approx(-0.84)
    assert 0.6 * r["succeeds"]["change"] + 0.4 * r["fails"]["change"] == pytest.approx(0)
    d = mm.share_price_impact("defendant", 100, 50e6, 100e6, 0.60, 0.30)         # full claim, signs reversed
    assert d["succeeds"]["change"] == pytest.approx(-0.80) and d["fails"]["change"] == pytest.approx(1.20)
    assert mm.share_price_impact("defendant", 1, 1e6, 100e6, 0.5)["succeeds"]["price"] == 0


# ---------------- document analysis ----------------
@pytest.mark.parametrize("text,value", [
    ("a sum of Rs. 2.5 crore is due", 25e6), ("PKR 45 million", 45e6), ("Rs. 7,25,00,000/-", 72_500_000),
    ("90 lakh rupees", 9e6), ("twenty five lakh rupees", 2.5e6), ("one hundred million rupees", 100e6),
    ("Rupees Two Crore", 20e6), ("Rs 500,000", 500_000)])
def test_rupee_amounts(text, value):
    assert da.extract_monetary_amounts(text)[0]["value"] == value


def test_dates():
    assert da.extract_dates("on 03.04.2023 and March 5th, 2022 and 14 August 2024 and 1st day of May 2021") == [
        "03.04.2023", "March 5th, 2022", "14 August 2024", "1st day of May 2021"]


def test_table_3_2_rules():
    s = da.suggest_values("agreement contract invoice award affidavit receipt breach default admitted liable bank "
                          "disputed appeal stay secp")
    assert s["evidence_strength"]["value"] == "Strong"
    assert s["legal_merits"]["value"] == 8                      # 5 + 4 - 1.5 = 7.5, rounded
    assert s["defendant_solvency"]["value"] == "High"
    assert s["procedural_risk"]["value"] == 5 and s["regulatory_risk"]["value"] == 7
    assert s["estimated_duration"]["value"] == 48               # appeal and award
    assert s["probability_of_recovery"]["value"] == 70          # 20 + 40 + 10
    assert da.suggest_values("company in liquidation, a bank is a witness")["defendant_solvency"]["value"] == "Low"


def test_sample_documents_give_parties_and_amounts():
    r = da.analyze_text(demo_data.DOCS["steel"])["suggestions"]
    assert r["claimant_name"]["value"] == "Indus Steel Mills (Private) Limited"
    assert r["defendant_name"]["value"] == "Ravi Construction Company Limited"
    assert r["claim_value"]["value"] == 100e6 and r["province"]["value"] == "Sindh"
    r = da.analyze_text(demo_data.DOCS["building"])["suggestions"]
    assert (r["claimant_name"]["value"], r["defendant_name"]["value"]) == (
        "Margalla Builders (Private) Limited", "Chenab Housing Projects")
    assert da.analyze_text(demo_data.DOCS["loan"])["suggestions"]["defendant_solvency"]["value"] == "Low"


def test_scanned_pdf_is_reported():
    with pytest.raises(ValueError, match="No readable text"):
        da.analyze_text("   ")


def test_match_percentage_from_the_report():
    assert round(da.match_percent("legal_merits", 9, 5)) == 56
    assert da.match_percent("evidence_strength", "Weak", "Strong") == 0


# ---------------- accounts ----------------
def test_only_two_roles_can_sign_up(fresh):
    assert not auth.register_user("hacker", "Abc12345", "X Y", cfg.ROLE_FIRM)[0]
    assert not auth.register_user("abc", "1", "X Y", cfg.ROLE_SEEKER)[0]
    assert auth.register_user("abc", "Abc12345", "X Y", cfg.ROLE_SEEKER)[0]
    assert not auth.register_user("abc", "Abc12345", "X Y", cfg.ROLE_SEEKER)[0]
    assert fresh.get_user("abc")["password_hash"].startswith("scrypt$")


def test_single_law_firm_account_needs_the_setup_code(fresh):
    assert not auth.create_firm_account("mablaw", "Firm12345", "WRONG")[0]
    assert auth.create_firm_account("mablaw", "Firm12345", auth.setup_code())[0]
    assert not auth.create_firm_account("other", "Firm12345", auth.setup_code())[0]
    assert not fresh.insert_user("second", "x", "Second firm", cfg.ROLE_FIRM)      # also blocked by the database


def test_login_lock_and_disabled_account(fresh):
    auth.register_user("abc", "Abc12345", "X Y", cfg.ROLE_SEEKER)
    for _ in range(auth.MAX_FAILED):
        assert auth.login_user("abc", "wrong")[0] is None
    assert "Too many" in auth.login_user("abc", "Abc12345")[1]
    fresh.update_user("abc", locked_until=None)
    assert auth.login_user("abc", "Abc12345")[0]
    fresh.update_user("abc", active=0)
    assert auth.login_user("abc", "Abc12345")[0] is None and auth.current_user({"username": "abc"}) is None


def test_old_password_hash_is_upgraded(fresh):
    import hashlib
    fresh.insert_user("old", hashlib.sha256(b"secret").hexdigest(), "Old User", cfg.ROLE_SEEKER)
    assert auth.login_user("old", "secret")[0]
    assert fresh.get_user("old")["password_hash"].startswith("scrypt$") and auth.login_user("old", "secret")[0]


# ---------------- first version data ----------------
def test_first_version_claims_are_kept(fresh):
    claims = fresh.get_all_claims()
    assert len(claims) == 17 and {c["claim_id"] for c in claims} == {f"LF-{i:03d}" for i in range(1, 18)}
    seed = json.load(open(cfg.SEED_PATH, encoding="utf-8"))
    assert "users" not in seed and "password" not in json.dumps(seed["claims"]).lower()
    fresh.initialize_database()
    assert len(fresh.get_all_claims()) == 17                                        # not imported twice


# ---------------- workflow, privacy ----------------
def test_claim_ids_are_never_reused(fresh):
    a = fresh.insert_claim({**form(), "lfrs_score": 1})
    with fresh.connect() as c:
        c.execute("DELETE FROM claims WHERE claim_id = ?", (a,))
    assert fresh.insert_claim({**form(), "lfrs_score": 1}) != a


@pytest.mark.parametrize("change", [dict(claimant_name=" "), dict(claim_value=0), dict(funding_required=0),
                                    dict(funding_required=100e6), dict(defendant_name="test mills")])
def test_bad_claims_are_refused(demo, change):
    with pytest.raises(workflow.NotAllowed):
        workflow.submit_claim(user(demo, "demo_seeker"), form(**change))


def test_full_journey(demo):
    firm = user(demo, "mablaw")
    auth.register_user("newseeker", "Abc12345", "New Seeker", cfg.ROLE_SEEKER)
    seeker, investor = user(demo, "newseeker"), user(demo, "demo_investor2")
    cid, _ = workflow.submit_claim(seeker, form())
    sees = lambda u: {c["claim_id"]: c for c in access.visible_claims(u)}

    assert cid in sees(seeker) and cid not in sees(user(demo, "demo_seeker")) and cid not in sees(investor)
    with pytest.raises(workflow.NotAllowed):
        workflow.change_status(firm, cid, cfg.ST_APPROVED)                          # no KYC, no assessment
    with pytest.raises(workflow.NotAllowed):
        workflow.save_firm_assessment(seeker, cid, FACTORS)
    workflow.save_firm_assessment(firm, cid, {**FACTORS, "legal_merits": 4}, "Public", "PRIVATE")
    assert demo.get_claim_by_id(cid)["lfrs_score"] == 68.0                          # the law firm's score is official
    demo.save_kyc("newseeker", dict(party_type="Company", legal_name="Test Mills", id_number="ABC-12345",
                                    phone="0300 1234567", address="x", city="Karachi", source_of_funds="", is_pep=0))
    with pytest.raises(workflow.NotAllowed):
        workflow.change_status(firm, cid, cfg.ST_APPROVED)                          # KYC only pending
    workflow.review_kyc(firm, "newseeker", True)
    workflow.change_status(firm, cid, cfg.ST_APPROVED)

    seen = sees(investor)[cid]
    assert seen["redacted"] and "Test Mills" not in json.dumps(seen) and "Secret" not in json.dumps(seen)
    assert access.kyc_public_view(seen)["status"] == cfg.KYC_VERIFIED                # result yes, identity no
    assert "Karachi" not in json.dumps(seen) and "newseeker" not in json.dumps(seen)
    with pytest.raises(workflow.NotAllowed):
        workflow.submit_claim(seeker, form(), claim_id=cid)                         # locked after approval
    with pytest.raises(workflow.NotAllowed):
        workflow.show_interest(investor, cid, 99e6)
    workflow.show_interest(investor, cid, 15e6)
    with pytest.raises(workflow.NotAllowed):
        workflow.fund_claim(firm, cid, "demo_investor2")                            # access not granted yet

    pdf = demo_data.make_pdf("hello")
    doc = workflow.add_document(seeker, "Invoice", "a.pdf", pdf, claim_id=cid)
    assert access.open_document(investor, doc) is None
    workflow.decide_interest(firm, cid, "demo_investor2", True)
    assert sees(investor)[cid]["claimant_name"] == "Test Mills"
    assert access.open_document(investor, doc) is None                              # not shared yet
    workflow.share_document(firm, doc, cfg.VIS_INVESTOR)
    assert access.open_document(investor, doc)["content"] == pdf
    assert access.open_document(user(demo, "demo_investor"), doc) is None

    workflow.fund_claim(firm, cid, "demo_investor2")
    assert cid not in sees(user(demo, "demo_investor"))                             # funded by somebody else
    with pytest.raises(workflow.NotAllowed):
        workflow.complete_milestone(firm, cid, 2)                                   # out of order
    for i in range(5):
        workflow.complete_milestone(firm, cid, i)
    assert sum(m["released"] for m in demo.get_milestones(cid).values()) == pytest.approx(15e6)
    assert demo.get_claim_by_id(cid)["status"] == cfg.ST_SETTLED
    assert len(demo.get_audit(cid)) >= 12


def test_changed_claim_needs_a_new_assessment(demo):
    firm, seeker = user(demo, "mablaw"), user(demo, "demo_seeker")
    cid, _ = workflow.submit_claim(seeker, form())
    workflow.save_firm_assessment(firm, cid, FACTORS)
    with pytest.raises(workflow.NotAllowed):
        workflow.change_status(firm, cid, cfg.ST_CHANGES)                           # a reason is needed
    workflow.change_status(firm, cid, cfg.ST_CHANGES, "Add the invoice")
    workflow.submit_claim(seeker, form(legal_merits=9), claim_id=cid)
    claim = demo.get_claim_by_id(cid)
    assert claim["status"] == cfg.ST_REVIEW and claim["score_basis"] == "seeker"
    assert "firm" not in demo.get_ratings(cid)
    with pytest.raises(workflow.NotAllowed):
        workflow.submit_claim(user(demo, "demo_seeker2"), form(), claim_id=cid)     # someone else's claim


def test_first_version_claims_never_reach_investors(demo):
    ids = {c["claim_id"] for c in access.visible_claims(user(demo, "demo_investor2"))}
    assert ids and all(int(i[3:]) > 17 for i in ids)


def test_uploads_are_checked_by_content(demo):
    s = user(demo, "demo_seeker")
    with pytest.raises(workflow.NotAllowed):
        workflow.add_document(s, "x", "virus.pdf", b"MZ not a pdf", kyc=True)


def test_kyc_documents_are_private(demo):
    doc = demo.get_documents(kyc_username="demo_seeker")[0]["doc_id"]
    assert access.open_document(user(demo, "mablaw"), doc) and access.open_document(user(demo, "demo_seeker"), doc)
    assert access.open_document(user(demo, "demo_seeker2"), doc) is None
    assert access.open_document(user(demo, "demo_investor"), doc) is None
    assert access.mask_id("12345-1234567-1") == "•••••••••••67-1"
    assert kyc_page.id_problem("Individual", "12345-1234567-1") is None
    assert kyc_page.id_problem("Individual", "123451234567") is not None


def test_audit_trail_cannot_be_changed(demo):
    import sqlite3
    for sql in ("DELETE FROM audit_log", "UPDATE audit_log SET action = 'x'"):
        with pytest.raises(sqlite3.DatabaseError), demo.connect() as c:
            c.execute(sql)


def test_ahp_weights_change_every_score_and_can_be_undone(demo):
    firm = user(demo, "mablaw")
    before = {c["claim_id"]: c["lfrs_score"] for c in demo.get_all_claims()}
    w = {k: 1 / 8 for k in risk.DEFAULT_WEIGHTS}
    workflow.apply_weights(firm, w)
    risk.set_weights(None)
    workflow.load_weights()                                                         # survives a restart
    assert risk.WEIGHTS == pytest.approx(w)
    assert {c["claim_id"]: c["lfrs_score"] for c in demo.get_all_claims()} != before
    workflow.apply_weights(firm, None)
    assert {c["claim_id"]: c["lfrs_score"] for c in demo.get_all_claims()} == before
    A = ahp.build_matrix(3, {(0, 1): 2, (0, 2): 4, (1, 2): 2})
    assert ahp.weights(A) == pytest.approx([4 / 7, 2 / 7, 1 / 7]) and ahp.consistency(A)[2] == pytest.approx(0, abs=1e-9)


def test_pdf_report_hides_names_for_investors(demo):
    import io
    import report_generator as rg
    from pypdf import PdfReader
    claim = access.visible_claims(user(demo, "demo_investor2"))[0]
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(rg.generate_claim_report(claim))).pages)
    real = demo.get_claim_by_id(claim["claim_id"])
    assert real["claimant_name"] not in text and "Hidden" in text and "MAB Law Associate" in text


def test_demo_reset_keeps_real_data(demo):
    demo_data.load("Demo12345")
    assert len([c for c in demo.get_all_claims() if c["is_demo"]]) == 5 and demo.get_user("mablaw")
    demo.clear_demo()
    assert len(demo.get_all_claims()) == 17 and not [u for u in demo.get_users() if u["is_demo"]]


def test_no_private_data_in_the_repository():
    assert "data/" in open(os.path.join(cfg.BASE_DIR, ".gitignore")).read()
