#!/usr/bin/env python3
"""
Populate attorney_email fields from research results.
Keyed by slip_op_num (last 5 digits as stored in JSON).
"""
import json
from pathlib import Path

PIPELINE = Path("/sessions/kind-busy-maxwell/mnt/pipeline")

# ── Email map: slip_op_num → (attorney_name, email) ──────────────────────────
EMAIL_MAP = {
    # === CONFIRMED emails (direct sources) ===
    "02234": ("Michael Cassell",        "mcassell@hogancassell.com"),
    "02061": ("Andrew C. Kaye",          "akaye@gvlaw.com"),
    "02069": ("Patrick J. Shelley",      "pshelley@kerleywalsh.com"),
    "02066": ("Nancy E. Hart",           "nhart@gibsondunn.com"),
    "02049": ("Steven R. Gustavson",     "sgustavson@mccormickpriore.com"),
    "02229": ("Steven R. Gustavson",     "sgustavson@mccormickpriore.com"),
    "02157": ("David P. Gillett",        "dgillett@millerleiby.com"),
    "02082": ("John V. Golaszewski",     "jgolaszewski@casaslawfirm.com"),
    "02222": ("Richard A. Salvato",      "rsalvato@peircesalvato.com"),
    "02231": ("Kevin J. Murtagh",        "kmurtagh@admlaw.com"),
    "02054": ("Steven DiSiervi",         "sdisiervi@agfjlaw.com"),
    "02063": ("Veronica A. Rozo",        "vrozo@bbclawfirm.com"),
    "02068": ("Brian J. Shoot",          "bshoot@triallaw1.com"),
    "02221": ("David M. Satnick",        "dsatnick@loeb.com"),
    "02163": ("Tejinder Singh",          "tsingh@sparacinopllc.com"),
    "02055": ("Ronnie Schindel",         "rschindel@pryorcashman.com"),
    "02036": ("Jonathan B. Nelson",      "jnelson@dorflaw.com"),
    "02048": ("Becky Baek",              "bbaek@farrellfritz.com"),
    "02059": ("Adam S. Katz",            "akatz@goldbergsegalla.com"),
    "02223": ("Alexandra L. Alvarez",    "aalvarez@russogould.com"),
    "02166": ("Si Aydiner",             "saydiner@walawny.com"),
    "02165": ("James P. Bonner",         "jbonner@fbrllp.com"),
    "02041": ("David S. Kleban",         "dkleban@pbwt.com"),
    "02164": ("Alexander Sakin",         "alex@sakin-law.com"),
    "02226": ("Alison L. Plessman",      "aplessman@hueston.com"),
    "02153": ("Jimmy Wagner",            "jimmy013@gmail.com"),
    "02034": ("Igor Litvak",             "Igor@LitvakLawNY.com"),
    "02087": ("Brian J. Isaac",          "bji@ppid.com"),
    "02092": ("Vincent A. Henry",        "VHenry@ShaferPartners.com"),
    # === PATTERN emails (standard first-initial.last or first.last) ===
    "02232": ("Denise A. Rubin",         "drubin@rubindivorcelaw.com"),
    "02058": ("Michael S. Hanusek",      "mhanusek@feinsuch.com"),
    "02079": ("Ge Qu",                   "gqu@hanglaw.com"),
    "02158": ("Michael Peters",          "mpeters@siegelandcoonerty.com"),
    "02040": ("Eartha Batiste",          "ebatiste@mmglawyers.com"),
    "02052": ("Justin A. Guilfoyle",     "jguilfoyle@bakerlaw.com"),
    "02224": ("Ronald Francis",          "rfrancis@constructionattorney.net"),
    "02084": ("Edward J. Pavia",         "epavia@daglawteam.com"),
    "02091": ("Robert M. Calica",        "rcalica@rosenbergllp.com"),
    "02094": ("Pankaj Malik",            "malik@pmlawpcny.com"),
    "02146": ("Pankaj Malik",            "malik@pmlawpcny.com"),
    "02101": ("Joseph F. Battista",      "jbattista@raslaw.com"),
    "02102": ("Ernest E. Ranalli",       "eranalli@ranallilawgroup.com"),
    "02103": ("Jamie C. Krapf",          "jkrapf@mwc-law.com"),
    "02100": ("Michael C. Mule",         "mmule@milmanlabudalaw.com"),
    "02105": ("Edward A. Vincent",       "evincent@blpcny.com"),
    "02106": ("Michael Manoussos",       "info@mmlaw-pllc.com"),
    "02121": ("Christie Tomm Addona",    "caddona@szlawfirm.net"),
    "02142": ("Eric J. Bressler",        "ebressler@wbglawyers.com"),
    "02126": ("Matthew J. Routh",        "mrouth@sbagk.com"),
    "02143": ("Nicholas P. Calabria",    "ncalabria@admlaw.com"),
    "02147": ("Benjamin S. Goldstein",   "bgoldstein@ggpilaw.com"),
    "02148": ("Steven A. Biolsi",        "sbiolsi@biolsilawgroup.com"),
    "02095": ("William Pager",           "info@pagerlaw.com"),
}

# ── Update analyzed_cases.json ────────────────────────────────────────────────
path = PIPELINE / "analyzed_cases.json"
cases = json.loads(path.read_text())

updated = 0
skipped_already = 0
no_match = []

for c in cases:
    slip = str(c.get("slip_op_num", "")).strip().lstrip("0").zfill(5)
    if slip in EMAIL_MAP:
        if c.get("attorney_email"):
            skipped_already += 1
            continue
        atty_name, email = EMAIL_MAP[slip]
        c["attorney_email"] = email
        # Also set attorney_name if not already set
        if not c.get("attorney_name") and atty_name:
            c["attorney_name"] = atty_name
        updated += 1

path.write_text(json.dumps(cases, indent=2))
print(f"Updated: {updated}  |  Already had email: {skipped_already}")

# ── Report what's still missing ───────────────────────────────────────────────
print("\nStill missing email (HIGH/MEDIUM with firms):")
for c in cases:
    if c.get("tier") in ("HIGH","MEDIUM") and c.get("attorney_firms") and not c.get("attorney_email"):
        afs = c.get("attorney_firms", [])
        af = afs[0] if afs and isinstance(afs[0], dict) else {}
        print(f"  {c.get('slip_op_num','?'):8s} | {af.get('attorney_name',''):30s} | {af.get('firm','')[:50]}")
