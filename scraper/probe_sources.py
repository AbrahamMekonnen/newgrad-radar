"""One-time check: which social service employers have a public job feed?"""
import re, time, requests
from concurrent.futures import ThreadPoolExecutor
from social_work import title_matches
KNOWN = {"lever": ["coloradocoalition","glide","wr"], "smartrecruiters": ["HumanServiceAgency","STJOSEPHCENTER","PositiveCare1"],
 "breezy": ["compass-family-services"], "ashby": ["vynca","sailorhealth","fira-health","abby-care"],
 "greenhouse": ["crestwoodcareers","lighthousebehavioralhealthsolutions"]}
NAMES = """Covenant House|The Trevor Project|RAICES|Global Refuge|International Rescue Committee|HIAS|Church World Service|USCRI|Bethany Christian Services|KVC Health Systems|Youth Villages|Sheltering Arms|Graham Windham|Good Shepherd Services|The Door|Safe Horizon|Sanctuary for Families|Urban Resource Institute|Henry Street Settlement|University Settlement|Goddard Riverside|BronxWorks|Project Renewal|Breaking Ground|Services for the UnderServed|Community Access|Fountain House|Housing Works|Bowery Residents Committee|Win NYC|Homes for the Homeless|HELP USA|Volunteers of America|Catholic Charities|Lutheran Social Services|Jewish Family Service|Friendship Place|Pathways to Housing DC|Miriams Kitchen|So Others Might Eat|N Street Village|Community of Hope|Calvary Womens Services|House of Ruth|Doorways|Bridges to Independence|Cornerstones|Northern Virginia Family Service|Pathway Homes|New Hope Housing|PRS Inc|Safe Shores|Sasha Bruce Youthwork|Latin American Youth Center|Marys Center|Unity Health Care|Community Connections|Hillcrest Children|MBI Health|Health Care for the Homeless|Catholic Relief Services|Family Service Foundation|HomeAgain|Richmond Behavioral Health|ReEstablish Richmond|UMFS|Virginia Home for Boys and Girls|Better Housing Coalition|Commonwealth Catholic Charities|Intercept Health|National Counseling Group|Elevance|ForKids|Samaritan House|The Up Center|Hope House|Crossroads Community|Pine Street Inn|FamilyAid|Heading Home|Bridge Over Troubled Waters|Vinfen|Bay Cove Human Services|Justice Resource Institute|The Home for Little Wanderers|Riverside Community Care|Advocates|Project Place|Rosies Place|Casa Myrna|Preble Street|Amistad|Spurwink|Sweetser|Institute for Family Health|Lifespan|Crossroads Rhode Island|Community Solutions|Year Up|City Year|Communities In Schools|Big Brothers Big Sisters|Boys and Girls Clubs|Boys Town|YWCA|YMCA|United Way|Easterseals|Goodwill|The Arc|Easter Seals|ResCare|Sevita|Clarvida|Pathways|Thrive Behavioral|Camelot Care|Benchmark Human Services|Dungarvin|LifeWorks|Any Baby Can|SAFE Alliance|Foundation Communities|Caritas of Austin|Haven for Hope|BakerRipley|Santa Maria Hostel|Houston Area Womens Center|Family Endeavors|Endeavors|Southwest Key|Urban Alliance|Larkin Street|Hamilton Families|Swords to Plowshares|Episcopal Community Services|LifeMoves|HomeFirst|Abode Services|Path|Downtown Womens Center|Weingart|LA Family Housing|The People Concern|Union Station Homeless Services|Hathaway Sycamores|Pacific Clinics|Seneca Family of Agencies|Five Acres|Aviva|Jovenes|Transition Projects|Central City Concern|Cascadia Health|Bradley Angle|New Avenues for Youth|YouthCare|DESC|Plymouth Housing|Mary's Place|Compass Health|Wellspring Family Services|Family Tree|Urban Peak|Mental Health Partners|Thresholds|Heartland Alliance|Chicago Coalition|Brightpoint|Lawrence Hall|Children's Home and Aid|Metropolitan Family Services|Erie Neighborhood House|Cityblock Health|Unite Us|Somatus|Wellbe|ChenMed|Equip Health|Pair Team|Waymark|Papa|Upward Health|Main Street Health|Aspire Living and Learning|Center for Employment Solutions|Center for Urban Community Services|Osborne Association|Fortune Society|Exodus Transitional|Vera Institute|Nurse Family Partnership|Healthy Families|Horizons for Homeless Children|Crisis Text Line|RAINN|National Domestic Violence Hotline|Polaris Project|Tahirih Justice Center|Ayuda|CASA|KIND|Kids in Need of Defense|Samaritas|Bethany|Pressley Ridge|Devereux|Merakey|JusticeWorks|Turning Points for Children|Project HOME|Mental Health America|Community Bridges|Lutheran Services Carolinas|Crossnore|Alexander Youth Network|Thompson|Roof Above|Triangle Family Services|InterAct|Families Together|Monarch""".split("|")
def slugs(n):
    b=re.sub(r"[^a-z0-9 ]","",n.lower()); return list(dict.fromkeys([b.replace(" ",""), b.replace(" ","-")]))
