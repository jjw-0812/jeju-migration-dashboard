"""Refresh Jeju resident population. Never log request URLs, payloads or credentials."""
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, unquote
from urllib.request import urlopen
from zoneinfo import ZoneInfo

FILE = Path("population.json")
TABLE = "DT_1B04006"
REFERENCE = [22496,14773,20910,18264,19123,13453,19366,18323]
BANDS = ((19,25),(26,29),(30,34),(35,39))

def query(key, start, end):
    params = dict(method="getList",apiKey=unquote(key),orgId="101",tblId=TABLE,
                  objL1="50",objL2="ALL",prdSe="M",startPrdDe=start,endPrdDe=end,
                  format="json",jsonVD="Y")
    url = "https://kosis.kr/openapi/Param/statisticsParameterData.do?" + urlencode(params) + "&itmId=T2+T3+T4"
    try:
        with urlopen(url,timeout=35) as response:
            payload = json.loads(response.read().decode("utf-8-sig"))
    except Exception:
        raise ValueError("KOSIS connection or JSON failure") from None
    if isinstance(payload,dict):
        code = str(payload.get("err",""))
        raise ValueError("KOSIS response code "+(code if code.isdigit() else "unknown"))
    if not isinstance(payload,list) or not payload:
        raise ValueError("KOSIS returned no rows")
    return payload

def aggregate(rows,start,end):
    values = {}
    for row in rows:
        month = str(row["PRD_DE"])
        if not (re.fullmatch(r"20\d{2}(0[1-9]|1[0-2])",month) and start<=month<=end
                and row.get("TBL_ID",TABLE)==TABLE and str(row["C1"])=="50"
                and "제주" in row["C1_NM"]):
            raise ValueError("Unexpected table, region or month")
        match = re.fullmatch(r"(?:만)?(\d+)세",re.sub(r"\s","",row["C2_NM"]))
        if not match or not 19<=int(match[1])<=39:
            continue
        item = row["ITM_NM"]
        sex = "M" if "남" in item else "F" if "여" in item else "A"
        label = (sex,int(match[1]))
        group = values.setdefault(month,{})
        if label in group:
            raise ValueError("Duplicate age")
        count = int(str(row["DT"]).replace(",",""))
        if not 0<count<50000:
            raise ValueError("Invalid population")
        group[label]=count
    result={}
    for month,group in values.items():
        if len(group)!=63 or any(group["M",a]+group["F",a]!=group["A",a] for a in range(19,40)):
            raise ValueError("Incomplete age/sex cells or inconsistent total")
        result[month]=[sum(group[s,a] for a in range(lo,hi+1)) for s in "MF" for lo,hi in BANDS]
    if not result:
        raise ValueError("No ages matched")
    return result

def refresh(key):
    now=datetime.now(ZoneInfo("Asia/Seoul"))
    last=now.replace(day=1)
    from datetime import timedelta
    end=(last-timedelta(days=1)).strftime("%Y%m")
    old=json.loads(FILE.read_text()) if FILE.exists() else {}
    # Validate the first connection against the independently collected MOIS table.
    if not old:
        reference=aggregate(query(key,"202609","202609"),"202609","202609")
        if reference.get("202609")!=REFERENCE:
            raise ValueError("September 2026 reference mismatch")
    data=dict(old)
    for year in range(2024, int(end[:4])+1):
        start=f"{year}01"
        stop=min(end,f"{year}12")
        if all(f"{year}{i:02}" in data for i in range(1,13)) and year<int(end[:4])-1:
            continue
        update=aggregate(query(key,start,stop),start,stop)
        data.update(update)
    if not old and data.get("202609")!=REFERENCE:
        raise ValueError("Reference month missing")
    for i in range(2024*12,int(max(data)[:4])*12+int(max(data)[4:])):
        if f"{i//12}{i%12+1:02}" not in data:
            raise ValueError("Missing intermediate month")
    print("Validated months:",len(data),"latest:",max(data))
    FILE.write_text(json.dumps(data,sort_keys=True,indent=2)+"\n")

if __name__=="__main__":
    key=os.getenv("KOSIS_API_KEY","").strip()
    if not key:
        sys.exit("Missing KOSIS_API_KEY repository secret")
    try:
        refresh(key)
    except Exception as error:
        print(str(error) if type(error) is ValueError and str(error).startswith(("KOSIS ","Unexpected ","Duplicate ","Invalid population","Incomplete ","No ages","September ","Reference ","Missing intermediate")) else "Population validation failed")
        sys.exit(1)
