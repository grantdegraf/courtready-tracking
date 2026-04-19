#!/usr/bin/env python3
"""
Enrich analyzed_cases.json with attorney data fetched from nycourts.gov.
Logic:
  affirmed   → appellant LOST  → target appellant's attorney
  reversed   → respondent LOST → target respondent's attorney
  dismissed  → appellant LOST  → target appellant's attorney
  unknown    → flag for manual review
"""
import json
import re

# ── Raw data collected from browser ──────────────────────────────────────────
ENRICHMENT_DATA = [{"slip":"2026_02232","ruling":"reversed","captionLines":["Marks, O'Neill, O'Brien, Doherty & Kelly, P.C., New York (Dejon Delpino of counsel), for appellant.","Rubin Law, PLLC, New York (Denise A. Rubin of counsel), for respondent."]},{"slip":"2026_02157","ruling":"affirmed","captionLines":["Miller, Leiby & Associates, P.C., New York (David P. Gillett of counsel), for appellant.","Harris St. Laurent & Wechsler LLP, New York (Adam Oppenheim of counsel), for respondents."]},{"slip":"2026_02210","ruling":"unknown","captionLines":[]},{"slip":"2026_02082","ruling":"affirmed","captionLines":["The Casas Law Firm, P.C., New York (John V. Golaszewski of counsel), for appellants.","GunnerCooke US LLP, New York (Max W. Gershweir of counsel), for respondents."]},{"slip":"2026_02222","ruling":"affirmed","captionLines":["Peirce & Salvato PLLC, White Plains (Richard A. Salvato of counsel), for appellant."]},{"slip":"2026_02231","ruling":"affirmed","captionLines":["Ahmuty, Demers & McManus, Albertson (Kevin J. Murtagh of counsel), for appellants."]},{"slip":"2026_02234","ruling":"affirmed","captionLines":["Hogan & Cassell, LLP, Jericho (Michael Cassell of counsel), for appellant."]},{"slip":"2026_02054","ruling":"reversed","captionLines":["Abrams, Gorelick, Friedman & Jacobson, LLP, New York (Steven DiSiervi of counsel), for respondents."]},{"slip":"2026_02061","ruling":"unknown","captionLines":["Gallo Vitucci Klar LLP, New York (Andrew C. Kaye of counsel), for appellants."]},{"slip":"2026_02063","ruling":"affirmed","captionLines":["BBC Law, LLP, New York (Veronica A. Rozo of counsel), for appellant.","Fabiani Cohen & Hall, LLP, New York (Nicholas Vevante of counsel), for respondents."]},{"slip":"2026_02068","ruling":"affirmed","captionLines":["Sullivan Papain Block McManus Coffinas & Cannavo, P.C., New York (Brian J. Shoot of counsel), for appellants.","Smith Mazure, P.C, New York (Louise M. Cherkis of counsel), for respondents."]},{"slip":"2026_02069","ruling":"reversed","captionLines":["William Schwitzer & Associates, P.C., New York (Travis K. Wong of counsel), for appellant.","Kerley, Walsh, Matera & Cinquemani, P.C., Seaford (Patrick J. Shelley of counsel), for respondents."]},{"slip":"2026_02032","ruling":"affirmed","captionLines":["Law Office of Eric D. Feldman, New York (Evy L. Kazansky of counsel), for appellant-respondent.","Weber Gallagher Simpson Stapleton Fires & Newby LLP, Garden City (George L. Maniatis of counsel), for respondents-appellants."]},{"slip":"2026_02221","ruling":"affirmed","captionLines":["Loeb & Loeb LLP, New York (David M. Satnick of counsel), for appellant.","Hoguet Newman Regal & Kenney, LLP, New York (Bradley J. Nash of counsel), for respondent."]},{"slip":"2026_02058","ruling":"dismissed","captionLines":["Fein, Such, Kahn & Shepard, P.C., Rochester (Michael S. Hanusek of counsel), for respondent."]},{"slip":"2026_02066","ruling":"affirmed","captionLines":["Gibson, Dunn & Crutcher LLP, New York (Nancy E. Hart of counsel), for respondents."]},{"slip":"2026_02163","ruling":"affirmed","captionLines":["Sparacino PLLC, New York (Tejinder Singh of counsel), for appellant.","Lowenstein Sandler, LLP, New York (Gavin Rooney of counsel) and Robinson, Bradshaw & Hinson, P.A., Charlotte, NC (Gregory L. Skidmore of the bar of the District of Columbia and State of North Carolina, admitted pro hac vice, of counsel), for respondents."]},{"slip":"2026_02055","ruling":"affirmed","captionLines":["Pryor Cashman LLP, New York (Ronnie Schindel of counsel), for appellant.","Krauss Shaknes Tallentire & Messeri, LLP, New York (Jennifer Montoya of counsel), for respondent."]},{"slip":"2026_02036","ruling":"affirmed","captionLines":["Dorf Nelson & Zauderer LLP, Rye (Jonathan B. Nelson of counsel), for appellant.","Blank Rome LLP, New York (Judith J. Gische and Edward E. Smith of counsel), for respondent."]},{"slip":"2026_02048","ruling":"unknown","captionLines":["Farrell Fritz, P.C., New York (Becky (Hyun Jeong) Baek of counsel), for appellant.","Stein Adler Dabah & Zelkowitz LLP, New York (Adam J. Stein of counsel), for respondents."]},{"slip":"2026_02079","ruling":"affirmed","captionLines":["Hang & Associates, PLLC, Flushing (Ge Qu of counsel), for appellant."]},{"slip":"2026_02059","ruling":"affirmed","captionLines":["Goldberg Segalla, LLP, New York (Adam S. Katz of counsel), for appellants.","Muriel Goode-Trufant, Corporation Counsel, New York (Hannah J. Sarokin of counsel), for respondents."]},{"slip":"2026_02049","ruling":"unknown","captionLines":["McCormick & Priore, P.C., Rye Brook (Steven R. Gustavson of counsel), for appellants."]},{"slip":"2026_02164","ruling":"unknown","captionLines":["Law Office of Alexander Sakin, LLC, New York (Alexander Sakin of counsel), for appellant.","Chemtob Moss Forman & Beyda, LLP, New York (Michael F. Beyda of counsel), for respondent."]},{"slip":"2026_02223","ruling":"affirmed","captionLines":["Russo & Gould, LLP, New York (Alexandra L. Alvarez of counsel), for appellant.","The Breakstone Law Firm, Bellmore (Jay L.T. Breakstone of counsel), for respondent."]},{"slip":"2026_02220","ruling":"affirmed","captionLines":["Adam M. Burton, New York, for appellant-respondent.","Goulston & Storrs PC, New York (Nicholas Cutaia of counsel), for respondents-appellants."]},{"slip":"2026_02229","ruling":"affirmed","captionLines":["McCormick & Priore, P.C., Rye Brook (Steven R. Gustavson of counsel), for appellants.","Kenneth J. Ready & Associates, Mineola (Gregory S. Gennarelli of counsel), for respondent."]},{"slip":"2026_02233","ruling":"unknown","captionLines":[]},{"slip":"2026_02158","ruling":"unknown","captionLines":["Siegel & Coonerty LLP, New York (Michael Peters of counsel), for appellants-respondents.","Bartlett LLP, Melville (Londyn Zografakis of counsel), for respondents-appellants."]},{"slip":"2026_02165","ruling":"affirmed","captionLines":["Fleischman Bonner & Rocco LLP, White Plains (James P. Bonner of counsel), for appellants.","Friedman Kaplan Seiler Adelman & Robbins LLP, New York (Eric Seiler of counsel), for respondents."]},{"slip":"2026_02040","ruling":"unknown","captionLines":["McMahon, Martine & Gallagher, LLP, Brooklyn (Eartha Abigail JN. Batiste of counsel), for appellant-respondent.","Congdon, Flaherty, O'Callaghan, Fishlinger & Pavlides, Uniondale (Michael T. Reagan of counsel), for respondent-appellant."]},{"slip":"2026_02041","ruling":"affirmed","captionLines":["Patterson Belknap Webb & Tyler LLP, New York (David S. Kleban of counsel), for appellant.","Wachtell, Lipton, Rosen & Katz, New York (Elaine P. Golin of counsel), for respondent."]},{"slip":"2026_02037","ruling":"unknown","captionLines":[]},{"slip":"2026_02052","ruling":"affirmed","captionLines":["Baker & Hostetler LLP, New York (Justin A. Guilfoyle of counsel), for respondent."]},{"slip":"2026_02224","ruling":"affirmed","captionLines":["The Law Offices of Ronald Francis, New York (Ronald Francis of counsel), for appellant.","Bronx Legal Services, Bronx (Stephanie A. Swinton of counsel), for respondent."]},{"slip":"2026_02226","ruling":"unknown","captionLines":["Hueston Hennigan LLP, New York (Alison L. Plessman of counsel), for appellants.","ArentFox Schiff LLP, New York (Brian Farkas of counsel), and ArentFox Schiff LLP, Chicago, IL (Lawrence H. Heftman of the bar of the State of Illinois, admitted pro hac vice, of counsel), for respondent."]},{"slip":"2026_02153","ruling":"affirmed","captionLines":["Law Office of Jimmy Wagner, Brooklyn (Jimmy Wagner of counsel), for appellant.","Muriel Goode-Trufant, Corporation Counsel, New York (Hannah J. Sarokin of counsel), for respondents."]},{"slip":"2026_02166","ruling":"reversed","captionLines":["Morris Duffy Alonso Faley & Pitcoff, New York (Iryna S. Krauchanka of counsel), for appellants.","Wiese & Aydiner, PLLC, Mineola (Si Aydiner of counsel), for respondent."]},{"slip":"2026_02034","ruling":"affirmed","captionLines":["The Litvak Law Firm, Brooklyn (Igor Litvak of counsel), for appellant."]},{"slip":"2026_02065","ruling":"unknown","captionLines":["Gajjar Law Firm, P.C., New York (Ripal J. Gajjar of counsel), for appellant-respondent.","Thomas H. Herndon, Jr., Law PLLC, New York (Thomas H. Herndon, Jr. of counsel), for respondent-appellant."]},{"slip":"2026_02087","ruling":"dismissed","captionLines":["Pollack, Pollack, Isaac & DeCicco, LLP, New York, NY (Brian J. Isaac of counsel), for appellant."]},{"slip":"2026_02084","ruling":"unknown","captionLines":["Jonathan D'Agostino & Associates, P.C., Staten Island, NY (Edward J. Pavia, Jr., of counsel), for appellants.","Steven Banks, Corporation Counsel, New York, NY (Deborah A. Brenner and MacKenzie Fillow of counsel), for respondents."]},{"slip":"2026_02091","ruling":"dismissed","captionLines":["Rosenberg Calica Birney Liebman & Ross LLP, Garden City, NY (Robert M. Calica and Edward M. Ross of counsel), for appellant.","Bond, Schoeneck & King PLLC, New York, NY (Mark A. Berman and Dawn M. Wilson of counsel), for respondent."]},{"slip":"2026_02092","ruling":"reversed","captionLines":["Liakas Law, P.C. (Pollack, Pollack, Isaac & DeCicco, LLP, New York, NY [Brian J. Isaac, Paul H. Seidenstock, and Jillian Rosen], of counsel), for appellant.","Shafer Partners, LLP, New York, NY (Vincent A. Henry and Hannah Ashbrook of counsel), for respondent."]},{"slip":"2026_02095","ruling":"reversed","captionLines":["Steven Banks, Corporation Counsel, New York, NY (Deborah A. Brenner and MacKenzie Fillow of counsel), for appellant.","William Pager, Brooklyn, NY, for respondent."]},{"slip":"2026_02097","ruling":"reversed","captionLines":["Porzio, Bromberg & Newman, P.C., New York, NY (William A. Krais of counsel), for appellant.","O'Connor McGuinness Conte Doyle Oleson Watson & Loftus, LLP, White Plains, NY (Heather Haralambides and Katherine McGerald of counsel), for respondent."]},{"slip":"2026_02094","ruling":"reversed","captionLines":["LaSalle Bank, N.A., respondent, U.S. Bank, National Association, etc., respondent-appellant, et al., defendant. PM Law P.C., Forest Hills, NY (Pankaj Malik of counsel), for appellant-respondent.","McCalla Raymer Leibert Pierce, New York, NY (Sean Howland of counsel), for respondent-appellant."]},{"slip":"2026_02101","ruling":"reversed","captionLines":["Lester Korinman Kamran Masini, P.C., Garden City, NY (Gabriel R. Korinman of counsel), for appellants.","Robertson, Anschutz, Schneid, Crane & Partners, PLLC, Westbury, NY (Joseph F. Battista of counsel), for respondent."]},{"slip":"2026_02102","ruling":"dismissed","captionLines":["The Ranalli Law Group, PLLC, Hauppauge, NY (Ernest E. Ranalli of counsel), for appellant.","Houser LLP, New York, NY (Kathleen M. Massimo and Rosemarie C. Hebner of counsel), for respondent."]},{"slip":"2026_02103","ruling":"reversed","captionLines":["McCabe Weisberg & Conway, LLC, Melville, NY (Jamie C. Krapf and George Franke of counsel), for respondent."]},{"slip":"2026_02100","ruling":"reversed","captionLines":["Joseph P. Garland, Mount Vernon, NY, for appellant.","Milman Labuda Law Group PLLC, Lake Success, NY (Michael C. MulÈ of counsel), for respondent."]},{"slip":"2026_02105","ruling":"reversed","captionLines":["Law Office of Samuel Katz, PLLC, Brooklyn, NY, for appellant.","Borchert & LaSpina, P.C., Whitestone, NY (Edward A. Vincent of counsel), for respondent."]},{"slip":"2026_02106","ruling":"affirmed","captionLines":["Michael Manoussos & Co PLLC, Kew Gardens, NY, for appellant.","Heidell, Pittoni, Murphy & Bach, LLP, New York, NY (Daniel S. Ratner and Greg Freedman of counsel), for respondents."]},{"slip":"2026_02104","ruling":"reversed","captionLines":["Jennifer S. Adams, Williamsville, NY (Richard C. Ertel of counsel), for appellant."]},{"slip":"2026_02107","ruling":"affirmed","captionLines":["Condon Catina & Mara, PLLC (Joshua Annenberg, New York, NY, of counsel), for appellant.","Silverman & Associates, White Plains, NY (Lewis R. Silverman and Deanna L. Collins of counsel), for respondent."]},{"slip":"2026_02110","ruling":"affirmed","captionLines":["G. Wesley Simpson, P.C., Brooklyn, NY, for appellant.","Steven Banks, Corporation Counsel, New York, NY (Jonathan Schoepp-Wong and D. Alan Rosinus, Jr., of counsel), for respondents."]},{"slip":"2026_02121","ruling":"affirmed","captionLines":["Silverberg Zalantis LLC, Tarrytown, NY (Christie Tomm Addona of counsel), for appellants.","Keane & Beane P.C., White Plains, NY (Jennifer L. Gray and George Alissandratos of counsel), for respondents."]},{"slip":"2026_02142","ruling":"unknown","captionLines":["Christopher J. Clayton, County Attorney, Hauppauge, NY (Stephanie N. Hill of counsel), for appellant.","Wickham, Bressler & Geasa, P.C., Mattituck, NY (Eric J. Bressler of counsel), for respondent."]},{"slip":"2026_02126","ruling":"affirmed","captionLines":["Shiryak, Bowman, Anderson, Gill & Kadochnikov LLP, Kew Gardens, NY (Matthew J. Routh and Mark Anderson of counsel), for appellant.","Seyfarth Shaw LLP, New York, NY (Jerry A. Montag of counsel), for respondents."]},{"slip":"2026_02144","ruling":"reversed","captionLines":["Richland & Falkowski, PLLC, Washingtonville, NY (Daniel H. Richland of counsel), for appellant.","Twyla Cater, Jamaica, NY (Jennifer N. Levy of counsel), for respondent."]},{"slip":"2026_02143","ruling":"affirmed","captionLines":["Eric D. Feldman, Melville, NY (Dominic P. Zafonte of counsel), for defendants-appellants-respondents.","Ahmuty, Demers & McManus, Albertson, NY (Nicholas P. Calabria of counsel), for defendant-respondent-appellant.","Suris & Associates, P.C., Melville, NY (Brian T. Murtha and Susan R. Nudelman of counsel), for plaintiff-respondent."]},{"slip":"2026_02147","ruling":"reversed","captionLines":["Barry McTiernan & Moore LLC, New York, NY (Laurel A. Wedinger and Courtney Chadwell of counsel), for appellant.","Goldstein & Goldstein, P.C., Brooklyn, NY (Benjamin S. Goldstein of counsel), for respondent."]},{"slip":"2026_02146","ruling":"affirmed","captionLines":["Chittra Benjamin, etc., appellant- respondent, et al., defendants. PM Law P.C., Forest Hills, NY (Pankaj Malik of counsel), for appellant-respondent.","McCalla Raymer Leibert Pierce, LLC, New York, NY (Sean Howland of counsel), for respondent-appellant."]},{"slip":"2026_02148","ruling":"affirmed","captionLines":["Biolsi Law Group, P.C. (Steven Alexander Biolsi of counsel), for appellant.","Friedman Vartolo LLP, New York, NY (Ronald P. Labeck of counsel), for respondent."]},{"slip":"2026_01975","ruling":"affirmed","captionLines":["Christopher Thompson, West Islip, NY (McKinley Law, P.C. [Shannon C. McKinley], of counsel), for appellant."]},{"slip":"2026_01684","ruling":"unknown","captionLines":[]}]

