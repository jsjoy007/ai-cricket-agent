# API-key refresh validation trigger
import os,json,time,re,urllib.request,urllib.parse,urllib.error
from datetime import datetime,timezone,timedelta
API="https://api.cricapi.com/v1"
MODEL=os.getenv("GEMINI_MODEL","gemini-3.8-flash")
def get(url,timeout=25,retries=2,headers=None):
    err="request failed"
    for n in range(retries+1):
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"AI-Cricket-Agent/2.0",**(headers or {})})
            with urllib.request.urlopen(req,timeout=timeout) as r:return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            err="HTTP "+str(e.code)+": "+e.read().decode("utf-8","replace")[:400]
            if e.code not in (408,425,429,500,502,503,504):break
        except Exception as e:err=type(e).__name__+": "+str(e)
        if n<retries:time.sleep(2**n)
    raise RuntimeError(err)
def cric(path,params=None):
    key=os.getenv("CRICKET_API_KEY","").strip()
    q={"offset":0};q.update(params or {})
    if len(key)>10:
        authenticated=dict(q);authenticated["apikey"]=key
        result=get(API+"/"+path+"?"+urllib.parse.urlencode(authenticated))
        # CricketData terms allow most APIs without registration with a short data delay.
        # If the saved key is rejected, retry only once without credentials.
        if result.get("status")=="success":return result
        reason=str(result.get("reason","")+" "+result.get("message","")).lower()
        if "invalid api key" not in reason:return result
    return get(API+"/"+path+"?"+urllib.parse.urlencode(q))
def sportscore_matches():
    # Free public feed; attribution is shown on the dashboard.
    today=datetime.now(timezone.utc).date()
    candidates=[]
    urls=[
      "https://sportscore.com/api/v1/cricket/live/",
      "https://sportscore.com/api/v1/fixtures/?"+urllib.parse.urlencode({"sport":"cricket","date":str(today)}),
      "https://sportscore.com/api/v1/fixtures/?"+urllib.parse.urlencode({"sport":"cricket","date":str(today+timedelta(days=1))})
    ]
    def collect(obj):
        found=[]
        if isinstance(obj,dict):
            if obj.get("home") and obj.get("away") and (obj.get("time") or obj.get("status") or obj.get("home_score") is not None):
                found.append(obj)
            for value in obj.values():found.extend(collect(value))
        elif isinstance(obj,list):
            for value in obj:found.extend(collect(value))
        return found
    errors=[]
    for url in urls:
        try:
            payload=get(url,timeout=20,retries=1,headers={"User-Agent":"JOY-AI-Cricket-Analyst/1.0"})
            candidates.extend(collect(payload))
        except Exception as e:errors.append(type(e).__name__+": "+str(e))
    unique={}
    for x in candidates:
        home=str(x.get("home") or "");away=str(x.get("away") or "")
        when=str(x.get("time") or x.get("start_time") or "")
        key=(home.lower(),away.lower(),when)
        if not home or not away:continue
        innings=[]
        for side in ("home","away"):
            for inn in x.get(side+"_innings",[]) or []:
                innings.append({"inning":side.title(),"r":inn.get("runs"),"w":inn.get("wickets"),"o":inn.get("overs")})
        if not innings:
            for side in ("home","away"):
                raw=x.get(side+"_score")
                if raw:innings.append({"inning":side.title(),"score_text":raw})
        status=str(x.get("status") or x.get("state") or "scheduled")
        unique[key]={
          "name":str(x.get("description") or (home+" vs "+away)),
          "teams":[home,away],"status":status,
          "venue":x.get("venue") or x.get("ground") or "",
          "dateTimeGMT":when,"score":innings,
          "series":x.get("competition") or x.get("series") or "",
          "result":x.get("result_text") or "",
          "_source":"SportScore"
        }
    return list(unique.values()),("; ".join(errors) if errors else None)
def matches():
    try:
        p=cric("currentMatches")
        if p.get("status")=="success":
            return p.get("data") or [],None
        cric_error="CricAPI status="+str(p.get("status"))+"; reason="+str(p.get("reason"))+"; response="+json.dumps(p,ensure_ascii=False)[:500]
    except Exception as e:cric_error=type(e).__name__+": "+str(e)
    fallback,feed_error=sportscore_matches()
    if fallback:return fallback,None
    return [],cric_error+"; SportScore fallback: "+str(feed_error or "no matches returned")
def live(m):
    s=str(m.get("status","")).lower()
    if any(x in s for x in ("stumps","result","won by","lost by","completed","abandoned","no result","cancelled","match tied")):return False
    return any(x in s for x in ("live","innings break","in progress","need ","require ","trail by","lead by")) and "day " not in s
def finished(m):
    s=str(m.get("status","")).lower()
    return bool(re.search(r"\b(won by|lost by|drawn|abandoned|no result|match tied|cancelled|completed|stumps)\b",s))
