# -*- coding: utf-8 -*-
"""naver_api.py - 네이버 API 공통 모듈 (무료 API만 사용)

필요한 키는 .env 에 넣는다. 발급 방법은 .env.example 참고.

- 검색광고 API (월간 검색량)      : NAVER_AD_API_KEY / NAVER_AD_SECRET_KEY / NAVER_AD_CUSTOMER_ID
- 오픈API 검색 (블로그 문서수)     : NAVER_CLIENT_ID / NAVER_CLIENT_SECRET
- 데이터랩 검색어 트렌드 (시즌 곡선): NAVER_CLIENT_ID / NAVER_CLIENT_SECRET
"""
import base64
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
AD_BASE = "https://api.searchad.naver.com"
OPENAPI_BLOG = "https://openapi.naver.com/v1/search/blog.json"
DATALAB = "https://openapi.naver.com/v1/datalab/search"


def load_env():
    envp = ROOT / ".env"
    if not envp.exists():
        return
    for line in envp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def need(name):
    load_env()
    v = os.environ.get(name, "")
    if not v:
        raise SystemExit(
            "[.env 설정 필요] %s 가 비어 있습니다.\n"
            "  .env.example 을 .env 로 복사하고 키를 채우세요." % name
        )
    return v


def _ad_headers(method, path):
    key = need("NAVER_AD_API_KEY")
    secret = need("NAVER_AD_SECRET_KEY")
    cust = need("NAVER_AD_CUSTOMER_ID")
    ts = str(int(time.time() * 1000))
    msg = "%s.%s.%s" % (ts, method, path)
    sig = base64.b64encode(
        hmac.new(secret.encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).digest()
    ).decode("utf-8")
    return {
        "X-Timestamp": ts,
        "X-API-KEY": key,
        "X-Customer": cust,
        "X-Signature": sig,
        "Content-Type": "application/json; charset=UTF-8",
    }


def _get(url, headers):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def _post(url, headers, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def _to_int(v):
    """검색광고 API 는 10 미만을 '< 10' 문자열로 준다."""
    if isinstance(v, int):
        return v
    s = str(v).replace("<", "").replace(",", "").strip()
    try:
        return int(s)
    except ValueError:
        return 0


def search_volume(keywords):
    """월간 검색량. {키워드: {'pc':n,'mobile':n,'total':n,'comp':'높음'}} 최대 5개씩."""
    out = {}
    keywords = [k for k in keywords if k]
    for i in range(0, len(keywords), 5):
        chunk = keywords[i:i + 5]
        hint = ",".join(k.replace(" ", "") for k in chunk)
        path = "/keywordstool"
        qs = urllib.parse.urlencode({"hintKeywords": hint, "showDetail": "1"})
        data = _get(AD_BASE + path + "?" + qs, _ad_headers("GET", path))
        wanted = {k.replace(" ", "").upper(): k for k in chunk}
        for row in data.get("keywordList", []):
            rel = str(row.get("relKeyword", "")).replace(" ", "").upper()
            if rel in wanted:
                pc = _to_int(row.get("monthlyPcQcCnt", 0))
                mo = _to_int(row.get("monthlyMobileQcCnt", 0))
                out[wanted[rel]] = {
                    "pc": pc,
                    "mobile": mo,
                    "total": pc + mo,
                    "comp": row.get("compIdx", "-"),
                }
        for k in chunk:
            out.setdefault(k, {"pc": 0, "mobile": 0, "total": 0, "comp": "-"})
    return out


def related_keywords(seeds, limit=100):
    """씨앗 키워드로 연관 키워드를 받아온다. 키워드도구 화면이 하는 일이다.

    [{'keyword','pc','mobile','total','comp'}] 을 검색량 내림차순으로 돌려준다.
    """
    hint = ",".join(k.replace(" ", "") for k in seeds[:5])
    path = "/keywordstool"
    qs = urllib.parse.urlencode({"hintKeywords": hint, "showDetail": "1"})
    data = _get(AD_BASE + path + "?" + qs, _ad_headers("GET", path))
    out = []
    for row in data.get("keywordList", []):
        pc = _to_int(row.get("monthlyPcQcCnt", 0))
        mo = _to_int(row.get("monthlyMobileQcCnt", 0))
        out.append({
            "keyword": row.get("relKeyword", ""),
            "pc": pc, "mobile": mo, "total": pc + mo,
            "comp": row.get("compIdx", "-"),
        })
    out.sort(key=lambda r: -r["total"])
    return out[:limit]


def blog_doc_count(keyword):
    """네이버 블로그 문서수(전체 건수)."""
    cid = need("NAVER_CLIENT_ID")
    csec = need("NAVER_CLIENT_SECRET")
    qs = urllib.parse.urlencode({"query": keyword, "display": 1})
    data = _get(OPENAPI_BLOG + "?" + qs, {"X-Naver-Client-Id": cid, "X-Naver-Client-Secret": csec})
    return int(data.get("total", 0))


def search_trend(keyword, start, end, time_unit="month"):
    """데이터랩 통합검색어 트렌드. [(기간, 상대비율), ...]"""
    cid = need("NAVER_CLIENT_ID")
    csec = need("NAVER_CLIENT_SECRET")
    payload = {
        "startDate": start,
        "endDate": end,
        "timeUnit": time_unit,
        "keywordGroups": [{"groupName": keyword, "keywords": [keyword]}],
    }
    data = _post(
        DATALAB,
        {
            "X-Naver-Client-Id": cid,
            "X-Naver-Client-Secret": csec,
            "Content-Type": "application/json",
        },
        payload,
    )
    res = data.get("results", [])
    if not res:
        return []
    return [(d["period"], float(d["ratio"])) for d in res[0].get("data", [])]