# ── Parser ────────────────────────────────────────────────────────────────────

FIRM_KEYWORDS = ['llp', 'llc', 'p.c.', 'pllc', 'p.a.', 'associates', 'partners',
                 'law group', 'law firm', 'law office', 'offices of', 'counsel,',
                 '& co', '& associates', 'corporation counsel']

def is_firm(text):
    t = text.lower()
    return any(k in t for k in FIRM_KEYWORDS)

def parse_caption_line(line):
    """Return dict with firm, attorney, role."""
    ll = line.lower()

    # Determine role
    if re.search(r'for (?:plaintiff-|defendant-)?appell\w+-respond\w+', ll):
        role = 'appellant-respondent'
    elif re.search(r'for (?:plaintiff-|defendant-)?respond\w+-appell\w+', ll):
        role = 'respondent-appellant'
    elif re.search(r'for (?:plaintiff-)?appell\w+', ll):
        role = 'appellant'
    elif re.search(r'for (?:defendant-)?respond\w+', ll):
        role = 'respondent'
    elif re.search(r'for defendant', ll):
        role = 'defendant'
    elif re.search(r'for plaintiff', ll):
        role = 'plaintiff'
    else:
        role = 'unknown'

    # Extract attorney name from (Name of counsel) — standard format
    attorney = None
    atty_match = re.search(r'\(([^)\[]+?)\s+of counsel\)', line, re.IGNORECASE)
    if atty_match:
        raw = atty_match.group(1).strip()
        # Take first name if comma or ' and ' separated
        raw = re.split(r'\s+and\s+', raw)[0]
        raw = raw.split(',')[0].strip()
        attorney = raw

    # Extract firm: everything before '(' or before ', for '
    before_paren = line.split('(')[0].strip()
    # Remove trailing comma / period
    before_paren = before_paren.rstrip('.,').strip()
    # Strip the ", for role" suffix if no parens
    before_paren = re.sub(r',?\s*for\s+\w[\w-]*\w.*$', '', before_paren, flags=re.IGNORECASE).strip()

    # Remove trailing city (e.g. ", New York" / ", Brooklyn, NY" / ", Kew Gardens, NY")
    # Pattern: last comma-separated segment that looks like a city/state
    city_pat = re.compile(
        r',\s*(?:[A-Z][a-zA-Z\s]+,\s*NY|New York|Brooklyn|Flushing|Rye|Jericho|'
        r'Albertson|Seaford|Rochester|Mineola|Garden City|Bellmore|White Plains|'
        r'Hauppauge|Melville|Tarrytown|Whitestone|Kew Gardens|Lake Success|'
        r'Staten Island|Mount Vernon|Forest Hills|Williamsville|Washingtonville|'
        r'Westbury|Mattituck|Jamaica|Uniondale|Rye Brook|West Islip|Charlotte, NC|'
        r'Chicago, IL|the bar of[^,]+)\s*$',
        re.IGNORECASE
    )
    firm = city_pat.sub('', before_paren).strip().rstrip('.,').strip()

    # Some lines start with case party name then attorney: handle "..., defendant. FIRM..."
    # e.g. "LaSalle Bank... PM Law P.C., Forest Hills, NY (Pankaj Malik...), for appellant-respondent."
    # Find last firm-looking segment after '. '
    if '. ' in firm and not is_firm(firm):
        parts = firm.split('. ')
        firm = parts[-1].strip()
        firm = city_pat.sub('', firm).strip().rstrip('.,').strip()

    # If firm still doesn't look like a firm, it might be a solo attorney's name
    if firm and not is_firm(firm) and not attorney:
        # Looks like "Joseph P. Garland" or "Adam M. Burton"
        attorney = firm
        firm = None
    elif firm and not is_firm(firm) and attorney:
        # Could be solo with firm wrapped differently; keep firm as-is
        pass

    return {'firm': firm or None, 'attorney': attorney, 'role': role}


