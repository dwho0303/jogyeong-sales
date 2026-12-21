"""나라장터 조경 영업 데이터 수집 (면허 기준).

1) 입찰공고 면허제한 → 조경 면허가 걸린 공고번호
2) 공사·용역 입찰공고 → 그 공고의 상세(현장 지역, 개찰일, 추정가격, 원문 링크)
3) 공사·용역 낙찰 → 위 공고와 연결 (면허 매칭), 공고명 키워드는 '관련'으로 보조

사용: python3 collect.py <data.json> <store.json> <일수> [기존 store.json]
  data.json: 페이지가 읽는 파일(낙찰 + 진행 중 공고), store.json: 다음 갱신에 쓰는 보관 파일
  일수: 공고·면허는 이 기간, 낙찰은 min(일수, 56)일. 기존 data.json과 합쳐 120일 보관.
"""
import json, os, re, sys, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from api import fetch_all

KST = dt.timezone(dt.timedelta(hours=9))
NB = "ad/BidPublicInfoService02/"
AB = "as/ScsbidInfoService/"

# 면허 코드 → 표시 이름
LIC_CONST = {"4993": "조경식재·시설물", "0005": "조경공사업"}
LIC_DESIGN = {"3584": "엔지니어링(조경)", "1352": "기술사(조경)", "4170": "산림기술(녹지조경)", "0043": "국가유산(조경)"}
LIC_ALL = {**LIC_CONST, **LIC_DESIGN}

# 면허 없이 공고명으로 잡는 '관련' 건
CORE = re.compile(r"조경|식재|수목|가로수|녹지|녹화|녹도|정원|놀이터|놀이시설|화단|잔디|플랜터|도시숲|명상숲|파고라|퍼걸러|근린공원|어린이공원|소공원|수목원|공원\s*(조성|정비|리모델링|재정비|개선|시설)")
RELATED = re.compile(r"공원|숲길|숲정원|산책로|둘레길|쉼터|생태|하천정비|친수|수변|광장|데크|휴게시설|운동시설|체육시설|조형물|꽃|경관")
FOREST = re.compile(r"숲가꾸기|산불예방|산림|사방|임도|벌채|조림")
CONST_EXCLUDE = re.compile(r"전기|통신|소방|정보통신|기계설비|승강기|태양광|CCTV|폐기물|도장공사|방수|경관조명|조명|화장실|관리동|건축\)|\(건축")
DESIGN_COMP = re.compile(r"설계\s*공모")
DESIGN_CORE = re.compile(r"조경|식재|녹지|녹화|정원|놀이터|도시숲|공원\s*조성|근린공원|어린이공원|수목원")
DESIGN_REL = re.compile(r"공원|숲|산책로|둘레길|생태|수변|광장|경관|가로환경|도시재생|친수")
DESIGN_EXCLUDE = re.compile(r"감리|감독|측량|지질|안전진단|정밀점검|유지관리|청소|위탁|운영|관리용역|교육|홍보|행사|\(전기\)|\(소방\)|\(통신\)|태양광|철거|전시|숲가꾸기|산불|주차장 실시")

NOTICE_F = ["bidNtceNo", "bidNtceOrd", "bidNtceNm", "ntceInsttNm", "dminsttNm", "bidNtceDt", "bidClseDt",
            "opengDt", "presmptPrce", "bdgtAmt", "cnstrtsiteRgnNm", "bidNtceDtlUrl", "cntrctCnclsMthdNm",
            "mainCnsttyNm", "dsgntCmptYn", "sucsfbidLwltRate"]
AWARD_F = ["bidNtceNo", "bidNtceOrd", "bidNtceNm", "prtcptCnum", "bidwinnrNm", "bidwinnrBizno",
           "bidwinnrCeoNm", "bidwinnrAdrs", "bidwinnrTelNo", "sucsfbidAmt", "sucsfbidRate",
           "rlOpengDt", "dminsttNm", "fnlSucsfDate"]