def choose(items):
    now=datetime.now(timezone.utc);out=[]
    for m in items:
        if not isinstance(m,dict) or finished(m):continue
        try:
            d=datetime.fromisoformat(str(m.get("dateTimeGMT") or m.get("date")).replace("Z","+00:00"))
            if d.tzinfo is None:d=d.replace(tzinfo=timezone.utc)
            if d<now-timedelta(hours=8) and not live(m):continue
        except Exception:d=now+timedelta(days=30)
        out.append((0 if live(m) else 1,d,m))
    out.sort(key=lambda x:(x[0],x[1]))
    return [x[2] for x in out[:3]]
def info(m):
    try:return cric("match_info",{"id":m["id"]}).get("data") or {}
    except Exception:return {}
def weather(m):
    venue=str(m.get("venue") or "")
    if not venue:return {"status":"MISSING","note":"Venue is not supplied by the match feed."}
    try:
        def geo(name):
            q=urllib.parse.urlencode({"name":name,"count":5,"language":"en","format":"json"})
            return get("https://geocoding-api.open-meteo.com/v1/search?"+q,15,1).get("results") or []
        teams=" ".join(str(x).lower() for x in (m.get("teams") or []))
        series=str(m.get("series") or "").lower()
        country_hints=[
          (("auckland","canterbury","otago","wellington","central stags","northern districts","new zealand"),"New Zealand"),
          (("brisbane","queensland","victoria","nsw","new south wales","tasmania","western australia","south australia","sydney sixers","melbourne stars"),"Australia"),
          (("bangladesh","dhaka","chattogram","rangpur","khulna","sylhet","barishal","rajshahi"),"Bangladesh"),
          (("india","mumbai","chennai","delhi","kolkata","punjab kings","rajasthan","gujarat titans","royal challengers"),"India"),
          (("england","surrey","somerset","yorkshire","lancashire","essex","kent","middlesex","hampshire","nottinghamshire","warwickshire"),"United Kingdom"),
          (("south africa","cape town","durban","johannesburg","pretoria","titans","dolphins","warriors","lions"),"South Africa"),
          (("pakistan","lahore","karachi","multan","peshawar","quetta","islamabad"),"Pakistan"),
          (("sri lanka","colombo","kandy","galle","jaffna"),"Sri Lanka"),
          (("west indies","barbados","jamaica","trinidad","guyana","antigua"),"West Indies")
        ]
        hint=next((country for keys,country in country_hints if any(k in teams or k in series for k in keys)),None)
        queries=[venue+", "+hint] if hint else [venue]
        places=[]
        for query in queries:
            places=geo(query)
            if places:break
        if not places and hint:
            places=geo(venue.split(",")[-1].strip()+", "+hint)
        if not places:return {"status":"NOT_FOUND","note":"Venue could not be reliably geocoded."}
        if hint:
            matched=[p for p in places if hint.lower() in str(p.get("country","")).lower()]
            if not matched:return {"status":"AMBIGUOUS","note":"Geocoding result did not match the match's likely country; weather withheld."}
            p=matched[0]
        else:
            # Never guess a city-only result when the feed gives no country context.
            p=places[0]
            if len(venue.split())<=2 and not any(x in venue.lower() for x in ("stadium","oval","ground","park")):
                return {"status":"AMBIGUOUS","note":"Short venue name has multiple possible locations; weather withheld."}
        q=urllib.parse.urlencode({"latitude":p["latitude"],"longitude":p["longitude"],"current":"temperature_2m,precipitation,wind_speed_10m,relative_humidity_2m","hourly":"precipitation_probability","forecast_days":2,"timezone":"auto"})
        w=get("https://api.open-meteo.com/v1/forecast?"+q,20,1)
        return {"status":"AVAILABLE","place":p.get("name"),"country":p.get("country"),"current":w.get("current"),"hourly":w.get("hourly"),"timezone":w.get("timezone"),"source":"Open-Meteo","note":"Venue-area forecast, not pitch data."}
    except Exception as e:return {"status":"ERROR","note":type(e).__name__}
def rows(x):
    out=[]
    if isinstance(x,dict):
        if set(k.lower() for k in x).intersection({"batsman","batter","bowler","player"}):out.append(x)
        for v in x.values():out+=rows(v)
    elif isinstance(x,list):
        for v in x:out+=rows(v)
    return out
def num(v):
    try:return float(str(v).replace(",",""))
    except Exception:return 0