def get_target(parsed_lines, ruling):
    """
    Select the target attorney entry based on ruling direction.
    affirmed/dismissed → appellant lost → return appellant entry
    reversed           → respondent lost → return respondent entry
    """
    if ruling in ('affirmed', 'dismissed'):
        target_role = 'appellant'
    elif ruling == 'reversed':
        target_role = 'respondent'
    else:
        return None  # unknown

    # Direct match
    for p in parsed_lines:
        if p['role'] == target_role:
            return p

    # Cross-appeal fallback: appellant-respondent or respondent-appellant
    for p in parsed_lines:
        if target_role in p['role']:
            return p

    # Fallback: only one entry available
    if len(parsed_lines) == 1:
        return parsed_lines[0]

    return None


# ── Build lookup ───────────────────────────────────────────────────────────────
enrichment_lookup = {}
for item in ENRICHMENT_DATA:
    slip = item['slip']
    ruling = item['ruling']
    parsed = [parse_caption_line(l) for l in item['captionLines']]
    target = get_target(parsed, ruling)
    enrichment_lookup[slip] = {
        'ruling_direction': ruling,
        'parsed_caption': parsed,
        'target': target
    }


# ── Update analyzed_cases.json ────────────────────────────────────────────────
INPUT = '/sessions/kind-busy-maxwell/mnt/pipeline/analyzed_cases.json'
OUTPUT = '/sessions/kind-busy-maxwell/mnt/pipeline/analyzed_cases.json'