def kw_tag(kind, nm):
    """면허가 없을 때 공고명으로 분류: (태그, 등급) 등급 core/comp/rel/forest"""
    if kind == "공사":
        m = CORE.search(nm)
        if m:
            if CONST_EXCLUDE.search(nm) and not re.search(r"조경|식재|수목|녹화|정원", nm):
                return None
            return m.group(0).split()[0][:6], "core"
        if CONST_EXCLUDE.search(nm):
            return None
        if FOREST.search(nm):
            return "산림", "forest"
        m = RELATED.search(nm)
        return (m.group(0), "rel") if m else None
    comp = bool(DESIGN_COMP.search(nm))
    if (DESIGN_EXCLUDE.search(nm) and not comp) or "설계" not in nm:
        return None
    m = DESIGN_CORE.search(nm)
    if m:
        return m.group(0).split()[0][:6], "core"
    if comp:
        return "설계공모", "comp"
    m = DESIGN_REL.search(nm)
    return (m.group(0), "rel") if m else None


def windows(days):
    """API는 달력 기준 최대 7일까지 허용"""
    today = dt.datetime.now(KST).date()
    cur = today - dt.timedelta(days=days - 1)
    while cur <= today:
        last = min(cur + dt.timedelta(days=6), today)
        yield cur.strftime("%Y%m%d") + "0000", last.strftime("%Y%m%d") + "2359"
        cur = last + dt.timedelta(days=1)


def pick(r, fields):
    return {k: (r.get(k) or "").strip() if isinstance(r.get(k), str) else (r.get(k) or "") for k in fields}


def run(tasks, workers=4):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(lambda t: t[0](*t[1:]), tasks))


def job_lic(a, b):
    rows = fetch_all(NB + "getBidPblancListInfoLicenseLimit02", {"inqryDiv": 1, "inqryBgnDt": a, "inqryEndDt": b})
    out = {}
    for r in rows:
        nm = r.get("lcnsLmtNm") or ""
        code = nm.rsplit("/", 1)[-1]
        if code in LIC_ALL:
            out.setdefault(r["bidNtceNo"], set()).add(code)
    print("면허", a[:8], len(rows), "->", len(out), flush=True)
    return out


def job_notice(kind, a, b):
    op = "getBidPblancListInfoCnstwk02" if kind == "공사" else "getBidPblancListInfoServc02"
    rows = fetch_all(NB + op, {"inqryDiv": 1, "inqryBgnDt": a, "inqryEndDt": b})
    print("공고", kind, a[:8], len(rows), flush=True)
    return kind, rows


def job_award(kind, a, b):
    op = "getScsbidListSttusCnstwk" if kind == "공사" else "getScsbidListSttusServc"
    rows = fetch_all(AB + op, {"inqryDiv": 1, "inqryBgnDt": a, "inqryEndDt": b})
    print("낙찰", kind, a[:8], len(rows), flush=True)
    return kind, rows