def scorecard(m):
    if not os.getenv("CRICKET_API_KEY","").strip():
        return {"status":"NOT_CONNECTED","note":"CRICKET_API_KEY is not configured."}
    if not m.get("id"):return {"status":"NOT_AVAILABLE","note":"No provider match ID; scorecard lookup skipped."}
    try:
        # CricAPI documents Fantasy Scorecard as available in trial mode on its free tier.
        # Keep this to the three selected matches to stay well inside the 100-hit daily quota.
        p=cric("match_scorecard",{"id":m["id"]})
        if p.get("status")!="success":
            reason=str(p.get("reason") or p.get("message") or "scorecard endpoint unavailable")
            return {"status":"UNAVAILABLE","note":reason[:220]}
        bat=[];bowl=[]
        for r in rows(p.get("data") or {}):
            d={str(k).lower():v for k,v in r.items()};name=d.get("batsman") or d.get("batter") or d.get("player")
            if not name:continue
            if {"4s","6s","sr","dismissal","out"}.intersection(d):bat.append({"player":str(name),"runs":int(num(d.get("r",d.get("runs",0)))),"sixes":int(num(d.get("6s",d.get("sixes",0))))})
            if {"w","wkts","wickets","econ","overs"}.intersection(d):bowl.append({"player":str(name),"wickets":int(num(d.get("w",d.get("wkts",d.get("wickets",0)))))})
        bat=sorted(bat,key=lambda x:x["runs"],reverse=True);bowl=sorted(bowl,key=lambda x:x["wickets"],reverse=True)
        six=sorted(bat,key=lambda x:x["sixes"],reverse=True)
        return {"status":"AVAILABLE" if bat or bowl else "PARTIAL","top_batter":bat[0] if bat else None,"top_bowler":bowl[0] if bowl else None,"most_sixes":six[0] if six and six[0]["sixes"] else None,"batting":bat[:10],"bowling":bowl[:10],"note":"Current scorecard leaders, not predictions."}
    except Exception as e:return {"status":"ERROR","note":type(e).__name__}
def odds(m):
    key=os.getenv("ODDS_API_KEY","").strip()
    if len(key)<10:return {"status":"NOT_CONNECTED","events":[],"note":"Optional ODDS_API_KEY not configured"}
    try:
        sports=get("https://api.the-odds-api.com/v4/sports?"+urllib.parse.urlencode({"apiKey":key,"all":"true"}))
        teams=[str(x).lower() for x in m.get("teams",[])];out=[]
        for s in [x for x in sports if "cricket" in str(x.get("key","")).lower() and x.get("active")][:8]:
            u="https://api.the-odds-api.com/v4/sports/"+urllib.parse.quote(s["key"],safe="")+"/odds?"+urllib.parse.urlencode({"apiKey":key,"regions":"uk,au","markets":"h2h","oddsFormat":"decimal"})
            for e in get(u,20,1):
                names=[str(e.get("home_team","")).lower(),str(e.get("away_team","")).lower()]
                if teams and all(any(t in z or z in t for z in names) for t in teams):
                    out.append({"event":str(e.get("home_team",""))+" vs "+str(e.get("away_team","")),"bookmakers":e.get("bookmakers",[]),"commence_time":e.get("commence_time")})
        return {"status":"AVAILABLE" if out else "NO_MATCHING_ODDS","events":out[:3],"note":"Provider-supported match winner odds only; not all bookmakers/player props."}
    except Exception as e:return {"status":"ERROR","events":[],"note":type(e).__name__}