H={"User-Agent":"Mozilla/5.0 (compatible; JobRadar/1.0)","Accept":"application/json"}
def get(u):
    try:
        r=requests.get(u,headers=H,timeout=15,allow_redirects=False)
        return r.json() if r.status_code==200 else None
    except Exception: return None
def greenhouse(t): d=get(f"https://boards-api.greenhouse.io/v1/boards/{t}/jobs"); return [(j["title"],(j.get("location")or{}).get("name")) for j in d["jobs"]] if d else None
def lever(t): d=get(f"https://api.lever.co/v0/postings/{t}?mode=json"); return [(j["text"],(j.get("categories")or{}).get("location")) for j in d] if isinstance(d,list) else None
def ashby(t): d=get(f"https://api.ashbyhq.com/posting-api/job-board/{t}"); return [(j["title"],j.get("location")) for j in d.get("jobs",[])] if d else None
def smartrecruiters(t):
    d=get(f"https://api.smartrecruiters.com/v1/companies/{t}/postings?limit=100"); return [(j["name"],(j.get("location")or{}).get("region")) for j in d["content"]] if d and d.get("totalFound") else None
def breezy(t): d=get(f"https://{t}.breezy.hr/json"); return [(j["name"],((j.get("location")or{}).get("name"))) for j in d] if isinstance(d,list) else None
def bamboohr(t): d=get(f"https://{t}.bamboohr.com/careers/list"); return [(j["jobOpeningName"],str((j.get("location")or{}).get("state"))) for j in d.get("result",[])] if d else None
def recruitee(t): d=get(f"https://{t}.recruitee.com/api/offers"); return [(j["title"],j.get("location")) for j in d.get("offers",[])] if d else None
S={f.__name__:f for f in (greenhouse,lever,ashby,smartrecruiters,breezy,bamboohr,recruitee)}
def run(kind):
    out=[]; toks=KNOWN.get(kind,[])+[s for n in NAMES for s in slugs(n)]
    for t in dict.fromkeys(toks):
        time.sleep(0.35)
        try: jobs=S[kind](t)
        except Exception: jobs=None
        if jobs:
            good=[j for j in jobs if title_matches(j[0] or "")]
            out.append((len(good),kind,t,len(jobs),good[:3]))
    return out
with ThreadPoolExecutor(7) as p: res=[r for x in p.map(run,S) for r in x]
for g,k,t,n,ex in sorted(res,key=lambda r:-r[0]): print("HIT",g,k,t,n,ex)
for pg in range(1,3):
    d=get(f"https://www.themuse.com/api/public/jobs?category=Social%20Services&page={pg}")
    print("MUSE",pg,d and d.get("total"),d and d.get("page_count"),[(j["name"],j["company"]["name"],[l["name"] for l in j["locations"]][:2],j["publication_date"][:10]) for j in (d or {}).get("results",[])])
