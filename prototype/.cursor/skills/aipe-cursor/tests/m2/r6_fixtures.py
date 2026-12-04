from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import yaml


def candidate() -> dict[str, Any]:
    return {
        "schema_version": "AIPE_PRODUCT_CANDIDATE_V1", "candidate_id": "SYNTHETIC_R6", "candidate_version": 1,
        "candidate_hash": "synthetic-candidate-hash", "intent": {"summary": "让校园成员发现服务、提交申请并持续查看办理结果。"},
        "applications": {"APP::CAMPUS": {"human_label": "校园服务平台"}},
        "roles": {"ROLE::MEMBER": {"human_label": "校园成员"}},
        "pages": {
            "PAGE::WORKBENCH": {"human_label": "服务工作台"}, "PAGE::REQUEST": {"human_label": "申请服务"},
            "PAGE::DETAIL": {"human_label": "办理进度"},
        },
        "journeys": {"JOURNEY::REQUEST": {"human_label": "发现服务至获取结果"}},
        "workflows": {"WORKFLOW::TRACE": {"human_label": "可追溯办理流程"}},
        "actions": {"ACTION::SUBMIT": {"human_label": "提交申请"}},
        "fields": {"FIELD::STATUS": {"human_label": "办理状态"}},
        "capabilities": {}, "business_objects": {}, "navigation": {}, "page_responsibilities": {},
        "lifecycles": {}, "permissions": {}, "data_scopes": {}, "solution_choices": {}, "exceptions": {},
    }


def decisions() -> list[dict[str, Any]]:
    return [{"decision_id": "D-1", "summary": "退回后允许修改并重新提交；驳回终止当前批次。"}]


def inputs() -> dict[str, Any]:
    return {
        "candidate_value": candidate(), "goal": {"summary": "统一校园服务办理体验"},
        "scope": ["服务发现", "在线申请", "进度查询"], "accepted_decisions": decisions(),
        "authority_context": {"permissions": "EXPLICIT_ONLY", "data_scope": "SELF"},
        "r4_review_context": {"findings": [{"finding_id": "F-1", "summary": "关注跨页状态连续性"}]},
        "r5_review_context": {"attention_items": [{"attention_id": "A-1", "topic": "任务优先或阶段优先"}]},
        "design_context": [{"design_context_ref": "DESIGN::RESPONSIVE", "guidance": "375/1440"}],
        "source_paths": ["accepted/r3", "accepted/r4", "accepted/r5"],
    }


HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>校创服务调度台</title><link rel="stylesheet" href="styles.css"></head>
<body><div class="grain"></div><header><a class="brand" href="#/">校创<span>服务调度台</span></a><nav aria-label="主导航">
<a href="#/">任务总览</a><a href="#/request">发起申请</a><a href="#/detail">办理进度</a></nav></header>
<main id="app" tabindex="-1"></main><script src="app.js"></script></body></html>
"""

CSS = """@import url('data:text/css,');
:root{--paper:#f4f0e6;--ink:#16332c;--soft:#dfe7d8;--signal:#f26b38;--line:#aab9a8;--white:#fffdf7}
*{box-sizing:border-box}html,body{margin:0;min-height:100%;background:var(--paper);color:var(--ink);font-family:"Songti SC","Noto Serif CJK SC",serif}
body{background-image:linear-gradient(90deg,transparent 49.8%,rgba(22,51,44,.035) 50%,transparent 50.2%)}
.grain{position:fixed;inset:0;pointer-events:none;opacity:.16;background-image:radial-gradient(#16332c 0.5px,transparent .5px);background-size:7px 7px}
header{position:sticky;top:0;z-index:3;display:flex;align-items:center;justify-content:space-between;padding:20px clamp(20px,5vw,78px);border-bottom:1px solid var(--line);background:rgba(244,240,230,.93);backdrop-filter:blur(12px)}
.brand{font-weight:900;font-size:20px;color:var(--ink);text-decoration:none;letter-spacing:.04em}.brand span{display:block;font-size:10px;letter-spacing:.38em;color:#587065;margin-top:2px}
nav{display:flex;gap:8px}nav a{color:var(--ink);text-decoration:none;padding:9px 14px;border:1px solid transparent;border-radius:99px}nav a[aria-current=page]{background:var(--ink);color:var(--paper)}
main{max-width:1440px;margin:auto;padding:clamp(32px,6vw,88px) clamp(20px,6vw,96px)}
.eyebrow{font-family:ui-monospace,monospace;text-transform:uppercase;font-size:12px;letter-spacing:.18em;color:#587065}.hero{display:grid;grid-template-columns:1.35fr .65fr;gap:56px;align-items:end;margin-bottom:48px}
h1{font-size:clamp(44px,7vw,108px);line-height:.88;letter-spacing:-.07em;margin:16px 0 24px;max-width:9ch}h2{font-size:clamp(27px,3vw,48px);letter-spacing:-.04em;margin:0 0 16px}.lede{font-size:18px;line-height:1.75;max-width:38em}
.status-rail{border-left:5px solid var(--signal);padding:8px 0 8px 22px}.status-rail strong{display:block;font-size:26px}.status-rail small{line-height:1.6;color:#587065}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.card{min-height:220px;padding:26px;border:1px solid var(--line);background:rgba(255,253,247,.68);display:flex;flex-direction:column;justify-content:space-between;transition:.2s transform,.2s background}.card:hover{transform:translateY(-4px);background:var(--white)}
.card b{font-size:22px}.tag{font-family:ui-monospace,monospace;font-size:11px;text-transform:uppercase;letter-spacing:.12em}.action{display:inline-flex;align-items:center;justify-content:center;width:max-content;border:0;border-radius:2px;padding:13px 18px;background:var(--signal);color:#1c211d;font-weight:900;text-decoration:none;cursor:pointer}.secondary{background:transparent;border:1px solid var(--ink)}
.panel{display:grid;grid-template-columns:minmax(0,1fr) 290px;gap:30px}.sheet{padding:clamp(22px,4vw,48px);background:var(--white);border:1px solid var(--line)}label{display:block;font-weight:700;margin:20px 0 7px}input,textarea,select{width:100%;font:inherit;padding:13px;border:1px solid var(--line);background:#fff}textarea{min-height:120px}.aside{padding:26px;border-top:7px solid var(--ink);background:var(--soft)}
.timeline{list-style:none;padding:0}.timeline li{display:grid;grid-template-columns:18px 1fr;gap:14px;padding:0 0 28px;position:relative}.timeline li:before{content:"";width:12px;height:12px;border:3px solid var(--paper);border-radius:50%;background:var(--ink)}.timeline li:not(:last-child):after{content:"";position:absolute;left:5px;top:13px;bottom:0;border-left:2px solid var(--line)}
@media (max-width:700px){header{align-items:stretch;flex-direction:column;gap:12px;padding:16px 18px}nav{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));width:100%;gap:4px}nav a{white-space:nowrap;padding:8px 4px;font-size:14px;text-align:center}.hero,.panel{grid-template-columns:1fr;gap:24px}.grid{grid-template-columns:1fr}.card{min-height:170px}h1{font-size:50px}main{padding:34px 18px}.status-rail{margin-top:8px}}
@media (max-width:375px){header{padding-left:14px;padding-right:14px}main{padding-left:16px;padding-right:16px}.brand{font-size:18px}nav a{font-size:13px}}
@media (min-width:701px) and (max-width:1200px){.grid{grid-template-columns:repeat(2,1fr)}}
@media (min-width:1440px){main{padding-left:104px;padding-right:104px}.grid{gap:20px}.card{min-height:250px}}
"""

JS = """const app=document.querySelector('#app');
const views={
'#/':()=>`<section class="hero"><div><p class="eyebrow">今日任务 / 03</p><h1>把服务推进到结果。</h1><p class="lede">从发现事项、提交材料到跟踪结果，所有关键动作都沿着同一条可追溯路径发生。</p></div><div class="status-rail"><strong>2 项进行中</strong><small>1 项待补充 · 1 项学院审核中<br>最近更新：今天 09:40</small></div></section><section class="grid"><article class="card"><span class="tag">01 / discover</span><b>寻找适合你的服务</b><a class="action" href="#/request">开始申请</a></article><article class="card"><span class="tag">02 / respond</span><b>补充创业项目材料</b><a class="action secondary" href="#/detail">查看退回原因</a></article><article class="card"><span class="tag">03 / track</span><b>跟踪学院审核进度</b><a class="action secondary" href="#/detail">打开办理记录</a></article></section>`,
'#/request':()=>`<p class="eyebrow">服务申请 / fixture only</p><div class="panel"><form class="sheet" id="request-form"><h2>创业训练项目申请</h2><p>先完成本次申请所需的核心信息。提交后仍可在办理记录中查看状态。</p><label for="title">项目名称</label><input id="title" required value="海岛低碳补给计划"><label for="summary">项目概述</label><textarea id="summary" required>为离岛社区设计可循环的日常补给服务。</textarea><label for="type">申请类别</label><select id="type"><option>创业训练</option><option>项目竞赛</option></select><p><button class="action" type="submit">提交申请</button></p></form><aside class="aside"><b>提交前检查</b><p>本演示使用合成数据，不连接真实业务系统。</p><a href="#/" class="secondary action">返回工作台</a></aside></div>`,
'#/detail':()=>`<p class="eyebrow">办理记录 / CX-2026-018</p><div class="panel"><section class="sheet"><h2>海岛低碳补给计划</h2><ol class="timeline"><li><div><b>学院审核中</b><p>材料已重新提交，等待学院审核。</p></div></li><li><div><b>已补充材料</b><p>根据退回意见补充实施计划。</p></div></li><li><div><b>申请已创建</b><p>系统已保留首次提交记录。</p></div></li></ol><a href="#/request" class="action">修改并重新提交</a></section><aside class="aside"><b>当前责任</b><p>申请人：等待审核结果<br>学院：审核补充材料</p><a href="#/" class="secondary action">返回任务总览</a></aside></div>`};
function render(){const route=views[location.hash]?location.hash:'#/';app.innerHTML=views[route]();document.querySelectorAll('nav a').forEach(a=>a.setAttribute('aria-current',a.getAttribute('href')===route?'page':'false'));const form=document.querySelector('#request-form');if(form)form.addEventListener('submit',e=>{e.preventDefault();location.hash='#/detail'});app.focus({preventScroll:true})}
addEventListener('hashchange',render);render();
"""


def build_prototype(root: Path) -> Mapping[str, Any]:
    prototype = root / "prototype"; prototype.mkdir(parents=True)
    (prototype / "index.html").write_text(HTML, encoding="utf-8")
    (prototype / "styles.css").write_text(CSS, encoding="utf-8")
    (prototype / "app.js").write_text(JS, encoding="utf-8")
    (root / "prototype-semantic-map.yaml").write_text(
        yaml.safe_dump(semantic_map(), allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return host_result()


def host_result() -> dict[str, Any]:
    return {
        "execution_succeeded": True,
        "artifact_root": "prototype",
        "required_artifact_files": ["prototype/app.js", "prototype/index.html", "prototype/styles.css"],
        "semantic_sidecar": "prototype-semantic-map.yaml",
    }


def semantic_map() -> dict[str, Any]:
    return {
        "surfaces": [
            {
                "locator": "#/", "label": "任务总览",
                "semantic_refs": ["CANDIDATE::pages::PAGE::WORKBENCH"],
                "interactions": ["CANDIDATE::actions::ACTION::SUBMIT"],
                "review_refs": ["REVIEW::R4::FINDING_SET"],
            },
            {
                "locator": "#/request", "label": "发起申请",
                "semantic_refs": ["CANDIDATE::pages::PAGE::REQUEST", "DECISION::D-1"],
            },
            {
                "locator": "#/detail", "label": "办理进度",
                "semantic_refs": ["CANDIDATE::pages::PAGE::DETAIL", "CANDIDATE::workflows::WORKFLOW::TRACE"],
            },
        ],
    }