def powerplay_analysis(match):
    """First-six-over statistics from Cricsheet. Historical candidates only, not confirmed XI."""
    import zipfile
    teams=match.get("teams") or []
    if len(teams)<2:
        return {"status":"UNAVAILABLE","note":"দুই দলের নাম নেই; Powerplay তুলনা করা যায়নি।","source":"Cricsheet"}
    cache="/tmp/joy_cricsheet_all_json.zip"
    try:
        if not os.path.exists(cache) or os.path.getsize(cache)<1000000:
            req=urllib.request.Request("https://cricsheet.org/downloads/all_json.zip",headers={"User-Agent":"JOY-AI-Cricket-Analyst/1.0"})
            with urllib.request.urlopen(req,timeout=240) as response,open(cache+".part","wb") as out:
                while True:
                    chunk=response.read(1024*1024)
                    if not chunk:break
                    out.write(chunk)
            os.replace(cache+".part",cache)
        archive=zipfile.ZipFile(cache)
    except Exception as e:
        return {"status":"UNAVAILABLE","note":"Cricsheet ball-by-ball archive পাওয়া যায়নি: "+type(e).__name__,"source":"Cricsheet"}
    def norm(s):
        return re.sub(r"[^a-z0-9]","",str(s).lower())
    target=[norm(x) for x in teams]
    target_date=str(match.get("dateTimeGMT") or match.get("date") or "")[:10]
    target_type=str(match.get("matchType") or match.get("format") or "t20").lower()
    def fmt_ok(t):
        if "t20" in target_type:return t in ("t20","it20")
        if "odi" in target_type or "one day" in target_type:return t in ("odi","odm")
        return False
    team_matches={t:[] for t in target}
    parsed=0
    try:
        for name in archive.namelist():
            if not name.endswith(".json") or name.startswith("__"):continue
            try:
                obj=json.loads(archive.read(name));meta=obj.get("info") or {}
                mtype=str(meta.get("match_type") or "").lower()
                if not fmt_ok(mtype):continue
                mteams=meta.get("teams") or [];nt=[norm(x) for x in mteams]
                if not all(t in nt for t in target):continue
                dates=meta.get("dates") or [];md=str(dates[0]) if dates else ""
                if target_date and md and md>target_date:continue
                per_team={t:{} for t in target};pairs={}
                for inn in obj.get("innings") or []:
                    batting_name=inn.get("team","");batting_key=norm(batting_name)
                    if batting_key not in target:continue
                    bowling_key=next((x for x in nt if x!=batting_key and x in target),None)
                    if not bowling_key:continue
                    for over in inn.get("overs") or []:
                        if int(over.get("over",99))>=6:continue
                        for delivery in over.get("deliveries") or []:
                            batter=delivery.get("batter","");bowler=delivery.get("bowler","")
                            runs=delivery.get("runs") or {};extras=delivery.get("extras") or {}
                            br=int(runs.get("batter",0) or 0);total=int(runs.get("total",0) or 0)
                            wide=int(extras.get("wides",0) or 0);noball=int(extras.get("noballs",0) or 0)
                            legal=1 if wide==0 and noball==0 else 0
                            conceded=total-int(extras.get("byes",0) or 0)-int(extras.get("legbyes",0) or 0)-int(extras.get("penalty",0) or 0)
                            bs=per_team[batting_key].setdefault(batter,{"runs":0,"balls":0,"fours":0,"sixes":0,"outs":0})
                            bs["runs"]+=br;bs["balls"]+=legal;bs["fours"]+=int(br==4);bs["sixes"]+=int(br==6)
                            ws=per_team[bowling_key].setdefault("::BOWL::"+bowler,{"runs":0,"balls":0,"wickets":0})
                            ws["runs"]+=conceded;ws["balls"]+=legal
                            pair=pairs.setdefault((batter,bowler),{"runs":0,"balls":0,"outs":0})
                            pair["runs"]+=br;pair["balls"]+=legal
                            for wicket in delivery.get("wickets") or []:
                                kind=str(wicket.get("kind","")).lower();out_name=wicket.get("player_out")
                                if kind not in ("run out","retired hurt","obstructing the field","retired out","hit the ball twice"):
                                    ws["wickets"]+=1
                                if out_name==batter:
                                    bs["outs"]+=1
                                    if kind not in ("run out","retired hurt","obstructing the field","retired out","hit the ball twice"):pair["outs"]+=1
                for t in target:
                    team_matches[t].append({"date":md,"teams":mteams,"stats":per_team[t],"pairs":pairs})
                parsed+=1
            except Exception:
                continue
        result={};all_pairs={}
        for t in target:
            hist=sorted(team_matches[t],key=lambda x:x.get("date") or "",reverse=True)[:5]
            batter_tot={};bowler_tot={}
            for game in hist:
                for player,s in game["stats"].items():
                    if player.startswith("::BOWL::"):
                        name=player[8:];a=bowler_tot.setdefault(name,{"runs":0,"balls":0,"wickets":0,"matches":0,"last5_match_records":[]})
                        a["runs"]+=s["runs"];a["balls"]+=s["balls"];a["wickets"]+=s["wickets"];a["matches"]+=1
                        a["last5_match_records"].append({"date":game["date"],"runs_conceded":s["runs"],"balls":s["balls"],"overs":round(s["balls"]/6,1),"wickets":s["wickets"],"economy":round(s["runs"]*6/s["balls"],2) if s["balls"] else None})
                    else:
                        a=batter_tot.setdefault(player,{"runs":0,"balls":0,"fours":0,"sixes":0,"outs":0,"matches":0,"last5_match_records":[]})
                        a["runs"]+=s["runs"];a["balls"]+=s["balls"];a["fours"]+=s["fours"];a["sixes"]+=s["sixes"];a["outs"]+=s["outs"];a["matches"]+=1
                        a["last5_match_records"].append({"date":game["date"],"runs":s["runs"],"balls":s["balls"],"strike_rate":round(s["runs"]*100/s["balls"],1) if s["balls"] else None,"fours":s["fours"],"sixes":s["sixes"],"dismissals":s["outs"]})
                for pair,s in game["pairs"].items():
                    a=all_pairs.setdefault(pair,{"runs":0,"balls":0,"outs":0,"matches":0})
                    a["runs"]+=s["runs"];a["balls"]+=s["balls"];a["outs"]+=s["outs"];a["matches"]+=1
            batters=[]
            for p,s in batter_tot.items():
                if s["balls"]<3:continue
                batters.append({"player":p,"matches":s["matches"],"runs":s["runs"],"balls":s["balls"],"strike_rate":round(s["runs"]*100/s["balls"],1),"fours":s["fours"],"sixes":s["sixes"],"dismissals":s["outs"],"average":round(s["runs"]/s["outs"],1) if s["outs"] else None,"last5_match_records":s["last5_match_records"]})
            bowlers=[]
            for p,s in bowler_tot.items():
                if s["balls"]<3:continue
                bowlers.append({"player":p,"matches":s["matches"],"runs_conceded":s["runs"],"balls":s["balls"],"overs":round(s["balls"]/6,1),"wickets":s["wickets"],"economy":round(s["runs"]*6/s["balls"],2),"last5_match_records":s["last5_match_records"]})
            batters.sort(key=lambda x:(x["strike_rate"],x["runs"]),reverse=True)
            bowlers.sort(key=lambda x:(x["wickets"],-x["economy"]),reverse=True)
            result[t]={"team":next((x for x in teams if norm(x)==t),t),"sample_matches":len(hist),"sample_match_dates":[x["date"] for x in hist],"top_powerplay_batters":batters[:3],"top_powerplay_bowlers":bowlers[:3]}
        matchups=[]
        for t in target:
            for batter in result[t]["top_powerplay_batters"][:3]:
                for other in target:
                    for bowler in result[other]["top_powerplay_bowlers"][:3]:
                        h=all_pairs.get((batter["player"],bowler["player"]))
                        if h and h["balls"]>=3:
                            matchups.append({"batter":batter["player"],"bowler":bowler["player"],"runs":h["runs"],"balls":h["balls"],"strike_rate":round(h["runs"]*100/h["balls"],1),"dismissals":h["outs"],"matches":h["matches"],"sample":"Cricsheet historical deliveries; small sample"})
        if not parsed:
            return {"status":"NO_COVERAGE","note":"এই দুই দলের এই format-এর Cricsheet historical ball-by-ball পাওয়া যায়নি।","source":"Cricsheet"}
        return {"status":"AVAILABLE","phase":"প্রথম ৬ ওভার (Powerplay)","format":target_type,"teams":result,"historical_batter_vs_bowler":matchups[:12],"matches_scanned":parsed,"source":"Cricsheet open ball-by-ball data","sample_note":"প্রতি দলের সর্বশেষ ৫টি উপলব্ধ মুখোমুখি ম্যাচ; নিশ্চিত Playing XI নয়।"}
    except Exception as e:
        return {"status":"ERROR","note":"Powerplay হিসাব: "+type(e).__name__+": "+str(e),"source":"Cricsheet"}

