"""Seed demo patents into the RAG index.

Runs by hitting the AI Engine /v1/index/patent endpoint. After this you can
do real queries through the gateway.

Usage:
    python -m backend.patent_db.seed
"""

from __future__ import annotations

import sys

import httpx

from backend.shared.config import settings

DEMO_PATENTS = [
    {
        "tenant_id": "tenant_a",
        "patent_no": "US7654321",
        "title": "Microchannel cooling system for electric vehicle battery pack",
        "abstract": (
            "A cooling system for an electric vehicle battery pack comprises a "
            "plurality of microchannels formed in a base plate, each microchannel "
            "having a varying cross-section to induce turbulent flow and improve "
            "heat transfer to coolant."
        ),
        "claims": [
            "A cooling system, comprising: a base plate having a plurality of microchannels; "
            "each microchannel having a non-uniform cross-section along its length; and a "
            "coolant manifold coupled to said microchannels.",
            "The cooling system according to claim 1, wherein said non-uniform cross-section "
            "comprises alternating constrictions and expansions.",
            "The cooling system according to claim 1, further comprising temperature sensors "
            "embedded between adjacent microchannels.",
        ],
        "publication_date": "2018-04-15T00:00:00+00:00",
        "jurisdiction": "US",
        "is_local": False,
        "spec_text": (
            "FIELD OF THE INVENTION\n"
            "The present invention relates generally to thermal management for batteries, "
            "and more particularly to microchannel cooling for high-density EV battery packs.\n\n"
            "BACKGROUND\n"
            "Conventional cold plates with parallel rectangular channels suffer from laminar "
            "flow regimes that limit convective heat transfer. Prior art such as US6543210 "
            "discloses solid heat sinks that are inadequate for high-current discharge.\n\n"
            "SUMMARY\n"
            "The present invention provides a microchannel arrangement with periodic "
            "constrictions causing localised flow acceleration and turbulence, achieving up "
            "to 32% reduction in thermal resistance.\n\n"
            "DETAILED DESCRIPTION\n"
            "Referring to FIG. 1, the base plate 100 contains channels 102 with sinusoidal "
            "width modulation. Sensors 104 placed at peak constriction points permit closed-loop "
            "thermal control.\n"
        ),
    },
    {
        "tenant_id": "tenant_a",
        "patent_no": "US6543210",
        "title": "Solid copper heat sink for power electronics",
        "abstract": (
            "A solid copper heat sink with extruded fins for cooling power electronics. "
            "The heat sink relies on conductive heat transfer through a homogeneous block."
        ),
        "claims": [
            "A heat sink, comprising: a solid copper block with a plurality of parallel "
            "extruded fins extending vertically from a base."
        ],
        "publication_date": "2010-09-21T00:00:00+00:00",
        "jurisdiction": "US",
        "is_local": False,
        "spec_text": (
            "BACKGROUND\nSolid heat sinks are well-suited for low-density applications. "
            "Microchannel approaches are explicitly NOT recommended due to manufacturing complexity.\n"
        ),
    },
    {
        "tenant_id": "tenant_a",
        "patent_no": "TW209900000",
        "title": "依離場時間排序之停車場充電方法及系統",
        "abstract": (
            "一種停車場充電方法，由控制主機取得每一充電車位之預定離場時間與剩餘電量，據以排出供電順位；"
            "停車場總用電量達到門檻值時，先暫停順位在後之車位，待用電量回落後再恢復供電。"
        ),
        "claims": [
            # 請求項 1 — 獨立項（方法）
            "一種停車場充電方法，由一控制主機執行，該停車場設有複數充電車位，該方法包括："
            "取得每一充電車位之一預定離場時間與一剩餘電量；"
            "依該預定離場時間與該剩餘電量排出該等充電車位之一供電順位；"
            "依該供電順位對該等充電車位供電；"
            "以及當該停車場之一總用電量達到一門檻值時，暫停對該供電順位在後之至少一充電車位供電。",
            # 請求項 2
            "如請求項1所述之停車場充電方法，其中該預定離場時間由車主於充電車位輸入。",
            # 請求項 3
            "如請求項1所述之停車場充電方法，其中該門檻值為該停車場契約容量之一預定比例，且該預定比例依時段調整。",
            # 請求項 4
            "如請求項1所述之停車場充電方法，其中當該總用電量低於該門檻值持續一預定時間後，恢復被暫停之該充電車位之供電。",
            # 請求項 5
            "如請求項1所述之停車場充電方法，更包括：當一充電車位之該剩餘電量低於一最低電量時，將該充電車位之該供電順位提前。",
            # 請求項 6
            "如請求項1所述之停車場充電方法，其中該控制主機每隔一預定週期重新排出該供電順位。",
            # 請求項 7
            "如請求項1所述之停車場充電方法，其中該供電順位另依每一充電車位之一累計等候時間修正。",
            # 請求項 8
            "如請求項1所述之停車場充電方法，更包括：於暫停供電時，由該控制主機產生一通知並傳送至一管理端。",
            # 請求項 9 — 範例通知函指摘的就是這一項：先行詞缺失（「該備援車位」前面沒有出現過）
            "如請求項1所述之停車場充電方法，其中當該總用電量達到該門檻值時，該控制主機另停止對該備援車位供電，並於該備援車位顯示一等候資訊。",
            # 請求項 10 — 獨立項（系統）
            "一種停車場充電系統，包括："
            "複數充電車位，設於一停車場；"
            "一電表，量測該停車場之一總用電量；以及"
            "一控制主機，連接該等充電車位與該電表，並用以："
            "取得每一充電車位之一預定離場時間與一剩餘電量；"
            "依該預定離場時間與該剩餘電量排出一供電順位並據以供電；以及"
            "於該總用電量達到一門檻值時，暫停對該供電順位在後之至少一充電車位供電。",
        ],
        "publication_date": "2026-03-16T00:00:00+00:00",
        "jurisdiction": "TW",
        "is_local": False,
        "spec_text": (
            "發明所屬之技術領域\n"
            "本發明係關於停車場之電動車充電，尤指一種依車主預定離場時間安排充電先後之方法及系統。\n\n"
            "先前技術\n"
            "停車場之契約容量有限，車位全數同時充電時容易超約。先到先充之作法，急需離場之車輛反而充電不足；平均分配功率之作法，每一車輛皆充得慢。\n\n"
            "發明內容\n"
            "本發明由控制主機取得每一充電車位之預定離場時間與剩餘電量，以離場時間較早且剩餘電量較低者為先，排出供電順位；總用電量達到門檻值時，由供電順位最末之車位開始暫停供電，待用電量回落後依原順位恢復，使車主於預定離場時取得所需電量。\n\n"
            "實施方式\n"
            "請參閱第一圖，停車場充電系統包括控制主機10、複數充電車位20、電表30及管理端40。控制主機10每隔5分鐘讀取每一充電車位20之剩餘電量並更新供電順位。電表30量測之總用電量達到契約容量之90%時，控制主機10暫停對順位最末之車位供電，並於該車位顯示預計恢復時間。停車場得保留部分充電車位20作為備援車位，供臨時進場之車輛使用；總用電量達到門檻值時，備援車位優先暫停供電。\n"
        ),
    },
    {
        "tenant_id": "tenant_a",
        "patent_no": "TW202131234",
        "title": "本國廠商 EV 電池冷卻管路設計",
        "abstract": (
            "一種電動車電池模組冷卻結構，包括具備非均勻截面之微流道板，提供電池芯之直接散熱。"
        ),
        "claims": [
            "一種電池冷卻結構，包含：基板，其上設置複數個微流道；每一微流道沿長度方向具有不均勻截面。",
        ],
        "publication_date": "2021-09-01T00:00:00+00:00",
        "jurisdiction": "TW",
        "is_local": True,  # 客戶內部專利
        "spec_text": "本發明涉及電動車冷卻系統，尤指採用微流道板之冷卻設計。",
    },
    {
        "tenant_id": "tenant_b",
        "patent_no": "EP3210987",
        "title": "Wireless charging coil alignment system",
        "abstract": "A wireless charging system with active coil alignment for misalignment tolerance.",
        "claims": [
            "A wireless charging system, comprising: a transmitting coil array; "
            "a position sensor; and a controller that energises selected coils based on receiver position."
        ],
        "publication_date": "2019-06-12T00:00:00+00:00",
        "jurisdiction": "EP",
        "is_local": False,
        "spec_text": "FIELD: wireless power transfer.\nBACKGROUND: misalignment reduces efficiency.",
    },
    # CN prior-art reference cited by sample_oa_cn.txt (对比文件1).
    {
        "tenant_id": "tenant_b",
        "patent_no": "CN101234567",
        "title": "电动车充电站负载管理方法",
        "abstract": (
            "一种电动车充电站的负载管理方法，服务器依据各充电站的装置资料动态"
            "调整可供电功率，以在充电负载集中时避免超过场域契约容量。"
        ),
        "claims": [
            "一种电动车充电站的负载管理方法，包括：服务器执行能源管理方案，"
            "取得第一充电站的装置资料，并据以确定可变动的参考值；以及当充电资料"
            "超过参考值时停止对该第一充电站执行负载管理作业。",
        ],
        "publication_date": "2017-03-08T00:00:00+00:00",
        "jurisdiction": "CN",
        "is_local": False,
        "spec_text": (
            "技术领域\n本发明涉及电动车充电站的能源与负载管理技术。\n\n"
            "背景技术\n现有充电场域多采固定上限分配电力，负载集中时易超过契约容量。\n"
        ),
    },
    # KR prior-art reference cited by sample_oa_kr.txt (인용발명 1).
    {
        "tenant_id": "tenant_b",
        "patent_no": "KR1020210012345",
        "title": "전기차 충전소 부하관리 방법",
        "abstract": (
            "전기차 충전소의 부하관리 방법으로서, 서버가 각 충전소의 장치 데이터에"
            "기초하여 가변적인 기준값을 결정하고 충전 데이터가 기준값을 초과하면"
            "해당 충전소에 대한 부하관리 작업을 중지한다."
        ),
        "claims": [
            "전기차 충전소의 부하관리 방법으로서, 서버가 에너지 관리 방안을 실행하여"
            "제1 충전소의 장치 데이터를 취득하고 이에 기초하여 가변적인 기준값을"
            "결정하는 단계; 및 충전 데이터가 상기 기준값을 초과하면 상기 제1 충전소에"
            "대한 부하관리 작업을 중지하는 단계를 포함하는, 부하관리 방법.",
        ],
        "publication_date": "2018-11-20T00:00:00+00:00",
        "jurisdiction": "KR",
        "is_local": False,
        "spec_text": (
            "기술분야\n본 발명은 전기차 충전소의 에너지 및 부하관리 기술에 관한 것이다.\n\n"
            "배경기술\n기존 충전장은 고정 상한으로 전력을 분배하여 부하 집중 시 계약용량을 초과한다.\n"
        ),
    },
]


def main():
    url = f"{settings.AI_ENGINE_URL}/v1/index/patent"
    # AI Engine requires a matching X-Internal-Token whenever INTERNAL_TOKEN
    # is configured (main.py middleware). Send it so seeding works against a
    # secured engine; empty token (local-dev/pytest mock) sends no header,
    # matching the engine's "empty + mock = permit" rule.
    headers = {"X-Internal-Token": settings.INTERNAL_TOKEN} if settings.INTERNAL_TOKEN else {}
    print(f"Seeding patents → {url}")
    with httpx.Client(timeout=30.0) as client:
        for p in DEMO_PATENTS:
            r = client.post(url, json=p, headers=headers)
            if r.status_code != 200:
                print(f"  ✗ {p['patent_no']}: HTTP {r.status_code} {r.text}")
                sys.exit(1)
            data = r.json()
            print(
                f"  ✓ {p['patent_no']} ({p['jurisdiction']}, tenant={p['tenant_id']}): "
                f"{data['chunks_indexed']} chunks"
            )
    print(f"\nDone. {len(DEMO_PATENTS)} patents indexed.")


if __name__ == "__main__":
    main()
