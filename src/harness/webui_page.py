"""本地 Web 工作台页面模板（从 webui.py 拆出，避免主模块超 800 行）。"""

PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="/api/icon">
<link rel="stylesheet" href="/static/codemirror/codemirror.min.css">
<link rel="stylesheet" href="/static/codemirror/addon/dialog/dialog.min.css">
<link rel="stylesheet" href="/static/codemirror/addon/fold/foldgutter.min.css">
<title>锻匠 · Forgehand</title>
<style>
:root{--bg:#0e1116;--panel:#151a22;--line:#252c38;--ink:#e6e9ef;--mut:#98a2b3;--acc:#f59e0b;--warn:#fbbf24;--bad:#f87171;--head:#0b0e13;--btn:#1f2937;--field:#0b0e13;--hover:#1b2330;--line2:#334155;--badge:#1f2937}
body[data-theme="light"]{--bg:#f6f7f9;--panel:#ffffff;--line:#e1e5ea;--ink:#111827;--mut:#667085;--acc:#2563eb;--warn:#b45309;--bad:#dc2626;--head:#ffffff;--btn:#f1f3f6;--field:#ffffff;--hover:#eef1f5;--line2:#cbd2dc;--badge:#f1f3f6}
body[data-theme="warm"]{--bg:#1a1510;--panel:#231c15;--line:#3d3024;--ink:#f3e9dc;--mut:#b9a58d;--acc:#f0b35c;--warn:#fbbf24;--bad:#fb7185;--head:#140f0b;--btn:#2c231b;--field:#140f0b;--hover:#2a2118;--line2:#574536;--badge:#2c231b}
body[data-theme="forge"]{--bg:#0c0d0f;--panel:#17191d;--line:#2b2d33;--ink:#eceef2;--mut:#9ca3ad;--acc:#f59e0b;--warn:#fbbf24;--bad:#ef4444;--head:#090a0c;--btn:#24262b;--field:#101114;--hover:#202227;--line2:#41454e;--badge:#24262b}
body[data-theme="dark"]{--bg:#101319;--panel:#181c22;--line:#2a3038;--ink:#e5e7eb;--mut:#9ca3af;--acc:#60a5fa;--warn:#fbbf24;--bad:#f87171;--head:#0c0f13;--btn:#222831;--field:#0f1217;--hover:#1e242c;--line2:#3a424d;--badge:#222831}
body[data-theme="steel"]{--bg:#0b1114;--panel:#121b20;--line:#24333a;--ink:#e4edf0;--mut:#8ca3ad;--acc:#22d3ee;--warn:#fbbf24;--bad:#f87171;--head:#080d10;--btn:#1b272d;--field:#0c1418;--hover:#1b2a31;--line2:#36505a;--badge:#1b272d}
body[data-theme="paper"]{--bg:#f2eee6;--panel:#fbf8f1;--line:#ddd5c6;--ink:#24211c;--mut:#6f675c;--acc:#b45309;--warn:#a16207;--bad:#b91c1c;--head:#f7f2e9;--btn:#eee7da;--field:#fffdf8;--hover:#efe8dc;--line2:#c9bfae;--badge:#eee7da}
*{box-sizing:border-box}body{margin:0;height:100vh;display:flex;flex-direction:column;overflow:hidden;font:14px/1.5 -apple-system,"Microsoft YaHei",sans-serif;background:var(--bg);color:var(--ink)}
header{display:flex;flex:none;gap:6px;align-items:center;padding:8px 14px;border-bottom:1px solid var(--line);background:var(--head);min-height:52px}
header b{font-size:17px;color:var(--ink)}header .sp{flex:1}
button{background:var(--btn);color:var(--ink);border:1px solid var(--line2);border-radius:6px;padding:6px 10px;cursor:pointer}
button:hover{border-color:var(--acc);color:var(--acc)}
button{transition:transform .06s ease, filter .06s ease, box-shadow .06s ease}
button:active:not(:disabled),.tab:active,.moreMenu button:active,#modal .list div:active,.asset:active,.task:active{transform:translateY(1px) scale(.97);filter:brightness(.9);box-shadow:inset 0 2px 8px #0006}
button.primary:active:not(:disabled){filter:brightness(.85);color:#08110f}
button.primary{background:var(--acc);border-color:var(--acc);color:#08110f;font-weight:600}
button.primary:hover{filter:brightness(1.08);color:#08110f}
.swatch{width:26px;height:26px;padding:0;border-radius:50%;border:2px solid var(--line2)}
.swatch:hover{transform:scale(1.08);border-color:var(--ink)}
input,textarea,select{background:var(--field);color:var(--ink);border:1px solid var(--line2);border-radius:6px;padding:7px}
.main{display:grid;grid-template-columns:var(--sideW,300px) 4px minmax(0,1fr);grid-template-rows:minmax(0,1fr) 4px var(--logH,250px);flex:1;min-height:0}
.side{grid-column:1;grid-row:1/4;border-right:1px solid var(--line);overflow:auto;padding:10px}
.sideTop{display:flex;align-items:center;gap:8px;margin:0 0 8px}
.sideBrand{font-size:20px;font-weight:700;color:var(--ink);letter-spacing:1px}
.sideNew{padding:6px 10px;font-size:12px;white-space:nowrap}
.sideNav{display:flex;gap:4px;flex-wrap:wrap;margin:0 0 10px}
.sideNav button{padding:3px 8px;font-size:11px;color:var(--mut)}
.chatMsgs{display:flex;flex-direction:column;gap:8px}
.chatMsg{padding:8px 10px;border-radius:8px;background:var(--field);border:1px solid var(--line);white-space:pre-wrap}
.chatMsg.user{border-color:var(--acc);color:var(--ink)}
.chatMsg.assistant{border-color:var(--line2)}
#paneTrace{padding:14px 18px;overflow:auto}
.fileTabs{display:flex;gap:3px;flex-wrap:wrap;padding:2px 0 4px;border-bottom:1px solid var(--line);min-height:28px}
.fileTab{display:flex;align-items:center;gap:5px;padding:4px 8px;border:1px solid var(--line);border-bottom:0;border-radius:6px 6px 0 0;background:var(--field);font-size:11px;color:var(--mut);cursor:pointer;max-width:220px}
.fileTab.on{color:var(--ink);border-color:var(--line2);background:var(--panel)}
.fileTab span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.fileTab b{font-weight:400;color:var(--mut);padding:0 2px}
.fileTab b:hover{color:var(--bad)}
.quickPalette{position:fixed;inset:0;z-index:80;display:none;background:rgba(4,8,12,.52);backdrop-filter:blur(3px);justify-content:center;align-items:flex-start;padding-top:12vh}
.quickPalette.on{display:flex}
.quickBox{width:min(680px,94vw);background:var(--panel);border:1px solid var(--line2);border-radius:12px;padding:10px;box-shadow:0 24px 70px #000b}
.quickList{max-height:48vh;overflow:auto}
.quickItem{display:flex;gap:10px;align-items:baseline;padding:7px 8px;border-radius:6px;cursor:pointer;font-size:12px}
.quickItem:hover,.quickItem.on{background:var(--hover)}
.quickItem .p{font-family:Consolas,monospace;color:var(--ink);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.quickItem .ln{color:var(--acc);font:11px Consolas,monospace;flex:none}
.quickItem .tx{color:var(--mut);font:11px Consolas,monospace;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mapBox{width:min(760px,94vw)!important;max-height:88vh;overflow:auto}
.pluginGrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px;max-height:50vh;overflow:auto;margin:10px 0}
.pluginCard{border:1px solid var(--line);border-radius:10px;padding:10px;background:var(--panel)}
.pluginCard b{font-size:13px}.pluginCard .mut{font-size:11px}
.dshBox{border-top:1px solid var(--line);margin:10px 0;padding-top:8px;font-size:11px}
.dshBox b{font-size:11px;letter-spacing:.1em;color:var(--mut)}
.pluginPending{border:1px solid var(--warn);border-radius:9px;background:color-mix(in srgb,var(--warn) 10%,var(--panel));padding:10px;margin:8px 0;display:none}
.pluginPending.official{border-color:var(--good);background:color-mix(in srgb,var(--good) 9%,var(--panel))}
.pluginPending.unsafe{border-color:var(--bad);background:color-mix(in srgb,var(--bad) 9%,var(--panel))}
.officialBadge{color:var(--good);font-weight:700;margin-bottom:4px}
.thirdPartyBadge{color:var(--bad);font-weight:700;margin-bottom:4px}
.pluginPending.on{display:block}
.pluginCard .row{margin-top:6px}
.diffBody{max-height:56vh;overflow:auto;margin:8px 0}
.diffFile{border:1px solid var(--line);border-radius:8px;margin-bottom:8px;overflow:hidden}
.diffFile>b{display:block;padding:6px 9px;background:var(--field);font:12px Consolas,monospace}
.diffFile pre{margin:0;padding:0;font:12px/1.6 Consolas,monospace;white-space:pre-wrap;max-height:260px;overflow:auto}
.diffLine{display:block;padding:0 9px;white-space:pre-wrap}
.diffLine.add{background:rgba(52,211,153,.12);color:#6ee7b7}
.diffLine.del{background:rgba(248,113,113,.12);color:#fca5a5}
.diffLine.meta{color:var(--mut)}
.mapPre{white-space:pre-wrap;font:12px/1.75 Consolas,monospace;background:var(--field);border:1px solid var(--line);border-radius:8px;padding:12px;max-height:52vh;overflow:auto}
.traceHead{display:flex;align-items:center;gap:8px;margin-bottom:10px}
.traceFeed{display:flex;flex-direction:column;gap:7px}
.traceStep{border:1px solid var(--line);border-radius:10px;background:var(--panel);overflow:hidden}
.traceStep>summary{cursor:pointer;list-style:none;display:flex;align-items:center;gap:8px;padding:9px 11px;font-size:12px}
.traceStep>summary::-webkit-details-marker{display:none}
.traceStep>summary:before{content:"▸";color:var(--mut)}
.traceStep[open]>summary:before{content:"▾";color:var(--acc)}
.traceIco{width:20px;text-align:center}
.traceTool{font:600 12px Consolas,monospace;color:var(--acc)}
.traceIntent{color:var(--ink);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:56vw}
.traceBody{padding:0 11px 10px 39px;font:12px/1.65 Consolas,monospace}
.traceBody .mut{font-family:inherit}
.tracePre{white-space:pre-wrap;word-break:break-word;background:var(--field);border:1px solid var(--line);border-radius:6px;padding:7px 8px;margin:5px 0;max-height:260px;overflow:auto}
.traceBad{color:var(--bad)}.traceOk{color:var(--good)}
#paneChat{padding:0;background:radial-gradient(1200px 500px at 50% -10%,rgba(245,158,11,.06),transparent 70%)}
.chatShell{flex:1;min-height:0;display:flex;flex-direction:column;width:100%;max-width:980px;margin:0 auto;padding:0 18px}
.chatTop{display:flex;align-items:flex-start;gap:10px;padding:14px 2px 10px;border-bottom:1px solid var(--line)}
.chatTitle{font-size:18px;font-weight:700;letter-spacing:.3px}
.chatFeed{flex:1;min-height:0;overflow:auto;padding:18px 2px;display:flex;flex-direction:column;gap:12px}
.chatFeed .chatMsg{max-width:86%;padding:11px 14px;border-radius:14px;font-size:13px;line-height:1.7}
.chatFeed .chatMsg.user{margin-left:auto;background:rgba(245,158,11,.12)}
.chatFeed .chatMsg.assistant{background:var(--panel);border-color:var(--line)}
.chatFeed .chatMsg .chatWho{font-size:10px;color:var(--mut);margin-bottom:4px;letter-spacing:.5px}
.chatQuick{display:flex;gap:6px;flex-wrap:wrap;padding:4px 0 8px}
.chatQuick button{font-size:11px;padding:4px 10px;border-radius:999px}
.fullComposer{display:flex;gap:8px;align-items:flex-end;padding:8px 0 16px;border-top:1px solid var(--line)}
.fullComposer textarea{flex:1;min-height:76px;padding:9px 11px;border-radius:10px;resize:vertical;font:13px/1.6 inherit}
.fullComposer button{padding:9px 18px;border-radius:10px;margin-bottom:1px}
.chatComposer{display:flex;gap:6px;padding:6px 8px 0;border-top:1px solid var(--line);margin-top:6px}
.followBox{display:flex;flex-direction:column;gap:6px;margin-top:8px;padding:8px;border:1px solid var(--line);border-radius:8px;background:var(--field)}
.followBox textarea{width:100%;min-height:96px;resize:vertical}
.side textarea{width:100%;min-height:64px}
.dragSide{grid-column:2;grid-row:1/4;background:var(--line);cursor:col-resize}
.dragBottom{grid-column:3;grid-row:2;background:var(--line);cursor:row-resize}
.center{grid-column:3;grid-row:1;display:flex;flex-direction:column;gap:8px;overflow:hidden;padding:10px;min-width:0}
.logsPanel{grid-column:3;grid-row:3;border-top:1px solid var(--line);padding:8px 10px;display:flex;flex-direction:column;min-height:0}
.main.focus{grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr)}
.main.focus .side,.main.focus .logsPanel,.main.focus .dragSide,.main.focus .dragBottom{display:none}
.main.focus .center{grid-column:1;grid-row:1}
.main.hideSide .side,.main.hideSide .dragSide{display:none}
.main.hideSide{grid-template-columns:minmax(0,1fr) 0 0}
.main.hideSide .center{grid-column:1}
.main.hideSide .dragBottom{grid-column:1}
.main.hideSide .logsPanel{grid-column:1/4}
.main.hideLogs .logsPanel,.main.hideLogs .dragBottom{display:none}
.main.hideLogs{grid-template-rows:minmax(0,1fr) 0 0}
.main.hideLogs .side,.main.hideLogs .dragSide{grid-row:1/4}
.main.chatMode .side,.main.chatMode .dragSide{display:none}
.main.chatMode{grid-template-columns:minmax(0,1fr) 0 0}
.main.chatMode .center{grid-column:1/4}
.main.chatMode .logsPanel,.main.chatMode .dragBottom{grid-column:1/4}
.editorWrap{flex:1;min-height:0;display:flex;border:1px solid var(--line);border-radius:6px;overflow:hidden;background:var(--field)}
.cmHost{flex:1;min-width:0;height:100%}
.cmHost .CodeMirror{height:100%;background:var(--field);color:var(--ink);font:13px/1.6 Consolas,"Cascadia Code",monospace}
.cmHost .CodeMirror-gutters{background:var(--panel);border-right:1px solid var(--line)}
.cmHost .CodeMirror-linenumber{color:var(--mut)}
.cmHost .CodeMirror-cursor{border-left:2px solid var(--acc)}
.cmHost .CodeMirror-selected{background:rgba(245,158,11,.18)}
.cmHost .CodeMirror-activeline-background{background:rgba(255,255,255,.045)}
.cmHost .cm-occ{background:rgba(96,165,250,.28);border-radius:2px}
.cmHost .cm-diag-line{background:rgba(248,113,113,.14)}
.cmHost .CodeMirror-matchingbracket{color:var(--acc)!important;border-bottom:1px solid var(--acc)}
.cmHost .CodeMirror-nonmatchingbracket{color:var(--bad)!important}
.cmHost .cm-keyword{color:#c792ea}.cmHost .cm-string,.cmHost .cm-string-2{color:#a5e075}
.cmHost .cm-comment{color:#7c8798;font-style:italic}.cmHost .cm-number{color:#f78c6c}
.cmHost .cm-def,.cmHost .cm-variable-2{color:#82aaff}.cmHost .cm-property{color:#89ddff}
.cmHost .cm-operator{color:#89ddff}.cmHost .cm-builtin,.cmHost .cm-atom{color:#ffcb6b}
.cmHost .cm-variable,.cmHost .cm-variable-3,.cmHost .cm-type{color:var(--ink)}
.cmHost .CodeMirror-foldmarker{color:var(--acc);text-shadow:none;background:rgba(245,158,11,.12);border-radius:3px;padding:0 4px}
.cmHost .CodeMirror-foldgutter{width:14px;color:var(--mut)}
.cmHost .cm-tab{background:url('data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><path d="M0 7 L7 7" stroke="%237c8798" stroke-width="1"/></svg>') right bottom no-repeat}
.CodeMirror-dialog{background:var(--panel);color:var(--ink);border:1px solid var(--line2);padding:6px 8px;font:13px Consolas}
.CodeMirror-dialog input{background:var(--field);color:var(--ink);border:1px solid var(--line2);padding:4px 6px}
.gutter{width:46px;overflow:hidden;text-align:right;padding:8px 6px;color:var(--mut);font:13px/1.5 Consolas,monospace;user-select:none;background:var(--panel);white-space:pre}
.editorStack{position:relative;flex:1;min-width:0}
#highlight,#editor{position:absolute;inset:0;margin:0;padding:8px;border:0;font:13px/1.5 Consolas,monospace;white-space:pre;overflow:auto;tab-size:4}
#highlight{pointer-events:none;color:var(--ink);background:transparent;z-index:1}
#editor{background:transparent;color:transparent;caret-color:var(--acc);resize:none;outline:none;z-index:2}
.tok-kw{color:#c792ea}.tok-str{color:#a5e075}.tok-com{color:#7c8798;font-style:italic}.tok-num{color:#f78c6c}.tok-fn{color:#82aaff}.tok-op{color:#89ddff}
.suggest{position:fixed;right:24px;bottom:90px;max-width:52vw;max-height:46vh;overflow:auto;background:var(--panel);border:1px solid var(--acc);border-radius:8px;padding:8px 10px;font:12px/1.55 Consolas,monospace;white-space:pre-wrap;z-index:30;box-shadow:0 8px 24px #0006}
.editorSplit{flex:1;min-height:0;display:flex;min-width:0}
.aiDock{width:var(--dockW,380px);min-width:240px;max-width:70%;border-left:1px solid var(--line);display:none;flex-direction:column;background:var(--panel);min-height:0}
.aiDock.on{display:flex}
.dockDrag{display:none;width:4px;cursor:col-resize;background:var(--line)}
.dockDrag.on{display:block}
.dockBody{flex:1;overflow:auto;padding:10px;margin:0;font:12px/1.65 Consolas,"Cascadia Code",monospace;white-space:pre-wrap;color:var(--ink);word-break:break-word}
.dockBody b{color:var(--acc)}
.dockBody .cmd{color:var(--mut)}
.dockBody .err{color:var(--bad)}
.dockBody .ok{color:var(--good)}
.aiDock .row{padding:6px 8px 0}
.runHead{font:12px/1.6 Consolas;color:var(--mut);padding:0 10px 6px}
.fold>summary{cursor:pointer;list-style:none;color:var(--ink);font-weight:600;padding:2px 0}
.fold>summary::-webkit-details-marker{display:none}
.fold>summary:before{content:"▸ ";color:var(--mut)}
.fold[open]>summary:before{content:"▾ "}
.comp{position:fixed;z-index:40;min-width:220px;max-width:420px;max-height:280px;overflow:auto;background:var(--panel);border:1px solid var(--line2);border-radius:6px;box-shadow:0 8px 24px #0007;padding:4px;font:12px/1.5 Consolas,monospace}
.comp .item{display:flex;align-items:center;gap:8px;padding:4px 7px;border-radius:4px;cursor:pointer;white-space:nowrap}
.comp .item.on{background:rgba(245,158,11,.16)}
.comp .ico{width:16px;text-align:center;color:var(--mut);font-size:10px;border:1px solid var(--line2);border-radius:3px;flex:none}
.comp .txt{overflow:hidden;text-overflow:ellipsis}
.comp .hit{color:var(--acc)}
.comp .kind{margin-left:auto;color:var(--mut);font-size:10px}
.suggest .hint{color:var(--mut);font-family:inherit;margin-top:4px}
.modal{position:fixed;inset:0;background:#0008;display:none;align-items:center;justify-content:center;z-index:20}
.modal.on{display:flex}
.modalBox{width:min(680px,92vw);max-height:86vh;overflow:auto;background:var(--panel);border:1px solid var(--line2);border-radius:12px;padding:20px 22px}
.modalBox h2{margin:0 0 10px;font-size:20px}
.modalBox li{margin:6px 0}
.modalBox code{background:var(--field);padding:1px 5px;border-radius:4px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:10px;margin-bottom:10px}
.mut{color:var(--mut);font-size:12px}.task{padding:6px;border-bottom:1px solid var(--line)}
.task:hover{background:var(--hover)}.task .st{font-size:11px;color:var(--mut);word-break:break-all}
.task .acts{display:flex;gap:4px;margin-top:3px;flex-wrap:wrap}.task .acts button{padding:2px 6px;font-size:11px}
details.group{border:1px solid var(--line);border-radius:6px;margin-bottom:6px;padding:2px 6px}
details.group summary{cursor:pointer;padding:5px 2px;font-size:12px;color:var(--mut);word-break:break-all}
.filetree div{padding:3px 4px;cursor:pointer;border-radius:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.filetree div:hover{background:var(--hover)}.filetree .dir{color:var(--acc)}
#editor{flex:1;min-height:220px;width:100%;font:13px/1.5 Consolas,monospace;resize:none}
.row{display:flex;gap:8px;align-items:center;margin:6px 0;flex-wrap:wrap}.row>*{min-width:0}
#logs{font:12px/1.5 Consolas,monospace;flex:1;overflow:auto;white-space:pre-wrap;color:var(--ink);background:var(--field);border:1px solid var(--line);border-radius:6px;padding:6px}
.meter{font-size:12px;color:var(--warn);white-space:nowrap;background:var(--btn);border:1px solid var(--line2);border-radius:6px;padding:5px 8px}
.badge{font-size:11px;padding:1px 6px;border-radius:10px;background:var(--badge);color:var(--mut)}
.badge.done{color:#34d399}.badge.blocked{color:var(--bad)}.badge.in_progress{color:var(--warn)}
#notice{position:fixed;inset:0;background:#0008;display:none;align-items:center;justify-content:center;z-index:12}
#notice .box{width:min(620px,92vw);background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:16px;box-shadow:0 18px 60px #0008}
#notice h3{margin:0 0 8px;color:var(--acc)}
#noticeBody{color:var(--ink);line-height:1.7}#noticeActions{display:flex;gap:8px;justify-content:flex-end;margin-top:14px;flex-wrap:wrap}
.whaleWidget{position:fixed;right:18px;bottom:42px;z-index:65;display:flex;align-items:flex-end;gap:8px}
.whaleBtn{width:52px;height:52px;border-radius:50%;font-size:26px;line-height:1;background:linear-gradient(145deg,#3a2a18,#160f09);border:1px solid var(--line2);box-shadow:0 6px 20px #0008;cursor:pointer;transition:transform .15s}
.whaleBtn:hover{transform:translateY(-2px) scale(1.05)}
.whaleBubble{width:250px;padding:10px 12px;border:1px solid var(--line2);border-radius:12px;background:rgba(16,26,34,.96);box-shadow:0 10px 30px #0009;display:none;cursor:pointer;backdrop-filter:blur(6px)}
.whaleBubble.on{display:block}
.whaleTitle{font-size:11px;color:var(--mut);margin-bottom:6px}
.whaleBody{font-size:12px;line-height:1.8;color:var(--ink)}
.whaleBody b{color:var(--acc)}
.whaleBody .warn{color:var(--warn)}
/* 2026 UI refresh */
body{background:radial-gradient(1200px 600px at 20% -10%,rgba(245,158,11,.055),transparent 60%),var(--bg)}
header{backdrop-filter:blur(10px);background:color-mix(in srgb,var(--head) 88%,transparent);box-shadow:0 1px 0 #0004}
header b{letter-spacing:.4px}
button{border-radius:8px;box-shadow:0 1px 0 #0003}
button:hover{box-shadow:0 0 0 3px color-mix(in srgb,var(--acc) 14%,transparent)}
button.primary{background:linear-gradient(135deg,var(--acc),color-mix(in srgb,var(--acc) 68%,#60a5fa));box-shadow:0 4px 16px color-mix(in srgb,var(--acc) 20%,transparent)}
.card{background:linear-gradient(180deg,color-mix(in srgb,var(--panel) 92%,#fff 2%),var(--panel));border:1px solid var(--line);border-radius:12px;padding:10px;margin-bottom:9px;box-shadow:0 1px 0 #0002}
.card b{letter-spacing:.2px}
input,textarea,select{border-radius:8px;transition:border-color .12s,box-shadow .12s}
input:focus,textarea:focus,select:focus{outline:none;border-color:var(--acc);box-shadow:0 0 0 3px color-mix(in srgb,var(--acc) 16%,transparent)}
.tab{border-radius:8px 8px 0 0}
.logsPanel{background:color-mix(in srgb,var(--panel) 70%,var(--bg))}
.modal{backdrop-filter:blur(6px);background:rgba(4,8,12,.62)}
.modalBox{background:linear-gradient(180deg,color-mix(in srgb,var(--panel) 94%,#fff 2%),var(--panel));border:1px solid var(--line2);border-radius:16px;box-shadow:0 30px 80px #000b;padding:22px}
.welcomeBox{width:min(920px,94vw)!important;max-height:90vh;overflow:auto}
.welcomeHero{display:flex;gap:16px;align-items:center;margin-bottom:16px}
.welcomeKicker{font-size:10px;letter-spacing:2.5px;color:var(--acc);margin-bottom:4px}
.welcomeHero h2{margin:0 0 6px;font-size:25px;letter-spacing:.5px}
.welcomeWhale{font-size:64px;filter:drop-shadow(0 8px 22px rgba(245,158,11,.18));flex:none}
.welcomeSteps{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin:14px 0}
.wStep{position:relative;border:1px solid var(--line2);border-radius:12px;padding:14px 12px;background:color-mix(in srgb,var(--field) 60%,var(--panel))}
.wStep b{display:block;font-size:14px;margin:4px 0 4px}
.wStep p{font-size:12px;color:var(--mut);min-height:54px;margin:0 0 9px}
.wNo{font:700 11px/1 Consolas,monospace;color:var(--acc);opacity:.85}
.welcomeGrid{display:grid;grid-template-columns:1fr 1fr;gap:8px 18px;margin-top:8px}
.welcomeGrid section{padding:8px 0;border-top:1px solid var(--line)}
.welcomeGrid h3{font-size:13px;margin:0 0 4px;color:var(--acc)}
.welcomeGrid p{font-size:12px;color:var(--mut);margin:0;line-height:1.7}
.welcomeFaq{margin-top:10px;padding:10px 12px;border:1px dashed var(--line2);border-radius:10px;font-size:12px;color:var(--mut)}
@media(max-width:780px){.welcomeSteps{grid-template-columns:1fr}.welcomeGrid{grid-template-columns:1fr}}
.guideBox{width:min(940px,95vw)!important;max-height:90vh;overflow:auto}
.guideHead{display:flex;align-items:flex-start;gap:12px;margin-bottom:14px}
.guideLayout{display:grid;grid-template-columns:150px minmax(0,1fr);gap:14px}
.guideNav{display:flex;flex-direction:column;gap:4px;border-right:1px solid var(--line);padding-right:10px}
.guideNav button{text-align:left;border-color:transparent;background:transparent;color:var(--mut);padding:8px 10px;font-size:12px}
.guideNav button.on{background:color-mix(in srgb,var(--acc) 12%,transparent);color:var(--acc);border-color:var(--line2)}
.guideSec{display:none}.guideSec.on{display:block}
.guideSec h3{margin:0 0 10px;font-size:16px}
.guideStep{border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin-bottom:8px;background:color-mix(in srgb,var(--field) 55%,var(--panel))}
.guideStep b{display:block;margin-bottom:3px;font-size:13px}
.guideStep p{font-size:12px;color:var(--mut);margin:0 0 8px;line-height:1.7}
.guideCode{white-space:pre-wrap;font:12px/1.7 Consolas,monospace;border:1px solid var(--line2);border-radius:8px;padding:10px;background:var(--field);color:var(--ink)}
.guideSec p{font-size:12px;line-height:1.8}
@media(max-width:720px){.guideLayout{grid-template-columns:1fr}.guideNav{flex-direction:row;flex-wrap:wrap;border-right:0;padding-right:0}}
#toast{position:fixed;right:18px;bottom:18px;z-index:20;display:flex;flex-direction:column;gap:8px}
#toast div{background:var(--panel);border:1px solid var(--line2);border-left:3px solid var(--acc);border-radius:8px;padding:9px 12px;max-width:420px;box-shadow:0 8px 24px #0006}
#modal{position:fixed;inset:0;background:#0008;display:none;align-items:center;justify-content:center;z-index:9}
#modal .box{width:min(760px,92vw);height:min(620px,86vh);background:var(--panel);border:1px solid var(--line);border-radius:10px;display:flex;flex-direction:column;padding:12px}
#modal .list{flex:1;overflow:auto;border:1px solid var(--line);border-radius:6px;margin:8px 0;padding:6px}
#modal .list div{padding:5px;cursor:pointer;border-radius:4px}#modal .list div:hover{background:var(--hover)}
.more{position:relative}
.more>summary{list-style:none;cursor:pointer;padding:6px 10px;border:1px solid var(--line2);border-radius:6px;color:var(--ink);white-space:nowrap}
.more>summary::-webkit-details-marker{display:none}
.moreMenu{position:absolute;right:0;top:38px;z-index:60;display:flex;flex-direction:column;gap:6px;min-width:150px;padding:8px;background:var(--panel);border:1px solid var(--line);border-radius:8px;box-shadow:0 10px 30px #0007}
.moreMenu button{text-align:left}
@media(max-width:900px){.main{grid-template-columns:1fr;grid-template-rows:auto minmax(300px,1fr) 220px;height:auto}.side,.center,.logsPanel{grid-column:1;grid-row:auto}.logsPanel{height:220px}}
/* v1.9：编辑器 / 变更流 / 素材 三页签 + 底部状态栏 */
.tabs{display:flex;gap:6px;align-items:center}
.tab{padding:5px 11px;font-size:12px;border-radius:6px 6px 0 0;background:transparent;border-color:transparent;color:var(--mut)}
.tab.on{background:var(--panel);border-color:var(--line);color:var(--acc)}
.pane{display:none;flex:1;min-height:0;flex-direction:column;gap:8px}
.pane.on{display:flex}
#changesWrap{overflow:auto;border:1px solid var(--line);border-radius:8px;background:var(--field);flex:1;min-height:0}
table.chg{width:100%;border-collapse:collapse;font:12px/1.6 Consolas,monospace}
table.chg th{position:sticky;top:0;background:var(--panel);text-align:left;padding:6px 8px;color:var(--mut);border-bottom:1px solid var(--line)}
table.chg td{padding:4px 8px;border-bottom:1px solid var(--line);white-space:nowrap}
table.chg tr:hover{background:var(--hover)}
.k-WRITE{color:var(--acc)}.k-READ{color:var(--mut)}.k-VERIFY{color:var(--warn)}.k-CLEAN{color:var(--bad)}.k-FINISH{color:#60a5fa}
#assets{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px;overflow:auto;flex:1;min-height:0}
.asset{border:1px solid var(--line);border-radius:8px;padding:6px;background:var(--panel);font-size:11px;word-break:break-all}
.asset img{width:100%;height:96px;object-fit:contain;background:var(--field);border-radius:4px}
.asset .sz{color:var(--mut)}
#rounds{font:12px/1.7 Consolas,monospace;overflow:auto;flex:1;color:var(--ink);padding:2px 4px}
#rounds div{padding:2px 0;border-bottom:1px dashed var(--line)}
.statusbar{position:static;flex:none;height:30px;display:flex;gap:16px;align-items:center;padding:0 14px;font-size:12px;color:var(--mut);background:var(--head);border-top:1px solid var(--line)}
.statusbar b{color:var(--ink);font-weight:600}
.statusbar .sp{flex:1}
.chip{font-size:12px;color:var(--mut);background:var(--btn);border:1px solid var(--line2);border-radius:10px;padding:2px 8px;max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

/* 工作台首页（元宝生成 + 本地接入） */
#paneHome{padding:0;overflow:auto}
.fh-workbench{--fh-bg:#071413;--fh-surface:#0d201e;--fh-surface-2:#12302c;--fh-line:rgba(245,158,11,.16);--fh-line-strong:rgba(245,158,11,.34);--fh-text:#e6f5f1;--fh-muted:#8fb5ad;--fh-teal:#f59e0b;--fh-teal-soft:#f59e0b;--fh-lime:#fb923c;--fh-radius:18px;box-sizing:border-box;width:100%;padding:24px;background:radial-gradient(1100px 520px at 82% -8%,rgba(245,158,11,.16),transparent 60%),radial-gradient(760px 460px at 4% 100%,rgba(251,146,60,.07),transparent 62%),var(--fh-bg);color:var(--fh-text);font:14px/1.6 -apple-system,"Microsoft YaHei",sans-serif;min-height:100%}
.fh-workbench *{box-sizing:border-box}
.fh-hero{position:relative;display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,.95fr);gap:28px;align-items:center;min-height:300px;padding:22px;border:1px solid var(--fh-line);border-radius:24px;background:linear-gradient(135deg,rgba(18,48,44,.9),rgba(7,20,19,.72));overflow:hidden}
.fh-hero__visual{width:100%;aspect-ratio:16/9;border-radius:16px;background:url('/api/hero') center/cover no-repeat;border:1px solid var(--fh-line);box-shadow:0 18px 44px rgba(0,0,0,.45)}
.fh-hero__eyebrow{margin:0 0 10px;font-size:11px;letter-spacing:.18em;color:var(--fh-teal-soft)}
.fh-hero__title{margin:0;font-size:clamp(26px,3vw,40px);line-height:1.16;font-weight:750;letter-spacing:-.02em}
.fh-hero__subtitle{margin:14px 0 20px;max-width:36ch;color:var(--fh-muted);font-size:14px}
.fh-hero__actions{display:flex;flex-wrap:wrap;gap:10px}
.fh-btn{display:inline-flex;align-items:center;justify-content:center;min-height:42px;padding:0 18px;border-radius:999px;font-size:13px;font-weight:650;border:1px solid transparent;cursor:pointer}
.fh-btn--primary{color:#04201c;background:linear-gradient(135deg,var(--fh-teal-soft),var(--fh-teal));box-shadow:0 10px 24px rgba(245,158,11,.24)}
.fh-btn--ghost{color:var(--fh-text);border-color:var(--fh-line-strong);background:rgba(255,255,255,.025)}
.fh-btn--ghost:hover{background:rgba(245,158,11,.1);border-color:var(--fh-teal-soft)}
.fh-stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-top:16px}
.fh-stat{display:flex;flex-direction:column;gap:3px;padding:15px;border:1px solid var(--fh-line);border-radius:16px;background:linear-gradient(160deg,var(--fh-surface-2),var(--fh-surface))}
.fh-stat__label{font-size:12px;color:var(--fh-muted)}
.fh-stat__value{font-size:23px;line-height:1.25;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.fh-stat__trend{font-size:11px;color:var(--fh-teal-soft)}
.fh-grid{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,.85fr);gap:12px;margin-top:16px}
.fh-panel{padding:16px;border:1px solid var(--fh-line);border-radius:16px;background:linear-gradient(180deg,rgba(18,48,44,.66),rgba(13,32,30,.86))}
.fh-panel__header{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px}
.fh-panel__title{margin:0;font-size:14px;font-weight:650}
.fh-panel__link{font-size:12px;color:var(--fh-teal-soft);background:none;border:0;cursor:pointer}
.fh-task-list{display:flex;flex-direction:column}
.fh-task{display:flex;gap:10px;padding:10px 0;border-top:1px solid rgba(245,158,11,.1);cursor:pointer}
.fh-task:first-child{border-top:0;padding-top:2px}
.fh-task__dot{flex:0 0 auto;width:8px;height:8px;margin-top:7px;border-radius:50%;background:var(--fh-muted)}
.fh-task__dot--done{background:var(--fh-lime);box-shadow:0 0 0 4px rgba(251,146,60,.1)}
.fh-task__dot--blocked{background:#f59e0b;box-shadow:0 0 0 4px rgba(245,158,11,.1)}
.fh-task__dot--running{background:var(--fh-teal);box-shadow:0 0 0 4px rgba(245,158,11,.12)}
.fh-task__body{display:flex;flex-direction:column;gap:2px;min-width:0}
.fh-task__title{font-size:13px;font-weight:550;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.fh-task__time{font-size:11px;color:var(--fh-muted)}
.fh-empty{margin:0;padding:12px 0;font-size:12px;color:var(--fh-muted)}
.fh-template-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}
.fh-template{display:flex;flex-direction:column;gap:3px;padding:12px;border:1px solid var(--fh-line);border-radius:12px;background:rgba(255,255,255,.02);text-align:left;cursor:pointer}
.fh-template:hover{transform:translateY(-2px);border-color:var(--fh-teal-soft);background:rgba(245,158,11,.09)}
.fh-template__name{font-size:13px;font-weight:650;color:var(--fh-text)}
.fh-template__desc{font-size:11px;color:var(--fh-muted)}
.fh-tips{margin-top:12px}
.fh-tips__grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:9px}
.fh-tip{padding:11px;border:1px solid var(--fh-line);border-radius:12px;background:rgba(7,20,19,.45)}
.fh-tip__key{display:inline-block;margin-bottom:4px;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:650;color:var(--fh-teal-soft);background:rgba(245,158,11,.12)}
.fh-tip__text{margin:0;font-size:12px;color:var(--fh-muted)}
@media(max-width:1080px){.fh-hero{grid-template-columns:1fr}.fh-stats{grid-template-columns:repeat(2,1fr)}.fh-grid{grid-template-columns:1fr}.fh-tips__grid{grid-template-columns:repeat(2,1fr)}}
@media(max-width:640px){.fh-workbench{padding:12px}.fh-stats,.fh-template-grid,.fh-tips__grid{grid-template-columns:1fr}.fh-btn{flex:1}.fh-hero{padding:14px}}

/* 侧栏重做：铁匠铺工具架，而不是一排卡片 */
.main{--sideW:276px}
.side{padding:12px 12px 18px;background:linear-gradient(180deg,color-mix(in srgb,var(--panel) 72%,var(--bg)),var(--bg))}
.sideTop{gap:10px;margin:0 0 10px;padding-bottom:10px;border-bottom:1px solid var(--line)}
.sideBrand{font-size:17px;letter-spacing:.5px;display:flex;align-items:center;gap:6px}
.sideBrand::before{content:"⚒";font-size:16px;color:var(--acc);filter:drop-shadow(0 0 8px color-mix(in srgb,var(--acc) 35%,transparent))}
.sideNew{flex:1;justify-content:center;font-size:12px;border-radius:999px;box-shadow:0 6px 16px color-mix(in srgb,var(--acc) 14%,transparent)}
.sideNav{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:4px;border:0;border-radius:0;padding:0;background:transparent;margin-bottom:12px}
.sideNav button{flex:none;border:1px solid var(--line);background:var(--field);padding:7px 3px;font-size:11px;border-radius:7px;color:var(--mut);white-space:nowrap}
.sideNav button:hover{background:var(--hover);color:var(--ink);box-shadow:none}
.side .card{background:transparent;border:0;border-top:1px solid var(--line);border-radius:0;box-shadow:none;margin:0;padding:11px 2px}
.side .card:first-of-type{border-top:0;padding-top:2px}
.side .card>b,.side .fold>summary{font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:var(--mut);font-weight:650}
.side .fold>summary:before{content:"＋ ";color:var(--acc);font-weight:400}
.side .fold[open]>summary:before{content:"－ "}
.side .row{gap:5px;margin:6px 0}
.side input,.side textarea,.side select{background:color-mix(in srgb,var(--field) 82%,var(--panel));border-color:color-mix(in srgb,var(--line2) 55%,transparent);font-size:12px}
.side textarea{min-height:84px}
.side button{font-size:11px;padding:5px 8px}
.side .mut{font-size:11px}
.side #proj{font-size:11px;color:var(--mut);word-break:break-all;line-height:1.5}
.side #samples{font-size:12px}
details.group{border:0;border-left:1px solid var(--line);border-radius:0;margin:2px 0 2px 4px;padding:0 0 0 7px}
details.group>summary{font-size:11px;padding:5px 0;color:var(--mut)}
.task{position:relative;padding:7px 7px 7px 12px;border:0;border-radius:8px;transition:background .12s}
.task::before{content:"";position:absolute;left:3px;top:11px;bottom:11px;width:2px;border-radius:2px;background:var(--line2)}
.task:hover{background:var(--hover)}
.task:hover::before{background:var(--acc)}
.task .st{font-size:10px}
.task .acts{opacity:0;transition:opacity .12s;gap:3px}
.task:hover .acts,.task:focus-within .acts{opacity:1}
.task .acts button{padding:2px 6px;font-size:10px;border-radius:999px}
.side .card .badge{font-size:10px;padding:1px 5px}
.side .filetree{max-height:220px;overflow:auto}
.side .filetree div{font-size:12px;padding:4px 6px}
.side .card>details>summary{margin-bottom:2px}
.side .card .row>span.mut[style*="width:96px"]{width:82px!important;font-size:10px}
.side .card .row>input[style*="flex:1"]{font-size:11px}
.side .card .row>button{white-space:nowrap}

.main.logsCollapsed{grid-template-rows:minmax(0,1fr) 4px 58px}
.logsPanel.collapsed #logs,.logsPanel.collapsed #rounds{display:none}

/* 主视觉渐变融入背景 + 工业感统计条 + 主题变体 */
.fh-hero{display:block;min-height:372px;padding:38px 34px;border-radius:10px;border:1px solid color-mix(in srgb,var(--fh-line-strong) 70%,transparent);background:url('/api/hero') left center/cover no-repeat;isolation:isolate}
.fh-hero::after{content:"";position:absolute;inset:0;z-index:0;background:linear-gradient(90deg,rgba(7,20,19,.08) 0%,rgba(7,20,19,.28) 36%,rgba(7,20,19,.9) 64%,var(--fh-bg) 100%),linear-gradient(0deg,rgba(7,20,19,.65),transparent 38%)}
.fh-hero__content{position:relative;z-index:1;margin-left:auto;max-width:560px;padding:12px 0}
.fh-hero__visual{display:none}
.fh-stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:0;margin-top:20px;border-top:1px solid var(--fh-line);border-bottom:1px solid var(--fh-line)}
.fh-stat{padding:14px 18px;border:0;border-right:1px solid var(--fh-line);border-radius:0;background:transparent}
.fh-stat:last-child{border-right:0}
.fh-stat__value{font-size:21px;font-weight:650;letter-spacing:-.01em}
.fh-panel{border-radius:10px;background:color-mix(in srgb,var(--fh-surface) 72%,transparent)}
.fh-template{border-radius:6px;background:transparent;border-color:var(--fh-line)}
.fh-tip{border-radius:6px;background:transparent}
body[data-theme="steel"] .fh-workbench{--fh-bg:#081014;--fh-surface:#0d1a1f;--fh-surface-2:#12262d;--fh-line:rgba(34,211,238,.15);--fh-line-strong:rgba(34,211,238,.32);--fh-text:#e4edf0;--fh-muted:#8ca3ad;--fh-teal:#22d3ee;--fh-teal-soft:#67e8f9;--fh-lime:#38bdf8}
body[data-theme="steel"] .fh-hero::after{background:linear-gradient(90deg,rgba(8,16,20,.05),rgba(8,16,20,.3) 36%,rgba(8,16,20,.92) 64%,var(--fh-bg)),linear-gradient(0deg,rgba(8,16,20,.65),transparent 38%)}
body[data-theme="paper"] .fh-workbench{--fh-bg:#f2eee6;--fh-surface:#fbf8f1;--fh-surface-2:#f7f2e9;--fh-line:rgba(90,75,55,.15);--fh-line-strong:rgba(90,75,55,.3);--fh-text:#24211c;--fh-muted:#6f675c;--fh-teal:#b45309;--fh-teal-soft:#92400e;--fh-lime:#c2410c;background:#f2eee6;color:#24211c}
body[data-theme="paper"] .fh-hero::after{background:linear-gradient(90deg,rgba(242,238,230,.05),rgba(242,238,230,.25) 36%,rgba(242,238,230,.93) 64%,var(--fh-bg)),linear-gradient(0deg,rgba(242,238,230,.55),transparent 38%)}
body[data-theme="paper"] .fh-panel,body[data-theme="paper"] .fh-stat,body[data-theme="paper"] .fh-template,body[data-theme="paper"] .fh-tip{background:rgba(255,253,248,.82)}
body[data-theme="paper"] .fh-btn--primary{color:#fff8ec}
@media(max-width:1080px){.fh-hero{min-height:320px;padding:26px}.fh-hero::after{background:linear-gradient(0deg,rgba(7,20,19,.95),rgba(7,20,19,.35) 70%),linear-gradient(90deg,rgba(7,20,19,.1),transparent)}.fh-hero__content{max-width:none;margin-top:120px}}

body[data-theme="dark"] .fh-workbench{--fh-bg:#101319;--fh-surface:#181c22;--fh-surface-2:#20252d;--fh-line:rgba(96,165,250,.14);--fh-line-strong:rgba(96,165,250,.3);--fh-text:#e5e7eb;--fh-muted:#9ca3af;--fh-teal:#60a5fa;--fh-teal-soft:#93c5fd;--fh-lime:#34d399}
body[data-theme="dark"] .fh-hero::after{background:linear-gradient(90deg,rgba(16,19,25,.05),rgba(16,19,25,.3) 36%,rgba(16,19,25,.92) 64%,var(--fh-bg)),linear-gradient(0deg,rgba(16,19,25,.65),transparent 38%)}
body[data-theme="light"] .fh-workbench{--fh-bg:#f6f7f9;--fh-surface:#ffffff;--fh-surface-2:#f3f5f8;--fh-line:rgba(37,99,235,.12);--fh-line-strong:rgba(37,99,235,.26);--fh-text:#111827;--fh-muted:#667085;--fh-teal:#2563eb;--fh-teal-soft:#1d4ed8;--fh-lime:#059669;background:#f6f7f9;color:#111827}
body[data-theme="light"] .fh-hero::after{background:linear-gradient(90deg,rgba(246,247,249,.03),rgba(246,247,249,.22) 36%,rgba(246,247,249,.94) 64%,var(--fh-bg)),linear-gradient(0deg,rgba(246,247,249,.6),transparent 38%)}
body[data-theme="light"] .fh-panel,body[data-theme="light"] .fh-stat,body[data-theme="light"] .fh-template,body[data-theme="light"] .fh-tip{background:rgba(255,255,255,.9)}
body[data-theme="light"] .fh-btn--primary{color:#fff}
.themeGallery{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px;margin:2px 0 6px}
.themeGallery button{display:flex;align-items:center;gap:5px;padding:5px 6px;font-size:10px;border-radius:6px;border:1px solid var(--line);background:var(--field);color:var(--mut)}
.themeGallery button.on{border-color:var(--acc);color:var(--ink);box-shadow:0 0 0 2px color-mix(in srgb,var(--acc) 12%,transparent)}
.themeGallery i{width:12px;height:12px;border-radius:3px;border:1px solid var(--line2);flex:none}

.fh-hero{--mx:0px;--my:0px;background-position:calc(50% + var(--mx,0px)) calc(50% + var(--my,0px));transition:background-position .35s ease}
.fh-sparks{position:absolute;inset:0;width:100%;height:100%;z-index:1;pointer-events:none;opacity:.8;mix-blend-mode:screen}
.fh-hero__content{z-index:2}
.fh-live{margin-top:14px;border:1px solid var(--fh-line);border-radius:8px;padding:10px 12px;background:color-mix(in srgb,var(--fh-surface) 72%,transparent);overflow:hidden}
.fh-live-head{display:flex;align-items:center;gap:8px;font-size:12px}
.fh-live-head b{font-size:12px;color:var(--fh-text)}
.fh-live-dot{width:7px;height:7px;border-radius:50%;background:var(--fh-muted);flex:none}
.fh-live.running .fh-live-dot{background:var(--fh-teal);box-shadow:0 0 0 4px color-mix(in srgb,var(--fh-teal) 14%,transparent);animation:fhPulse 1.4s infinite}
@keyframes fhPulse{50%{opacity:.45;transform:scale(.8)}}
.fh-live-bar{height:2px;background:color-mix(in srgb,var(--fh-line) 70%,transparent);margin:8px 0;overflow:hidden;border-radius:2px}
.fh-live-bar i{display:block;height:100%;width:0;background:linear-gradient(90deg,var(--fh-teal),var(--fh-teal-soft));transition:width .5s}
.fh-live.running .fh-live-bar i{width:38%;animation:fhBar 1.8s ease-in-out infinite}
@keyframes fhBar{0%{transform:translateX(-110%)}100%{transform:translateX(280%)}}
.fh-live-steps{display:flex;gap:6px;flex-wrap:wrap;font-size:11px;color:var(--fh-muted);min-height:18px}
.fh-live-step{display:inline-flex;align-items:center;gap:4px;padding:2px 7px;border:1px solid var(--fh-line);border-radius:999px;background:color-mix(in srgb,var(--fh-field) 55%,transparent);white-space:nowrap;max-width:100%;overflow:hidden;text-overflow:ellipsis}
.fh-live-step em{font-style:normal;color:var(--fh-teal-soft);font-family:Consolas,monospace}
.fh-hero__subtitle{transition:opacity .25s}
.fh-hero__subtitle.fade{opacity:.25}

/* 主流 AI 聊天布局 */
#paneChat{padding:0;background:var(--bg)}
.chatApp{flex:1;min-height:0;display:flex;width:100%;overflow:hidden}
.convSide{width:250px;flex:none;display:flex;flex-direction:column;gap:8px;padding:12px;border-right:1px solid var(--line);background:color-mix(in srgb,var(--panel) 55%,var(--bg))}
.newConv{width:100%;justify-content:flex-start;padding:9px 12px;border-radius:10px;border-color:var(--line2);font-size:13px}
.convSide input{width:100%;font-size:12px;padding:8px 10px;border-radius:9px}
.convList{flex:1;overflow:auto;display:flex;flex-direction:column;gap:2px}
.convItem{padding:8px 9px;border-radius:8px;cursor:pointer;font-size:12px;color:var(--mut);display:flex;gap:7px;align-items:center}
.convItem:hover,.convItem.on{background:var(--hover);color:var(--ink)}
.convItem .dot{width:6px;height:6px;border-radius:50%;background:var(--mut);flex:none}
.convGroup{margin:0}
.convSummary{list-style:none;padding:7px 8px;border-radius:8px;cursor:pointer;font-size:12px;color:var(--mut);display:flex;gap:7px;align-items:center}
.convSummary::-webkit-details-marker{display:none}
.convSummary:before{content:"▸";color:var(--mut);font-size:10px;width:8px}
.convGroup[open] .convSummary:before{content:"▾"}
.convSummary:hover,.convSummary.on{background:var(--hover);color:var(--ink)}
.convSummary span:last-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.convItem.convChild{padding-left:25px}
.convItem .dot.done{background:var(--good)}.convItem .dot.blocked{background:var(--bad)}.convItem .dot.in_progress{background:var(--warn)}
.convItem span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.convSideFoot{font-size:10px;color:var(--mut);padding:6px 2px}
.chatMain{flex:1;min-width:0;display:flex;flex-direction:column;max-width:1200px;margin:0 auto;width:100%}
.center>.row:first-child{flex-wrap:nowrap;overflow:hidden;gap:6px}
.center>.row:first-child .tabs{flex:1;min-width:0;overflow-x:auto;scrollbar-width:none}
.center>.row:first-child .tabs::-webkit-scrollbar{display:none}
.center>.row:first-child .tab{flex:none;white-space:nowrap}
.center>.row:first-child>button{flex:none;white-space:nowrap}
#pathLabel{max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
@media(max-width:1250px){#pathLabel{display:none}}
@media(max-width:1100px){.convSide{display:none}.chatMain{max-width:100%}}
.chatTop{padding:12px 20px 9px;border-bottom:1px solid var(--line);align-items:center;gap:8px}
.chatTop>div:first-child{min-width:0;flex:1}
.chatTop .chatTitle{font-size:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.chatTop button{padding:5px 9px;white-space:nowrap;flex:none;font-size:11px}
.chatScroll{flex:1;min-height:0;overflow:auto;padding:18px 20px 0}
.chatFeed{display:flex;flex-direction:column;gap:16px;max-width:820px;margin:0 auto;padding:0}
.msgRow{display:flex;gap:10px;align-items:flex-start;max-width:100%}
.msgRow.user{flex-direction:row-reverse}
.msgAvatar{width:28px;height:28px;border-radius:50%;flex:none;display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:700;background:color-mix(in srgb,var(--acc) 18%,var(--panel));color:var(--acc);border:1px solid var(--line2)}
.msgRow.user .msgAvatar{background:var(--btn);color:var(--ink)}
.msgBubble{max-width:78%;font-size:13px;line-height:1.75;color:var(--ink);padding:10px 14px;border-radius:14px;background:var(--panel);border:1px solid var(--line);white-space:normal;overflow-wrap:anywhere}
.msgRow.user .msgBubble{background:color-mix(in srgb,var(--acc) 14%,var(--panel));border-color:color-mix(in srgb,var(--acc) 30%,var(--line))}
.mdH{font-weight:700;margin:5px 0 1px;color:var(--ink)}
.mdLi{margin:0;padding-left:12px;text-indent:-10px;line-height:1.7;color:var(--ink)}
.msgBubble .cmd{display:block;white-space:pre-wrap;background:var(--field);border:1px solid var(--line);border-radius:7px;padding:7px 9px;margin:5px 0;font:12px/1.6 Consolas,monospace}
.msgTools{display:flex;gap:8px;margin-top:6px;font-size:10px;color:var(--mut)}
.msgTools button{padding:1px 6px;font-size:10px;border-radius:5px;color:var(--mut)}
.chatWelcome{max-width:760px;margin:4vh auto 0;text-align:center;padding:10px 0}
.cwMark{width:52px;height:52px;border-radius:16px;margin:0 auto 12px;display:flex;align-items:center;justify-content:center;font-size:25px;background:color-mix(in srgb,var(--acc) 12%,var(--panel));border:1px solid var(--line2);color:var(--acc)}
.chatWelcome h2{font-size:22px;margin:0 0 6px;letter-spacing:.3px}
.chatWelcome p{color:var(--mut);font-size:12px;margin:0 0 16px}
.cwCards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;max-width:560px;margin:0 auto}
.cwCards button{text-align:left;font-size:12px;padding:10px 12px;border-radius:10px;background:var(--panel);border-color:var(--line);color:var(--ink)}
.cwCards button:hover{border-color:var(--acc)}
.chatQuick{max-width:none;width:100%;box-sizing:border-box;margin:0;padding:4px 8px 6px;border-top:1px solid transparent}
.fullComposer{max-width:none;width:100%;box-sizing:border-box;margin:0;padding:4px 8px 14px;display:block;border:0}
.composerBox{width:100%;box-sizing:border-box;display:flex;align-items:stretch;gap:8px;border:1px solid var(--line2);border-radius:22px;background:var(--field);padding:14px 13px 12px 18px;min-height:118px;box-shadow:0 8px 26px #0003}
.composerBox textarea{flex:1;border:0;background:transparent;box-shadow:none;min-height:76px;max-height:240px;padding:2px 2px;resize:none;overflow-y:auto;scrollbar-width:none;font:15px/1.75 inherit}
.composerBox textarea::-webkit-scrollbar{width:0;height:0;display:none}
.fullComposer textarea{min-height:0}
.composerBox textarea:focus{box-shadow:none;border:0}
.taskBtn{width:42px;height:42px;align-self:flex-end;border-radius:50%;padding:0;font-size:14px;background:transparent;color:var(--acc);border:1px solid var(--line2);flex:none}
.taskBtn:hover{background:var(--hover)}
.chatWorking{display:none;max-width:820px;margin:0 auto;padding:5px 20px;align-items:center;gap:8px;font-size:12px;color:var(--acc)}
.chatWorking.on{display:flex}
.spinner{width:12px;height:12px;border:2px solid color-mix(in srgb,var(--acc) 30%,transparent);border-top-color:var(--acc);border-radius:50%;animation:fhspin .8s linear infinite}
@keyframes fhspin{to{transform:rotate(360deg)}}
.dragShield{position:fixed;inset:0;z-index:99999;background:transparent}
.dragGhost{position:fixed;z-index:100000;background:var(--acc);box-shadow:0 0 12px color-mix(in srgb,var(--acc) 60%,transparent);pointer-events:none}
body.dragging{user-select:none;cursor:row-resize}
.sendBtn{width:42px;height:42px;align-self:flex-end;border-radius:50%;padding:0;font-size:17px;background:var(--acc);color:#08110f;border:0;flex:none}
.sendBtn:hover{filter:brightness(1.08)}
.composerHint{text-align:center;font-size:10px;color:var(--mut);margin-top:6px}
@media(max-width:820px){.convSide{display:none}.chatMain{max-width:100%}}

/* 浅色/宣纸主题：Hero 白雾遮罩 + 浅色挂件，避免深图黑字/深色小部件 */
body[data-theme="light"] .fh-hero,
body[data-theme="paper"] .fh-hero{
  background-image:linear-gradient(90deg,rgba(246,247,249,.42) 0%,rgba(246,247,249,.62) 34%,rgba(246,247,249,.90) 58%,var(--fh-bg) 78%),url('/api/hero?theme=light');
  background-position:center,left center;
  background-size:cover,cover;
  background-repeat:no-repeat;
}
body[data-theme="paper"] .fh-hero{
  background-image:linear-gradient(90deg,rgba(242,238,230,.42) 0%,rgba(242,238,230,.64) 34%,rgba(242,238,230,.92) 58%,var(--fh-bg) 78%),url('/api/hero?theme=paper');
}
body[data-theme="light"] .fh-hero::after,
body[data-theme="paper"] .fh-hero::after{background:linear-gradient(90deg,rgba(246,247,249,.08),rgba(246,247,249,.55) 44%,rgba(246,247,249,.96) 66%,var(--fh-bg))}
body[data-theme="light"] .fh-btn--primary,
body[data-theme="paper"] .fh-btn--primary{color:#fff}
body[data-theme="light"] .fh-stat,
body[data-theme="light"] .fh-panel,
body[data-theme="light"] .fh-live{background:rgba(255,255,255,.86)}
body[data-theme="paper"] .fh-live{background:rgba(255,253,248,.88)}
body[data-theme="light"] .whaleBtn,
body[data-theme="paper"] .whaleBtn{background:linear-gradient(145deg,#ffffff,#e8edf5);border-color:#cbd5e1;color:#1f2937;box-shadow:0 6px 20px #64748b33}
body[data-theme="light"] .whaleBubble,
body[data-theme="paper"] .whaleBubble{background:rgba(255,255,255,.97);box-shadow:0 10px 30px #64748b44}
body[data-theme="light"] .fh-hero__title,
body[data-theme="paper"] .fh-hero__title{color:var(--fh-text);text-shadow:0 1px 0 #ffffffaa}
body[data-theme="light"] .fh-hero__subtitle,
body[data-theme="paper"] .fh-hero__subtitle{color:var(--fh-muted)}
.sleepVeil{position:fixed;inset:0;background:rgba(0,0,0,.92);z-index:9999;display:none;align-items:center;justify-content:center;color:#8fe3c8;flex-direction:column;gap:18px}.sleepVeil.on{display:flex}.sleepDot{width:18px;height:18px;border-radius:50%;background:#54d6a4;box-shadow:0 0 18px #54d6a4;animation:breathe 2s ease-in-out infinite}@keyframes breathe{0%,100%{opacity:.25;transform:scale(.8)}50%{opacity:1;transform:scale(1.2)}}.sleepVeil .box{text-align:center;font-size:13px;line-height:1.8}
</style>
<header><img src="/api/icon" alt="" width="26" height="26" style="border-radius:6px"><b>锻匠</b><span class="mut" style="font-size:12px">Forgehand</span><span id="projChip" class="chip">未打开项目</span><button id="updateDot" class="chip" style="display:none" onclick="openUpdate()">有新版本</button><button class="chip" onclick="startAuto()">挂机</button>
 <input id="project" style="flex:1;min-width:150px" placeholder="项目路径">
 <button onclick="pickProject()">选目录</button><button class="primary" onclick="setProject()">打开</button>
 <span class="sp"></span>
 <button data-i18n="pause" onclick="control('pause')">暂停</button><button data-i18n="continue" onclick="control('continue')">继续</button><button data-i18n="stop" onclick="forceStop()">停止</button>
 <details class="more"><summary data-i18n="more">更多</summary><div class="moreMenu">
  <button onclick="runAll()">连续跑</button><button onclick="openAppWindow()">新窗口</button>
  <button onclick="toggleSide()">侧栏</button><button onclick="toggleLogs()">日志</button>
  <button onclick="toggleFocus()">全屏</button><button onclick="openGuide()">使用指南</button>
  <button onclick="refreshAll()">刷新</button>
  <button onclick="shellMenu('register')">注册右键菜单</button><button onclick="shellMenu('unregister')">移除右键菜单</button>
 </div></details>
</header>
<div class="main">
 <aside class="side">
  <div class="sideTop"><div><div class="sideBrand">锻匠</div><div class="mut" style="font-size:11px">本地工坊</div></div>
   <button class="primary sideNew" onclick="focusNewTask()">＋ 新建任务</button></div>
  <div class="sideNav">
   <button onclick="jumpSide('cardTasks')">任务</button><button onclick="jumpSide('cardFiles')">文件</button>
   <button onclick="jumpSide('cardSamples')">样例</button><button onclick="jumpSide('cardModel')">设置</button><button onclick="analyzeProject()">体检</button><button onclick="openGuide()">指南</button><button onclick="openPlugins()">插件</button>
  </div>
  <div class="card"><div class="mut">当前项目</div><div id="proj" style="word-break:break-all"></div></div>
  <div class="card" id="cardSamples"><details class="fold"><summary>样例作品</summary>
   <div class="row"><span class="mut">官方样例，装完就能玩</span><span class="sp"></span><button onclick="loadSamples()">刷新</button></div>
   <div id="samples" class="mut">加载中…</div>
  </details></div>
  <div class="card" id="cardTasks"><div class="row"><b>任务</b><span class="sp"></span><span id="runState" class="badge">idle</span></div>
    <div class="row"><input id="newTitle" placeholder="标题（给用户看，例如：贪吃蛇小游戏）" style="flex:1"></div>
    <div class="row"><textarea id="newInstruction" rows="4" placeholder="任务指令（给 AI 看：要做什么、验收标准）" style="width:100%;min-height:80px;resize:vertical"></textarea></div>
    <div class="row"><span class="sp"></span><button class="primary" onclick="newTask()">新建任务</button></div>
    <div class="row"><span class="mut">类型</span><select id="newProfile" style="flex:1">
     <option value="auto">自动判断</option><option value="code">代码</option>
     <option value="writing">写作</option><option value="research">研究</option>
    </select></div>
    <div id="tasks"></div>
  </div>
  <div class="card"><div class="row"><b>停止原因 / 下一步</b><span class="sp"></span><span id="detailTask" class="mut"></span></div>
   <div id="detail" class="mut">点一个任务查看它为什么停、该怎么继续。</div></div>
  <div class="card" id="cardFiles"><div class="row"><b>项目树</b><span class="sp"></span><button onclick="upDir()">上一级</button><button onclick="loadFiles()">刷新</button></div>
   <div class="row"><input id="dirPath" placeholder="当前子目录" style="flex:1"><button onclick="pickSubdir()">选择…</button><button onclick="enterTypedDir()">进入</button></div>
   <div id="tree" class="filetree"></div></div>
  <div class="card"><div class="mut">花费 / 缓存</div><div id="cost">—</div></div>
  <div class="card"><details class="fold"><summary>资源库（插件）</summary>
   <div class="row"><span class="mut">只读插件：补全 / 模板 / 素材</span><span class="sp"></span><button onclick="showPluginGuide()">插件说明</button><button onclick="addResource()">接入目录</button></div>
   <div id="resources" class="mut">未接入。目录 + index.json，不执行代码。</div>
  </details></div>
  <div class="card"><details class="fold"><summary>运行上限</summary>
   <div class="row"><span class="mut">工具步数 / token / 费用</span><span class="sp"></span><button onclick="toggleLimitsHelp()">这是什么？</button></div>
   <div id="limitsHelp" class="mut" style="font-size:12px">
    <div><b>token</b> 是模型的计费/长度单位：1 个汉字约 1 token，1 个英文单词约 1~2 token；读进来的文件、对话历史和模型写出的内容都算。</div>
    <div style="margin-top:6px"><b>工具调用（步）</b>：读文件 / 写文件 / 跑测试 / 搜索，各算 1 次；一轮里超过步数会以 step_limit 停下、等下一轮，不是失败。</div>
   </div>
   <div class="row"><span class="mut" style="width:96px">单轮工具步数</span><input id="limSteps" type="number" min="1" max="200" style="flex:1"></div>
   <div class="row"><span class="mut" style="width:96px">单任务 token</span><input id="limTask" type="number" min="1000" max="20000000" style="flex:1"></div>
   <div class="row"><span class="mut" style="width:96px">单次输出 token</span><input id="limCall" type="number" min="256" max="128000" style="flex:1"></div>
   <div class="row"><span class="mut" style="width:96px">任务轮次</span><input id="limRounds" type="number" min="1" max="200" style="flex:1"></div>
   <div class="row"><span class="mut" style="width:96px">会话 token</span><input id="limSess" type="number" min="0" max="100000000" style="flex:1"></div>
   <div class="row"><span class="mut" style="width:96px">费用上限 ¥</span><input id="limCost" type="number" step="0.1" min="0" max="100000" style="flex:1"></div>
   <div class="row"><span class="mut" style="width:96px">按次工具</span><input id="limBilled" type="number" min="0" max="100000" style="flex:1"></div>
   <div class="row"><span class="mut">预设</span><button onclick="presetLimits('safe')">省着用</button><button onclick="presetLimits('std')">标准</button><button onclick="presetLimits('wide')">放开</button><span class="sp"></span><button class="primary" onclick="saveLimits()">保存上限</button></div>
   <div class="mut" style="font-size:11px">保存后对新开的轮次生效；正在跑的那一轮仍用旧值。</div>
  </details></div>
  <div class="card" id="cardModel"><details class="fold"><summary><span data-i18n="model">对话模型</span> <span id="modelState" class="badge">—</span></summary>
<div class="row"><span class="mut" data-i18n="provider">服务商</span><select id="modelPreset" style="flex:1" onchange="applyModelPreset()">
 <option value="deepseek">DeepSeek（默认）</option><option value="openai">OpenAI</option>
 <option value="zhipu">智谱 GLM</option><option value="dashscope">通义千问</option>
 <option value="moonshot">Kimi / Moonshot</option><option value="custom">自定义</option>
</select></div>
<div class="row"><span class="mut" data-i18n="base.url">接口地址</span><input id="modelBase" style="flex:1" placeholder="https://api.deepseek.com"></div>
<div class="row"><span class="mut" data-i18n="model.name">模型名</span><input id="modelName" style="flex:1" placeholder="deepseek-flash"></div>
<div class="row"><span class="mut">任何 OpenAI 兼容模型，Key 仍在上方「API Key」填</span><span class="sp"></span><button onclick="saveModel()" data-i18n="save">保存</button></div>
</details></div>
<div class="card" id="cardKey"><details class="fold"><summary>API Key <span id="keyState" class="badge">—</span></summary>
   <div class="row"><input id="apiKey" type="password" autocomplete="off" spellcheck="false" placeholder="输入新的 DeepSeek Key（不会回显已保存值）" style="flex:1"></div>
   <div class="row"><span class="mut">存钥匙串，失败才降级本地文件</span><span class="sp"></span><button onclick="saveKey()">保存 Key</button></div>
  </details></div>
  <div class="card"><details class="fold"><summary>外观</summary>
   <div class="row"><span class="mut">主题 / 配色</span><span class="sp"></span><button onclick="resetAccent()">恢复主题色</button></div>
   <div class="row"><span class="mut">配色</span><select id="theme" onchange="setTheme(this.value)">
    <optgroup label="通用"><option value="dark">深色</option><option value="light">浅色</option><option value="warm">暖色</option></optgroup><optgroup label="锻匠主题"><option value="forge">熔炉</option><option value="steel">钢青</option><option value="paper">宣纸</option></optgroup>
   </select></div>
   <div class="themeGallery" id="themeGallery">
    <button data-t="dark" onclick="setTheme('dark')"><i style="background:#101319"></i>深色</button>
    <button data-t="light" onclick="setTheme('light')"><i style="background:#f6f7f9"></i>浅色</button>
    <button data-t="warm" onclick="setTheme('warm')"><i style="background:#231c15"></i>暖色</button>
    <button data-t="forge" onclick="setTheme('forge')"><i style="background:#0c0d0f"></i>熔炉</button>
    <button data-t="steel" onclick="setTheme('steel')"><i style="background:#0b1114"></i>钢青</button>
    <button data-t="paper" onclick="setTheme('paper')"><i style="background:#f2eee6"></i>宣纸</button>
   </div>
   <div class="row"><span class="mut">主题色</span><input id="accent" type="color" value="#f59e0b" onchange="setAccent(this.value)" style="width:44px;height:30px;padding:1px"><span id="accentHex" class="mut">#f59e0b</span></div>
   <div class="row" id="swatches">
    <button class="swatch" style="background:#f59e0b" onclick="setAccent('#f59e0b')" title="青绿"></button>
    <button class="swatch" style="background:#60a5fa" onclick="setAccent('#60a5fa')" title="蓝"></button>
    <button class="swatch" style="background:#a78bfa" onclick="setAccent('#a78bfa')" title="紫"></button>
    <button class="swatch" style="background:#fb923c" onclick="setAccent('#fb923c')" title="橙"></button>
    <button class="swatch" style="background:#fb7185" onclick="setAccent('#fb7185')" title="玫红"></button>
    <button class="swatch" style="background:#34d399" onclick="setAccent('#34d399')" title="绿"></button>
   </div>
  </details></div>
 </aside>
 <div class="dragSide" id="dragSide" title="拖动调整侧栏宽度"></div>
 <section class="center">
  <div class="row"><div class="tabs" style="margin:0">
    <button class="tab on" id="tabBtnHome" onclick="showTab('home')">工作台</button>
    <button class="tab" id="tabBtnEditor" onclick="showTab('editor')">编辑器</button>
    <button class="tab" id="tabBtnChanges" onclick="showTab('changes')">变更流</button>
    <button class="tab" id="tabBtnAssets" onclick="showTab('assets')">素材 <span id="assetCount" class="badge">0</span></button>
    <button class="tab" id="tabBtnChat" onclick="showTab('chat')">对话</button>
    <button class="tab" id="tabBtnTrace" onclick="showTab('trace')">执行轨迹</button>
   </div><span class="sp"></span>
   <span id="pathLabel" class="mut">未选择文件</span>
   <button onclick="pickOpenFile()">打开文件</button><button onclick="newFile()">新建文件</button><button class="primary" onclick="saveFile()">保存 (Ctrl+S)</button></div>
  <div class="pane on" id="paneHome">
   <section class="fh-workbench">
    <header class="fh-hero" id="fhHero">
     <canvas id="fhSparks" class="fh-sparks"></canvas>
     <div class="fh-hero__content">
      <p class="fh-hero__eyebrow">FORGEHAND · 本地优先</p>
      <h1 class="fh-hero__title">把一句话，<br>做成能跑的作品</h1>
      <p class="fh-hero__subtitle" id="fhHeroSub">选一个项目，写清标题和指令；生成、运行、验收、说明都在一个工作台里完成。</p>
      <div class="fh-hero__actions"><button class="fh-btn fh-btn--primary" onclick="focusNewTask()">新建任务</button><button class="fh-btn fh-btn--ghost" onclick="pickProject()">打开项目</button><button class="fh-btn fh-btn--ghost" onclick="analyzeProject()">接手已有项目</button><button class="fh-btn fh-btn--ghost" onclick="openGuide()">使用指南</button></div>
     </div>
    </header>
    <div class="fh-stats">
     <article class="fh-stat"><span class="fh-stat__label">当前项目</span><strong class="fh-stat__value" id="fhProject">—</strong><span class="fh-stat__trend">本地目录</span></article>
     <article class="fh-stat"><span class="fh-stat__label">任务</span><strong class="fh-stat__value" id="fhTasks">0</strong><span class="fh-stat__trend" id="fhRunning">进行中 0</span></article>
     <article class="fh-stat"><span class="fh-stat__label">完成率</span><strong class="fh-stat__value" id="fhDone">—</strong><span class="fh-stat__trend">按任务状态统计</span></article>
     <article class="fh-stat"><span class="fh-stat__label">今日 token</span><strong class="fh-stat__value" id="fhTokens">0</strong><span class="fh-stat__trend">本机消耗</span></article>
    </div>
    <section class="fh-live" id="fhLive">
     <div class="fh-live-head"><span class="fh-live-dot"></span><b id="fhLiveTitle">工作台待命</b><span class="mut" id="fhLiveMeta">选一个任务开始，或点「新建任务」</span><span class="sp"></span><button onclick="showTab('trace')">执行轨迹 →</button></div>
     <div class="fh-live-bar"><i id="fhLiveBar"></i></div>
     <div id="fhLiveSteps" class="fh-live-steps"><span class="mut">运行时的搜索、读写、测试步骤会实时出现在这里。</span></div>
    </section>
    <div class="fh-grid">
     <section class="fh-panel fh-recent"><div class="fh-panel__header"><h2 class="fh-panel__title">最近任务</h2><button class="fh-panel__link" onclick="jumpSide('cardTasks')">全部任务 →</button></div><div id="fhRecent" class="fh-task-list"><p class="fh-empty">还没有任务。写一句标题和指令，点「运行」。</p></div></section>
     <section class="fh-panel fh-quickstart"><div class="fh-panel__header"><h2 class="fh-panel__title">快捷开始</h2></div><div class="fh-template-grid">
      <button class="fh-template" onclick="startTemplate('贪吃蛇','用 HTML 写一个可玩的贪吃蛇，手机和 PC 都能玩；有暂停键；测试断言初始蛇长和移动方向。')"><span class="fh-template__name">贪吃蛇</span><span class="fh-template__desc">经典小游戏 · 一次生成</span></button>
      <button class="fh-template" onclick="startTemplate('个人主页','做一个响应式个人主页，包含头像、作品集、联系方式；纯 HTML/CSS，无后端。')"><span class="fh-template__name">个人主页</span><span class="fh-template__desc">响应式 · 作品集</span></button>
      <button class="fh-template" onclick="startTemplate('小小说','写一篇 200 字以内的小小说，感情深厚、触动人心，结尾留白。')"><span class="fh-template__name">小小说</span><span class="fh-template__desc">创意写作 · 短篇</span></button>
      <button class="fh-template" onclick="startTemplate('数据分析','写一个 Python 脚本，读取 CSV 并输出清洗后的汇总报表；用 pytest 断言统计结果。')"><span class="fh-template__name">数据分析</span><span class="fh-template__desc">清洗 · 汇总</span></button>
     </div></section>
    </div>
    <section class="fh-panel fh-tips"><div class="fh-panel__header"><h2 class="fh-panel__title">工作台提示</h2></div><div class="fh-tips__grid">
     <div class="fh-tip"><span class="fh-tip__key">运行</span><p class="fh-tip__text">单 Agent 直接做；大多数任务用它。</p></div>
     <div class="fh-tip"><span class="fh-tip__key">拆分</span><p class="fh-tip__text">大任务拆成可执行子任务，逐个推进。</p></div>
     <div class="fh-tip"><span class="fh-tip__key">继续修改</span><p class="fh-tip__text">在已有成果上追加指令，保留上一版。</p></div>
     <div class="fh-tip"><span class="fh-tip__key">锻炉</span><p class="fh-tip__text">右下角看余额、今日已用和本次 token。</p></div>
    </div></section>
   </section>
  </div>
  <div class="pane" id="paneEditor">
   <div id="fileTabs" class="fileTabs"></div>
   <div class="row"><span id="diag" class="mut">本地诊断：等待选择文件</span><span class="sp"></span>
    <span id="completeState" class="mut" title="本地补全：当前文件词 + 关键字 + 片段，不调模型"></span>
    <span id="ghostState" class="mut"></span>
    <button onclick="assist('explain')" title="人工触发，不挂在保存钩子上">解释</button>
    <button onclick="assist('fix')" title="按当前诊断给局部修改（不改其它行）">修复建议</button>
    <button onclick="runCode('file')" title="运行当前 .py，结果显示在右侧">运行</button>
    <button onclick="runCode('tests')" title="在项目根跑 pytest -q">跑测试</button>
   </div>
   <div class="editorSplit">
    <div class="editorWrap">
     <div id="cmHost" class="cmHost"></div>
    </div>
    <div class="dockDrag" id="dockDrag" title="拖动调整 AI 面板宽度"></div>
    <aside class="aiDock" id="aiDock">
     <div class="row"><div class="tabs" style="margin:0">
       <button class="tab on" id="dockTabAI" onclick="showDock('ai')">AI 输出</button>
       <button class="tab" id="dockTabRun" onclick="showDock('run')">运行结果</button>
       <button class="tab" id="dockTabChat" onclick="showDock('chat')">对话</button>
      </div><span class="sp"></span><button onclick="closeDock()">关闭</button></div>
     <div id="aiBody" class="dockBody"></div>
     <pre id="runBody" class="dockBody" style="display:none"></pre>
     <div id="chatBody" class="dockBody" style="display:none;flex-direction:column">
      <div id="chatMsgs" class="chatMsgs"></div>
      <div class="chatComposer"><textarea id="chatInput" rows="3" placeholder="问这个任务/产物…（Enter 发送，Shift+Enter 换行）" style="flex:1;min-height:64px;resize:vertical"></textarea><button class="primary" onclick="sendChat()">发送</button></div>
     </div>
    </aside>
   </div>
   <div id="compList" class="comp" style="display:none"></div>
   <div id="suggest" class="suggest" style="display:none"></div>
  </div>
  <div class="pane" id="paneChat">
   <div class="chatApp">
    <aside class="convSide">
     <button class="newConv" onclick="newChat()">＋ 新对话</button>
     <input id="chatConvSearch" placeholder="搜索对话" oninput="renderChatConvs()">
     <div id="chatConvList" class="convList"></div>
     <div class="convSideFoot">本地优先 · 自带 Key</div>
    </aside>
    <main class="chatMain">
     <header class="chatTop"><div><div id="fullChatTitle" class="chatTitle">新对话</div><div id="fullChatMeta" class="mut">选一个任务，或直接开始聊天</div></div><span class="sp"></span><button onclick="showTab('trace')">执行过程</button><button onclick="showTab('editor')">编辑器</button></header>
     <div class="chatScroll"><div id="fullChatMsgs" class="chatFeed"></div>
      <div id="chatWelcome" class="chatWelcome">
       <div class="cwMark">⚒</div><h2>今天想做什么？</h2><p>可以直接问，也可以选一个任务继续追问。</p>
       <div class="cwCards"><button onclick="quickChat('这个项目怎么运行？')">这个项目怎么运行</button><button onclick="quickChat('帮我规划一个功能怎么改')">规划一个功能</button><button onclick="quickChat('解释一下当前项目的结构')">解释项目结构</button><button onclick="quickChat('这次改了哪些文件？')">改了哪些文件</button></div>
      </div>
     </div>
     <div id="chatWorking" class="chatWorking"><span class="spinner"></span><span id="chatWorkingText">锻匠正在执行…</span><span id="chatElapsed" class="mut">0s</span></div>
     <div class="chatQuick"><button onclick="quickChat('怎么运行这个作品？')">怎么运行</button><button onclick="quickChat('这次改了哪些文件？')">改了哪些文件</button><button onclick="quickChat('还有什么没做完？')">还有什么没做完</button></div>
     <div class="fullComposer"><div class="composerBox"><textarea id="fullChatInput" rows="1" placeholder="给锻匠发消息…" oninput="autoGrowChat(this)" onkeydown="chatKey(event)"></textarea><button class="taskBtn" onclick="sendAsTask()" title="把这段文字作为任务执行">⚒</button><button class="sendBtn" onclick="sendChat()">↑</button></div><div class="composerHint">锻匠可能会犯错，请核对关键结果 · 本地模式</div></div>
    </main>
   </div>
  </div>
  <div class="pane" id="paneTrace">
   <div class="traceHead"><div><b>AI 干了什么</b><span class="mut" style="font-size:12px;margin-left:8px">每一步的说明、工具、参数和输出</span></div><span class="sp"></span><button onclick="refreshTrace(true)">刷新</button></div>
   <div id="traceFeed" class="traceFeed"><p class="mut">选一个任务后，这里会显示执行轨迹。</p></div>
  </div>
  <div class="pane" id="paneChanges">
   <div class="row"><span class="mut">来自 tool_call 事件流（与实时日志同一份数据）</span><span class="sp"></span>
    <button onclick="clearChanges()">清空</button></div>
   <div id="changesWrap"><table class="chg">
    <thead><tr><th>seq</th><th>轮</th><th>kind</th><th>file</th><th>delta</th><th>hole</th><th>dup</th></tr></thead>
    <tbody id="changes"></tbody></table></div>
  </div>
  <div class="pane" id="paneAssets">
   <div class="row"><span class="mut">assets/ 下的素材：图片可预览，其它给路径</span><span class="sp"></span>
    <button onclick="refreshEvents(true)">刷新</button></div>
   <div id="assets"></div>
  </div>
 </section>
 <div class="dragBottom" id="dragBottom" title="拖动调整日志高度"></div>
 <section class="logsPanel">
  <div class="row"><div class="tabs" style="margin:0">
    <button class="tab on" id="tabBtnLogs" onclick="showBottom('logs')">实时日志</button>
    <button class="tab" id="tabBtnRounds" onclick="showBottom('rounds')">最近轮次</button>
   </div><span class="sp"></span>
   <span id="logSummary" class="logSummary"></span><span class="sp"></span>
   <button id="logToggle" onclick="toggleLogsCollapse()">收起日志</button>
   <button onclick="setLogFilter('all')">全部</button><button onclick="setLogFilter('error')">仅看错误</button><button onclick="clearLogs()">清屏</button></div>
  <div id="logs"></div>
  <div id="rounds" style="display:none"></div>
 </section>
</div>
<footer class="statusbar">
 <span>项目 <b id="barProject">—</b></span>
 <span>任务 <b id="barTask">—</b></span>
 <span>状态 <b id="barState">idle</b></span>
 <span class="sp"></span>
 <span id="barMem">记忆 —</span>
 <span id="barAuto" title="自主完成率 = 未人工续跑就 done / 全部 done">自主 —</span>
 <span id="meter" class="meter">💸 — | 缓存 — | ¥—</span>
</footer>
<div id="welcome" class="modal"><div class="modalBox welcomeBox">
 <div class="welcomeHero"><div><div class="welcomeKicker">FORGEHAND · 本地优先</div><h2>把一句话，做成能跑的作品</h2>
  <p class="mut">选一个项目 → 写清标题和给 AI 的指令 → 点运行。写代码、跑测试、收尾说明都在一个工作台里。</p></div><div class="welcomeWhale">⚒️</div></div>
 <div class="welcomeSteps">
  <div class="wStep"><span class="wNo">01</span><b>打开项目</b><p>选一个空文件夹或已有项目；不要选锻匠自己的程序目录。</p><button onclick="closeWelcome();pickProject()">选目录</button></div>
  <div class="wStep"><span class="wNo">02</span><b>填 API Key</b><p>左侧「API Key」粘贴 DeepSeek Key，存钥匙串；不填也能先看界面。</p><button onclick="closeWelcome();focusKey()">去填 Key</button></div>
  <div class="wStep"><span class="wNo">03</span><b>新建任务</b><p>标题给用户看，指令给 AI：要做什么、验收标准、限制条件。</p><button onclick="closeWelcome();focusNewTask()">写第一个任务</button></div>
 </div>
 <div class="welcomeGrid">
  <section><h3>跑起来</h3><p>任务行点「运行」= 单 Agent 直接做；「拆分并运行」才走 Planner → Coder → Tester → Reviewer。完成后在「对话」页会补一段完成说明，可继续追问。</p></section>
  <section><h3>改一版</h3><p>任务详情底部「继续修改」写追加指令，会生成新一版并保留旧版本；不想改标题时只写指令即可。</p></section>
  <section><h3>看懂状态</h3><p>右下角 ⚒️ 看余额、今日已用、本次 token/剩余；运行中日志展开，结束后自动折叠，随时可展开全部。</p></section>
  <section><h3>少花钱</h3><p>任务写小一点；预算撞线会停而不是无限重试；环境探针测试不算验收，避免假完成。需要右键打开代码，去「更多 → 注册右键菜单」。</p></section>
 </div>
 <div class="welcomeFaq"><b>打不开 / 没反应？</b> 先完全退出旧进程（托盘 → 退出），再开新 exe；仍失败用「更多 → 导出日志」把 zip 发给作者。</div>
 <div class="row" style="margin-top:14px"><span class="mut" style="font-size:11px">快捷键：Ctrl+S 保存 · Ctrl+F 查找 · Ctrl+Space 补全 · Esc 关闭弹窗</span><span class="sp"></span><button onclick="closeWelcome()">稍后</button><button class="primary" onclick="closeWelcome();pickProject()">开始：选项目</button></div>
</div></div>
<div id="guide" class="modal"><div class="modalBox guideBox">
 <div class="guideHead"><div><div class="welcomeKicker">使用指南 · 随时打开</div><h2 style="margin:0 0 4px">第一次进入，从这里开始</h2><p class="mut" style="margin:0">左边选主题，右边照着做；每一步都有按钮，不用记文档。</p></div><span class="sp"></span><button onclick="closeGuide()">关闭</button></div>
 <div class="guideLayout">
  <div class="guideNav">
   <button class="on" data-g="start" onclick="guideTab('start')">① 开始</button>
   <button data-g="task" onclick="guideTab('task')">② 写任务</button>
   <button data-g="run" onclick="guideTab('run')">③ 运行</button>
   <button data-g="result" onclick="guideTab('result')">④ 看结果</button>
   <button data-g="money" onclick="guideTab('money')">⑤ 省钱</button>
   <button data-g="fix" onclick="guideTab('fix')">⑥ 排错</button>
  </div>
  <div class="guideBody">
   <section class="guideSec on" data-g="start"><h3>打开项目并准备</h3>
    <div class="guideStep"><b>1. 选项目</b><p>点「选目录」选你的项目根目录，再点「打开」。不要选锻匠自己的程序目录。</p><button class="primary" onclick="closeGuide();pickProject()">现在选择项目</button></div>
    <div class="guideStep"><b>2. 填 Key</b><p>左侧 API Key 粘贴 DeepSeek Key；不填能看界面，但运行任务需要。</p><button onclick="closeGuide();focusKey()">去填 Key</button></div>
    <div class="guideStep"><b>3. 新建任务</b><p>标题是给用户看的名字，指令才是给 AI 的任务。</p><button onclick="closeGuide();focusNewTask()">写第一个任务</button></div>
   </section>
   <section class="guideSec" data-g="task"><h3>标题 / 指令怎么写</h3>
    <p>标题像作文题目，短、给人看；指令写给 AI，讲清目标、验收、限制。</p>
    <pre class="guideCode">标题：贪吃蛇小游戏
指令：用 HTML 写一个可玩的贪吃蛇，手机和 PC 都能玩；
      有暂停键；测试要断言初始蛇长和移动方向。</pre>
    <p class="mut">指令里最好写“怎么算完成”，不要只写“做个游戏”。</p>
   </section>
   <section class="guideSec" data-g="run"><h3>两种运行方式</h3>
    <div class="guideStep"><b>运行（推荐）</b><p>单 Agent 直接做，大多数任务用它。运行中日志会说明 AI 准备做什么。</p></div>
    <div class="guideStep"><b>拆分并运行</b><p>走 Planner → Coder → Tester → Reviewer，适合明确要拆步骤的大任务。</p></div>
   </section>
   <section class="guideSec" data-g="result"><h3>跑完以后</h3>
    <div class="guideStep"><b>对话</b><p>中间「对话」页会自动补完成说明；可问“怎么运行”“改了哪些文件”。</p><button onclick="closeGuide();showTab('chat')">打开对话页</button></div>
    <div class="guideStep"><b>继续修改</b><p>任务详情底部写追加指令，生成新一版并保留上一版。</p></div>
    <div class="guideStep"><b>看作品 / 导出</b><p>「看作品」预览，「导出桌面」复制成果；日志跑完自动折叠，可展开全部。</p></div>
   </section>
   <section class="guideSec" data-g="money"><h3>少花钱</h3>
    <p>任务写小、写具体；预算撞线会停，不会无限重试。右下角 ⚒️ 显示余额、今日已用、本次 token 已用/上限/剩余。环境探针测试不算验收，避免假完成。</p>
   </section>
   <section class="guideSec" data-g="fix"><h3>没反应 / 打不开</h3>
    <p>先完全退出旧进程（托盘 → 退出），再开新 exe。仍失败：「更多 → 导出日志」把 zip 发给作者。需要右键打开代码，去「更多 → 注册右键菜单」。</p>
   </section>
  </div>
 </div>
</div></div>
<div id="pluginModal" class="modal"><div class="modalBox mapBox">
 <div class="row"><div><div class="welcomeKicker">PLUGINS · 只读插件</div><b style="font-size:18px">插件市场</b></div><span class="sp"></span><button onclick="closePlugins()">关闭</button></div>
 <p class="mut" style="font-size:12px">导入 ZIP 后先解压到临时目录校验；确认权限后才安装。第一版不执行插件代码。</p>
 <div id="pluginPending" class="pluginPending"></div>
 <div id="pluginList" class="pluginGrid">加载中…</div>
<div class="row"><span class="mut">在线市场（签名索引，多源 fallback）</span><span class="sp"></span><button onclick="loadMarket(true)">刷新市场</button></div>
<div id="marketList" class="pluginGrid"></div>
 <div class="dshBox"><b>DSH 兼容（只读）</b><div id="dshList" class="mut">读取中…</div></div>
 <div class="row"><span class="sp"></span><button onclick="verifyLicense()">验证 License</button><button onclick="importPluginZip()">导入 ZIP 插件</button></div>
</div></div>
<div id="diffModal" class="modal"><div class="modalBox mapBox">
 <div class="row"><div><div class="welcomeKicker">DIFF · 改动审阅</div><b style="font-size:18px">红绿对比</b></div><span class="sp"></span><button onclick="closeDiff()">关闭</button></div>
 <p class="mut" style="font-size:12px">接受 = 保留本次改动；拒绝 = 按任务基线回滚这些文件。回滚前会再次确认。</p>
 <div id="diffBody" class="diffBody">加载中…</div>
 <div class="row"><span class="sp"></span><button onclick="closeDiff()">接受，保留</button><button class="primary" onclick="rejectDiff()">拒绝并回滚</button></div>
</div></div>
<div id="reviewModal" class="modal"><div class="modalBox mapBox">
 <div class="row"><div><div class="welcomeKicker">REVIEW · 外部审核</div><b style="font-size:18px">审核报告</b></div><span class="sp"></span><button onclick="closeReview()">关闭</button></div>
 <pre id="reviewBody" class="mapPre">暂无报告</pre>
</div></div>
<div id="mapModal" class="modal"><div class="modalBox mapBox">
 <div class="row"><div><div class="welcomeKicker">PROJECT MAP · 接手已有项目</div><b style="font-size:18px">项目体检</b></div><span class="sp"></span><button onclick="closeMap()">关闭</button></div>
 <p class="mut" style="font-size:12px">只读本地结构，不上传代码；大项目先看入口和测试，不要一次读完。</p>
 <pre id="mapBody" class="mapPre">分析中…</pre>
 <div class="row"><span class="mut" style="font-size:11px">新建任务时，AI 会自动带上这份结构；改已有项目先小步改，不要重写。</span><span class="sp"></span><button onclick="closeMap()">关闭</button><button class="primary" onclick="useMap()">基于结构写任务</button></div>
</div></div>
<div id="quickPalette" class="quickPalette"><div class="quickBox">
 <div class="row" style="margin:0 0 6px"><input id="quickInput" placeholder="快速打开文件" style="flex:1" autocomplete="off"><button onclick="closeQuick()">Esc</button></div>
 <div id="quickList" class="quickList"></div>
 <div id="quickHint" class="mut" style="font-size:11px;padding:6px 2px 0">输入文件名，↑↓ 选择，Enter 打开；Ctrl+Shift+F 全局搜索</div>
</div></div>
<div id="notice"><div class="box">
 <h3 id="noticeTitle">提示</h3><div id="noticeBody"></div><div id="noticeActions"></div>
</div></div>
<div id="whaleWidget" class="whaleWidget">
 <div id="whaleBubble" class="whaleBubble" onclick="refreshBalance(true)">
  <div class="whaleTitle">⚒️ 锻炉余额 · DeepSeek</div>
  <div id="whaleBody" class="whaleBody">读取中…</div>
 </div>
 <button id="whaleBtn" class="whaleBtn" onclick="toggleWhale()" title="锻炉余额 / 本次 token">⚒️</button>
</div>
<div id="toast"></div>
<div id="capModal" style="position:fixed;inset:0;background:#0008;display:none;align-items:center;justify-content:center;z-index:70">
 <div style="width:min(860px,92vw);max-height:86vh;overflow:auto;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px">
  <div class="row"><b>能力清单</b><span class="sp"></span><button onclick="closeCapabilities()">关闭</button></div>
  <pre id="capBody" style="white-space:pre-wrap;font:12px/1.6 Consolas,monospace"></pre>
 </div></div>
<div id="modal"><div class="box">
 <div class="row"><b>选择项目目录</b><span class="sp"></span><button onclick="closePicker()">关闭</button></div>
 <div class="row"><input id="pickPath" style="flex:1" placeholder="输入绝对路径或从下面选择"><button onclick="browseTo(document.getElementById('pickPath').value)">转到</button></div>
 <div id="pickList" class="list"></div>
 <div class="row"><span id="pickCurrent" class="mut"></span><span class="sp"></span>
  <button onclick="closePicker()">取消</button><button class="primary" onclick="choosePicker()">选择此目录</button></div>
</div></div>
<script src="/static/codemirror/codemirror.min.js"></script>
<script src="/static/codemirror/mode/python/python.min.js"></script>
<script src="/static/codemirror/mode/javascript/javascript.min.js"></script>
<script src="/static/codemirror/mode/xml/xml.min.js"></script>
<script src="/static/codemirror/mode/css/css.min.js"></script>
<script src="/static/codemirror/mode/htmlmixed/htmlmixed.min.js"></script>
<script src="/static/codemirror/mode/clike/clike.min.js"></script>
<script src="/static/codemirror/mode/markdown/markdown.min.js"></script>
<script src="/static/codemirror/addon/edit/matchbrackets.min.js"></script>
<script src="/static/codemirror/addon/edit/closebrackets.min.js"></script>
<script src="/static/codemirror/addon/selection/active-line.min.js"></script>
<script src="/static/codemirror/addon/search/search.min.js"></script>
<script src="/static/codemirror/addon/search/match-highlighter.min.js"></script>
<script src="/static/codemirror/addon/dialog/dialog.min.js"></script>
<script src="/static/codemirror/addon/comment/comment.min.js"></script>
<script src="/static/codemirror/addon/fold/foldcode.min.js"></script>
<script src="/static/codemirror/addon/fold/brace-fold.min.js"></script>
<script src="/static/codemirror/addon/fold/foldgutter.min.js"></script>
<div id="sleepVeil" class="sleepVeil"><div class="sleepDot"></div><div class="box">挂机运行中<br><span class="mut">屏幕已调暗；到点或预算耗尽会自动停止</span></div><button onclick="stopAuto()">停止挂机</button></div>
<script>
let state={},currentFile="",currentDir="",pickDir="",lastTs=0,largeDoc=false;
let groupOpen={},lastTasksSig="",logLines=[],logFilter="all",lastTaskStatus={},lastDetailStatus="";
let logsCollapsed=false,lastRunning=false;
const fmtK=n=>n>=1000000?(n/1000000).toFixed(1)+"M":n>=1000?(n/1000).toFixed(1)+"K":String(n||0);
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"'`]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;','`':'&#96;'}[c]));
async function api(path,opts){opts=opts||{};opts.headers=Object.assign({'X-Forgehand-CSRF':'1'},opts.headers||{});const r=await fetch(path,opts);const t=await r.text();let d;try{d=JSON.parse(t)}catch(e){d={error:t}}if(!r.ok||d.error)throw new Error(d.error||r.status);return d}
function post(path,data){return api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data||{})})}
async function refreshAll(){await refreshState();await loadFiles();await refreshLogs();await refreshEvents(true)}
const MODEL_PRESETS={
 deepseek:{base:"https://api.deepseek.com",model:"deepseek-flash"},
 openai:{base:"https://api.openai.com/v1",model:"gpt-4o-mini"},
 zhipu:{base:"https://open.bigmodel.cn/api/paas/v4",model:"glm-4-flash"},
 dashscope:{base:"https://dashscope.aliyuncs.com/compatible-mode/v1",model:"qwen-plus"},
 moonshot:{base:"https://api.moonshot.cn/v1",model:"moonshot-v1-8k"},
 custom:{base:"",model:""}};
let I18N={};
function T(k){return (I18N&&I18N[k])||k}
function applyI18n(){document.querySelectorAll('[data-i18n]').forEach(el=>{const v=T(el.getAttribute('data-i18n'));if(v&&v!==el.getAttribute('data-i18n'))el.textContent=v})}
async function loadI18n(){try{const d=await api('/api/i18n');I18N=d.i18n.messages;const sel=$('langSel');if(sel){sel.innerHTML='';for(const [code,name] of Object.entries(d.i18n.locales)){const o=document.createElement('option');o.value=code;o.textContent=name;if(code===d.i18n.current)o.selected=true;sel.appendChild(o)}sel.onchange=()=>saveLang(sel.value)}applyI18n()}catch(e){}}
async function saveLang(code){try{const d=await post('/api/lang',{code});I18N=d.i18n.messages;applyI18n();notify('语言已切换 / Language changed')}catch(e){alert(e.message)}}
function applyModelPreset(){const p=$('modelPreset').value,cfg=MODEL_PRESETS[p];if(cfg&&p!=='custom'){$('modelBase').value=cfg.base;$('modelName').value=cfg.model}}
async function loadModel(){try{const d=await api('/api/model');const m=d.model;$('modelBase').value=m.base_url||'';$('modelName').value=m.model||'';const sel=$('modelPreset');if(sel){for(const k of Object.keys(MODEL_PRESETS)){if(MODEL_PRESETS[k].base&&MODEL_PRESETS[k].base===m.base_url){sel.value=k;break}}}if($('modelState'))$('modelState').textContent=m.provider+' / '+(m.model||'—')}catch(e){}}
async function saveModel(){try{const d=await post('/api/model',{provider:$('modelPreset').value,base_url:$('modelBase').value.trim(),model:$('modelName').value.trim()});$('modelState').textContent=d.model.provider+' / '+d.model.model;notify('模型已保存：'+d.model.model)}catch(e){alert(e.message)}}
async function refreshState(){
 if(document.hidden)return;
 try{state=await api('/api/state');$('proj').textContent=state.project;$('project').value=state.project;
  $('runState').textContent=state.running?'运行中':'idle';
  if(state.running&&!lastRunning){expandLogsForRun()}else if(lastRunning&&!state.running){setLogsCollapsed(true);renderLogs()}
  lastRunning=!!state.running;$('runState').className='badge '+(state.running?'in_progress':'');
  $('keyState').textContent=state.key_configured?'已配置':'未配置';
  $('keyState').className='badge '+(state.key_configured?'done':'blocked');
  if($('completeState'))$('completeState').textContent='补全：本地（不调模型）';
  edReadOnly(!!state.running)
  if(state.running)$('diag').textContent='Agent 运行中：编辑区只读，停止后可编辑';
  renderTasks(state.tasks||[]);refreshHome();renderChatConvs();
  const running=!!state.running;if(running)setWorking(true,'锻匠正在执行…');else if(!workHold)setWorking(false);
  if(state.running&&noticeOpen)closeNotice();
  if(state.desktop_notifications&&noticeOpen)closeNotice();
  for(const t of state.tasks||[]){
   const prev=lastTaskStatus[t.id];
   if(t.status==='blocked'){
    if(prev===undefined){if(!selectedTask)selectTask(t.id)}
    else if(prev!=='blocked'&&!state.desktop_notifications){showBlockedNotice(t)}
   }
   lastTaskStatus[t.id]=t.status;
  }
  if(selectedTask){
   const cur=(state.tasks||[]).find(x=>x.id===selectedTask);
   if(cur&&cur.status!==lastDetailStatus){lastDetailStatus=cur.status;selectTask(selectedTask)}
  }
  const c=state.cost||{};const hit=Math.round((c.hit_ratio||c.cache_hit_ratio||0)*100);
  const sec=Number(c.wall_ms||0)/1000;
  $('cost').innerHTML=`请求 <b>${c.calls||0}</b> · 实付 <b>¥${Number(c.cost_yuan||0).toFixed(3)}</b>`+
   ` · 命中 <b>${hit}%</b> · 已等 <b>${sec.toFixed(1)}s</b>`+
   `<div class="mut" style="font-size:11px;margin-top:2px">token ${fmtK(c.total_tokens||0)}（二级）</div>`;
  $('meter').textContent=`💸 ${fmtK(c.total_tokens||0)} | 缓存 ${c.total_tokens?hit+'%':'—'} | ¥${c.cost_yuan?Number(c.cost_yuan).toFixed(2):'—'}`;
  const pn=(state.project||'').replace(/[\\/]+$/,'').split(/[\\/]/).pop()||'未打开';
  $('projChip').textContent=pn;$('projChip').title=state.project||'';
  $('barProject').textContent=pn||'—';
  $('barTask').textContent=state.cost_task||selectedTask||'—';
  $('barState').textContent=state.running?'运行中':'空闲';
  $('barState').style.color=state.running?'var(--warn)':'var(--mut)';
  if(!state.welcome_seen&&!welcomeShown){welcomeShown=true;openWelcome()}
  const mem=state.memory||{};
  $('barMem').textContent=`记忆 ${mem.rounds||0} 轮 / ${mem.chunks||0} 块 / ${mem.files||0} 指纹`;
  const au=state.autonomy||{};
  $('barAuto').textContent=`自主 ${au.done_clean||0}/${au.done||0}（${Math.round((au.rate||0)*100)}%） · 补意图 ${au.hints||0} 次`;
 }catch(e){$('runState').textContent='连接失败'}
}
function taskRow(t){
 const runDis=t.status!=='pending'?'disabled':'';
 const runMode='run';
 const runLabel='运行';
 return `<div class="task" onclick="openTaskFile(event,'${esc(t.id)}')"><div>${esc(t.id)} <span class="badge ${esc(t.status)}">${esc(t.status)}</span></div>
  <div class="st">${esc(t.title)}</div>
  ${t.last_abort?`<div class="mut">停止: ${esc(t.last_abort)}</div>`:''}
  ${t.human_hint?`<div class="mut">指令: ${esc(t.human_hint).slice(0,90)}</div>`:''}
  <div class="acts"><button ${runDis} onclick="runTask('${esc(t.id)}','${runMode}')">${runLabel}</button>
   <button ${(t.status==='in_progress'||(t.status==='blocked'&&t.can_resume))?'':'disabled'} onclick="runTask('${esc(t.id)}','${t.status==='in_progress'?'recover':'resume'}')">续跑</button>
   ${t.parent?'':`<button onclick="runTask('${esc(t.id)}','split')">拆分</button>`}
   <button onclick="addHint('${esc(t.id)}')">加指令</button>
   <button onclick="editTaskFile('${esc(t.id)}')">编辑代码</button>
   <button onclick="deleteTask('${esc(t.id)}')">删除</button>
   <button onclick="reworkTask('${esc(t.id)}')">回炉重造</button></div></div>`;
}
function renderTasks(tasks){
 // 任务状态没变就不重绘，避免每隔 2 秒把用户刚收起的 <details> 重新展开。
 const sig=JSON.stringify(tasks);
 if(sig===lastTasksSig)return;
 lastTasksSig=sig;
 const ids=new Set(tasks.map(t=>t.id));
 const roots=tasks.filter(t=>!t.parent);
 const groups=roots.map(p=>{
  const kids=tasks.filter(t=>t.parent===p.id);
  const open=groupOpen[p.id]===false?'':'open';
  return `<details class="group" data-group="${esc(p.id)}" ${open} ontoggle="groupOpen['${esc(p.id)}']=this.open"><summary>${esc(p.id)} · ${esc(p.title).slice(0,42)} <span class="badge ${esc(p.status)}">${esc(p.status)}</span></summary>${taskRow(p)}${kids.map(taskRow).join('')}</details>`;
 });
 const orphans={};
 for(const t of tasks){if(t.parent&&!ids.has(t.parent)){(orphans[t.parent]||(orphans[t.parent]=[])).push(t)}}
 for(const [pid,kids] of Object.entries(orphans)){
  const open=groupOpen[pid]===false?'':'open';
  groups.push(`<details class="group" data-group="${esc(pid)}" ${open} ontoggle="groupOpen['${esc(pid)}']=this.open"><summary>${esc(pid)}（父任务缺失） <span class="badge blocked">orphan</span></summary>${kids.map(taskRow).join('')}</details>`);
 }
 $('tasks').innerHTML=groups.join('')||'<div class="mut">暂无任务</div>';
}
// toggle 不冒泡，但在捕获阶段能拿到；记住每组是开还是关。
document.getElementById('tasks').addEventListener('toggle',e=>{
 const box=e.target;
 if(box&&box.tagName==='DETAILS'&&box.dataset.group)groupOpen[box.dataset.group]=box.open;
},true);
document.getElementById('tasks').addEventListener('click',e=>{
 const s=e.target.closest&&e.target.closest('summary');
 if(s&&s.parentElement){const d=s.parentElement;setTimeout(()=>{if(d.dataset.group)groupOpen[d.dataset.group]=d.open;},0)}
},true);
function taskPath(id){
 const t=(state.tasks||[]).find(x=>x.id===id);if(!t)return "";
 const text=[t.title,t.note,t.human_hint].join('\n');
 const m=text.match(/(?:^|[^\w/])((?:src|tests|assets)\/[\w./-]+\.\w+)/);
 return m&&m[1]?m[1]:"";
}
function openTaskFile(e,id){
 if(e.target.closest&&e.target.closest('button'))return;
 selectTask(id);
 const p=taskPath(id);if(p)openEditable(p);
}
let selectedTask="";
const PLAIN_REASON={verify_failed:"自动验收没通过",budget_exceeded:"这次任务的额度用完了",step_limit:"这一轮的步数用完了",stalled:"卡住了，没有产生有效修改",llm_error:"模型连接失败",failed_hard:"重试到上限，已停止",group_limit:"这一轮动作太多，先停一下",loop_detected:"重复动作太多，先停一下",stopped:"你手动停止了",hook_failed:"任务开始前的准备步骤失败了"};
function plainReason(reason){return PLAIN_REASON[reason]||"任务停下来了";}
async function viewWork(id){
 try{await post('/api/artifact',{task_id:id,action:'preview'});notify('已打开作品窗口');return}
 catch(e){}
 try{
  const info=await api('/api/artifacts?task_id='+encodeURIComponent(id));
  const doc=info.doc||'';
  if(doc){
   const d=await post('/api/artifact',{task_id:id,action:'code',path:doc});
   renderAi('<div><b>作品预览 · '+esc(d.path)+'</b></div><pre class="cmd" style="white-space:pre-wrap">'+esc(d.content)+'</pre>');
   notify('已在右侧打开作品（文字预览）');
   return;
  }
  notify('这个任务没有可预览的成品，可以点「打开文件夹」看看文件');
 }catch(e){notify('作品读取失败：'+e.message)}
}
async function runWork(id){
 try{const d=await post('/api/artifact',{task_id:id,action:'run'});notify('已启动：'+d.command)}
 catch(e){notify(e.message+'（可以点「打开文件夹」手动运行）')}
}
async function revealWork(id){
 try{await post('/api/artifact',{task_id:id,action:'reveal'});notify('已打开文件夹')}catch(e){alert(e.message)}
}
async function showProjection(id){
 try{
  const d=await post('/api/plugin',{action:'projection',task_id:id});
  const views=d.views||{};
  const attr=s=>escHtml(String(s)).replace(/"/g,'&quot;');
  const frame=(name,label)=>`<details open><summary>${label}</summary><iframe sandbox srcdoc="${attr(views[name]||'')}" style="width:100%;height:420px;border:1px solid var(--line);border-radius:6px;background:#fff"></iframe></details>`;
  const board=`<details><summary>数字屏</summary><pre class="cmd" style="max-height:220px;overflow:auto">${esc(String(views.board||'').slice(0,4000))}</pre></details>`;
  renderAi('<div><b>链尾投影（PLG-01）</b><div class="mut">同一份成品：网页 / A4 打印（渲染）· 数字屏（摘要）</div></div>'+
   frame('screen','网页')+frame('print','A4 打印')+board);
 }catch(e){notify('投影失败：'+e.message)}
}
async function showVersions(id){
 try{
  const d=await api('/api/versions?task_id='+encodeURIComponent(id));
  if(!(d.versions||[]).length){notify('这个任务还没有版本记录');return}
  const rows=d.versions.map(v=>`<div class="cmd">v${v.version} · ${esc(v.at)} · ${esc((v.files||[]).join(', '))} <button onclick="rollbackTask('${esc(id)}',${v.version})">回滚</button></div>`).join('');
  renderAi('<div><b>版本历史（最近 30 版）</b></div>'+rows);
 }catch(e){notify('版本历史读取失败：'+e.message)}
}
async function rollbackTask(id,version){
 if(!confirm('回滚到 v'+version+'？当前工作区文件会被覆盖'))return;
 try{const d=await post('/api/rollback',{task_id:id,version});notify('已回滚 '+d.restored.length+' 个文件')}
 catch(e){notify('回滚失败：'+e.message)}
}
async function viewCode(id){
 try{
  const d=await post('/api/artifact',{task_id:id,action:'code'});
  renderAi(`<div><b>${esc(d.path)}</b></div><pre class="cmd" style="white-space:pre-wrap">${esc(d.content)}</pre>`);
 }catch(e){notify('没有可查看的代码：'+e.message)}
}
async function selectTask(id){
 selectedTask=id;$('detailTask').textContent=id;$('detail').textContent='加载中…';
 try{
  const d=await api('/api/diagnose?task_id='+encodeURIComponent(id));
  lastDetailStatus=d.status;syncChatTask(id,d.status);
  const tips=(d.suggestions||[]).map(x=>`<li>${esc(x)}</li>`).join('');
  const can=d.can_resume?'':'disabled';
  const mode=(d.status==='in_progress')?'recover':'resume';
  const st=(state.tasks||[]).find(x=>x.id===id);
  const splitBtn=(st&&!st.parent)?`<button onclick="runTask('${esc(id)}','split')">拆分并运行</button>`:'';
  $('detail').innerHTML=`<div><b>现在：</b>${esc(plainReason(d.reason||d.status))}</div>
   <div class="mut" style="margin:4px 0">${d.status==='blocked'?'作品还没收尾，但已经做出来的部分都在。':'正在处理中。'}</div>
   <div class="row" style="margin-top:6px">
    <button onclick="openChat('${esc(id)}')">对话</button><button onclick="showReview('${esc(id)}')">审核报告</button><button onclick="showDiff('${esc(id)}')">审阅改动</button>${d.status==='blocked'?`<button onclick="recheckTask('${esc(id)}')">重新验收</button>`:''}
    <button onclick="viewWork('${esc(id)}')">看作品</button>
    <button onclick="runWork('${esc(id)}')">运行作品</button>
    <button onclick="revealWork('${esc(id)}')">打开文件夹</button>
    <button onclick="viewCode('${esc(id)}')">看代码</button>
    <button onclick="showVersions('${esc(id)}')">版本历史</button>
    <button onclick="showProjection('${esc(id)}')">投影</button>
    <button ${can} onclick="runTask('${esc(id)}','${mode}')">从上一版继续</button>
    <button onclick="retellTask('${esc(id)}')">换个说法</button>
    <button onclick="showReplay('${esc(id)}')">看回放</button>
   </div>
   ${d.status==='blocked'?`<div style="margin-top:8px;border-top:1px dashed var(--line);padding-top:8px">
     <b>半件作品</b><div class="mut">先别从头重写：工作区里已经跑过的那一版还在，回放也在。</div></div>`:''}
   <details class="mut" style="margin-top:8px"><summary>技术细节（给排查用）</summary>
    <div>原因代码：${esc(d.reason||d.status)}</div>
    <div>下一步：${esc(d.action)}</div>
    ${tips?`<ul style="margin:4px 0 4px 18px;padding:0">${tips}</ul>`:''}
    ${d.last_error?`<div>最近错误：${esc(d.last_error)}</div>`:''}
    ${d.detail?`<div style="margin-top:4px">${esc(d.detail).slice(0,600)}</div>`:''}
    <div class="row">${splitBtn}<button onclick="exportTask('${esc(id)}')">导出桌面</button>
     <button onclick="reworkTask('${esc(id)}')">回炉重造</button></div>
   <div class="followBox"><textarea id="followInput" rows="4" placeholder="继续修改指令（给 AI）：例如把分数改大一点 / 加一个暂停键 / 适配手机触屏" style="width:100%;min-height:96px;resize:vertical"></textarea>
    <div class="row"><span class="mut" style="font-size:11px">追加给 AI，不改标题；新一版会重新跑</span><span class="sp"></span><button class="primary" onclick="followTask('${esc(id)}')">继续修改</button></div></div></div>
   </details>`;
 }catch(e){$('detail').textContent=e.message}
}
let noticeOpen=false;
function closeNotice(){$('notice').style.display='none';noticeOpen=false}
function showNotice(title,body,actions){
 noticeOpen=true;$('noticeTitle').textContent=title;$('noticeBody').innerHTML=body;
 const box=$('noticeActions');box.innerHTML='';
 for(const a of actions||[]){
  const b=document.createElement('button');b.textContent=a.label;
  if(a.primary)b.className='primary';
  b.onclick=()=>{closeNotice();if(a.run)a.run()};
  box.appendChild(b);
 }
 $('notice').style.display='flex';
}
function notify(text){
 const box=$('toast');
 if(box.lastElementChild&&box.lastElementChild.textContent===text)return;
 const item=document.createElement('div');item.textContent=text;box.appendChild(item);
 while(box.children.length>4)box.firstElementChild.remove();
 setTimeout(()=>item.remove(),4500);
}
async function showBlockedNotice(t){
 try{
  const d=await api('/api/diagnose?task_id='+encodeURIComponent(t.id));
  if(noticeOpen)return;
  const acts=[];
  if(d.can_resume)acts.push({label:'续跑',primary:true,run:()=>runTask(t.id,d.status==='in_progress'?'recover':'resume')});
  else acts.push({label:'回炉重造',primary:true,run:()=>reworkTask(t.id)});
  acts.push({label:'查看详情',run:()=>selectTask(t.id)});
  acts.push({label:'关闭'});
  showNotice('任务停止：'+t.id,
   `<div><b>原因：</b>${esc(d.reason||t.status)}</div>
    <div style="margin-top:6px"><b>下一步：</b>${esc(d.action)}</div>
    ${d.last_error?`<div class="mut" style="margin-top:6px">最近错误：${esc(d.last_error)}</div>`:''}`,
   acts);
 }catch(e){notify('读取停止原因失败：'+e.message)}
}
async function openEditable(path){
 try{const d=await api('/api/file?path='+encodeURIComponent(path));currentFile=path;edSet(d.content);$('pathLabel').textContent=path;}
 catch(e){notify('文件不存在：'+path+'；请从项目树打开或新建文件');currentFile='';$('pathLabel').textContent='未选择文件';}
}
function editTaskFile(id){
 const p=taskPath(id);
 if(!p){notify('这个任务没有关联文件；请在左侧项目树里选择文件');showTab('editor');return}
 openEditable(p);
}
async function deleteTask(id){
 if(!confirm('删除任务 '+id+' 及其子任务？会从活动列表移除并归档到 .harness/tasks_archive.json，历史仍可查。'))return;
 try{const d=await post('/api/delete',{task_id:id});alert('已归档 '+d.removed+' 个任务');await refreshState()}catch(e){alert(e.message)}
}
async function addHint(id){const hint=prompt('给这个任务添加指令（会注入下一轮 Prompt）：','');if(!hint||!hint.trim())return;try{await post('/api/hint',{task_id:id,hint});await refreshState();}catch(e){alert(e.message)}}
async function runTask(id,mode){try{await post('/api/run',{task_id:id,mode});await refreshState()}catch(e){alert(e.message)}}
async function runAll(){if(!confirm('连续跑所有待办任务，遇到阻塞会停下。继续？'))return;try{await post('/api/run',{mode:'all'});await refreshState()}catch(e){alert(e.message)}}
async function reworkTask(id){const hint=prompt('请补充重做建议（可选，会注入下一轮 Prompt）：','');if(hint===null)return;if(!confirm('回炉重造只重写选中任务及其子任务（选中根任务才会重写整棵树）。原任务保留为历史，继续？'))return;try{const d=await post('/api/rework',{task_id:id,hint});alert('已创建回炉任务 '+d.id);await refreshState()}catch(e){alert(e.message)}}
async function exportTask(id){
 try{const d=await post('/api/export',{task_id:id});notify('已导出 '+d.files+' 个文件到 '+d.target)}
 catch(e){notify('导出失败：'+e.message)}
}
async function saveKey(){
 const k=$('apiKey').value.trim();
 if(!k)return notify('请输入新的 API Key');
 try{const d=await post('/api/key',{key:k});$('apiKey').value='';await refreshState();notify('Key 已保存到 '+d.storage)}
 catch(e){notify('Key 保存失败：'+e.message)}
}
async function newTask(){const t=$('newTitle').value.trim();const ins=($('newInstruction')&&$('newInstruction').value.trim())||'';if(!t)return;try{const p=$('newProfile')?$('newProfile').value:'auto';await post('/api/tasks',{title:t,instruction:ins,profile:p});$('newTitle').value='';if($('newInstruction'))$('newInstruction').value='';await refreshState()}catch(e){alert(e.message)}}
async function followTask(id){const el=$('followInput');const text=(el&&el.value||'').trim();if(!text)return notify('先写一句继续修改的指令');try{const d=await post('/api/followup',{task_id:id,instruction:text});notify('已开始新一版：'+d.task_id);el.value='';await refreshState();await selectTask(d.task_id)}catch(e){alert(e.message)}}
async function control(action){const text=action==='instruct'?prompt('补充指令'):'';try{await post('/api/control',{action,text})}catch(e){alert(e.message)}}
async function forceStop(){
 if(!confirm('强制停止当前任务？会在下一个安全点收尾，已写文件保留。'))return;
 try{await post('/api/control',{action:'stop',text:''});notify('已发送强制停止信号，下一步生效')}
 catch(e){alert(e.message)}
}
function enterDir(p){currentDir=p;$('dirPath').value=p;loadFiles()}
function enterTypedDir(){enterDir($('dirPath').value.trim())}
function upDir(){const p=currentDir.replace(/\/+$/,'');const i=p.lastIndexOf('/');enterDir(i<0?'':p.slice(0,i))}
async function loadFiles(){try{
 const d=await api('/api/files?path='+encodeURIComponent(currentDir));
 $('tree').innerHTML=d.entries.map(e=>`<div class="${e.is_dir?'dir':''}" onclick="${e.is_dir?`enterDir('${esc(e.path)}')`:`openFile('${esc(e.path)}')`}">${e.is_dir?'▸ ':'· '}${esc(e.name)}</div>`).join('')||'<div class="mut">空目录</div>'
}catch(e){$('tree').innerHTML='<div class="mut">'+esc(e.message)+'</div>'}}
let openTabs=[],quickMode='files',quickItems=[],quickSel=0;
function renderTabs(){
 const box=$('fileTabs');if(!box)return;
 box.innerHTML=openTabs.map(p=>`<div class="fileTab ${p===currentFile?'on':''}" onclick="openFile('${esc(p)}')"><span>${esc(p.split('/').pop())}</span><b onclick="closeTab(event,'${esc(p)}')">×</b></div>`).join('');
}
function closeTab(e,p){e.stopPropagation();openTabs=openTabs.filter(x=>x!==p);if(currentFile===p){currentFile='';edSet('');$('pathLabel').textContent='未选择文件'}renderTabs()}
async function openFileAt(p,line){await openFile(p);if(cm&&line){cm.setCursor({line:Math.max(0,line-1),ch:0});cm.scrollIntoView({line:Math.max(0,line-1),ch:0},80)}closeQuick()}
function showQuick(mode){quickMode=mode;quickSel=0;$('quickPalette').classList.add('on');$('quickInput').value='';$('quickInput').placeholder=mode==='search'?'全局搜索代码…':'快速打开文件';$('quickHint').textContent=mode==='search'?'搜索项目文件内容，Enter 跳到对应行':'输入文件名，↑↓ 选择，Enter 打开；Ctrl+Shift+F 全局搜索';loadQuick();setTimeout(()=>$('quickInput').focus(),30)}
function closeQuick(){$('quickPalette').classList.remove('on')}
async function loadQuick(){
 const q=$('quickInput').value.trim();const box=$('quickList');box.innerHTML='<div class="mut" style="padding:8px">搜索中…</div>';
 try{
  if(quickMode==='files'){const d=await api('/api/quick-open?q='+encodeURIComponent(q));quickItems=(d.items||[]).map(x=>x.path)}
  else{const d=await api('/api/search?q='+encodeURIComponent(q));quickItems=(d.items||[])}
  quickSel=0;renderQuick();
 }catch(e){box.innerHTML='<div class="mut" style="padding:8px">'+esc(e.message)+'</div>'}
}
function renderQuick(){
 const box=$('quickList');if(!quickItems.length){box.innerHTML='<div class="mut" style="padding:8px">没有匹配</div>';return}
 if(quickMode==='files')box.innerHTML=quickItems.map((p,i)=>`<div class="quickItem ${i===quickSel?'on':''}" onclick="openFileAt('${esc(p)}',0)"><span class="p">${esc(p)}</span></div>`).join('');
 else box.innerHTML=quickItems.map((x,i)=>`<div class="quickItem ${i===quickSel?'on':''}" onclick="openFileAt('${esc(x.path)}',${x.line||0})"><span class="p">${esc(x.path)}</span><span class="ln">:${x.line||0}</span><span class="tx">${esc((x.text||'').slice(0,120))}</span></div>`).join('');
 const on=box.querySelector('.quickItem.on');if(on)on.scrollIntoView({block:'nearest'});
}
function quickKey(e){
 if(e.key==='Escape'){closeQuick();return}
 if(e.key==='ArrowDown'){e.preventDefault();quickSel=Math.min(quickItems.length-1,quickSel+1);renderQuick();return}
 if(e.key==='ArrowUp'){e.preventDefault();quickSel=Math.max(0,quickSel-1);renderQuick();return}
 if(e.key==='Enter'){e.preventDefault();const it=quickItems[quickSel];if(!it)return;if(quickMode==='files')openFileAt(it,0);else openFileAt(it.path,it.line)}
}
async function openFile(p){try{
 const info=await api('/api/fileinfo?path='+encodeURIComponent(p));
 currentFile=p;if(!openTabs.includes(p))openTabs.push(p);renderTabs();largeDoc=!!info.large;diagLine=0;
 if(largeDoc){await loadLargeFile(p,info)}
 else{const d=await api('/api/file?path='+encodeURIComponent(p));edSet(d.content)}
 showTab('editor');$('pathLabel').textContent=p+(largeDoc?' · 大文件模式':'');
 renderEditor();
 if(largeDoc){notify('大文件模式：按窗口分段读取；高亮只算可视区；补全只取光标附近，仍可编辑/保存')}
 else{checkEditor();loadPluginSnippets(p)}
}catch(e){alert(e.message)}}
async function loadLargeFile(p,info){
 let start=1,version=info.version,parts=[];
 while(true){
  const w=await api('/api/filewindow?path='+encodeURIComponent(p)+'&start='+start+'&end='+(start+1999)+'&version='+version);
  parts.push(w.content);start=w.end+1;
  const pct=Math.min(100,Math.round(w.end*100/Math.max(1,w.lines)));
  if($('pathLabel'))$('pathLabel').textContent=p+' · 分段读取 '+pct+'%';
  if(!w.has_more)break;
 }
 edSet(parts.join(''));
}
async function checkEditor(){
 if(!currentFile)return;
 try{const d=await post('/api/check',{path:currentFile,content:edValue()});
  $('diag').textContent=d.ok?'本地诊断：通过':`本地诊断：第 ${d.line} 行 ${d.message}`;
  $('diag').style.color=d.ok?'var(--mut)':'var(--bad)';
  diagLine=d.ok?0:Number(d.line||0);renderEditor();
 }catch(e){$('diag').textContent='诊断失败：'+e.message}
}
async function saveFile(){
 if(!currentFile)return alert('先选文件');
 if(state.running)return notify('Agent 运行中，编辑区只读');
 try{await post('/api/file',{path:currentFile,content:edValue()});notify('已保存');loadFiles();checkEditor()}catch(e){alert(e.message)}
}
async function openAppWindow(){
 try{await post('/api/window',{});notify('已打开独立窗口')}
 catch(e){alert(e.message)}
}
async function newFile(){const p=prompt('新文件相对路径（如 src/new.py）');if(!p)return;try{await post('/api/file',{path:p,content:''});currentFile=p;edSet('');$('pathLabel').textContent=p;loadFiles()}catch(e){alert(e.message)}}
async function exportLogs(){try{const d=await post('/api/export-logs',{});notify('日志已导出: '+d.path)}catch(e){alert(e.message)}}
async function showCapabilities(){try{const d=await api('/api/capabilities');$('capBody').textContent=JSON.stringify(d,null,2);$('capModal').style.display='flex'}catch(e){alert(e.message)}}
function closeCapabilities(){$('capModal').style.display='none'}
async function openPicker(){$('modal').style.display='flex';await browseTo($('project').value||$('proj').textContent||'')}
function closePicker(){$('modal').style.display='none'}
async function browseTo(path){try{const d=await api('/api/browse?path='+encodeURIComponent(path||''));pickDir=d.current;$('pickPath').value=d.current;$('pickCurrent').textContent='当前: '+d.current;
 $('pickList').innerHTML=d.dirs.map(x=>`<div onclick="browseTo(decodeURIComponent('${encodeURIComponent(x.path)}'))">▸ ${esc(x.name)}</div>`).join('')||'<div class="mut">没有子目录</div>'
}catch(e){$('pickCurrent').textContent=e.message}}
async function choosePicker(){try{await post('/api/project',{path:pickDir});closePicker();currentDir='';currentFile='';edSet('');$('pathLabel').textContent='未选择文件';await refreshAll()}catch(e){alert(e.message)}}
async function setProject(){try{await post('/api/project',{path:$('project').value.trim()});currentDir='';currentFile='';edSet('');$('pathLabel').textContent='未选择文件';await refreshAll()}catch(e){alert(e.message)}}
async function refreshLogs(){
 if(document.hidden)return;try{const d=await api('/api/logs?after='+lastTs);for(const e of d.events){lastTs=Math.max(lastTs,e.ts||0);const text=`[${e.time}] ${e.level} ${e.stage} ${e.task_id||''} ${e.message}\n`;logLines.push({level:e.level,text,err:e.level==='ERROR'||/Traceback|FAILED|Error/.test(String(e.message||''))});}if(logLines.length>30000)logLines=logLines.slice(-30000);renderLogs()}catch(e){}}
function renderLogs(){const list=logFilter==='error'?logLines.filter(x=>x.err):logLines;const box=$('logs');if(box){box.textContent=list.map(x=>x.text).join('');box.scrollTop=box.scrollHeight}
 const errs=logLines.filter(x=>x.err).length;const last=logLines[logLines.length-1]||{text:''};
 const sum=$('logSummary');if(sum)sum.textContent=`日志 ${logLines.length} 条 · 错误 ${errs} · ${String(last.text||'').trim().slice(0,60)||'暂无'}`}
function setLogsCollapsed(v){logsCollapsed=!!v;const panel=document.querySelector('.logsPanel'),main=document.querySelector('.main');
 if(panel)panel.classList.toggle('collapsed',logsCollapsed);if(main)main.classList.toggle('logsCollapsed',logsCollapsed);
 const btn=$('logToggle');if(btn)btn.textContent=logsCollapsed?'展开全部日志':'收起日志'}
function toggleLogsCollapse(){setLogsCollapsed(!logsCollapsed)}
function expandLogsForRun(){if(logsCollapsed)setLogsCollapsed(false)}
function setLogFilter(v){logFilter=v;renderLogs()}
function clearLogs(){logLines=[];renderLogs()}
// ===== 变更流 / 素材 / 轮次（v1.8 事件流，四个视图共用同一份数据）=====
let lastSeq=0,changes=[],lastRounds=[];
const kindCls=k=>'k-'+String(k||'');
function showTab(name){
 for(const n of ['home','editor','changes','assets','chat','trace']){
  const pane=$('pane'+n.charAt(0).toUpperCase()+n.slice(1));
  const btn=$('tabBtn'+n.charAt(0).toUpperCase()+n.slice(1));
  if(pane)pane.classList.toggle('on',n===name);
  if(btn)btn.classList.toggle('on',n===name);
 }
 mainEl().classList.toggle('chatMode',name==='chat');
 if(name==='trace')refreshTrace(false);
 if(name!=='editor')refreshEvents(true);
 else if(cm)cm.refresh();
}
function showBottom(name){
 $('logs').style.display=name==='logs'?'block':'none';
 $('rounds').style.display=name==='rounds'?'block':'none';
 $('tabBtnLogs').classList.toggle('on',name==='logs');
 $('tabBtnRounds').classList.toggle('on',name==='rounds');
 if(name==='rounds')refreshEvents(true);
}
function clearChanges(){changes=[];lastSeq=0;$('changes').innerHTML='';refreshEvents(true)}
async function refreshEvents(force){
 if(document.hidden)return;
 try{
  const d=await api('/api/events?after='+(force?0:lastSeq));
  if(force){changes=[]}
  for(const e of (d.events||[])){
   lastSeq=Math.max(lastSeq,Number(e.seq)||0);
   if(e.kind!=='project_select')changes.push(e);
  }
  if(changes.length>600)changes=changes.slice(-600);
  renderChanges();renderAssets(d.assets||[]);renderRounds(d.rounds||[]);
 }catch(e){}
}
function renderChanges(){
 const rows=changes.slice(-400).map(e=>`<tr title="${esc(e.intent||'')}">
  <td>${esc(e.seq??'')}</td><td>${esc(e.round??'')}</td>
  <td class="${kindCls(e.kind)}">${esc(e.kind||'')}</td>
  <td>${esc(String(e.file||'').slice(0,52))}</td>
  <td>+${esc(e.delta_add||0)} -${esc(e.delta_del||0)}</td>
  <td>${esc(e.hole||'')}</td><td>${e.dup?'✓':''}</td></tr>`).join('');
 $('changes').innerHTML=rows||'<tr><td colspan="7" class="mut">还没有工具事件 —— 跑一轮就会出现</td></tr>';
}
function renderAssets(list){
 $('assetCount').textContent=list.length;
 const html=list.map(a=>{
  const p=String(a.path||'');
  const img=/\.(png|jpe?g|gif|webp|svg|bmp|ico)$/i.test(p)
    ?`<img loading="lazy" src="/api/raw?path=${encodeURIComponent(p)}" alt="">`:'';
  return `<div class="asset">${img}<div title="${esc(p)}">${esc(p)}</div>
   <div class="sz">${fmtK(a.size||0)} B</div></div>`;
 }).join('');
 $('assets').innerHTML=html||'<div class="mut">assets/ 还是空的；让 Agent 写素材或自己拖进来</div>';
}
function renderRounds(list){
 lastRounds=list;
 $('rounds').innerHTML=list.map(r=>`<div>${esc(r.line||'')}</div>`).join('')
  ||'<div class="mut">还没有轮次记录 —— 跑完一轮会写一行摘要</div>';
}
function setTheme(v){
 document.body.dataset.theme=v;
 try{localStorage.setItem('forgehand-theme',v)}catch(e){}
 for(const b of document.querySelectorAll('#themeGallery button'))b.classList.toggle('on',b.dataset.t===v);
 if(!document.body.style.getPropertyValue('--acc')){
  const c=getComputedStyle(document.body).getPropertyValue('--acc').trim();
  if($('accent'))$('accent').value=c;if($('accentHex'))$('accentHex').textContent=c;
 }
}
function setAccent(v){
 if(!v)return;
 document.body.style.setProperty('--acc',v);
 if($('accent'))$('accent').value=v;
 if($('accentHex'))$('accentHex').textContent=v;
 try{localStorage.setItem('forgehand-accent',v)}catch(e){}
}
function resetAccent(){
 document.body.style.removeProperty('--acc');
 try{localStorage.removeItem('forgehand-accent')}catch(e){}
 const v=getComputedStyle(document.body).getPropertyValue('--acc').trim()||'#f59e0b';
 if($('accent'))$('accent').value=v;
 if($('accentHex'))$('accentHex').textContent=v;
}
try{
 const t=localStorage.getItem('forgehand-theme')||'forge';
 const a=localStorage.getItem('forgehand-accent');
 if(t){document.body.dataset.theme=t;if($('theme'))$('theme').value=t;for(const b of document.querySelectorAll('#themeGallery button'))b.classList.toggle('on',b.dataset.t===t)}
 if(a)setAccent(a);
 else{const v=getComputedStyle(document.body).getPropertyValue('--acc').trim();if($('accentHex'))$('accentHex').textContent=v}
}catch(e){}
// ===== 面板布局：拖拽 / 收起 / 全屏（v1.10）=====
const LAYOUT_KEY='forgehand-layout';
function mainEl(){return document.querySelector('.main')}
function initLayout(){
 document.querySelectorAll('.dragShield,.dragGhost').forEach(e=>e.remove());
 document.body.classList.remove('dragging');
 try{const v=JSON.parse(localStorage.getItem(LAYOUT_KEY)||'{}');
  if(v.sideW)mainEl().style.setProperty('--sideW',v.sideW+'px');
  if(v.logH)mainEl().style.setProperty('--logH',v.logH+'px');
  if(v.hideSide)mainEl().classList.add('hideSide');
  if(v.hideLogs)mainEl().classList.add('hideLogs');
 }catch(e){}
 const side=$('dragSide'),bottom=$('dragBottom');
 if(side)side.addEventListener('pointerdown',e=>startDrag(e,'side'));
 if(bottom)bottom.addEventListener('pointerdown',e=>startDrag(e,'bottom'));
 window.addEventListener('resize',()=>{const m=mainEl();if(!m)return;const w=parseInt(getComputedStyle(m).getPropertyValue('--sideW'))||300;if(w>Math.floor(window.innerWidth*.45))m.style.setProperty('--sideW',Math.floor(window.innerWidth*.45)+'px')});
}
function startDrag(e,which){
 e.preventDefault();e.stopPropagation();const m=mainEl();const rect=m.getBoundingClientRect();
 const shield=document.createElement('div');shield.className='dragShield';shield.style.cursor=which==='side'?'col-resize':'row-resize';shield.style.pointerEvents='none';
 document.body.appendChild(shield);document.body.classList.add('dragging');
 function move(ev){
  if(which==='side'){
   const maxW=Math.max(180,Math.min(640,Math.floor(window.innerWidth*.45)));
   const w=Math.max(160,Math.min(maxW,ev.clientX-rect.left));
   m.style.setProperty('--sideW',w+'px');
  }else{
   const h=Math.max(90,Math.min(window.innerHeight-rect.top-140,rect.bottom-ev.clientY));
   m.style.setProperty('--logH',h+'px');
  }
 }
 function up(){window.removeEventListener('pointermove',move,true);window.removeEventListener('pointerup',up,true);window.removeEventListener('pointercancel',up,true);window.removeEventListener('blur',up);document.removeEventListener('mouseup',up,true);shield.remove();document.body.classList.remove('dragging');saveLayout()}
 window.addEventListener('pointermove',move,true);window.addEventListener('pointerup',up,true);window.addEventListener('pointercancel',up,true);window.addEventListener('blur',up);document.addEventListener('mouseup',up,true);
}
function saveLayout(){
 const m=mainEl();const cs=getComputedStyle(m);
 const sideW=parseInt(cs.getPropertyValue('--sideW'))||300;
 const logH=parseInt(cs.getPropertyValue('--logH'))||250;
 try{localStorage.setItem(LAYOUT_KEY,JSON.stringify({sideW,logH,hideSide:m.classList.contains('hideSide'),hideLogs:m.classList.contains('hideLogs')}))}catch(e){}
}
function toggleSide(){mainEl().classList.toggle('hideSide');saveLayout()}
function toggleLogs(){mainEl().classList.toggle('hideLogs');saveLayout()}
function toggleFocus(){mainEl().classList.toggle('focus');if(mainEl().classList.contains('focus'))notify('编辑器全屏：Esc 退出');renderEditor()}
// ===== CodeMirror 编辑器：语法高亮 / 行号 / 括号匹配 / 同名变量 / 诊断 =====
let cm=null,diagLine=0,occMarks=[];
const CM_MODES={py:"python",js:"javascript",cpp:"clike",json:{name:"javascript",json:true},md:"markdown",html:"htmlmixed",plain:null};
function langOf(path){
 const p=String(path||'').toLowerCase();
 if(p.endsWith('.py'))return'py';if(/\.(js|mjs|ts)$/.test(p))return'js';
 if(p.endsWith('.json'))return'json';if(/\.(md|markdown)$/.test(p))return'md';
 if(/\.(html|css)$/.test(p))return'html';
 if(/\.(cpp|cc|cxx|h|hpp|hxx|c)$/.test(p))return'cpp';return'plain';
}
function escHtml(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')}
function editorMode(path){return CM_MODES[langOf(path)]||null}
function initEditor(){
 const host=$('cmHost');if(!host||typeof CodeMirror==='undefined')return;
 cm=CodeMirror(host,{value:'',mode:null,lineNumbers:true,lineWrapping:true,
  indentUnit:4,tabSize:4,indentWithTabs:false,styleActiveLine:true,
  matchBrackets:true,autoCloseBrackets:true,highlightSelectionMatches:{minChars:2},
  foldGutter:true,gutters:['CodeMirror-linenumbers','CodeMirror-foldgutter'],
  extraKeys:{Tab:c=>{if(compOpen&&acceptComp())return;
    if(c.somethingSelected()&&c.getSelection().includes('\n')){c.indentSelection('add')}
    else{c.replaceSelection('    ')}},
   'Shift-Tab':c=>c.indentSelection('subtract'),
   'Ctrl-Z':c=>{c.undo();return},
   'Ctrl-Y':c=>{c.redo();return},
   'Ctrl-Shift-Z':c=>{c.redo();return},
   'Ctrl-A':c=>{c.execCommand('selectAll');return},
   'Ctrl-D':c=>{const p=c.getCursor();const line=c.getLine(p.line);
     c.replaceRange('\n'+line,{line:p.line,ch:line.length});},
   'Ctrl-/':c=>{if(c.toggleComment)c.toggleComment();return},
   'Ctrl-F':c=>{c.execCommand('find');return},
   'Ctrl-H':c=>{c.execCommand('replace');return},
   'Ctrl-G':c=>{c.execCommand('jumpToLine');return},
   'Ctrl-S':()=>{saveFile();return},
   'Ctrl-Space':()=>{openCompletion(true);return},
   'Ctrl-N':()=>{moveComp(1);return},
   'Ctrl-P':()=>{moveComp(-1);return},
   Up:()=>{if(compOpen){moveComp(-1);return}return CodeMirror.Pass},
   Down:()=>{if(compOpen){moveComp(1);return}return CodeMirror.Pass},
   Enter:c=>{if(compOpen&&acceptComp())return;c.execCommand('newlineAndIndent')},
   Esc:()=>{if(compOpen){closeComp();return}return CodeMirror.Pass}}});
 cm.on('change',()=>{clearTimeout(diagTimer);diagTimer=setTimeout(checkEditor,350);onEditorChange()});
 cm.on('cursorActivity',()=>{scheduleOccurrences();updateCursorInfo();if(largeDoc)scheduleWordCache()});
 cm.on('blur',()=>{setTimeout(()=>{closeComp();hideSuggest()},150)});
}
function edValue(){return cm?cm.getValue():''}
function edSet(v){if(!cm)return;cm.setValue(v||'');cm.clearHistory();cm.setCursor(0,0);setEditorMode();rebuildWordCache()}
function setEditorMode(){if(cm)cm.setOption('mode',editorMode(currentFile))}
function edReadOnly(flag){if(!cm)return;cm.setOption('readOnly',!!flag);cm.getWrapperElement().style.opacity=flag?'.68':'1'}
function renderEditor(){if(!cm)return;setEditorMode();markDiagLine();highlightOccurrences();cm.refresh()}
function markDiagLine(){
 if(!cm)return;
 const line=(diagLine>0&&diagLine<=cm.lineCount())?diagLine-1:-1;
 if(line===diagLineShown)return;
 if(diagLineShown>=0)cm.removeLineClass(diagLineShown,'background','cm-diag-line');
 diagLineShown=line;
 if(line>=0)cm.addLineClass(line,'background','cm-diag-line');
}
// 同名变量高亮：每次按键全量搜索会拖慢输入，改成 90ms 防抖 + 只搜可视区。
function scheduleOccurrences(){clearTimeout(occTimer);occTimer=setTimeout(highlightOccurrences,90)}
function highlightOccurrences(){
 if(!cm)return;
 occMarks.forEach(m=>{try{m.clear()}catch(e){}});occMarks=[];
 let word=cm.getSelection();
 if(!/^[A-Za-z_$][\w$]*$/.test(word||''))word='';
 if(!word){
  const pos=cm.getCursor();const tok=cm.getTokenAt(pos,true);
  const text=String(tok.string||'');
  const re=/[A-Za-z_$][\w$]*/g;let m;
  while((m=re.exec(text))){const s=tok.start+m.index;if(pos.ch>=s&&pos.ch<=s+m[0].length){word=m[0];break}}
 }
 if(!word||word.length<2)return;
 const vp=cm.getViewport();
 const from={line:Math.max(0,vp.from-30),ch:0};
 const to={line:Math.min(cm.lineCount()-1,vp.to+30),ch:0};
 const cursor=cm.getSearchCursor(word,from,to);let count=0;
 while(count<250&&cursor.findNext()){
  occMarks.push(cm.markText(cursor.from(),cursor.to(),{className:'cm-occ'}));count++;
 }
}
function updateCursorInfo(){
 if(!cm)return;const p=cm.getCursor();
 $('ghostState').textContent=`行 ${p.line+1} · 列 ${p.ch+1}`;
}
// ===== 补全：停顿 400ms、Tab 采纳、Esc 关闭 =====
// ===== 本地补全（不调模型，VS Code 式下拉）=====
const STDLIB_MODULES=["os","sys","json","re","math","random","time","datetime","pathlib","subprocess","typing","collections","itertools","functools","asyncio","dataclasses","enum","logging","unittest","pytest","sqlite3","csv","hashlib","base64","shutil","glob","tempfile","urllib","http","threading","multiprocessing","socket","struct","io","abc","contextlib","weakref","decimal","fractions","statistics","string","textwrap","unicodedata","uuid","zlib","gzip","tarfile","zipfile","platform","getpass","argparse","configparser","difflib","heapq","bisect","array","queue","copy","pprint","traceback","warnings","inspect","importlib","operator","numbers","secrets","hmac","ssl","email","smtplib","ftplib","xml","html","webbrowser"];
const MODULE_ATTRS={
 os:["getcwd","listdir","makedirs","path","environ","remove","rename","stat","system","urandom","walk","sep","linesep"],
 "os.path":["join","dirname","basename","abspath","exists","isdir","isfile","split","splitext","normpath","relpath","getsize"],
 sys:["argv","exit","path","version","platform","stdout","stderr","stdin","modules","executable"],
 json:["dumps","loads","dump","load"],
 re:["match","search","findall","finditer","sub","split","compile","escape","IGNORECASE","MULTILINE","DOTALL"],
 math:["sqrt","ceil","floor","pi","e","log","sin","cos","tan","pow","fabs","inf"],
 time:["time","sleep","monotonic","strftime","localtime","gmtime","perf_counter"],
 datetime:["datetime","date","timedelta","timezone","now","today","strftime","isoformat","timestamp","fromisoformat"],
 random:["random","randint","choice","shuffle","sample","uniform","seed","randrange"],
 collections:["defaultdict","Counter","deque","OrderedDict","namedtuple"],
 itertools:["chain","product","combinations","permutations","groupby","islice","count","cycle","repeat"],
 functools:["partial","reduce","lru_cache","wraps","cached_property"],
 subprocess:["run","Popen","call","check_output","check_call","DEVNULL","PIPE"],
 typing:["Any","Optional","List","Dict","Tuple","Iterable","Callable","Union","Literal","Protocol"],
 logging:["getLogger","info","debug","warning","error","basicConfig","INFO","DEBUG"],
 pytest:["fixture","mark","raises","approx","param","skip","main"],
 asyncio:["run","gather","sleep","create_task","Queue","Lock","Event"],
 dataclasses:["dataclass","field","asdict","astuple","replace"],
 enum:["Enum","IntEnum","auto","Flag"],
 csv:["reader","writer","DictReader","DictWriter"],
 hashlib:["sha256","md5","new"],
 base64:["b64encode","b64decode","urlsafe_b64encode"],
 shutil:["copy","copy2","copytree","rmtree","move","disk_usage","which"],
 glob:["glob","iglob","escape"],
 tempfile:["TemporaryDirectory","NamedTemporaryFile","mkstemp","gettempdir"],
 io:["StringIO","BytesIO","open"],
 threading:["Thread","Lock","Event","Timer","current_thread"],
 socket:["socket","create_connection","gethostname"],
 argparse:["ArgumentParser"],
 string:["ascii_letters","digits","punctuation","Template"],
 statistics:["mean","median","mode","stdev","variance"],
 decimal:["Decimal","getcontext"],
 uuid:["uuid4","uuid1"],
 platform:["system","release","platform","python_version"],
 urllib:["parse","request","error"],
 Path:["exists","is_dir","is_file","read_text","write_text","mkdir","iterdir","glob","rglob","name","parent","stem","suffix","resolve","open","unlink","rename","as_posix"]
};
const TYPE_ATTRS={
 list:["append","clear","copy","count","extend","index","insert","pop","remove","reverse","sort"],
 dict:["clear","copy","fromkeys","get","items","keys","pop","popitem","setdefault","update","values"],
 set:["add","clear","copy","difference","discard","intersection","isdisjoint","issubset","issuperset","pop","remove","symmetric_difference","union","update"],
 tuple:["count","index"],
 str:["capitalize","casefold","center","count","encode","endswith","find","format","index","isalnum","isalpha","isdigit","islower","isspace","isupper","join","ljust","lower","lstrip","partition","replace","rfind","rjust","rpartition","rsplit","rstrip","split","splitlines","startswith","strip","swapcase","title","upper","zfill"],
 int:["bit_length","to_bytes"],
 float:["is_integer","hex"]
};
const PY_BUILTINS=["abs","all","any","ascii","bin","bool","bytearray","bytes","callable","chr","classmethod","complex","delattr","dict","dir","divmod","enumerate","eval","exec","filter","float","format","frozenset","getattr","globals","hasattr","hash","help","hex","id","input","int","isinstance","issubclass","iter","len","list","locals","map","max","memoryview","min","next","object","oct","open","ord","pow","print","property","range","repr","reversed","round","set","setattr","slice","sorted","staticmethod","str","sum","super","tuple","type","vars","zip"];
const KW={
 py:["def","class","return","if","elif","else","for","while","import","from","as","with","try","except","finally","raise","yield","lambda","pass","break","continue","and","or","not","in","is","None","True","False","async","await","global","nonlocal","assert","del"],
 js:["function","const","let","var","return","if","else","for","while","class","new","try","catch","finally","throw","async","await","import","export","from","default","null","true","false","undefined","typeof","instanceof","this"],
 json:["true","false","null"],
 cpp:["include","define","namespace","using","class","struct","public","private","protected","virtual","override","const","static","return","if","else","for","while","switch","case","break","continue","try","catch","throw","new","delete","nullptr","true","false","void","int","double","float","char","bool","auto","template","typename","std"]
};
const SNIP={
 cpp:[{label:"for",text:"for (int i = 0; i < n; ++i) {\n    |\n}"},{label:"class",text:"class | {\npublic:\n    \n};"}],
 py:[{label:"if __name__",text:"if __name__ == \"__main__\":\n    |"},{label:"try",text:"try:\n    |\nexcept Exception as exc:\n    raise"},
     {label:"for",text:"for "},{label:"while",text:"while "},{label:"with",text:"with open() as f:\n    |"}],
 js:[{label:"function",text:"function |() {\n  \n}"},{label:"for",text:"for (let i = 0; i < ; i++) {\n  |\n}"}]
};
let compItems=[],compIndex=0,compOpen=false,compPrefix="",compStart=null;
let diagLineShown=-1,occTimer=null,wordCache=[],wordTimer=null,syntaxCache=null;
function rebuildWordCache(){
 if(!cm)return;
 const freq=new Map();const re=/[A-Za-z_$][\w$]*/g;let m;
 let doc=cm.getValue();
 if(largeDoc){
  const cur=cm.getCursor(),from=Math.max(0,cur.line-400),to=Math.min(cm.lineCount(),cur.line+400);
  doc=cm.getRange({line:from,ch:0},{line:to,ch:0});
 }
 while((m=re.exec(doc))){if(m[0].length>1)freq.set(m[0],(freq.get(m[0])||0)+1)}
 wordCache=[...freq.entries()].sort((a,b)=>b[1]-a[1]).map(([text,f])=>({text,freq:f}));
 syntaxCache=null;
}
function scheduleWordCache(){clearTimeout(wordTimer);wordTimer=setTimeout(rebuildWordCache,300)}
function wordBefore(){
 if(!cm)return{prefix:"",from:{line:0,ch:0}};
 const cur=cm.getCursor();const line=cm.getLine(cur.line)||"";
 let start=cur.ch;
 while(start>0&&/[A-Za-z0-9_$]/.test(line[start-1]))start--;
 return{prefix:line.slice(start,cur.ch),from:{line:cur.line,ch:start}};
}
function docImports(){
 const map={};const names=new Set();
 const lines=cm?cm.getValue().split("\n"):[];
 for(const ln of lines){
  let m=ln.match(/^\s*import\s+([\w.]+)(?:\s+as\s+([\w]+))?/);
  if(m){map[m[2]||m[1]]=m[1];continue}
  m=ln.match(/^\s*from\s+([\w.]+)\s+import\s+(.+)$/);
  if(m){
   const mod=m[1];
   for(const part of m[2].split(",")){
    const mm=part.trim().match(/^([\w]+)(?:\s+as\s+([\w]+))?$/);
    if(!mm)continue;
    names.add(mm[1]);
    if(mm[2])map[mm[2]]=mod+(MODULE_ATTRS[mm[1]]?"":"");
   }
  }
 }
 return{map,names};
}
function docClasses(){
 const classes={};const lines=cm?cm.getValue().split("\n"):[];
 let cur=null;
 for(const ln of lines){
  const c=ln.match(/^(\s*)class\s+([A-Za-z_]\w*)/);
  if(c){cur={name:c[2],indent:c[1].length,members:new Set(),attrs:new Set()};classes[c[2]]=cur;continue}
  if(!cur)continue;
  if(ln.trim()&&ln.match(/^\s*/)[0].length<=cur.indent){cur=null;continue}
  const f=ln.match(/^\s+def\s+([A-Za-z_]\w*)/);if(f)cur.members.add(f[1]);
  const a=ln.match(/self\.([A-Za-z_]\w*)\s*=/);if(a)cur.attrs.add(a[1]);
 }
 return classes;
}
function docAssignments(){
 const map={};const lines=cm?cm.getValue().split("\n"):[];
 for(const ln of lines){
  const m=ln.match(/^\s*([A-Za-z_]\w*)\s*=\s*(.+)$/);
  if(!m)continue;
  const v=m[2].trim();
  if(/^\[/.test(v))map[m[1]]={type:"list"};
  else if(/^\{/.test(v))map[m[1]]={type:"dict"};
  else if(/^(?:f?["'])/.test(v))map[m[1]]={type:"str"};
  else if(/^(?:list|dict|set|tuple|str|int|float)\(/.test(v))map[m[1]]={type:v.split("(")[0]};
  else if(/^[A-Za-z_]\w*\(/.test(v))map[m[1]]={type:v.split("(")[0]};
  else if(/^\d+\.\d/.test(v))map[m[1]]={type:"float"};
  else if(/^\d/.test(v))map[m[1]]={type:"int"};
 }
 return map;
}
function getSyntax(){
 if(!syntaxCache)syntaxCache={imports:docImports(),classes:docClasses(),assigns:docAssignments()};
 return syntaxCache;
}
function resolveAttributes(name){
 const syn=getSyntax();const imports=syn.imports;
 if(imports.map[name]){const mod=imports.map[name];return MODULE_ATTRS[mod]||[]}
 if(imports.names.has(name)&&MODULE_ATTRS[name])return MODULE_ATTRS[name];
 if(name==="self"){
  const classes=syn.classes;const cur=cm.getCursor();
  let best=null;const lines=cm.getValue().split("\n");
  for(let i=cur.line;i>=0;i--){const m=lines[i].match(/^\s*class\s+([A-Za-z_]\w*)/);if(m&&classes[m[1]]){best=classes[m[1]];break}}
  return best?[...best.members,...best.attrs]:[];
 }
 const classes=syn.classes;
 if(classes[name])return [...classes[name].members,...classes[name].attrs];
 const assign=syn.assigns[name];
 if(assign&&TYPE_ATTRS[assign.type])return TYPE_ATTRS[assign.type];
 if(assign&&classes[assign.type])return [...classes[assign.type].members,...classes[assign.type].attrs];
 if(pyLib.modules.includes(name)){
  if(!pyLib.attrs[name])ensurePyAttrs(name);
  return pyLib.attrs[name]||[];
 }
 if(MODULE_ATTRS[name])return MODULE_ATTRS[name];
 return null;
}
function localNames(){
 const cur=cm.getCursor();const lines=cm.getValue().split("\n");
 let defLine=-1,defIndent=-1,params="";
 for(let i=cur.line;i>=0;i--){
  const m=lines[i].match(/^(\s*)def\s+[A-Za-z_]\w*\s*\(([^)]*)/);
  if(m){defLine=i;defIndent=m[1].length;params=m[2];break}
 }
 const names=new Set();
 if(params)params.split(",").map(s=>s.trim().split(/[:=]/)[0].replace(/^\*+/,"").trim()).filter(Boolean).forEach(n=>names.add(n));
 if(defLine>=0){
  for(let i=defLine+1;i<lines.length;i++){
   const ln=lines[i];
   if(ln.trim()&&ln.match(/^\s*/)[0].length<=defIndent)break;
   const a=ln.match(/^\s*([A-Za-z_]\w*)\s*(?::[^=\n]+)?=(?!=)/);if(a)names.add(a[1]);
   const f=ln.match(/^\s*for\s+([A-Za-z_]\w*)/);if(f)names.add(f[1]);
  }
 }
 return names;
}
function candidates(prefix){
 if(!cm)return[];
 const cur=cm.getCursor();
 const tok=cm.getTokenAt(cur,true);
 if(/string|comment/.test(tok.type||""))return[];
 const line=cm.getLine(cur.line)||"";
 const info=wordBefore();
 const before=line.slice(0,info.from.ch);
 const prevChar=before.slice(-1);
 const lang=langOf(currentFile);
 const seen=new Set();const items=[];
 const add=(text,kind,extra)=>{
  if(!text||seen.has(text)||text===prefix||!text.toLowerCase().startsWith(prefix.toLowerCase()))return;
  seen.add(text);items.push(Object.assign({text,kind},extra||{}));
 };
 const rank=i=>({local:0,import:1,word:2,attr:3,module:4,builtin:5,keyword:6,snippet:7}[i.kind]||9)*1000
  +(i.text.startsWith(prefix)?0:400)-(i.freq||0);
 const done=()=>items.sort((a,b)=>rank(a)-rank(b)).slice(0,12);
 if(prevChar==="."){
  const recv=before.slice(0,-1).match(/([A-Za-z_$][\w$]*)\s*$/);
  if(!recv)return[];                      // 不知道对象类型就不补，避免乱猜
  const attrs=resolveAttributes(recv[1]);
  if(!attrs)return[];
  attrs.forEach(a=>add(a,"attr"));
  return done();
 }
 const fromImport=before.match(/^\s*from\s+([\w.]+)\s+import\s+/);
 if(fromImport){const mod=fromImport[1].split(".").pop();(MODULE_ATTRS[mod]||[]).forEach(a=>add(a,"module"));return done()}
 if(/^\s*import\s+[\w.,\s]*$/.test(before)||/^\s*from\s+[\w.]*$/.test(before)){
  STDLIB_MODULES.forEach(m=>add(m,"module"));return done();
 }
 const isStatement=/^\s*$/.test(before);
 for(const n of localNames())add(n,"local");
 const imports=getSyntax().imports;
 imports.names.forEach(n=>add(n,"import"));
 Object.keys(imports.map).forEach(n=>add(n,"import"));
 if(!wordCache.length)rebuildWordCache();
 wordCache.forEach(w=>{if((KW[lang]||[]).includes(w.text))return;add(w.text,"word",{freq:w.freq})});
 PY_BUILTINS.forEach(b=>add(b,"builtin"));
 if(isStatement){
  (KW[lang]||[]).forEach(k=>add(k,"keyword"));
  (SNIP[lang]||[]).forEach(s=>add(s.label,"snippet",s));
 }
 return done();
}
function closeComp(){compOpen=false;const box=$("compList");if(box)box.style.display="none"}
function renderComp(){
 const box=$("compList");if(!box||!cm)return;
 const p=cm.cursorCoords(null,"window");
 box.style.left=Math.min(Math.max(8,p.left),window.innerWidth-380)+"px";
 const h=Math.min(compItems.length*27+8,270);
 box.style.top=(p.bottom+4+h>window.innerHeight-36?Math.max(8,p.top-h-4):p.bottom+4)+"px";
 box.innerHTML=compItems.map((it,i)=>{
  const head=it.text.slice(0,compPrefix.length),rest=it.text.slice(compPrefix.length);
  const icon=({word:"W",local:"V",import:"I",attr:"M",module:"M",builtin:"B",keyword:"K",snippet:"S"})[it.kind]||"W";
  return `<div class="item${i===compIndex?" on":""}" data-i="${i}"><span class="ico">${icon}</span><span class="txt"><span class="hit">${escHtml(head)}</span>${escHtml(rest)}</span><span class="kind">${it.kind}</span></div>`;
 }).join("");
 box.style.display="block";
}
function openCompletion(manual){
 if(!cm||(typeof state!=="undefined"&&state.running))return closeComp();
 const info=wordBefore();
 if(!manual&&!info.prefix)return closeComp();
 const items=candidates(info.prefix);
 if(!items.length)return closeComp();
 compItems=items;compIndex=0;compPrefix=info.prefix;compStart=info.from;compOpen=true;renderComp();
}
function moveComp(delta){
 if(!compOpen)return;
 compIndex=(compIndex+delta+compItems.length)%compItems.length;renderComp();
}
function acceptComp(){
 if(!compOpen||!compItems.length)return false;
 const item=compItems[compIndex];
 let text=item.insert||item.text,caret=-1;
 const bar=text.indexOf("|");
 if(bar>=0){text=text.slice(0,bar)+text.slice(bar+1);caret=bar}
 cm.replaceRange(text,compStart,cm.getCursor());
 if(caret>=0){
  const upto=text.slice(0,caret);const lines=upto.split("\n");
  cm.setCursor({line:compStart.line+lines.length-1,
   ch:lines.length===1?compStart.ch+lines[0].length:lines[lines.length-1].length});
 }
 closeComp();return true;
}
function onEditorChange(){
 if(cm&&diagLineShown>=0){cm.removeLineClass(diagLineShown,'background','cm-diag-line');diagLineShown=-1}
 scheduleWordCache();
 if(!cm)return;
 const cur=cm.getCursor();const line=cm.getLine(cur.line)||"";
 const ch=line[cur.ch-1]||"";
 if(/[A-Za-z0-9_$]/.test(ch)||ch==="."){
  // 已经打开就原地过滤，不关掉再开 —— 否则每敲一个字符都闪一下。
  if(compOpen)openCompletion(false);else requestAnimationFrame(()=>openCompletion(ch==="."));
 }else closeComp();
}
$("compList").addEventListener("mousedown",e=>{
 const el=e.target.closest(".item");if(!el)return;
 e.preventDefault();compIndex=Number(el.dataset.i);acceptComp();
});
$("aiBody").addEventListener("click",e=>{
 const btn=e.target.closest("[data-apply]");if(!btn)return;
 e.preventDefault();applyEdits();
});// ===== 自纠错：解释 / 修复建议（人工触发） =====
async function assist(mode){
 if(!currentFile)return notify('先选择一个文件');
 // 有选区就只解释选中的那段 —— 长文件整篇发过去容易超时 / 被截断。
 const sel=cm?cm.getSelection():'';
 const code=(sel&&sel.trim())?sel:edValue();
 if(!code.trim())return notify('文件是空的');
 renderAi('<span class="hint">正在查找相关代码并请求模型…</span>');
 try{
  const line=cm?cm.getCursor().line+1:0;
  const d=await post('/api/assist',{mode,code,path:currentFile,diagnostics:$('diag').textContent,line});
  const text=String(d.text||'').trim();
  const rng=d.range?`<div class="hint">已抽取第 ${d.range[0]}–${d.range[1]} 行（长文件只发相关片段）</div>`:'';
  if(!text){renderAi('<span class="err">模型没有返回内容（可能超时或被截断）。请重试，或先选中要解释的片段。</span>');return}
  if(mode==='fix'&&d.edits&&d.edits.length){
   window.__fixEdits=d.edits;
   const note=(String(text).match(/"note"\s*:\s*"((?:\\.|[^"\\])*)"/)||[])[1]||'给出局部修改';
   let html='<div>'+markdownish(note)+'</div><div class="hint">命中 '+d.edits.length+' 处，只改这些片段：</div>';
   d.edits.forEach((e,i)=>{html+='<div class="cmd">'+(i+1)+'. '+escHtml(String(e.old).slice(0,100))+'</div>'});
   html+=`<div><button class="primary" data-apply="1">应用修改（${d.edits.length} 处）</button></div>`;
   renderAi(rng+html);
  }else{
   renderAi(rng+'<div>'+markdownish(text)+'</div>');
   const m=/```[a-zA-Z]*\n([\s\S]*?)```/.exec(text);
   if(mode==='fix'&&m){
    window.__fixCode=m[1];
    renderAi(rng+'<div>'+markdownish(text)+'</div><div><button onclick="applyFix()">插入建议代码（不动其它行）</button></div>');
   }
  }
  if(d.tokens)$('ghostState').textContent='本次 '+d.tokens+' token';
 }catch(e){renderAi('<span class="err">'+escHtml(e.message)+'</span>')}
}
function dockNote(text){
 const body=$('aiBody');if(!body)return;
 const d=document.createElement('div');d.className='hint';d.textContent=text;
 d.style.marginTop='6px';body.appendChild(d);body.scrollTop=body.scrollHeight;
}
function applyEdits(){
 const edits=window.__fixEdits||[];
 if(!cm||!edits.length){dockNote('没有可应用的修改。');return}
 const doc=cm.getValue();
 const jobs=[];let miss=0;
 for(const e of edits){
  const old=String(e.old||'').replace(/\r\n/g,'\n');
  const neu=String(e.new||'').replace(/\r\n/g,'\n');
  if(!old){miss++;continue}
  const idx=doc.indexOf(old);
  if(idx<0||doc.indexOf(old,idx+1)>=0){miss++;continue}   // 未找到或匹配不唯一
  jobs.push({idx,old,neu});
 }
 if(!jobs.length){
  dockNote(`没有匹配到可替换的片段（${edits.length} 条建议都没找到唯一原文，可能文件已改过）。`);
  return;
 }
 jobs.sort((a,b)=>b.idx-a.idx);   // 从后往前改，避免偏移
 let done=0;
 for(const j of jobs){
  cm.replaceRange(j.neu,cm.posFromIndex(j.idx),cm.posFromIndex(j.idx+j.old.length));
  done++;
 }
 window.__fixEdits=[];
 dockNote(`已修改 ${done} 处${miss?`，跳过 ${miss} 处（未找到或匹配不唯一）`:''}。记得 Ctrl+S 保存。`);
 checkEditor();
}
function applyFix(){
 const code=window.__fixCode;if(!code||!cm)return;
 // 有选区就替换选区，没有就插到光标处 —— 绝不整文件覆盖。
 if(cm.somethingSelected())cm.replaceSelection(code);else cm.replaceRange(code,cm.getCursor());
 hideSuggest();notify('已插入建议代码（记得保存）');
}
function showSuggest(html){const box=$('suggest');if(!box)return;box.innerHTML=html;box.style.display='block'}
function hideSuggest(){const box=$('suggest');if(box)box.style.display='none'}
// ===== 右侧 AI / 运行面板（不挡代码）=====
const DOCK_KEY='forgehand-dock';
function dockEl(){return $('aiDock')}
function openDock(kind){if(!dockEl())return;dockEl().classList.add('on');$('dockDrag').classList.add('on');showDock(kind);if(cm)setTimeout(()=>cm.refresh(),40)}
function closeDock(){if(!dockEl())return;dockEl().classList.remove('on');$('dockDrag').classList.remove('on');if(cm)setTimeout(()=>cm.refresh(),40)}
function showDock(kind){
 if(!$('aiBody'))return;
 const ai=kind==='ai',run=kind==='run',chat=kind==='chat';
 $('dockTabAI').classList.toggle('on',ai);$('dockTabRun').classList.toggle('on',run);
 $('dockTabChat').classList.toggle('on',chat);
 $('aiBody').style.display=ai?'block':'none';
 $('runBody').style.display=run?'block':'none';
 $('chatBody').style.display=chat?'flex':'none';
}
async function refreshTrace(force){
 if(document.hidden)return;
 const box=$('traceFeed');if(!box)return;
 if(!selectedTask){box.innerHTML='<p class="mut">先在左侧选一个任务。</p>';return}
 try{
  const d=await api('/api/trace?task_id='+encodeURIComponent(selectedTask));
  const steps=(d.steps||[]).filter(s=>s.step==='tool_result');
  if(!steps.length){box.innerHTML='<p class="mut">这个任务还没有执行记录。点「运行」后，这里会逐步出现。</p>';if(force)notify('暂无执行记录');return}
  box.innerHTML=steps.slice(-60).map(s=>{
   const args=s.args||{};const file=args.path||args.file||args.command||'';
   const intent=(s.intent||'').trim();const ok=!s.failed;
   const icon=/TEST|VERIFY/i.test(s.tool||'')?'🧪':(/WRITE|PATCH/i.test(s.tool||'')?'✍️':(/READ|LIST/i.test(s.tool||'')?'📖':'🛠️'));
   const pretty=JSON.stringify(args,null,2);const out=String(s.output||'').slice(0,6000);
   return `<details class="traceStep"><summary><span class="traceIco">${icon}</span><span class="traceTool">${esc(s.tool||'tool')}</span><span class="traceIntent">${esc(intent||file||'执行一步')}</span><span class="sp"></span><span class="${ok?'traceOk':'traceBad'}">${ok?'完成':'失败'}</span><span class="mut">${s.elapsed_ms||0}ms</span></summary><div class="traceBody"><div class="mut">意图：${esc(intent||'（模型未写说明）')}</div><div class="mut">参数：</div><pre class="tracePre">${esc(pretty)}</pre><div class="mut">输出：</div><pre class="tracePre">${esc(out||'（空）')}</pre></div></details>`;
  }).join('');
  if(force)notify('轨迹已刷新');
 }catch(e){box.innerHTML='<p class="mut">读取轨迹失败：'+esc(e.message)+'</p>'}
}
async function recheckTask(id){try{const d=await post('/api/recheck',{task_id:id});if(d.passed){notify('外部验收通过，任务已收尾')}else{notify('仍未通过：'+(d.output||'').slice(0,120))}await refreshState();await selectTask(id)}catch(e){alert('重新验收失败：'+e.message)}}
let diffTask="";
function renderDiffLine(line){const cls=line.startsWith("+")&&!line.startsWith("+++")?"add":(line.startsWith("-")&&!line.startsWith("---")?"del":"meta");return `<span class="diffLine ${cls}">${esc(line)}</span>`}
async function showDiff(id){try{const d=await api('/api/diff?task_id='+encodeURIComponent(id));diffTask=id;const files=d.files||[];if(!files.length){$('diffBody').innerHTML='<p class="mut">这个任务没有可展示的基线改动（可能是旧任务，基线功能之后才启用）。</p>'}else{$('diffBody').innerHTML=files.map(f=>`<div class="diffFile"><b>${esc(f.path)} · ${esc(f.status)}</b><pre>${String(f.diff||'').split('\n').map(renderDiffLine).join('')}</pre></div>`).join('')}$('diffModal').classList.add('on')}catch(e){alert('读取 Diff 失败：'+e.message)}}
function closeDiff(){$('diffModal').classList.remove('on')}
async function rejectDiff(){if(!diffTask)return;if(!confirm('拒绝本次改动并回滚到任务开始前的基线？'))return;try{const d=await post('/api/diff-reject',{task_id:diffTask});notify('已回滚：'+(d.restored||[]).join('、'));closeDiff();await refreshState();await loadFiles()}catch(e){alert('回滚失败：'+e.message)}}
async function showReview(id){try{const d=await api('/api/review?task_id='+encodeURIComponent(id));const r=d.review;if(!r){$('reviewBody').textContent='这个任务还没有 Reviewer 报告（单 Agent 任务或尚未跑到审核）。'}else{const fs=(r.findings||[]).map(f=>`[${f.severity}] ${f.file}${f.line?':'+f.line:''}\n  ${f.comment||''}`).join('\n');$('reviewBody').textContent=`结论：${r.verdict}\n覆盖：${r.coverage}\n分片：${r.chunks_reviewed||0}/${r.chunks_total||0}\n\n${r.summary||''}\n\n${fs||'没有具体意见'}\n\n${r.verify_output||''}`}$('reviewModal').classList.add('on')}catch(e){alert('读取审核报告失败：'+e.message)}}
function closeReview(){$('reviewModal').classList.remove('on')}
async function analyzeProject(){
 try{const d=await api('/api/project-map');$('mapBody').textContent=d.markdown||'项目为空';$('mapModal').classList.add('on')}
 catch(e){alert('项目体检失败：'+e.message)}
}
function closeMap(){$('mapModal').classList.remove('on')}
function useMap(){closeMap();if($('newInstruction')){$('newInstruction').value='先阅读项目入口、相关测试和现有结构，说明你准备改哪里，再动手；不要重写整个项目。\n\n我的需求：';$('newTitle').value='修改已有项目';focusNewTask();notify('已填入接手项目的任务指令，可继续补充')}}
let sparkRaf=0,sparkParts=[],heroSubTimer=0;
function sizeSparks(){const c=$('fhSparks');if(!c)return;const r=c.getBoundingClientRect();c.width=Math.max(1,Math.floor(r.width));c.height=Math.max(1,Math.floor(r.height));}
function startSparks(){
 const c=$('fhSparks');if(!c||sparkRaf)return;if(window.matchMedia&&window.matchMedia('(prefers-reduced-motion:reduce)').matches)return;
 sizeSparks();const ctx=c.getContext('2d');const spawn=()=>{sparkParts=[];for(let i=0;i<36;i++)sparkParts.push({x:c.width*(.18+Math.random()*.42),y:c.height*(.3+Math.random()*.5),vx:(Math.random()-.5)*.35,vy:-.25-Math.random()*.65,life:40+Math.random()*90,max:80+Math.random()*90,r:.6+Math.random()*1.5})};
 spawn();const acc=getComputedStyle(document.body).getPropertyValue('--acc').trim()||'#f59e0b';
 const tick=()=>{ctx.clearRect(0,0,c.width,c.height);ctx.globalCompositeOperation='lighter';for(const p of sparkParts){p.x+=p.vx;p.y+=p.vy;p.vy*=.996;p.life--;if(p.life<=0){p.x=c.width*(.18+Math.random()*.42);p.y=c.height*(.45+Math.random()*.35);p.vx=(Math.random()-.5)*.35;p.vy=-.25-Math.random()*.65;p.life=p.max=70+Math.random()*80}p.r=p.r||1;ctx.globalAlpha=Math.max(0,p.life/p.max);ctx.fillStyle=acc;ctx.beginPath();ctx.arc(p.x,p.y,p.r,0,6.283);ctx.fill()}ctx.globalAlpha=1;sparkRaf=requestAnimationFrame(tick)};tick();
}
function stopSparks(){if(sparkRaf){cancelAnimationFrame(sparkRaf);sparkRaf=0}const c=$('fhSparks');if(c){const ctx=c.getContext('2d');ctx&&ctx.clearRect(0,0,c.width,c.height)}}
function initHeroDynamics(){
 const hero=$('fhHero');if(!hero)return;
 hero.onmousemove=e=>{const r=hero.getBoundingClientRect();const x=(e.clientX-r.left)/r.width-.5;const y=(e.clientY-r.top)/r.height-.5;hero.style.setProperty('--mx',(x*14).toFixed(1)+'px');hero.style.setProperty('--my',(y*8).toFixed(1)+'px')};
 hero.onmouseleave=()=>{hero.style.setProperty('--mx','0px');hero.style.setProperty('--my','0px')};
 if(!heroSubTimer){const subs=['选一个项目，写清标题和指令；生成、运行、验收、说明都在一个工作台里完成。','改已有项目时先做结构体检；AI 会用 search_project 先定位，再小步修改。','跑完在「对话」看说明，在「执行轨迹」看每一步；预算在右下角 ⚒️ 看。'];let i=0;heroSubTimer=setInterval(()=>{const el=$('fhHeroSub');if(!el)return;el.classList.add('fade');setTimeout(()=>{i=(i+1)%subs.length;el.textContent=subs[i];el.classList.remove('fade')},220)},7000)}
 startSparks();
}
async function refreshLive(){
 const live=$('fhLive');if(!live)return;
 const tasks=state.tasks||[];let run=tasks.find(t=>t.status==='in_progress')||tasks.find(t=>t.id===selectedTask);
 if(run){live.classList.add('running');$('fhLiveTitle').textContent=run.title;$('fhLiveMeta').textContent=`${run.id} · ${run.status} · ${fmtK(run.spent_tokens||0)} token`;}
 else{live.classList.remove('running');$('fhLiveTitle').textContent='工作台待命';$('fhLiveMeta').textContent='选一个任务开始，或点「新建任务」';$('fhLiveSteps').innerHTML='<span class="mut">运行时的搜索、读写、测试步骤会实时出现在这里。</span>';return}
 try{const d=await api('/api/trace?task_id='+encodeURIComponent(run.id));const steps=(d.steps||[]).filter(s=>s.step==='tool_result').slice(-3);if(steps.length)$('fhLiveSteps').innerHTML=steps.map(s=>`<span class="fh-live-step"><em>${esc(s.tool||'tool')}</em>${esc((s.intent||'').slice(0,50))}</span>`).join('')}
 catch(e){}
}
function refreshHome(){
 if(!$('fhProject'))return;const tasks=state.tasks||[];const done=tasks.filter(t=>t.status==='done').length;
 const running=tasks.filter(t=>t.status==='in_progress').length;const pn=(state.project||'').replace(/[\\/]+$/,'').split(/[\\/]/).pop()||'未打开';
 $('fhProject').textContent=pn;$('fhTasks').textContent=String(tasks.length);$('fhRunning').textContent='进行中 '+running;
 $('fhDone').textContent=tasks.length?Math.round(done/tasks.length*100)+'%':'—';
 $('fhTokens').textContent=fmtK((state.cost||{}).total_tokens||0);initHeroDynamics();refreshLive();
 const recent=tasks.slice(-3).reverse();const box=$('fhRecent');
 box.innerHTML=recent.length?recent.map(t=>{
  const cls=t.status==='done'?'done':(t.status==='blocked'?'blocked':(t.status==='in_progress'?'running':''));
  return `<div class="fh-task" onclick="openChat('${esc(t.id)}')"><span class="fh-task__dot fh-task__dot--${cls}"></span><span class="fh-task__body"><span class="fh-task__title">${esc(t.title)}</span><span class="fh-task__time">${esc(t.id)} · ${esc(t.status)}</span></span></div>`;
 }).join(''):'<p class="fh-empty">还没有任务。写一句标题和指令，点「运行」。</p>';
}
function startTemplate(title,instruction){if($('newTitle'))$('newTitle').value=title;if($('newInstruction'))$('newInstruction').value=instruction;focusNewTask();notify('已填入模板，可修改后点「新建任务」')}
let chatTask="",chatHistory=[],chatThread=[],chatSessionId="",chatSessions=[],chatSkills=[];
function chatAdd(role,text){
 chatThread.push({role,content:String(text||'')});
 const dock=$('chatMsgs');
 if(dock){
  const el=document.createElement('div');el.className='chatMsg '+role;
  const who=document.createElement('div');who.className='chatWho';
  who.textContent=role==='user'?'你':'锻匠';
  const body=document.createElement('div');body.innerHTML=role==='assistant'?markdownish(text):esc(text);
  el.appendChild(who);el.appendChild(body);dock.appendChild(el);dock.scrollTop=dock.scrollHeight;
 }
 const box=$('fullChatMsgs');
 if(box){
  const row=document.createElement('div');row.className='msgRow '+role;
  const av=document.createElement('div');av.className='msgAvatar';av.textContent=role==='user'?'我':'⚒';
  const bubble=document.createElement('div');bubble.className='msgBubble';
  bubble.innerHTML=role==='assistant'?markdownish(text):esc(text).replace(/\n/g,'<br>');
  if(role==='assistant'){
   const tools=document.createElement('div');tools.className='msgTools';
   const copy=document.createElement('button');copy.textContent='复制';copy.onclick=()=>{try{navigator.clipboard.writeText(text);copy.textContent='已复制'}catch(e){}};
   tools.appendChild(copy);bubble.appendChild(tools);
  }
  row.appendChild(av);row.appendChild(bubble);box.appendChild(row);
  const sc=box.closest('.chatScroll');if(sc)sc.scrollTop=sc.scrollHeight;
  const w=$('chatWelcome');if(w)w.style.display='none';
 }
}
async function syncChatTask(id,status){
 if(!id)return;
 const st=(state.tasks||[]).find(x=>x.id===id)||{};
 if($('fullChatTitle'))$('fullChatTitle').textContent=st.title||id;
 if($('fullChatMeta'))$('fullChatMeta').textContent=`${id} · ${status||st.status||''} · 可以追问，也可以去详情页「继续修改」`;
 if(chatTask!==id){chatSessionId='';chatTask=id;chatHistory=[];chatThread=[];for(const bid of ['chatMsgs','fullChatMsgs']){if($(bid))$(bid).innerHTML=''}}
 renderChatConvs();
 if(chatHistory.some(x=>x.kind==='summary'))return;
 if(status!=='done'&&status!=='blocked'){
  if(!chatHistory.length){chatHistory.push({kind:'intro'});chatAdd('assistant',`已选择任务「${st.title||id}」。当前状态：${status||st.status||''}。你可以直接追问，或去详情页继续修改。`)}
  return;
 }
 try{
  const d=await api('/api/task-summary?task_id='+encodeURIComponent(id));
  chatHistory.push({kind:'summary'});chatAdd('assistant',d.markdown||'（无完成说明）');
  const sc=$('fullChatMsgs')&&$('fullChatMsgs').closest('.chatScroll');if(sc)sc.scrollTop=0;
 }catch(e){}
}
async function loadChats(){try{const d=await api('/api/chats');chatSessions=d.chats||[];renderChatConvs()}catch(e){}}
let convOpen={};
function convTaskRow(t,child){
 return `<div class="convItem ${child?'convChild':''} ${t.id===chatTask?'on':''}" onclick="openChat('${esc(t.id)}')"><span class="dot ${esc(t.status)}"></span><span>${esc(t.title||t.id)}</span></div>`;
}
function convGroup(t,tasks,visible){
 const kids=tasks.filter(x=>x.parent===t.id&&visible.has(x.id));
 const active=t.id===chatTask||kids.some(k=>k.id===chatTask);
 const open=convOpen[t.id]===undefined?active:convOpen[t.id];
 const body=kids.map(k=>k.parent&&tasks.some(x=>x.id===k.id&&x.parent===k.id)?convGroup(k,tasks,visible):convTaskRow(k,true)).join('');
 if(!kids.length)return convTaskRow(t,false);
 return `<details class="convGroup" ${open?'open':''} ontoggle="convOpen['${esc(t.id)}']=this.open"><summary class="convSummary ${active?'on':''}" onclick="openChat('${esc(t.id)}')"><span class="dot ${esc(t.status)}"></span><span>${esc(t.title||t.id)}</span></summary>${body}</details>`;
}
function renderChatConvs(){
 const box=$('chatConvList');if(!box)return;
 const q=(($('chatConvSearch')&&$('chatConvSearch').value)||'').toLowerCase();
 const chats=chatSessions.filter(c=>!q||String(c.title||'').toLowerCase().includes(q));
 const all=(state.tasks||[]);
 const matched=all.filter(t=>!q||String(t.title||'').toLowerCase().includes(q)||String(t.id||'').toLowerCase().includes(q));
 const visible=new Set(matched.map(t=>t.id));
 let changed=true;while(changed){changed=false;for(const t of all){if(t.parent&&visible.has(t.id)&&!visible.has(t.parent)){visible.add(t.parent);changed=true}}}
 const rows=all.filter(t=>visible.has(t.id)&&(!t.parent||!visible.has(t.parent))).reverse().map(t=>convGroup(t,all,visible)).join('');
 const chatRows=chats.map(c=>`<div class="convItem ${c.id===chatSessionId?'on':''}" onclick="openChatSession('${esc(c.id)}')"><span class="dot"></span><span>${esc(c.title||'新对话')}</span></div>`).join('');
 box.innerHTML=(chatRows+rows)||'<div class="mut" style="font-size:11px;padding:8px">还没有对话</div>';
}
async function openChatSession(id){
 try{const d=await api('/api/chat/history?chat_id='+encodeURIComponent(id));const c=d.chat;if(!c)return;
  chatSessionId=id;chatTask='';chatHistory=[];chatThread=[];
  for(const bid of ['chatMsgs','fullChatMsgs']){if($(bid))$(bid).innerHTML=''}
  if($('fullChatTitle'))$('fullChatTitle').textContent=c.title||'对话';
  if($('fullChatMeta'))$('fullChatMeta').textContent='通用对话 · 本地保存';
  for(const m of (c.messages||[]))chatAdd(m.role,m.content);
  const w=$('chatWelcome');if(w)w.style.display=(c.messages||[]).length?'none':'';
  renderChatConvs();showTab('chat');setTimeout(()=>{const el=$('fullChatInput');if(el)el.focus()},60);
 }catch(e){alert('读取对话失败：'+e.message)}
}
function maybeHashChat(){if(location.hash!=='#chat')return;showTab('chat');setTimeout(()=>{const t=(state.tasks||[]).find(x=>x.status==='done')||(state.tasks||[])[0];if(t)openChat(t.id);else newChat()},500)}
async function newChat(){
 chatTask='';chatHistory=[];chatThread=[];
 for(const bid of ['chatMsgs','fullChatMsgs']){if($(bid))$(bid).innerHTML=''}
 chatSessionId='';
 try{const d=await post('/api/chats',{title:'新对话'});chatSessionId=d.id;chatSessions.unshift({id:d.id,title:d.title||'新对话'});}catch(e){}
 if($('fullChatTitle'))$('fullChatTitle').textContent='新对话';
 if($('fullChatMeta'))$('fullChatMeta').textContent='直接问，或从左侧选一个任务';
 const w=$('chatWelcome');if(w)w.style.display='';
 renderChatConvs();showTab('chat');setTimeout(()=>{const el=$('fullChatInput');if(el)el.focus()},60);
}
let workStart=0,tickTimer=null,workHold=false;
function setWorking(on,label,hold){
 const el=$('chatWorking');if(!el)return;
 if(on&&hold)workHold=true;if(!on)workHold=false;
 el.classList.toggle('on',!!on);
 if(label&&$('chatWorkingText'))$('chatWorkingText').textContent=label;
 if(on&&!workStart){workStart=Date.now();clearInterval(tickTimer);tickTimer=setInterval(()=>{if($('chatElapsed'))$('chatElapsed').textContent=Math.floor((Date.now()-workStart)/1000)+'s'},1000)}
 if(!on){workStart=0;clearInterval(tickTimer);tickTimer=null;if($('chatElapsed'))$('chatElapsed').textContent='0s'}
}
async function sendAsTask(){
 const input=$('fullChatInput');const text=(input&&input.value||'').trim();if(!text)return;
 const title=text.split('\n')[0].slice(0,30)||'新任务';
 try{
  const d=await post('/api/tasks',{title,profile:'',instruction:text});
  await post('/api/run',{task_id:d.id,mode:'run'});
  input.value='';autoGrowChat(input);chatAdd('assistant',`已发起任务「${title}」。执行中会在上方显示进度，完成后这里会给出说明。`);
  setWorking(true,'任务已启动，锻匠正在执行…');await refreshState();await selectTask(d.id);showTab('chat');
 }catch(e){chatAdd('assistant','发起任务失败：'+e.message)}
}
async function sendChat(){
 const full=$('paneChat')&&$('paneChat').classList.contains('on');
 const input=full?$('fullChatInput'):$('chatInput');
 const text=(input&&input.value||'').trim();if(!text)return;
 if(text.startsWith('/task ')){input.value=text.slice(6);sendAsTask();return}
 input.value='';const history=chatThread.slice(-20);chatAdd('user',text);
 try{const body=chatSessionId&&!chatTask?{chat_id:chatSessionId,message:text}:{task_id:chatTask,message:text,history,skills:chatSkills};const d=await post('/api/chat',body);chatAdd('assistant',d.reply||'（没有返回）');if(d.chat_id){chatSessionId=d.chat_id;loadChats()}}
 catch(e){chatAdd('assistant','连接失败：'+e.message)}
}
async function openChat(id){try{if(id&&id!==selectedTask)await selectTask(id);showTab('chat');setTimeout(()=>{const el=$('fullChatInput');if(el)el.focus()},80)}catch(e){alert(e.message)}}
async function refreshBalance(force){
 if(document.hidden)return;
 try{
  const d=await post('/api/balance',{task_id:selectedTask||''});
  const b=d.balance||{};const cur=b.currency||'CNY';
  const used=Number(d.task_tokens||0),lim=Number(d.task_limit||0),left=Number(d.task_remaining||0);
  let html=`余额 <b>¥${Number(b.total||0).toFixed(2)}</b> ${cur}<br>今日已用 ¥${Number(d.today_used||0).toFixed(2)}`;
  if(lim)html+=`<br>本次 token <b>${used.toLocaleString()}</b> / ${lim.toLocaleString()}<br>剩余 <b>${left.toLocaleString()}</b> token`;
  if(!d.ok)html+=`<br><span class="warn">余额接口：${esc(d.error||'失败')}</span>`;
  $('whaleBody').innerHTML=html;
  if(force)notify('余额已刷新');
 }catch(e){$('whaleBody').textContent='余额读取失败：'+e.message}
}
function toggleWhale(){const b=$('whaleBubble');const on=b.classList.toggle('on');if(on)refreshBalance(false)}
function autoGrowChat(el){el.style.height='auto';el.style.height=Math.min(el.scrollHeight,240)+'px'}
function chatKey(e){if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendChat()}}
function quickChat(text){if($('fullChatInput')){$('fullChatInput').value=text;sendChat()}}
async function shellMenu(action){try{const d=await post('/api/shell-menu',{action});notify(action==='register'?('已注册右键菜单：'+d.count+' 种文件'):('已移除：'+d.removed))}catch(e){alert(e.message)}}
let pluginToken="";
async function openPlugins(){ $('pluginModal').classList.add('on'); await loadPlugins(); await loadDsh(); }
function closePlugins(){ $('pluginModal').classList.remove('on') }
async function loadPlugins(){
 try{const d=await api('/api/plugin-market');const rows=d.plugins||[];const box=$('pluginList');
  box.innerHTML=rows.length?rows.map(p=>{const m=p.manifest||{};return `<div class="pluginCard"><b>${esc(m.name||m.id)}</b>${p.official?' <span class="officialBadge">✔ 官方</span>':''}<div class="mut">${esc(m.id)} · v${esc(m.version||'')} · ${esc(m.author||'未知作者')}</div><div class="mut">${esc(m.description||'')}</div><div class="row"><span class="sp"></span><button onclick="removePlugin('${esc(m.id)}')">卸载</button></div></div>`}).join(''):'<p class="mut">还没有安装插件。导入一个 ZIP 试试。</p>';
 }catch(e){$('pluginList').textContent='读取插件失败：'+e.message}
}
let updateUrl="";
function showSleep(on){$('sleepVeil').classList.toggle('on',!!on)}
async function startAuto(){if(!confirm('挂机模式会自动推进 pending 队列；不会绕过命令确认。继续？'))return;try{await post('/api/plugin-autopilot',{action:'start'});showSleep(true);notify('已进入挂机模式')}catch(e){alert('启动挂机失败：'+e.message)}}
async function stopAuto(){try{await post('/api/plugin-autopilot',{action:'stop'});notify('已请求停止挂机')}catch(e){alert(e.message)}}
async function pollAuto(){try{const d=await api('/api/plugin-autopilot');if(d.running)showSleep(true);else if($('sleepVeil').classList.contains('on')){showSleep(false);notify('挂机已结束')}}catch(e){}}
async function checkUpdate(){try{const d=await api('/api/plugin-update-check');if(d.has_update){updateUrl=d.url||'';const b=$('updateDot');b.style.display='';b.textContent='有新版本 '+esc(d.latest||'')}}catch(e){}}
function openUpdate(){if(updateUrl)window.open(updateUrl,'_blank')}
async function loadMarket(force){
 const box=$('marketList');box.textContent='加载中…';
 try{const d=await api('/api/plugin-market-remote'+(force?'?refresh=1':''));const rows=d.plugins||[];
  box.innerHTML=rows.length?rows.map(p=>`<div class="pluginCard"><b>${esc(p.name||p.id)}</b>${p.official?' <span class="officialBadge">✔ 官方</span>':''}<div class="mut">${esc(p.id)} · v${esc(p.version||'')} · ${esc(p.author||'未知作者')}</div><div class="mut">${esc(p.description||'')}</div><div class="row"><span class="sp"></span><button onclick="installMarket('${esc(p.id)}')">安装</button></div></div>`).join(''):'<p class="mut">市场暂无插件，或网络不可用。</p>';
  if(d.error)box.innerHTML+=`<p class="mut">${esc(d.error)}</p>`;
 }catch(e){box.textContent='读取市场失败：'+e.message}
}
async function installMarket(id){
 try{const d=await post('/api/plugin-market-fetch',{id});pluginToken=d.token;const m=d.manifest||{};
  const official=!!d.official;const warns=(d.warnings||[]).map(x=>`<div class="mut">⚠ ${esc(x)}</div>`).join('');
  $('pluginPending').className='pluginPending on '+(official?'official':'unsafe');
  const badge=official?'<div class="officialBadge">✔ 官方验证通过</div>':'<div class="thirdPartyBadge">⚠ 第三方未认证插件，请确认来源可靠</div>';
  const buttons=official?'<button class="primary" onclick="confirmPlugin()">安装官方插件</button>':'<button class="primary" onclick="discardPlugin()">取消导入</button><button class="danger" onclick="confirmPlugin()">我已了解风险，继续</button>';
  $('pluginPending').innerHTML=`${badge}<b>${esc(m.name||m.id)}</b> · v${esc(m.version||'')}<div class="mut">${esc(m.id)} · ${d.files} 个文件 · SHA256 ${esc((d.sha256||'').slice(0,16))}…</div>${warns||'<div class="mut">未声明高危权限。</div>'}<div class="row"><span class="sp"></span>${buttons}</div>`;
 }catch(e){alert('下载插件失败：'+e.message)}
}
async function loadDsh(){try{const d=await api('/api/dsh');const s=d.skills||[],p=d.plugins||[];const rows=[...s.map(x=>`<div class="dshRow">🧩 ${esc(x.name)} · skill<button style="margin-left:8px;padding:1px 7px;font-size:10px" onclick='useDshSkill(${JSON.stringify(x.path)})'>启用</button></div>`),...p.map(x=>`<div>🔌 ${esc(x.name)} · ${esc(x.version||'')} · ${esc(x.runtime||'cordis-not-executed')}</div>`)];$('dshList').innerHTML=rows.length?rows.join(''):'未发现 DSH skills/plugins（只读扫描，不执行）。'}catch(e){$('dshList').textContent='DSH 读取失败：'+e.message}}
async function useDshSkill(path){try{const d=await post('/api/dsh-skill-install',{path});if(!chatSkills.includes(d.id))chatSkills.push(d.id);notify('已启用 DSH 技能：'+d.name);await loadDsh()}catch(e){alert('启用失败：'+e.message)}}
async function verifyLicense(){const token=prompt('粘贴付费插件 License（payload.signature）：','');if(!token)return;const plugin=prompt('插件 ID（可留空）：','')||'';try{const d=await post('/api/plugin-license-verify',{token,plugin});alert('License 有效：'+JSON.stringify(d.payload))}catch(e){alert('License 无效：'+e.message)}}
async function importPluginZip(){
 try{const pick=await post('/api/pick-file',{});if(!pick.path)return;
  const d=await post('/api/plugin-inspect',{path:pick.path});pluginToken=d.token;const m=d.manifest||{};
 const warns=(d.warnings||[]).map(w=>`<div>⚠️ ${esc(w)}</div>`).join('');
  const official=!!d.official;
  $('pluginPending').className='pluginPending on '+(official?'official':'unsafe');
  const badge=official?'<div class="officialBadge">✔ 官方验证通过</div>':'<div class="thirdPartyBadge">⚠ 第三方未认证插件，请确认来源可靠</div>';
  const buttons=official
   ?'<button class="primary" onclick="confirmPlugin()">安装官方插件</button>'
   :'<button class="primary" onclick="discardPlugin()">取消导入</button><button class="danger" onclick="confirmPlugin()">我已了解风险，继续</button>';
  $('pluginPending').innerHTML=`${badge}<b>${esc(m.name||m.id)}</b> · v${esc(m.version||'')}<div class="mut">${esc(m.id)} · ${d.files} 个文件 · ${(d.size/1024).toFixed(1)} KB · SHA256 ${esc((d.sha256||'').slice(0,16))}…</div>${warns||'<div class="mut">未声明高危权限。</div>'}<div class="row"><span class="sp"></span>${buttons}</div>`;
 }catch(e){alert('导入失败：'+e.message)}
}
async function confirmPlugin(){if(!pluginToken)return;try{const d=await post('/api/plugin-install',{token:pluginToken});pluginToken="";$('pluginPending').classList.remove('on');$('pluginPending').innerHTML='';notify('已安装插件：'+((d.manifest||{}).name||''));await loadPlugins()}catch(e){alert('安装失败：'+e.message)}}
async function discardPlugin(){if(pluginToken){try{await post('/api/plugin-discard',{token:pluginToken})}catch(e){}}pluginToken="";$('pluginPending').classList.remove('on');$('pluginPending').innerHTML=''}
async function removePlugin(id){if(!confirm('卸载插件 '+id+'？只删除插件目录。'))return;try{await post('/api/plugin-remove',{id});notify('已卸载');await loadPlugins()}catch(e){alert(e.message)}}
function openGuide(){const g=$('guide');if(g){g.classList.add('on');guideTab('start')}}
function closeGuide(){const g=$('guide');if(g)g.classList.remove('on')}
function guideTab(name){for(const b of document.querySelectorAll('#guide .guideNav button'))b.classList.toggle('on',b.dataset.g===name);for(const s of document.querySelectorAll('#guide .guideSec'))s.classList.toggle('on',s.dataset.g===name)}
function focusKey(){const el=$('cardKey');if(el){el.scrollIntoView({block:'center'});const d=el.querySelector('details');if(d)d.open=true}}
function focusNewTask(){const el=$('newTitle');if(el){el.focus();el.scrollIntoView({block:'center'})}}
function jumpSide(id){const el=$(id);if(el)el.scrollIntoView({block:'start',behavior:'smooth'})}
function markdownish(text){
 let s=escHtml(text||'');
 s=s.replace(/```[a-zA-Z]*\n([\s\S]*?)```/g,(m,c)=>'<span class="cmd">'+c+'</span>');
 s=s.replace(/`([^`\n]+)`/g,'<b>$1</b>');
 s=s.replace(/\*\*([^*\n]+)\*\*/g,'<b>$1</b>');
 s=s.replace(/^#{1,6}\s?(.*)$/gm,'<div class="mdH">$1</div>');
 s=s.replace(/^\s*[-*]\s+(.*)$/gm,'<div class="mdLi">• $1</div>');
 s=s.replace(/\n{2,}/g,'<br><br>').replace(/\n/g,'<br>');
 s=s.replace(/(<\/div>)<br>/g,'$1').replace(/<br>(<div class="md(?:H|Li)">)/g,'$1');
 s=s.replace(/(<br>){3,}/g,'<br><br>');
 return s;
}
function renderAi(html){openDock('ai');$('aiBody').innerHTML=html}
function initDock(){
 try{const w=parseInt(localStorage.getItem(DOCK_KEY)||'0');if(w)document.documentElement.style.setProperty('--dockW',w+'px')}catch(e){}
 const handle=$('dockDrag');if(!handle)return;
 handle.addEventListener('pointerdown',e=>{
  e.preventDefault();const dock=dockEl();const rect=dock.getBoundingClientRect();
  function move(ev){const w=Math.max(240,Math.min(window.innerWidth*0.7,rect.right-ev.clientX));dock.style.width=w+'px'}
  function up(){document.removeEventListener('pointermove',move);document.removeEventListener('pointerup',up);
   try{localStorage.setItem(DOCK_KEY,String(parseInt(dock.style.width)||380))}catch(e){}}
  document.addEventListener('pointermove',move);document.addEventListener('pointerup',up);
 });
}
function runCode(mode){
 if(!confirm('运行会以你的本机身份执行当前 .py 文件，并可能修改项目。只运行你信任的代码。继续？'))return;
 openDock('run');
 const body=$('runBody');body.textContent='运行中…';
 post('/api/exec',{path:currentFile,mode,confirm:'yes'}).then(d=>{
  body.textContent='';
  const head=document.createElement('div');head.className=d.ok?'ok':'err';
  head.textContent=`$ ${d.command||''}\n退出码 ${d.code} · ${d.seconds}s\n`;
  const out=document.createElement('div');
  out.textContent=(d.stdout||'')+(d.stderr?('\n[stderr]\n'+d.stderr):'')||'（无输出）';
  body.appendChild(head);body.appendChild(out);
 }).catch(e=>{body.textContent='运行失败：'+e.message});
}
// ===== 首次使用说明 =====
function openWelcome(){$('welcome').classList.add('on')}
function closeWelcome(){
 $('welcome').classList.remove('on');
 post('/api/welcome',{}).catch(()=>{});
}
let welcomeShown=false;
let welcomeReported=false;
function maybeWelcome(){}
// 用户直接点窗口右上角关闭也算「看过」：欢迎页还开着就走一次上报。
// CHG-27：只上报一次，且无 sendBeacon 的老 WebView 用 fetch keepalive 兜底。
function welcomeOnLeave(){
 if(welcomeReported)return;
 if(!($('welcome')&&$('welcome').classList.contains('on')))return;
 welcomeReported=true;
 try{
  if(navigator.sendBeacon){navigator.sendBeacon('/api/welcome');return}
 }catch(e){}
 try{fetch('/api/welcome',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json','X-Forgehand-CSRF':'1'},body:'{}'}).catch(()=>{})}catch(e){}
}
window.addEventListener('pagehide',welcomeOnLeave);
window.addEventListener('beforeunload',welcomeOnLeave);

let diagTimer=null;
setTimeout(checkUpdate,5000);
setInterval(pollAuto,5000);
initEditor();
document.addEventListener('click',e=>{
 const m=document.querySelector('details.more[open]');
 if(m&&!m.contains(e.target))m.open=false;
});
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&$('welcome')&&$('welcome').classList.contains('on')){closeWelcome(false);return}
 if((e.ctrlKey||e.metaKey)&&String(e.key).toLowerCase()==='s'){e.preventDefault();saveFile();return}
 if(e.key==='Escape'){
  if(mainEl().classList.contains('focus')){mainEl().classList.remove('focus');renderEditor()}
  hideSuggest();closeComp();
 }
});
// ===== 运行上限（工具步数 / token / 轮次 / 费用）=====
let limitFields=null;
async function loadLimits(){
 try{
  const d=await api('/api/limits');limitFields=d.fields||[];const v=d.limits||{};
  $('limSteps').value=v.max_tool_steps;
  $('limTask').value=v.per_task_tokens;
  $('limCall').value=v.per_call_tokens;
  $('limRounds').value=v.max_rounds;
  $('limSess').value=v.max_session_tokens;
  $('limCost').value=v.max_cost_yuan;
  $('limBilled').value=v.max_billed_calls;
 }catch(e){}
}
function limitBody(){
 return {max_tool_steps:+$('limSteps').value,
  per_task_tokens:+$('limTask').value,
  per_call_tokens:+$('limCall').value,
  max_rounds:+$('limRounds').value,
  max_session_tokens:+$('limSess').value,
  max_cost_yuan:+$('limCost').value,
  max_billed_calls:+$('limBilled').value};
}
async function saveLimits(){
 try{
  const d=await post('/api/limits',limitBody());
  const n=Object.keys(d.limits||{}).length;
  notify(`已保存 ${n} 项上限（下一轮生效）`);
  loadLimits();
 }catch(e){alert(e.message)}
}
function toggleLimitsHelp(){
 const h=$('limitsHelp');if(!h)return;
 h.style.display=h.style.display==='none'?'block':'none';
}
function presetLimits(kind){
 const presets={
  safe:{max_tool_steps:8,per_task_tokens:50000,per_call_tokens:4000,max_rounds:5,max_session_tokens:200000,max_cost_yuan:0.5,max_billed_calls:20},
  std:{max_tool_steps:12,per_task_tokens:100000,per_call_tokens:8000,max_rounds:8,max_session_tokens:600000,max_cost_yuan:1,max_billed_calls:100},
  wide:{max_tool_steps:20,per_task_tokens:300000,per_call_tokens:16000,max_rounds:20,max_session_tokens:2000000,max_cost_yuan:5,max_billed_calls:300}
 };
 const p=presets[kind];if(!p)return;
 $('limSteps').value=p.max_tool_steps;$('limTask').value=p.per_task_tokens;
 $('limCall').value=p.per_call_tokens;$('limRounds').value=p.max_rounds;
 $('limSess').value=p.max_session_tokens;$('limCost').value=p.max_cost_yuan;
 $('limBilled').value=p.max_billed_calls;
 saveLimits();
}
async function pickFolder(start){
 try{
  const d=await post('/api/pick-folder',{path:start||''});
  if(d.path)return d.path;
  notify('没有选择文件夹');
 }catch(e){notify('打开选择框失败：'+e.message+'（可以手动填路径）')}
 return '';
}
async function pickProject(){
 const path=await pickFolder($('project').value||'');
 if(path){$('project').value=path;await setProject()}
}
async function pickSubdir(){
 const base=(state&&state.project)||$('project').value||'';
 const path=await pickFolder(base);
 if(!path)return;
 const root=String(base||'').replace(/\\/g,'/').replace(/\/+$/,'');
 const chosen=path.replace(/\\/g,'/');
 const rel=chosen.toLowerCase().startsWith(root.toLowerCase())
   ? chosen.slice(root.length).replace(/^\/+/,'') : chosen;
 $('dirPath').value=rel;enterTypedDir()
}
async function pickOpenFile(){
 try{
  const d=await post('/api/pick-file',{});
  if(d.path)await openFile(d.path);
 }catch(e){notify('只能打开项目内的文件：'+e.message)}
}
async function loadResources(){
 try{
  const d=await api('/api/resources');const box=$('resources');if(!box)return;
  if(!d.packs||!d.packs.length){box.textContent='未接入。只读资源库 = 目录 + index.json（纯文本/图片，不执行代码）。';return}
  box.innerHTML=d.packs.map(p=>`<div class="row"><span>${esc(p.name)} <span class="mut">(${p.type==='snippets'?('补全 · '+esc(p.language||'')+' · '):''}${p.count} 项${p.exists?'':' · 目录丢失'}${p.missing?` · 缺 ${p.missing}`:''})</span></span><span class="sp"></span><button onclick="removeResource('${esc(p.id)}')">移除</button></div>`).join('');
 }catch(e){const box=$('resources');if(box)box.textContent='读取失败：'+e.message}
}
async function addResource(){
 const path=await pickFolder($('project').value||'');if(!path)return;
 try{await post('/api/resources',{action:'import',path});notify('已接入资源库');loadResources()}catch(e){alert(e.message)}
}
async function removeResource(id){
 try{await post('/api/resources',{action:'remove',id});loadResources()}catch(e){alert(e.message)}
}
let sampleCache=[];
let pyLib={modules:[],attrs:{}};
async function loadPyLib(){
 try{const d=await api('/api/pylib');pyLib.modules=d.modules||[]}catch(e){}
}
async function ensurePyAttrs(module){
 if(!module||pyLib.attrs[module])return;
 try{
  const d=await api('/api/pylib?module='+encodeURIComponent(module));
  pyLib.attrs[module]=d.attrs||[];
  if(compOpen)openCompletion(false);
 }catch(e){}
}
async function showPluginGuide(){
 try{const d=await api('/api/plugin-doc');renderAi('<div>'+markdownish(d.text)+'</div>')}
 catch(e){notify('插件说明读取失败：'+e.message)}
}
let pluginSnippets={};
async function loadPluginSnippets(path){
 const map={py:'python',cpp:'cpp',html:'html',js:'js'};
 const lang=map[langOf(path)];if(!lang)return;
 if(pluginSnippets[lang])return;
 try{const d=await api('/api/snippets?lang='+lang);pluginSnippets[lang]=d.snippets||[]}catch(e){}
}
async function loadSamples(){
 try{
  const d=await api('/api/samples');sampleCache=d.samples||[];const box=$('samples');if(!box)return;
  box.innerHTML=sampleCache.length?sampleCache.map(s=>`<div class="row"><span>${esc(s.title)} <span class="mut">${esc(s.publisher)}</span></span><span class="sp"></span>
   <button onclick="openSample('${esc(s.id)}')">打开</button>
   <button onclick="showSampleReplay('${esc(s.id)}')">看回放</button>
   <button onclick="useSampleHint('${esc(s.id)}')">照着改一句</button></div>`).join(''):'（没有样例）';
 }catch(e){const box=$('samples');if(box)box.textContent='读取失败：'+e.message}
}
async function openSample(id){
 try{await post('/api/sample-open',{id});notify('已打开样例（不依赖 Key）')}catch(e){alert(e.message)}
}
function showSampleReplay(id){
 const s=sampleCache.find(x=>x.id===id);if(!s)return;
 const rows=(s.replay||[]).map(r=>`<div class="cmd">${r.step}. [${esc(r.kind)}] ${esc(r.file)} — ${esc(r.note)}</div>`).join('');
 renderAi(`<div><b>${esc(s.title)} · 生长回放</b></div><div class="mut">${esc(s.summary)}</div>${rows}`);
}
function useSampleHint(id){
 const s=sampleCache.find(x=>x.id===id);if(!s)return;
 $('newTitle').value=s.edit_hint||s.title;notify('已填入任务标题：填 Key 后可运行');$('newTitle').focus();
}
async function retellTask(id){
 const text=prompt('换一种说法描述你想要的结果（会作为人工指令带到下一轮）：');if(!text)return;
 try{await post('/api/hint',{task_id:id,hint:text});notify('已记录，点「从上一版继续」生效')}catch(e){alert(e.message)}
}
async function showReplay(id){
 try{
  const d=await api('/api/replay?task_id='+encodeURIComponent(id));
  if(!(d.steps||[]).length){showTab('changes');refreshEvents(true);notify('暂无回放事件，已切到变更流');return}
  const rounds=(d.rounds||[]).map(r=>`<div class="cmd">第 ${r.round_no||'?'} 轮 · ${esc(r.summary||'')}</div>`).join('');
  const rows=d.steps.map(s=>`<div class="cmd">${esc(s.tag)} · ${esc(s.stage)} · ${esc(s.file)} · Δ${esc(s.delta)} · ${esc(s.hash)}${s.dup?' · dup':''}</div>`).join('');
  renderAi('<div><b>生长回放</b><div class="mut">同一份 append-only 事件流 · [core-step] / [plugin]</div></div>'+(rounds?`<div>${rounds}</div>`:'')+rows);
 }catch(e){showTab('changes');refreshEvents(true);notify('回放读取失败，已切到变更流')}
}
initLayout();initDock();renderEditor();loadLimits();loadResources();loadSamples();loadPyLib();
loadFiles();loadI18n();loadModel();refreshState();
if($('chatInput'))$('chatInput').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendChat()}});
if($('fullChatInput'))$('fullChatInput').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendChat()}});
if($('quickInput')){$('quickInput').addEventListener('input',()=>{clearTimeout(window.__quickT);window.__quickT=setTimeout(loadQuick,160)});$('quickInput').addEventListener('keydown',quickKey)}
document.addEventListener('visibilitychange',()=>{if(!document.hidden){refreshState();refreshLogs();refreshEvents(true);refreshBalance(false)}});
document.addEventListener('keydown',e=>{const mod=e.ctrlKey||e.metaKey;if(mod&&e.key.toLowerCase()==='p'&&!e.shiftKey){e.preventDefault();showQuick('files')}else if(mod&&e.shiftKey&&e.key.toLowerCase()==='f'){e.preventDefault();showQuick('search')}});renderLogs();if(!logLines.length)setLogsCollapsed(true);refreshEvents(true);refreshBalance(false);setTimeout(loadChats,600);setTimeout(maybeHashChat,800);setInterval(refreshState,2000);setInterval(refreshLogs,1500);setInterval(refreshEvents,2500);setInterval(()=>{if(selectedTask)refreshTrace(false)},3000);setInterval(()=>refreshBalance(false),60000);
</script></html>"""