def player_performance_analysis(match):
    """Full-innings batting and bowling statistics from Cricsheet; historical evidence, not confirmed XI."""
    import zipfile
    teams=match.get("teams") or []
    if len(teams)<2:
        return {"status":"UNAVAILABLE","note":"দুই দলের নাম নেই; Full match player performance তুলনা করা যায়নি।","source":"Cricsheet"}
    cache="/tmp/joy_cricsheet_all_json.zip"
    try:
        if not os.path.exists(cache) or os.path.getsize(cache)<1000000:
            req=urllib.request.Request("https://cricsheet.org/downloads/all_json.zip",headers={"User-Agent":"JOY-AI-Cricket-Analyst/1.0"})
            with urllib.request.urlopen(req,timeout=240) as response,open(cache+".part","wb") as out:
                while True:
                    chunk=response.read(1024*1024)
                    if not chunk:break
                    out.write(chunk)
            os.replace(cache+".part",cache)
        archive=zipfile.ZipFile(cache)
    except Exception as e:
        return {"status":"UNAVAILABLE","note":"Cricsheet ball-by-ball archive পাওয়া যায়নি: "+type(e).__name__,"source":"Cricsheet"}
    def norm(s):
        return re.sub(r"[^a-z0-9]","",str(s).lower())
    target=[norm(x) for x in teams]
    target_date=str(match.get("dateTimeGMT") or match.get("date") or "")[:10]
    target_type=str(match.get("matchType") or match.get("format") or "t20").lower()
    def fmt_ok(t):
        if "t20" in target_type:return t in ("t20","it20")
        if "odi" in target_type or "one day" in target_type:return t in ("odi","odm")
        return False
    team_matches={t:[] for t in target}
    parsed=0
    try:
        for name in archive.namelist():
            if not name.endswith(".json") or name.startswith("__"):continue
            try:
                obj=json.loads(archive.read(name));meta=obj.get("info") or {}
                mtype=str(meta.get("match_type") or "").lower()
                if not fmt_ok(mtype):continue
                mteams=meta.get("teams") or [];nt=[norm(x) for x in mteams]
                if not all(t in nt for t in target):continue
                dates=meta.get("dates") or [];md=str(dates[0]) if dates else ""
                if target_date and md and md>target_date:continue
                per_team={t:{} for t in target};pairs={}
                for inn in obj.get("innings") or []:
                    batting_name=inn.get("team","");batting_key=norm(batting_name)
                    if batting_key not in target:continue
                    bowling_key=next((x for x in nt if x!=batting_key and x in target),None)
                    if not bowling_key:continue
                    for over in inn.get("overs") or []:
                        
                        for delivery in over.get("deliveries") or []:
                            batter=delivery.get("batter","");bowler=delivery.get("bowler","")
                            runs=delivery.get("runs") or {};extras=delivery.get("extras") or {}
                            br=int(runs.get("batter",0) or 0);total=int(runs.get("total",0) or 0)
                            wide=int(extras.get("wides",0) or 0);noball=int(extras.get("noballs",0) or 0)
                            legal=1 if wide==0 and noball==0 else 0
                            batter_ball=1 if wide==0 else 0
                            conceded=total-int(extras.get("byes",0) or 0)-int(extras.get("legbyes",0) or 0)-int(extras.get("penalty",0) or 0)
                            bs=per_team[batting_key].setdefault(batter,{"runs":0,"balls":0,"fours":0,"sixes":0,"outs":0})
                            bs["runs"]+=br;bs["balls"]+=batter_ball;bs["fours"]+=int(br==4);bs["sixes"]+=int(br==6)
                            ws=per_team[bowling_key].setdefault("::BOWL::"+bowler,{"runs":0,"balls":0,"wickets":0})
                            ws["runs"]+=conceded;ws["balls"]+=legal
                            pair=pairs.setdefault((batter,bowler),{"runs":0,"balls":0,"outs":0})
                            pair["runs"]+=br;pair["balls"]+=legal
                            for wicket in delivery.get("wickets") or []:
                                kind=str(wicket.get("kind","")).lower();out_name=wicket.get("player_out")
                                if kind not in ("run out","retired hurt","obstructing the field","retired out","hit the ball twice"):
                                    ws["wickets"]+=1
                                if out_name==batter:
                                    bs["outs"]+=1
                                    if kind not in ("run out","retired hurt","obstructing the field","retired out","hit the ball twice"):pair["outs"]+=1
                for t in target:
                    team_matches[t].append({"date":md,"teams":mteams,"stats":per_team[t],"pairs":pairs})
                parsed+=1
            except Exception:
                continue
        result={};all_pairs={}
        for t in target:
            hist=sorted(team_matches[t],key=lambda x:x.get("date") or "",reverse=True)[:5]
            batter_tot={};bowler_tot={}
            for game in hist:
                for player,s in game["stats"].items():
                    if player.startswith("::BOWL::"):
                        name=player[8:];a=bowler_tot.setdefault(name,{"runs":0,"balls":0,"wickets":0,"matches":0,"last5_match_records":[]})
                        a["runs"]+=s["runs"];a["balls"]+=s["balls"];a["wickets"]+=s["wickets"];a["matches"]+=1
                        a["last5_match_records"].append({"date":game["date"],"runs_conceded":s["runs"],"balls":s["balls"],"overs":round(s["balls"]/6,1),"wickets":s["wickets"],"economy":round(s["runs"]*6/s["balls"],2) if s["balls"] else None})
                    else:
                        a=batter_tot.setdefault(player,{"runs":0,"balls":0,"fours":0,"sixes":0,"outs":0,"matches":0,"last5_match_records":[]})
                        a["runs"]+=s["runs"];a["balls"]+=s["balls"];a["fours"]+=s["fours"];a["sixes"]+=s["sixes"];a["outs"]+=s["outs"];a["matches"]+=1
                        a["last5_match_records"].append({"date":game["date"],"runs":s["runs"],"balls":s["balls"],"strike_rate":round(s["runs"]*100/s["balls"],1) if s["balls"] else None,"fours":s["fours"],"sixes":s["sixes"],"dismissals":s["outs"]})
                for pair,s in game["pairs"].items():
                    a=all_pairs.setdefault(pair,{"runs":0,"balls":0,"outs":0,"matches":0})
                    a["runs"]+=s["runs"];a["balls"]+=s["balls"];a["outs"]+=s["outs"];a["matches"]+=1
            batters=[]
            for p,s in batter_tot.items():
                if s["balls"]<3:continue
                batters.append({"player":p,"matches":s["matches"],"runs":s["runs"],"balls":s["balls"],"strike_rate":round(s["runs"]*100/s["balls"],1),"fours":s["fours"],"sixes":s["sixes"],"dismissals":s["outs"],"average":round(s["runs"]/s["outs"],1) if s["outs"] else None,"last5_match_records":s["last5_match_records"]})
            bowlers=[]
            for p,s in bowler_tot.items():
                if s["balls"]<3:continue
                bowlers.append({"player":p,"matches":s["matches"],"runs_conceded":s["runs"],"balls":s["balls"],"overs":round(s["balls"]/6,1),"wickets":s["wickets"],"economy":round(s["runs"]*6/s["balls"],2),"last5_match_records":s["last5_match_records"]})
            batters.sort(key=lambda x:(x["strike_rate"],x["runs"]),reverse=True)
            bowlers.sort(key=lambda x:(x["wickets"],-x["economy"]),reverse=True)
            result[t]={"team":next((x for x in teams if norm(x)==t),t),"sample_matches":len(hist),"sample_match_dates":[x["date"] for x in hist],"top_batters":batters[:3],"top_bowlers":bowlers[:3]}
        matchups=[]
        for t in target:
            for batter in result[t]["top_batters"][:3]:
                for other in target:
                    for bowler in result[other]["top_bowlers"][:3]:
                        h=all_pairs.get((batter["player"],bowler["player"]))
                        if h and h["balls"]>=3:
                            matchups.append({"batter":batter["player"],"bowler":bowler["player"],"runs":h["runs"],"balls":h["balls"],"strike_rate":round(h["runs"]*100/h["balls"],1),"dismissals":h["outs"],"matches":h["matches"],"sample":"Cricsheet historical deliveries; small sample"})
        if not parsed:
            return {"status":"NO_COVERAGE","note":"এই দুই দলের এই format-এর পূর্ণ ম্যাচ Cricsheet ball-by-ball পাওয়া যায়নি।","source":"Cricsheet"}
        return {"status":"AVAILABLE","phase":"সম্পূর্ণ ইনিংস (Full match)","format":target_type,"teams":result,"historical_batter_vs_bowler":matchups[:12],"matches_scanned":parsed,"source":"Cricsheet open ball-by-ball data","sample_note":"প্রতি দলের সর্বশেষ ৫টি উপলব্ধ মুখোমুখি ম্যাচের পূর্ণ ইনিংস; নিশ্চিত Playing XI নয়।"}
    except Exception as e:
        return {"status":"ERROR","note":"পূর্ণ ম্যাচের খেলোয়াড় পরিসংখ্যান: "+type(e).__name__+": "+str(e),"source":"Cricsheet"}