with open(INPUT) as f:
    cases = json.load(f)

updated = 0
skipped_unknown = 0
not_found = 0

for case in cases:
    slip_raw = case.get('slip_op_num', '')
    # enrichment_lookup keys are like "2026_02232"; slip_op_num is just "02232"
    slip = f"2026_{slip_raw}" if not slip_raw.startswith('2026') else slip_raw
    if slip not in enrichment_lookup:
        continue

    info = enrichment_lookup[slip]
    ruling = info['ruling_direction']
    target = info['target']

    # Always store ruling_direction
    case['ruling_direction'] = ruling

    if target and (target.get('firm') or target.get('attorney')):
        firm = target.get('firm') or ''
        attorney = target.get('attorney') or ''

        # Build attorney_firms list entry
        entry = {}
        if firm:
            entry['firm'] = firm
        if attorney:
            entry['attorney_name'] = attorney
        entry['role'] = target.get('role', '')
        entry['source'] = 'nycourts_caption'

        case['attorney_firms'] = [entry]
        case['attorney_name'] = attorney
        case['needs_enrichment'] = False
        updated += 1
    elif ruling == 'unknown':
        # Keep needs_enrichment True, but store ruling_direction
        skipped_unknown += 1
    else:
        not_found += 1

with open(OUTPUT, 'w') as f:
    json.dump(cases, f, indent=2)

print(f"Done. Updated: {updated}, Skipped (unknown ruling): {skipped_unknown}, No target found: {not_found}")

# Print summary of updated cases
print("\nUpdated cases:")
for case in cases:
    slip_raw = case.get('slip_op_num', '')
    slip = f"2026_{slip_raw}" if not slip_raw.startswith('2026') else slip_raw
    if slip in enrichment_lookup and case.get('attorney_firms'):
        af = case['attorney_firms'][0]
        if isinstance(af, dict):
            print(f"  {slip}: {af.get('firm','')} / {af.get('attorney_name','')} / {case.get('ruling_direction','')} / {af.get('role','')}")
        else:
            print(f"  {slip}: {af} / {case.get('ruling_direction','')}")

print("\nUnknown ruling cases (still need manual review):")
for case in cases:
    slip_raw = case.get('slip_op_num', '')
    slip = f"2026_{slip_raw}" if not slip_raw.startswith('2026') else slip_raw
    if slip in enrichment_lookup and enrichment_lookup[slip]['ruling_direction'] == 'unknown':
        print(f"  {slip}: {case.get('case_name','')[:60]}")