def main():
    out_path, store_path, days = sys.argv[1], sys.argv[2], int(sys.argv[3])
    prev = sys.argv[4] if len(sys.argv) > 4 else None
    old = {}
    if prev and os.path.exists(prev):
        try:
            old = json.load(open(prev, encoding="utf-8"))
        except Exception as e:
            print("기존 자료 읽기 실패", e)
    W = list(windows(days))
    WA = list(windows(min(days, 56)))

    # 1) 면허
    lic = {k: set(v) for k, v in old.get("lic", {}).items()}
    for part in run([(job_lic, a, b) for a, b in W]):
        for no, codes in part.items():
            lic.setdefault(no, set()).update(codes)

    # 2) 공고
    notices = {n["bidNtceNo"]: n for n in old.get("notices", [])}
    for kind, rows in run([(job_notice, k, a, b) for k in ("공사", "용역") for a, b in W]):
        for r in rows:
            no = r["bidNtceNo"]
            nm = r.get("bidNtceNm") or ""
            codes = lic.get(no, set())
            if kind == "공사":
                codes = {c for c in codes if c in LIC_CONST}
            else:
                codes = {c for c in codes if c in LIC_DESIGN}
            t = None if codes else kw_tag(kind, nm)
            if not codes and not t:
                continue
            if not codes and r.get("dsgntCmptYn") == "Y" and kind == "용역":
                t = ("설계공모", "comp")
            n = pick(r, NOTICE_F)
            n["kind"] = kind
            n["lic"] = sorted(codes)
            n["tag"], n["lvl"] = ("면허", "lic") if codes else t
            cur = notices.get(no)
            if not cur or n["bidNtceOrd"] >= cur["bidNtceOrd"]:
                notices[no] = n

    # 3) 낙찰
    awards = {(r["bidNtceNo"], r["kind"]): r for r in old.get("awards", [])}
    for kind, rows in run([(job_award, k, a, b) for k in ("공사", "용역") for a, b in WA]):
        for r in rows:
            awards[(r["bidNtceNo"], kind)] = {**pick(r, AWARD_F), "kind": kind}

    # 연결·분류
    out_awards = []
    for (no, kind), r in awards.items():
        n = notices.get(no)
        codes = {c for c in lic.get(no, set()) if c in (LIC_CONST if kind == "공사" else LIC_DESIGN)}
        if codes:
            r["lic"], r["tag"], r["lvl"] = sorted(codes), "면허", "lic"
        else:
            t = kw_tag(kind, r.get("bidNtceNm") or "")
            if not t and n and n.get("lvl") == "comp":
                t = ("설계공모", "comp")
            if not t:
                continue
            r["lic"], (r["tag"], r["lvl"]) = [], t
        if n:
            r["site"] = n.get("cnstrtsiteRgnNm", "")
            r["url"] = n.get("bidNtceDtlUrl", "")
            r["presmptPrce"] = n.get("presmptPrce", "")
        out_awards.append(r)

    now = dt.datetime.now(KST)
    cut = (now - dt.timedelta(days=120)).strftime("%Y-%m-%d")
    out_awards = [r for r in out_awards if (r.get("fnlSucsfDate") or r.get("rlOpengDt") or "")[:10] >= cut]
    out_awards.sort(key=lambda r: (r.get("fnlSucsfDate") or "", r.get("rlOpengDt") or ""), reverse=True)
    awarded = {r["bidNtceNo"] for r in out_awards}
    nl = [n for n in notices.values() if (n.get("bidNtceDt") or "")[:10] >= cut]
    for n in nl:
        n["awarded"] = n["bidNtceNo"] in awarded
    nl.sort(key=lambda n: n.get("opengDt") or "")
    keep = {n["bidNtceNo"] for n in nl} | awarded
    store = {"updated": now.strftime("%Y-%m-%d %H:%M"),
             "lic": {k: sorted(v) for k, v in lic.items() if k in keep},
             "notices": nl, "awards": out_awards}
    json.dump(store, open(store_path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    today = now.strftime("%Y-%m-%d")
    two_wk = (now - dt.timedelta(days=14)).strftime("%Y-%m-%d")
    page_n = [{k: n.get(k, "") for k in ("bidNtceNo", "bidNtceNm", "ntceInsttNm", "dminsttNm", "bidClseDt", "opengDt",
                                         "presmptPrce", "cnstrtsiteRgnNm", "bidNtceDtlUrl", "cntrctCnclsMthdNm",
                                         "kind", "lic", "tag", "lvl")}
              for n in nl if not n["awarded"] and (n.get("opengDt") or "")[:10] >= two_wk]
    for n in page_n:
        n["awarded"] = False
    data = {"updated": store["updated"], "licNames": LIC_ALL, "notices": page_n, "awards": out_awards}
    json.dump(data, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    c = {}
    for r in out_awards:
        c[(r["kind"], r["lvl"])] = c.get((r["kind"], r["lvl"]), 0) + 1
    print("낙찰", len(out_awards), c, "공고", len(nl), "면허공고", len(keep))


if __name__ == "__main__":
    main()