def call_ai(prompt):
    key=os.getenv("GEMINI_API_KEY","").strip()
    if len(key)<10:raise RuntimeError("GEMINI_API_KEY missing or invalid")
    # Standard GenerateContent API is the stable API-key route for this workflow.
    models=[MODEL]
    last="Gemini unavailable"
    for model in dict.fromkeys(models):
        for attempt in range(4):
            try:
                url="https://generativelanguage.googleapis.com/v1beta/models/"+urllib.parse.quote(model,safe="")+":generateContent"
                body=json.dumps({
                    "contents":[{"role":"user","parts":[{"text":prompt}]}],
                    "generationConfig":{"responseMimeType":"application/json","temperature":0.2,"maxOutputTokens":1800}
                }).encode()
                req=urllib.request.Request(url,data=body,headers={
                    "Content-Type":"application/json","x-goog-api-key":key,
                    "User-Agent":"AI-Cricket-Agent/2.1"
                },method="POST")
                with urllib.request.urlopen(req,timeout=75) as r:p=json.loads(r.read().decode())
                candidates=p.get("candidates") or []
                parts=(candidates[0].get("content") or {}).get("parts") or [] if candidates else []
                raw="".join(x.get("text","") for x in parts if isinstance(x,dict)).strip()
                if not raw:raise RuntimeError("Empty Gemini response: "+json.dumps(p,ensure_ascii=False)[:300])
                if raw.startswith("```"):
                    raw=raw.split("\n",1)[-1].rsplit("```",1)[0].strip()
                return json.loads(raw),model
            except urllib.error.HTTPError as e:
                detail=e.read().decode("utf-8","replace")[:350]
                last=model+" HTTP "+str(e.code)+": "+detail
                if e.code not in (408,425,429,500,502,503,504):break
            except Exception as e:last=model+" "+type(e).__name__+": "+str(e)
            if attempt<3:time.sleep(min(2**(attempt+1),12))
    raise RuntimeError(last)

def analyse(m):
    pp=powerplay_analysis(m)
    players=player_performance_analysis(m)
    inf=info(m)
    # Match-info responses often contain venue, teams and score omitted by compact live feeds.
    m=dict(m)
    for key in ("name","teams","venue","dateTimeGMT","date","score","matchType","series","tossWinner","tossChoice","pitchReport","pitch"):
        if not m.get(key) and inf.get(key):m[key]=inf.get(key)
    if not m.get("teams") and m.get("name"):
        parts=re.split(r"\\s+vs\\.?\\s+",str(m["name"]),flags=re.I)
        if len(parts)==2:m["teams"]=[x.strip() for x in parts]
    w=weather(m);sc=scorecard(m);od=odds(m)
    toss={"winner":inf.get("tossWinner") or m.get("tossWinner"),"decision":inf.get("tossChoice") or m.get("tossChoice")}
    pitch=inf.get("pitchReport") or inf.get("pitch") or m.get("pitchReport") or m.get("pitch");missing=[]
    if sc.get("status") not in ("AVAILABLE","PARTIAL"):missing.append("verified player scorecard/form")
    if not toss["winner"]:missing.append("confirmed toss")
    if not pitch:missing.append("official pitch report")
    if w.get("status")!="AVAILABLE":missing.append("venue weather")
    if od.get("status")!="AVAILABLE":missing.append("bookmaker odds")
    data={"powerplay_first_six_overs":pp,"full_match_player_performance":players,"match":m.get("name"),"teams":m.get("teams"),"status":m.get("status"),"venue":m.get("venue"),"date":m.get("dateTimeGMT") or m.get("date"),"score":m.get("score"),"toss":toss,"pitch":pitch,"weather":w,"scorecard":sc,"odds":od}
    prompt=("তুমি সতর্ক ক্রিকেট বিশ্লেষক। শুধু দেওয়া ডেটা ব্যবহার করবে; কোনো player form, injury, pitch, toss, weather, odds বা stat বানাবে না। "
      "Live scorecard leader-কে pre-match prediction বলবে না। Betting advice বা guarantee দেবে না। শুধু JSON দাও: analysis (বাংলা), decision (NO BET অথবা WATCH ONLY), "
      "confidence (0-100 evidence completeness, win probability নয়), data_quality (LOW/MEDIUM/HIGH), missing_data (array), key_factors (array), "
      "top_batter_view, top_bowler_view, sixes_view (string). Scorecard না থাকলে player view unavailable বলবে.\nDATA:\n"+json.dumps(data,ensure_ascii=False))
    try:
        a,model=call_ai(prompt);decision=a.get("decision","NO BET")
        if decision not in ("NO BET","WATCH ONLY"):decision="NO BET"
        c=a.get("confidence",0)
        if not isinstance(c,int) or c<0 or c>100:c=0
        quality=a.get("data_quality","LOW")
        if quality not in ("LOW","MEDIUM","HIGH"):quality="LOW"
        if sc.get("status") not in ("AVAILABLE","PARTIAL"):decision="NO BET";c=min(c,25);quality="LOW"
        return {"match":m.get("name"),"teams":m.get("teams",[]),"status":m.get("status"),"venue":m.get("venue"),"date":m.get("dateTimeGMT") or m.get("date"),"score":m.get("score",[]),"toss":toss,"data_source":m.get("_source","CricAPI"),"pitch_report":pitch,"weather":w,"player_markets":sc,"powerplay":pp,"player_performance":players,"odds":od,"decision":decision,"confidence":c,"confidence_type":"evidence completeness, not win probability","data_quality":quality,"analysis":a.get("analysis","যথেষ্ট তথ্য নেই"),"missing_data":a.get("missing_data",missing),"key_factors":a.get("key_factors",[]),"player_views":{"top_batter":a.get("top_batter_view","তথ্য নেই"),"top_bowler":a.get("top_bowler_view","তথ্য নেই"),"sixes":a.get("sixes_view","তথ্য নেই")},"ai_model":model}
    except Exception as e:
        return {"match":m.get("name"),"teams":m.get("teams",[]),"status":m.get("status"),"venue":m.get("venue"),"date":m.get("date"),"score":m.get("score",[]),"toss":toss,"pitch_report":pitch,"weather":w,"player_markets":sc,"powerplay":pp,"odds":od,"decision":"NO BET","confidence":0,"data_quality":"LOW","analysis":"AI analysis unavailable","reason":str(e)[:400],"missing_data":missing}
def main():
    print("AI CRICKET AGENT STARTED")
    allm,error=matches();selected=choose(allm)
    # currentMatches can contain only active/recent records. If none are upcoming/live,
    # use CricAPI's official +/-7 day score feed as a low-cost fixture fallback.
    if not selected:
        try:
            feed=cric("cricScore")
            extra=feed.get("data") or [] if feed.get("status")=="success" else []
            if isinstance(extra,dict):extra=extra.get("matches") or extra.get("data") or []
            if isinstance(extra,list):
                known={str(x.get("id") or (x.get("name"),x.get("dateTimeGMT") or x.get("date"))) for x in allm if isinstance(x,dict)}
                for item in extra:
                    if not isinstance(item,dict):continue
                    key=str(item.get("id") or (item.get("name"),item.get("dateTimeGMT") or item.get("date")))
                    if key not in known:
                        # Normalize CricAPI cricScore's compact live-feed fields.
                        if item.get("t1") or item.get("t2"):
                            item=dict(item)
                            team1=str(item.get("t1") or "").split(" [")[0].strip()
                            team2=str(item.get("t2") or "").split(" [")[0].strip()
                            item["teams"]=[x for x in (team1,team2) if x]
                            item["name"]=str(item.get("name") or (team1+" vs "+team2)).strip()
                            item["venue"]=item.get("venue") or item.get("ground") or ""
                            item["score"]=[{"inning":team1,"score_text":item.get("t1s")} for _ in [0] if item.get("t1s")]
                            if item.get("t2s"):item["score"].append({"inning":team2,"score_text":item.get("t2s")})
                            item["dateTimeGMT"]=item.get("dateTimeGMT") or item.get("date")
                            item["status"]=item.get("status") or "scheduled"
                        allm.append(item);known.add(key)
            selected=choose(allm)
            if not selected and not error:error="CricAPI currentMatches/cricScore returned no upcoming or live fixtures."
        except Exception as e:
            if not error:error="CricAPI fixture fallback: "+type(e).__name__+": "+str(e)
    reports=[analyse(m) for m in selected]
    report={"generated_at":datetime.now(timezone.utc).isoformat(),"api_configured":len(os.getenv("CRICKET_API_KEY","").strip())>10,"gemini_configured":len(os.getenv("GEMINI_API_KEY","").strip())>10,"odds_configured":len(os.getenv("ODDS_API_KEY","").strip())>10,"fantasy_scorecard_enabled":os.getenv("CRICKET_ENABLE_FANTASY_API","false").lower()=="true","matches_found":len(allm),"matches_selected":len(selected),"matches_analyzed":len(reports),"reports":reports,"sources":["CricAPI (primary)","SportScore (free fallback)","Google Gemini GenerateContent API","Open-Meteo"],"match_source":(reports[0].get("_source") if reports else ("SportScore" if allm and allm[0].get("_source") else "CricAPI")) ,"limitations":["Fantasy scorecard is attempted only for the three selected matches; provider trial/quota may restrict it","Player historical form and player props need a suitable player-statistics feed","Odds need optional ODDS_API_KEY and provider coverage","Official pitch report is available only when returned by match-info feed","Weather is venue-area forecast, not stadium sensor"],"error":error,"warning":"Evidence score is not win probability. No betting advice or guaranteed result. Missing evidence means NO BET."}
    with open("cricket_report.json","w",encoding="utf-8") as f:json.dump(report,f,indent=2,ensure_ascii=False)
    print(json.dumps(report,indent=2,ensure_ascii=False))
if __name__=="__main__":main()
