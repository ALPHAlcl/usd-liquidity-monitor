#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""美元流动性监控 · 汇总页生成器（纯 stdlib，无外链、无外部 JS）"""
import html as H
from datetime import datetime, timedelta, timezone


def _lm():
    """惰性导入 liqmon（liqmon 会 import 本模块，放顶层会循环）"""
    import liqmon
    return liqmon

TZ = timezone(timedelta(hours=8))

RULE_NAMES = {
    'SRF_STRESS': 'SRF 用量放大',
    'SPREAD_STRESS': 'SOFR 高于 IORB',
    'BUFFER_THIN': '缓冲见底',
    'STRESS_PERSIST': '挤压持续',
    'BILLS_PURCHASE': '联储买短债',
    'EQ_BLOOD': '纳指跌破逼宫线',
    'DIVERGENCE': '相对强弱背离（金/币领先）',
    'FOMC_WATCH': 'FOMC 决议临近',
    'RMP_OPS': 'RMP 直观测（大额购买）',
    'RMP_RESTART': '官方公告 RMP 重启',
    'LEAD_CONFIRM': '金先动复核',
    'RDE_TIGHT': 'RDE 转紧（准备金开始稀缺）',
    'NFCI_CHG': '金融条件变化',
    'KRE_STRESS': '区域银行压力',
    'HAYES_BUY': '海耶斯买入信号',
}

CSS = """
*{box-sizing:border-box}
:root{
  --bg:#f4f1e8; --panel:#fbf9f3; --tx:#1b1a16; --ink:#1b1a16; --dim:#6d6759; --mute:#948d7c;
  --line:#d5cebc; --line2:#b9b19d;
  --navbg:rgba(244,241,232,.92); --hover:rgba(0,0,0,.025);
  --stale-bg:#f7efd7; --stale-fg:#6a5600; --stale-bd:#dbc58c;
  --acc:#1f4e6b; --grn:#2f6b3f; --ylw:#8a6100; --red:#ad3226; --gry:#7b7566;
  --chart-blue:#2f5e7a; --chart-amber:#b07a12;
  --serif:"Songti SC","STSong","Noto Serif SC","Source Han Serif SC",Georgia,"Times New Roman",serif;
  --sans:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace;
}
html{scroll-behavior:smooth;scroll-padding-top:60px}
body{margin:0;padding:0 32px 72px;background:var(--bg);color:var(--tx);
  font:15px/1.75 var(--sans);-webkit-font-smoothing:antialiased}
.wrap{max-width:1040px;margin:0 auto}
a{color:var(--ink);text-decoration:underline;text-decoration-color:var(--line2);text-underline-offset:3px}
a:hover{color:var(--red)}
h1{font-family:var(--serif);font-size:44px;font-weight:700;margin:40px 0 2px;letter-spacing:.02em;line-height:1.2}
h1::before{content:"USD LIQUIDITY MONITOR";display:block;font:11px var(--mono);letter-spacing:.28em;color:var(--dim);margin-bottom:12px;font-weight:400}
h2{font-family:var(--serif);font-size:22px;font-weight:700;margin:52px 0 16px;padding-top:14px;border-top:2px solid var(--ink);letter-spacing:.02em}
.sub{color:var(--dim);font-size:12px;border-bottom:1px solid var(--line);padding-bottom:14px}
.sub b{color:var(--ink);font-weight:600}
.badge{display:inline-block;padding:2px 9px;border:1px solid currentColor;border-radius:2px;font-size:12px;font-weight:600;margin-left:12px;vertical-align:6px;letter-spacing:.04em}
.b-grn{color:var(--grn)}.b-ylw{color:var(--ylw)}.b-red{color:var(--red)}.b-gry{color:var(--dim)}
.nav{position:sticky;top:0;z-index:40;display:flex;flex-wrap:wrap;align-items:center;margin:0 -32px;padding:9px 32px;
  font-size:11.5px;background:var(--navbg);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);border-bottom:1px solid var(--line)}
.nav span{color:var(--mute);margin-right:4px}
.nav a{color:var(--dim);text-decoration:none;padding:2px 8px}
.nav a:hover{color:var(--ink);text-decoration:underline}
.why{border-top:2px solid var(--ink);border-bottom:1px solid var(--line);padding:14px 0 12px;margin:16px 0 0;
  font-family:var(--serif);font-size:17px;line-height:1.9;color:var(--tx)}
.why b{font-weight:700}
.summary{background:var(--panel);border:1px solid var(--line);border-top:3px solid var(--ink);padding:20px 26px 22px;margin-top:22px;font-size:14.5px;line-height:1.9}
.summary .tag{display:inline-block;font:600 11px var(--mono);letter-spacing:.22em;color:var(--red);margin-bottom:8px}
.src{color:var(--dim);font-size:11.5px;margin-top:10px;line-height:1.8}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:0 24px;margin-top:18px;border-top:2px solid var(--ink)}
.card{position:relative;padding:12px 0 14px;border-bottom:1px solid var(--line);min-height:92px;transition:background .15s,transform .15s}
.card:hover{background:var(--hover);transform:translateY(-2px)}
.k{color:var(--dim);font-size:11.5px}
.v{font-family:var(--mono);font-size:25px;font-weight:600;margin-top:4px;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.n{color:var(--dim);font-size:11px;margin-top:3px;line-height:1.55}
table{width:100%;border-collapse:collapse;font-size:13px;border-top:1px solid var(--ink);border-bottom:1px solid var(--ink);margin:10px 0}
th{font-weight:600;font-size:11.5px;color:var(--dim);text-align:right;border-bottom:1px solid var(--line2);padding:6px 8px;letter-spacing:.03em}
td{padding:7px 8px;text-align:right;border-bottom:1px solid var(--line);font-variant-numeric:tabular-nums}
th:first-child,td:first-child{text-align:left}
tr:last-child td{border-bottom:none}
table tr:hover td{background:var(--hover)}
.tblwrap{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:8px 0}
.tblwrap table{margin:0}
svg{display:block;width:100%;height:auto;max-width:100%;background:var(--panel);border:1px solid var(--line)}
.cap{color:var(--dim);font-size:12.5px;font-weight:600;margin:22px 0 8px;letter-spacing:.02em}
.howto{color:var(--dim);font-size:11.5px;line-height:1.85;margin:8px 0 18px;padding:2px 0 2px 12px;
  border-left:2px solid var(--line2);background:none}
.howto b{color:var(--tx)}
.note{color:var(--dim);font-size:11.5px;margin:8px 0 0;line-height:1.7}
.help,.limits{background:transparent;border:0;border-top:1px solid var(--line);padding:14px 2px 2px;font-size:13.5px;line-height:1.88}
.help h3{font-family:var(--serif);font-size:17px;margin:24px 0 6px;color:var(--tx);font-weight:700}
.help h3:first-child{margin-top:0}
.help p{margin:6px 0}
.help b{color:var(--tx)}
.help .q{color:var(--dim)}
.help table{font-size:12.5px;margin:10px 0}
.help th{text-align:left;white-space:nowrap}
.help td{text-align:left;vertical-align:top}
.help td:first-child{white-space:nowrap;color:var(--tx)}
.help code{background:var(--panel);border:1px solid var(--line);padding:1px 5px;border-radius:2px;font-size:12px}
.limits dt{color:var(--ink);font-weight:600;margin-top:14px}
.limits dt:first-child{margin-top:0}
.limits dd{margin:4px 0 0;color:var(--dim);line-height:1.82}
ul.rules{margin:0;padding-left:18px}
ul.rules li{margin:6px 0}
.pill{display:inline-block;padding:0 7px;border:1px solid currentColor;border-radius:2px;font-size:11px;margin-right:8px}
.p-warn{color:var(--ylw)}.p-trig{color:var(--red)}.p-info{color:var(--dim)}.p-sig{color:var(--grn)}
.hi{color:var(--ylw)}.hot{color:var(--red)}.ok{color:var(--grn)}
.ok2{color:var(--grn)}.bad{color:var(--ylw)}
.stale{margin-top:12px;padding:10px 14px;font-size:12px;background:var(--stale-bg);color:var(--stale-fg);border:1px solid var(--stale-bd)}
.empty{color:var(--dim);padding:16px;background:var(--panel);border:1px solid var(--line)}
.more summary{color:var(--dim);font-size:12px;cursor:pointer;margin:8px 0 2px;user-select:none}
.more table{margin-top:4px}
.steps{margin:6px 0 0;padding-left:20px}
.steps li{margin:4px 0}
.foot{margin-top:44px;padding-top:14px;border-top:2px solid var(--ink);color:var(--dim);font-size:11.5px;line-height:1.9}
.tipbox{position:fixed;display:none;background:var(--panel);border:1px solid var(--line2);color:var(--tx);
  font:12px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;padding:7px 10px;
  pointer-events:none;z-index:999;max-width:360px;white-space:pre-line;box-shadow:0 10px 30px rgba(30,20,0,.18)}
html[data-theme="dark"]{
  --bg:#0c0f15; --panel:#111823; --tx:#dbe4ef; --ink:#c9d5e3; --dim:#8d99a9; --mute:#5f6c7d;
  --line:#22303f; --line2:#32485e;
  --acc:#7db8ff; --grn:#58c878; --ylw:#e3b649; --red:#ff786c; --gry:#7b8797;
  --chart-blue:#4f8fb8; --chart-amber:#d69c2e;
  --navbg:rgba(12,15,21,.9); --hover:rgba(255,255,255,.04);
  --stale-bg:#2a2414; --stale-fg:#e2c16a; --stale-bd:#5a4a20;
}
html[data-theme="dark"] body{background:radial-gradient(1100px 480px at 50% -240px,rgba(30,58,92,.5),rgba(12,15,21,0) 70%),var(--bg)}
html[data-theme="dark"] ::selection{background:#3d4c63;color:#fff}
#readbar{position:fixed;top:0;left:0;width:100%;height:3px;transform-origin:0 50%;transform:scaleX(0);background:var(--red);z-index:100;pointer-events:none}
.nav a.on{color:var(--tx);text-decoration:underline;text-decoration-color:var(--red);text-decoration-thickness:2px;text-underline-offset:5px}
#tools{position:fixed;right:16px;bottom:16px;display:flex;flex-direction:column;gap:8px;z-index:95}
.toolbtn{width:38px;height:38px;border:1px solid var(--line2);background:var(--panel);color:var(--ink);font-size:15px;line-height:1;cursor:pointer;border-radius:50%;opacity:0;transform:translateY(6px);transition:opacity .2s,transform .2s,background .15s;pointer-events:none}
.toolbtn.on{opacity:1;transform:none;pointer-events:auto}
.toolbtn:hover{background:var(--bg)}
#themeBtn,#cmdkBtn{opacity:1;transform:none;pointer-events:auto}
pre{background:var(--panel);border:1px solid var(--line);padding:12px 14px;overflow:auto;font-size:12.5px;line-height:1.6}
.prewrap{position:relative}
.copybtn{position:absolute;top:6px;right:8px;font:11px var(--sans);color:var(--dim);background:var(--bg);border:1px solid var(--line);padding:2px 8px;cursor:pointer;border-radius:2px}
.copybtn:hover{color:var(--tx)}
h2{position:relative}
h2::before{content:"";position:absolute;top:-2px;left:0;width:56px;height:2px;background:var(--red)}
body{counter-reset:sec}
h2{counter-increment:sec}
h2::after{content:counter(sec,decimal-leading-zero);position:absolute;right:0;top:20px;font:11px var(--mono);color:var(--mute);letter-spacing:.1em}
.spark{display:block;width:100%;height:22px;margin-top:7px;background:none!important;border:0!important;color:var(--acc);opacity:.65}
.spark polyline{fill:none;stroke:currentColor;stroke-width:1.3}
.spark circle{fill:currentColor}
::selection{background:#f0d9a3;color:#111}
:target{scroll-margin-top:70px}
h2:target{color:var(--red)}
@media(max-width:760px){
  body{padding:0 14px 48px;font-size:13.5px}
  h1{font-size:30px;margin-top:26px}
  h2{font-size:19px;margin:36px 0 12px}
  .nav{margin:0 -14px;padding:7px 14px}
  h2::after{display:none}
  #tools{right:10px;bottom:10px}
  .grid{grid-template-columns:repeat(2,1fr);gap:0 16px}
  .v{font-size:21px}
  .why{font-size:15px}
  .help,.limits{padding:12px 0 0}
  th,td{padding:6px 7px;font-size:12px}
  ul.rules{padding-left:16px}
}
@media print{
  #tools,#readbar{display:none!important}
  h2::before,h2::after{display:none!important}
  body{background:#fff;color:#111;padding:0}
  .wrap{max-width:none}
  h1,h2{color:#111}.sub,.foot,.n,.k,.q{color:#555}
  .card,table,svg,.help,.summary,.limits{background:#fff;border-color:#ccc}
  th,td{border-color:#ddd}
  a{color:#111 !important}
  h2{page-break-after:avoid}
  table,.help,.card{page-break-inside:avoid}
  .nav{position:static}
  .tipbox{display:none!important}
}
.sky{margin:30px 0 8px;border-top:2px solid var(--ink);padding:14px 0 0}
.sky .skyh{font-family:var(--serif);font-size:21px;font-weight:700;margin:0;border:0;padding:0;counter-increment:none}
.sky .skyh::before,.sky .skyh::after{display:none}
.sky-head{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
.sky-ranges button{font:11px var(--mono);padding:3px 8px;border:1px solid var(--line);background:transparent;color:var(--dim);cursor:pointer}
.sky-ranges button.on{border-color:var(--ink);color:var(--ink);font-weight:600}
.sky-ranges button:hover{color:var(--tx)}
.sky-tabs{display:flex;flex-wrap:wrap;gap:0;margin:12px 0 4px;border-bottom:1px solid var(--line)}
.sky-tabs button{font:12px var(--sans);padding:5px 11px;border:0;border-bottom:2px solid transparent;background:transparent;color:var(--dim);cursor:pointer;margin-bottom:-1px}
.sky-tabs button:hover{color:var(--tx)}
.sky-tabs button.on{color:var(--ink);border-bottom-color:var(--red);font-weight:600}
.sky-main{display:grid;grid-template-columns:minmax(0,1fr) 200px;gap:18px}
.sky-chart{min-height:290px;outline:none}
.sky-chart:focus-visible{box-shadow:0 0 0 2px var(--acc)}
.sky-side{border-left:1px solid var(--line);padding:8px 0 0 16px;font-size:12.5px;line-height:1.6}
.sky-side .ss-date{font-family:var(--mono);color:var(--dim);font-size:11.5px}
.sky-side .ss-val{font-family:var(--mono);font-size:28px;font-weight:600;letter-spacing:-.02em;margin:4px 0 2px}
.sky-side .ss-name{color:var(--dim);font-size:11.5px}
.sky-side .ss-meta{margin-top:10px;color:var(--dim);font-size:11.5px}
.sky-side .ss-meta b{color:var(--tx)}
.sky-scrub{display:flex;align-items:center;gap:10px;margin-top:10px}
.sky-scrub input{flex:1;accent-color:var(--red)}
.sky-date{font-family:var(--mono);font-size:12px;color:var(--dim);min-width:86px;text-align:right}
.sky-note{color:var(--dim);font-size:11.5px;margin:6px 0 0}
.skychart{display:block;width:100%;height:auto}
.sky-empty{color:var(--dim);padding:40px 0}
.card.clickable{cursor:pointer}
.card.clickable:after{content:"↗";position:absolute;top:8px;right:0;font-size:11px;color:var(--mute)}
.card.clickable:hover:after{color:var(--red)}
@media(max-width:760px){.sky-main{grid-template-columns:1fr}.sky-side{border-left:0;border-top:1px solid var(--line);padding:10px 0 0}}

.skyplay{width:26px;height:23px;font-size:11px;border:1px solid var(--line);background:transparent;color:var(--dim);cursor:pointer;line-height:1}
.skyplay.on{color:var(--red);border-color:var(--red)}
.skyplay:hover{color:var(--tx)}
#cmdk{position:fixed;inset:0;background:rgba(20,16,10,.45);z-index:200;display:none;padding-top:14vh;justify-content:center;align-items:flex-start}
#cmdk.open{display:flex}
.cmdk-box{width:min(560px,92vw);background:var(--panel);border:1px solid var(--line2);box-shadow:0 20px 60px rgba(0,0,0,.25);padding:10px}
#cmdkInput{width:100%;border:0;border-bottom:1px solid var(--line);background:transparent;color:var(--tx);font:16px var(--sans);padding:8px 4px;outline:none}
.cmdk-list{max-height:50vh;overflow:auto;margin-top:6px}
.cmdk-item{padding:6px 8px;font-size:13px;cursor:pointer;display:flex;justify-content:space-between;color:var(--dim)}
.cmdk-item.sel,.cmdk-item:hover{background:var(--hover);color:var(--tx)}
.cmdk-kind{font:10px var(--mono);color:var(--mute)}
@media print{#cmdk{display:none!important}}

"""


TIP_JS = '''<script>
(function(){
  function init(){
    var tip=document.createElement('div'); tip.className='tipbox'; document.body.appendChild(tip);
    function show(e){
      var el=e.target&&e.target.closest?e.target.closest('[data-tip]'):null;
      if(!el){tip.style.display='none';return;}
      tip.textContent=el.getAttribute('data-tip'); tip.style.display='block';
      var x=e.clientX+14, y=e.clientY+14, r=tip.getBoundingClientRect();
      if(x+r.width>window.innerWidth-10) x=e.clientX-r.width-14;
      if(y+r.height>window.innerHeight-10) y=e.clientY-r.height-14;
      tip.style.left=x+'px'; tip.style.top=y+'px';
    }
    document.addEventListener('mousemove', show);
    document.addEventListener('click', show);          // 触屏/点按也能看
    document.addEventListener('mouseout', function(e){
      if(e.target&&e.target.closest&&e.target.closest('[data-tip]')) tip.style.display='none';
    });
    document.addEventListener('scroll', function(){tip.style.display='none';}, true);
  }
  if(document.readyState==='loading'){document.addEventListener('DOMContentLoaded', init);}else{init();}
})();
</script>'''

UI_HTML = '''<div id="tools">
<button id="themeBtn" class="toolbtn" type="button" title="浅色 / 深色" aria-label="切换深浅色">◐</button>
<button id="totop" class="toolbtn" type="button" title="回到顶部" aria-label="回到顶部">↑</button>
</div>
<script>
(function(){
  var d=document.documentElement;
  try{var th=localStorage.getItem('liq-theme'); if(th==='dark') d.setAttribute('data-theme','dark');}catch(e){}
  function init(){
    var bar=document.getElementById('readbar'), top=document.getElementById('totop'),
        tb=document.getElementById('themeBtn');
    var links=[].slice.call(document.querySelectorAll('.nav a'));
    var secs=links.map(function(a){return document.querySelector(a.getAttribute('href'));});
    function upd(){
      var y=window.pageYOffset||d.scrollTop||document.body.scrollTop||0;
      var h=(document.documentElement.scrollHeight-window.innerHeight)||1;
      if(bar) bar.style.transform='scaleX('+Math.min(1,Math.max(0,y/h))+')';
      if(top) top.classList.toggle('on', y>520);
      var cur=-1;
      for(var i=0;i<secs.length;i++){ if(secs[i] && secs[i].getBoundingClientRect().top<=110) cur=i; }
      for(var j=0;j<links.length;j++) links[j].classList.toggle('on', j===cur);
    }
    window.addEventListener('scroll', upd, {passive:true});
    window.addEventListener('resize', upd);
    upd();
    if(top) top.addEventListener('click', function(){ window.scrollTo({top:0,behavior:'smooth'}); });
    if(tb) tb.addEventListener('click', function(){
      var dark = d.getAttribute('data-theme')==='dark';
      if(dark) d.removeAttribute('data-theme'); else d.setAttribute('data-theme','dark');
      try{ localStorage.setItem('liq-theme', dark?'light':'dark'); }catch(e){}
    });
    [].forEach.call(document.querySelectorAll('pre'), function(pre){
      if(pre.parentNode && pre.parentNode.className==='prewrap') return;
      var b=document.createElement('button'); b.type='button'; b.className='copybtn'; b.textContent='复制';
      function fb(txt){
        var ta=document.createElement('textarea'); ta.value=txt; ta.style.position='fixed'; ta.style.opacity='0';
        document.body.appendChild(ta); ta.select(); try{document.execCommand('copy');}catch(e){}
        document.body.removeChild(ta);
      }
      b.addEventListener('click', function(){
        var txt=pre.textContent;
        if(navigator.clipboard&&navigator.clipboard.writeText){
          navigator.clipboard.writeText(txt).then(done, function(){fb(txt);done();});
        } else {fb(txt);done();}
        function done(){ b.textContent='已复制'; setTimeout(function(){b.textContent='复制';},1200); }
      });
      var w=document.createElement('div'); w.className='prewrap';
      pre.parentNode.insertBefore(w, pre); w.appendChild(pre); w.appendChild(b);
    });
  }
  if(document.readyState==='loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
</script>'''


SKY_HTML = """
<section class="sky" id="sky">
  <div class="sky-head">
    <h2 class="skyh">走势图：切一个指标，拖一下时间</h2>
    <div class="sky-ranges" id="skyRanges"><button type="button" data-r="30">30 天</button><button type="button" data-r="90" class="on">90 天</button><button type="button" data-r="180">180 天</button><button type="button" data-r="365">1 年</button><button type="button" data-r="0">全部</button></div>
  </div>
  <div class="sky-tabs" id="skyTabs"></div>
  <div class="sky-main">
    <div class="sky-chart" id="skyChart" tabindex="0" role="img" aria-label="指标趋势图"></div>
    <div class="sky-side" id="skySide"></div>
  </div>
  <div class="sky-scrub"><button id="skyPlay" class="skyplay" type="button" title="回放最近这段">▶</button><input id="skyScrub" type="range" min="0" max="0" value="0" step="1" aria-label="选择日期"><span id="skyDate" class="sky-date"></span></div>
  <p class="sky-note">鼠标放图上、或拖时间轴，看某一天的数。红线是触发线（离得远就不画，右边写差多少）。点上面任一张卡片也会切过来。键盘 ← → 能逐日走。</p>
</section>"""


SKY_JS = r'''<script>
(function(){
  var el=document.getElementById('sky-data'); if(!el) return;
  var D; try{D=JSON.parse(el.textContent);}catch(e){return;}
  function col(arr, idx){ return arr.filter(function(r){return r[idx]!=null;}).map(function(r){return [r[0], r[idx]];}); }
  var S={};
  S.srf=col(D.d,1); S.rrp=col(D.d,4); S.reserves=col(D.w,2); S.netliq=col(D.w,4); S.nfci=col(D.n,1);
  S.spread=D.d.filter(function(r){return r[2]!=null&&r[3]!=null;}).map(function(r){return [r[0], Math.round((r[2]-r[3])*1000)/10];});
  S.billswow=[]; for(var i=1;i<D.w.length;i++){ if(D.w[i][1]!=null&&D.w[i-1][1]!=null) S.billswow.push([D.w[i][0], Math.round((D.w[i][1]-D.w[i-1][1])*10)/10]); }
  ['gold','btc','ndx','zec','kre'].forEach(function(k){ S[k]=D.p[k]||[]; });
  S.fedassets=D.fa||[]; S.bank=D.ba||[]; S.hk=D.hk||[];
  S.tga=D.w.filter(function(r){return r[3]!=null;}).map(function(r){return [r[0], r[3]];});

  var TABS=[['srf','SRF 用量','亿'],['spread','SOFR−IORB','bp'],['reserves','准备金','万亿'],['rrp','RRP','亿'],['billswow','短债周增','亿'],['netliq','净流动性','万亿'],['nfci','NFCI',''],['ndx','纳指 100','$'],['gold','黄金','$'],['btc','BTC','$'],['zec','ZEC','$'],['kre','KRE','$'],['fedassets','联储总资产','万亿'],['tga','TGA','万亿'],['bank','银行总资产','万亿'],['hk','香港美元存款（万亿港元）','万亿']];
  var THR={srf:D.thr.srf, spread:D.thr.spread, reserves:D.thr.reserves, rrp:D.thr.rrp, billswow:D.thr.bills};
  var THRN={srf:'挤压线', spread:'警戒线', reserves:'见底线', rrp:'见底线', billswow:'触发线'};
  var LOW={reserves:1, rrp:1};
  var NM={}; TABS.forEach(function(t){NM[t[0]]=t[1];});
  var UNIT={}; TABS.forEach(function(t){UNIT[t[0]]=t[2];});

  var chart=document.getElementById('skyChart'), tabsEl=document.getElementById('skyTabs'),
      sideEl=document.getElementById('skySide'), scrub=document.getElementById('skyScrub'),
      dateEl=document.getElementById('skyDate'), rngEl=document.getElementById('skyRanges');
  var st={k:'srf', range:90, idx:null, view:null, geo:null};

  function fmt(v, unit){
    if(v==null) return '—';
    var a=Math.abs(v);
    if(unit==='亿'){ if(a<1) return Math.round(v*10000)+' 万'; return (a>=100?v.toFixed(0):(a>=10?v.toFixed(1):v.toFixed(2)))+' 亿'; }
    if(unit==='万亿') return v.toFixed(2)+' 万亿';
    if(unit==='bp') return (v>0?'+':'')+v.toFixed(1)+' bp';
    if(unit==='$') return '$'+Math.round(v).toLocaleString('en-US');
    return (+v).toFixed(2);
  }
  function tickFmt(v, unit){
    var a=Math.abs(v);
    if(unit==='$') return a>=1000?(v/1000).toFixed(1).replace(/\.0$/,'')+'k':String(Math.round(v));
    if(a>=100) return String(Math.round(v));
    if(a>=10) return v.toFixed(1).replace(/\.0$/,'');
    return v.toFixed(2).replace(/0+$/,'').replace(/\.$/,'');
  }
  function niceTicks(lo, hi, want){
    var span=hi-lo; if(!(span>0)) span=1;
    var raw=span/want;
    var mag=Math.pow(10, Math.floor(Math.log(raw)/Math.LN10));
    var q=raw/mag;
    var step=mag*(q>=7.5?10:q>=3.5?5:q>=1.5?2:1);
    var out=[], v=Math.ceil(lo/step)*step;
    for(var i=0;i<12&&v<=hi+step*0.01;i++,v+=step) out.push(Math.round(v*1e6)/1e6);
    return out;
  }

  function draw(){
    var data=S[st.k]||[];
    var view=st.range>0?data.slice(-st.range):data;
    st.view=view;
    if(!view.length){chart.innerHTML='<div class="sky-empty">这个指标没数据</div>'; return;}
    if(st.idx==null||st.idx>=view.length) st.idx=view.length-1;
    var W=chart.clientWidth||900; if(W<300)W=300;
    var H=290, ml=60, mr=16, mt=16, mb=26;
    var vals=view.map(function(x){return x[1];});
    var lo=Math.min.apply(null,vals), hi=Math.max.apply(null,vals);
    var thr=THR[st.k]||null;
    var withThr = thr!=null && thr <= hi*1.25 && thr >= lo - Math.max(hi-lo, 0.0001)*0.05;
    if(withThr && thr>hi) hi=thr;
    var pad=(hi-lo)*0.1 || Math.abs(hi)*0.05 || 1;
    hi+=pad; lo-=pad;
    if(lo<0 && Math.min.apply(null,vals)>=0) lo=0;
    var X=function(i){ return ml + (view.length===1?0:i*(W-ml-mr)/(view.length-1)); };
    var Y=function(v){ return mt + (hi-v)/(hi-lo)*(H-mt-mb); };
    st.geo={W:W,H:H,ml:ml,mr:mr,mt:mt,mb:mb,lo:lo,hi:hi};
    st.geo.X=X; st.geo.Y=Y;

    var out='<svg class="skychart" viewBox="0 0 '+W+' '+H+'" width="100%" height="'+H+'">';
    var ticks=niceTicks(lo,hi,4);
    for(var ti=0;ti<ticks.length;ti++){
      var tv=ticks[ti], ty=Y(tv);
      out+='<line x1="'+ml+'" y1="'+ty.toFixed(1)+'" x2="'+(W-mr)+'" y2="'+ty.toFixed(1)+'" stroke="var(--line)" stroke-width="1"/>';
      out+='<text x="'+(ml-8)+'" y="'+(ty+4).toFixed(1)+'" text-anchor="end" font-size="10" font-family="var(--mono)" fill="var(--dim)">'+tickFmt(tv,UNIT[st.k])+'</text>';
    }
    if(withThr){
      var yt=Y(thr);
      out+='<line x1="'+ml+'" y1="'+yt.toFixed(1)+'" x2="'+(W-mr)+'" y2="'+yt.toFixed(1)+'" stroke="var(--red)" stroke-width="1.2" stroke-dasharray="5 4" opacity="0.8"/>';
      out+='<text x="'+(W-mr-4)+'" y="'+(yt-5).toFixed(1)+'" text-anchor="end" font-size="10.5" fill="var(--red)">'+THRN[st.k]+' '+fmt(thr,UNIT[st.k])+'</text>';
    }
    var pts=view.map(function(p,i){return X(i).toFixed(1)+','+Y(p[1]).toFixed(1);});
    out+='<path d="M'+pts.join(' L')+' L'+X(view.length-1).toFixed(1)+','+(H-mb)+' L'+ml+','+(H-mb)+' Z" fill="var(--acc)" opacity="0.08"/>';
    out+='<path d="M'+pts.join(' L')+'" fill="none" stroke="var(--acc)" stroke-width="1.8" stroke-linejoin="round"/>';
    out+='<text x="'+ml+'" y="'+(mt-4)+'" font-size="10" fill="var(--mute)" font-family="var(--mono)">'+NM[st.k]+(UNIT[st.k]?' · '+UNIT[st.k]:'')+'</text>';
    var xlab=[[0,'start'],[Math.floor((view.length-1)/2),'middle'],[view.length-1,'end']];
    xlab.forEach(function(q){ var p=view[q[0]]; if(!p) return; if(W<520 && q[0]===Math.floor((view.length-1)/2)) return;
      out+='<text x="'+X(q[0]).toFixed(1)+'" y="'+(H-8)+'" text-anchor="'+q[1]+'" font-size="10" font-family="var(--mono)" fill="var(--dim)">'+p[0]+'</text>'; });
    out+='<g id="skyCross"></g></svg>';
    chart.innerHTML=out;
    marker();
  }

  function marker(){
    var g=document.getElementById('skyCross'); if(!g||!st.view||!st.view.length||st.idx==null) return;
    var p=st.view[st.idx], gg=st.geo, unit=UNIT[st.k];
    var x=gg.X(st.idx), y=gg.Y(p[1]);
    g.innerHTML='<line x1="'+x.toFixed(1)+'" y1="'+gg.mt+'" x2="'+x.toFixed(1)+'" y2="'+(gg.H-gg.mb)+'" stroke="var(--line2)" stroke-width="1"/>'+
      '<circle cx="'+x.toFixed(1)+'" cy="'+y.toFixed(1)+'" r="4" fill="var(--red)"/>';
    var vm=-Infinity, vmd='';
    st.view.forEach(function(q){ if(q[1]>vm){vm=q[1]; vmd=q[0];} });
    var h='<div class="ss-date">'+p[0]+'</div><div class="ss-val">'+fmt(p[1],unit)+'</div><div class="ss-name">'+NM[st.k]+'</div>';
    var thr=THR[st.k];
    if(thr!=null){
      var low=!!LOW[st.k];
      var ok=low?p[1]<=thr:p[1]>=thr;
      h+='<div class="ss-meta">'+THRN[st.k]+' <b>'+fmt(thr,unit)+'</b> · <b'+(ok?' style="color:var(--red)"':'')+'>'+(ok?'已过线':'还差 '+fmt(Math.abs(p[1]-thr),unit))+'</b></div>';
    }
    h+='<div class="ss-meta">'+(st.range>0?st.range+' 天':'全部')+'最高 <b>'+fmt(vm,unit)+'</b>（'+vmd.slice(5)+'）</div>';
    sideEl.innerHTML=h;
    dateEl.textContent=p[0];
    scrub.max=st.view.length-1; scrub.value=st.idx;
  }

  function drawTabs(){
    tabsEl.innerHTML=TABS.map(function(t){return '<button type="button" data-k="'+t[0]+'"'+(t[0]===st.k?' class="on"':'')+'>'+t[1]+'</button>';}).join('');
  }
  function drawRanges(){ [].forEach.call(rngEl.querySelectorAll('button'), function(b){ b.classList.toggle('on', +b.dataset.r===st.range); }); }
  function setMetric(k){ st.k=k; st.idx=null; stopPlay(); drawTabs(); draw(); saveHash(); }
  function saveHash(){ try{ history.replaceState(null,'','#sky='+st.k+','+st.range); }catch(e){} }
  window.LIQSKY={tabs:function(){return TABS.map(function(t){return [t[0],t[1]];});}, set:setMetric};
  var playBtn=document.getElementById('skyPlay'), playTimer=null;
  function stopPlay(){ if(playTimer){clearInterval(playTimer); playTimer=null;} if(playBtn){playBtn.textContent='▶'; playBtn.classList.remove('on');} }
  function togglePlay(){ if(playTimer){stopPlay(); return;} if(st.idx==null||st.idx>=st.view.length-1) st.idx=0; playBtn.textContent='⏸'; playBtn.classList.add('on'); playTimer=setInterval(function(){ if(st.idx>=st.view.length-1){stopPlay(); return;} st.idx++; marker(); }, 110); }
  if(playBtn) playBtn.addEventListener('click', togglePlay);

  tabsEl.addEventListener('click', function(e){ var b=e.target.closest('button[data-k]'); if(!b)return; setMetric(b.dataset.k); });
  rngEl.addEventListener('click', function(e){ var b=e.target.closest('button[data-r]'); if(!b)return; st.range=+b.dataset.r; st.idx=null; stopPlay(); drawRanges(); draw(); saveHash(); });
  scrub.addEventListener('input', function(){ st.idx=+scrub.value; marker(); });
  function hoverAt(clientX){
    var svg=chart.querySelector('svg'); if(!svg||!st.geo)return;
    var r=svg.getBoundingClientRect();
    var gx=(clientX-r.left)*st.geo.W/r.width;
    var i=Math.round((gx-st.geo.ml)/(st.geo.W-st.geo.ml-st.geo.mr)*(st.view.length-1));
    i=Math.max(0,Math.min(st.view.length-1,i));
    if(i!==st.idx){st.idx=i; marker();}
  }
  chart.addEventListener('mousemove', function(e){ hoverAt(e.clientX); });
  chart.addEventListener('click', function(e){ hoverAt(e.clientX); });
  chart.addEventListener('touchstart', function(e){ if(e.touches&&e.touches[0]) hoverAt(e.touches[0].clientX); }, {passive:true});
  chart.addEventListener('touchmove', function(e){ if(e.touches&&e.touches[0]) hoverAt(e.touches[0].clientX); }, {passive:true});
  chart.addEventListener('keydown', function(e){
    if(e.key==='ArrowLeft'||e.key==='ArrowRight'){ e.preventDefault(); st.idx=Math.max(0,Math.min(st.view.length-1,(st.idx||0)+(e.key==='ArrowRight'?1:-1))); marker(); }
  });
  var rt=null; window.addEventListener('resize', function(){ clearTimeout(rt); rt=setTimeout(draw, 150); });

  var CMAP=[['SRF','srf'],['SOFR','spread'],['SOMA','billswow'],['准备金','reserves'],['净流动性','netliq'],['金融条件','nfci'],['黄金','gold'],['BTC','btc'],['纳指','ndx'],['ZEC','zec'],['区域银行','kre']];
  [].forEach.call(document.querySelectorAll('.grid .card'), function(c){
    var kk=(c.querySelector('.k')||{}).textContent||''; if(kk.indexOf('RDE')>=0) return;
    for(var i=0;i<CMAP.length;i++){ if(kk.indexOf(CMAP[i][0])>=0){
      (function(key){ c.classList.add('clickable'); c.title='点一下 → 在互动图里看 '+(NM[key]||''); c.addEventListener('click', function(){ setMetric(key); document.getElementById('sky').scrollIntoView({behavior:'smooth',block:'start'}); }); })(CMAP[i][1]);
      break; } }
  });

  try{ var hh=location.hash; if(hh.indexOf('#sky=')===0){ var ab=hh.slice(5).split(','); if(S[ab[0]]) st.k=ab[0]; if(ab[1]!=null&&ab[1]!=='') st.range=+ab[1]; } }catch(e){}
  drawTabs(); drawRanges(); draw();
})();
</script>'''


CMDK_JS = r'''<script>
(function(){
  var box=document.createElement('div'); box.id='cmdk';
  box.innerHTML='<div class="cmdk-box"><input id="cmdkInput" autocomplete="off" placeholder="跳转：输入指标名或章节"><div class="cmdk-list" id="cmdkList"></div></div>';
  document.body.appendChild(box);
  var input=document.getElementById('cmdkInput'), list=document.getElementById('cmdkList');
  var items=[], cur=0;
  function build(){
    items=[];
    [].forEach.call(document.querySelectorAll('.nav a'), function(a){ items.push({t:a.textContent, kind:'章节', go:function(){ location.hash=a.getAttribute('href'); }}); });
    if(window.LIQSKY) window.LIQSKY.tabs().forEach(function(t){ items.push({t:t[1], kind:'指标', go:function(){ window.LIQSKY.set(t[0]); var y=document.getElementById('sky'); if(y) y.scrollIntoView({behavior:'smooth',block:'start'}); }}); });
  }
  function render(){
    var q=input.value.trim().toLowerCase();
    var fl=items.filter(function(it){ return !q||it.t.toLowerCase().indexOf(q)>=0; });
    if(cur>=fl.length) cur=Math.max(0,fl.length-1);
    list._fl=fl;
    list.innerHTML=fl.map(function(it,i){ return '<div class="cmdk-item'+(i===cur?' sel':'')+'" data-i="'+i+'"><span>'+it.t+'</span><span class="cmdk-kind">'+it.kind+'</span></div>'; }).join('') || '<div class="cmdk-item">没找到</div>';
  }
  function close(){ box.classList.remove('open'); }
  function open(){ build(); input.value=''; cur=0; render(); box.classList.add('open'); input.focus(); }
  function pick(i){ var fl=list._fl||[]; if(fl[i]){ fl[i].go(); close(); } }
  list.addEventListener('click', function(e){ var el=e.target.closest('.cmdk-item'); if(el&&el.dataset.i!=null) pick(+el.dataset.i); });
  input.addEventListener('input', function(){ cur=0; render(); });
  input.addEventListener('keydown', function(e){
    var fl=list._fl||[];
    if(e.key==='ArrowDown'){ e.preventDefault(); cur=Math.min(fl.length-1,cur+1); render(); }
    else if(e.key==='ArrowUp'){ e.preventDefault(); cur=Math.max(0,cur-1); render(); }
    else if(e.key==='Enter'){ e.preventDefault(); pick(cur); }
    else if(e.key==='Escape'){ close(); }
  });
  box.addEventListener('click', function(e){ if(e.target===box) close(); });
  document.addEventListener('keydown', function(e){
    if((e.metaKey||e.ctrlKey)&&(e.key==='k'||e.key==='K')){ e.preventDefault(); if(box.classList.contains('open')) close(); else open(); }
  });
  var tb=document.getElementById('tools');
  if(tb){ var b=document.createElement('button'); b.type='button'; b.className='toolbtn'; b.id='cmdkBtn'; b.textContent='⌘K'; b.title='快速跳转（⌘K）'; b.style.fontSize='11px'; b.addEventListener('click', open); tb.insertBefore(b, tb.firstChild); }
})();
</script>'''


def _tip(text):
    """悬停提示：data-tip 属性（原生 title 在打印/长文本上不好用，这里用自绘 tooltip）"""
    return ' data-tip="%s"' % H.escape(text).replace('"', '&quot;')


def spark(vals):
    """迷你走势线：一张没有坐标轴的小 SVG（只做趋势提示，数值看大字）"""
    v = [x for x in vals if x is not None]
    if len(v) < 4:
        return ''
    lo, hi = min(v), max(v)
    rng = (hi - lo) or 1.0
    n = len(v)
    W, H = 100.0, 24.0
    pts = ' '.join('%.1f,%.1f' % (1 + i * (W - 2) / (n - 1),
                                   H - 3 - (x - lo) / rng * (H - 6))
                   for i, x in enumerate(v))
    lx = W - 1
    ly = H - 3 - (v[-1] - lo) / rng * (H - 6)
    return ('<svg class="spark" viewBox="0 0 %d %d" preserveAspectRatio="none" aria-hidden="true">'
            '<polyline points="%s"/><circle cx="%.1f" cy="%.1f" r="1.7"/></svg>'
            % (W, H, pts, lx, ly))


def sky_json(series, cfg):
    """给互动图嵌数据：都用「好读的单位」（亿 / 万亿 / bp / 美元）。"""
    import json
    daily = series.get('daily') or {}
    weekly = series.get('weekly') or {}
    prices = series.get('prices') or {}
    nfci = (series.get('nfci') or {}).get('NFCI') or {}

    def r(v, nd):
        return None if v is None else round(v, nd)

    d = []
    for k in sorted(daily):
        v = daily[k]
        srf = v.get('srf')
        rrp = v.get('rrp')
        d.append([k,
                  None if srf is None else round(srf / 1e8, 2),
                  None if v.get('sofr') is None else round(v['sofr'], 2),
                  None if v.get('iorb') is None else round(v['iorb'], 2),
                  None if rrp is None else round(rrp / 1e8, 2)])

    # 净流动性（跟 liqmon 同一算法：WALCL − TGA − ON RRP）
    fa = series.get('fed_assets') or {}
    rrp_d = [(k, daily[k]['rrp']) for k in sorted(daily) if daily[k].get('rrp') is not None]
    w = []
    for k in sorted(weekly):
        v = weekly[k]
        f = fa.get(k)
        if f is None:
            pv = [x for x in fa if x <= k]
            f = fa[max(pv)] if pv else None
        tga = v.get('tga')
        nl = None
        if f is not None and tga is not None:
            rp = [x for dd, x in rrp_d if dd <= k]
            nl = (f - tga - (rp[-1] if rp else 0)) / 1e12
        w.append([k,
                  None if v.get('bills') is None else round(v['bills'] / 1e8, 1),
                  None if v.get('reserves') is None else round(v['reserves'] / 1e12, 4),
                  None if tga is None else round(tga / 1e12, 4),
                  None if nl is None else round(nl, 4)])

    n = [[k, round(nfci[k], 3)] for k in sorted(nfci)]
    p = {}
    for key, nd in (('gold', 1), ('btc', 0), ('ndx', 1), ('zec', 2),
                    ('kre', 2), ('real10', 2), ('dxy', 2)):
        arr = [[k, round(prices[k][key], nd)] for k in sorted(prices)
               if prices[k].get(key) is not None]
        if arr:
            p[key] = arr

    thr = {'srf': round(cfg['srf_stress_abs'] / 1e8, 0),
           'spread': cfg['spread_stress_bp'],
           'bills': round(cfg['bills_purchase_wow'] / 1e8, 0),
           'reserves': round(cfg['reserves_low'] / 1e12, 2),
           'rrp': round(cfg['rrp_low'] / 1e8, 0)}
    fa = [[k, round(v / 1e12, 3)] for k, v in sorted((series.get('fed_assets') or {}).items())]
    ba = [[k, round(v / 1000.0, 2)] for k, v in sorted((series.get('bank_assets') or {}).items())]
    hk = [[k, round(v / 1e6, 2)] for k, v in sorted((series.get('hkma_usd') or {}).items())]
    return json.dumps({'d': d, 'w': w, 'n': n, 'p': p, 'thr': thr, 'fa': fa, 'ba': ba, 'hk': hk},
                      ensure_ascii=False, separators=(',', ':'))


def howto(text):
    """图表/表格下面的小字号「怎么读」"""
    return '<div class="howto">怎么读：%s</div>' % text


def pct(v):
    return '%+.1f%%' % v if v is not None else '—'


def yi(v):
    if v is None:
        return '—'
    if abs(v) >= 1e8:
        return '%.0f 亿' % (v / 1e8)
    if abs(v) >= 1e6:
        return '%.0f 万' % (v / 1e4)
    return '0 亿'


def wan(v):
    return '%.2f 万亿' % (v / 1e12) if v is not None else '—'


def bp(v):
    return '%+.1f' % v if v is not None else '—'


def syi(v):
    """带符号亿；小数值保留一位小数"""
    if v is None:
        return '—'
    if 0 < abs(v) < 1e8:
        return '%+.1f 亿' % (v / 1e8)
    return '%+.0f 亿' % (v / 1e8)



def rmp_stacked(periods, W=900, HH=210, small=False):
    """RMP 计划堆叠柱：下段=再投资（到期续买），上段=新增 RMP（真正的增量）。
    0 的周期标一个灰色「0」，方便看出暂停期。"""
    if not periods:
        return '<div class="empty">暂无 RMP 计划数据</div>'
    rows = list(reversed(periods))[-10:]        # 时间正序，最多 10 期
    n = len(rows)
    pad_l, pad_t = 58, (26 if small else 30)
    pad_b = 34 if small else 42
    maxv = max([r['reinvest'] + r['rmp'] for r in rows] + [10])
    # 取整刻度：10/20/40/60 这种整数上限
    step = 10 if maxv <= 20 else (20 if maxv <= 60 else 50)
    top = step * (int(maxv / step) + 1)
    plot_h = HH - pad_t - pad_b
    bw = (W - pad_l - 14) / n

    def Y(v):
        return HH - pad_b - (v / top) * plot_h

    out = []
    for k in range(4):
        v = top * k / 3
        y = Y(v)
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--line)" opacity=".55"/>'
                   % (pad_l, y, W - 8, y))
        out.append('<text x="%d" y="%.1f" fill="var(--dim)" font-size="9" text-anchor="end">%.0f 亿</text>'
                   % (pad_l - 6, y + 3, v * 10))
    cur_i = n - 1
    for i, r in enumerate(rows):
        x = pad_l + i * bw + bw * 0.2
        w = bw * 0.6
        rein, rmp = r['reinvest'], r['rmp']
        if rein:
            y0 = Y(rein)
            out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="1" fill="var(--chart-blue)"/>'
                       % (x, y0, w, max(Y(0) - y0, 1)))
        if rmp:
            y0 = Y(rein + rmp)
            out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="1" fill="var(--ylw)"/>'
                       % (x, y0, w, max(Y(rein) - y0, 1)))
            out.append('<text x="%.1f" y="%.1f" fill="var(--ylw)" font-size="9" text-anchor="middle">%.0f</text>'
                       % (x + w / 2, y0 - 3, rmp * 10))
        else:
            out.append('<text x="%.1f" y="%.1f" fill="var(--mute)" font-size="9" text-anchor="middle">0</text>'
                       % (x + w / 2, Y(rein) - 3))
        lbl = r['start'][5:]
        out.append('<text x="%.1f" y="%d" fill="%s" font-size="%d" text-anchor="middle">%s</text>'
                   % (x + w / 2, HH - pad_b + 14, 'var(--tx)' if i == cur_i else 'var(--dim)',
                      9 if small else 10, lbl))
    # 图例（一行，三块，按宽度排）
    out.append('<rect x="%d" y="%d" width="8" height="8" fill="var(--chart-blue)"/>' % (pad_l, 4))
    out.append('<text x="%d" y="12" fill="var(--dim)" font-size="9">再投资</text>' % (pad_l + 12))
    out.append('<rect x="%d" y="%d" width="8" height="8" fill="var(--ylw)"/>' % (pad_l + 62, 4))
    out.append('<text x="%d" y="12" fill="var(--dim)" font-size="9">新增 RMP</text>' % (pad_l + 74))
    out.append('<text x="%d" y="12" fill="var(--mute)" font-size="9">灰 0 = 该期暂停</text>' % (pad_l + 140))
    return '<svg viewBox="0 0 %d %d">%s</svg>' % (W, HH, ''.join(out))


def chart(rows, threshold, unit_fmt=None, annotate_last=False):
    """柱状图：左轴刻度 + 网格 + 阈值虚线 + 首尾日期"""
    if not rows:
        return '<div class="empty">暂无数据</div>'
    fmt = unit_fmt or (lambda v: yi(v))
    W, HH, pad_l, pad_b = 900, 210, 52, 34
    n = len(rows)
    raw = max([v for _, v in rows] + [threshold * 1.15]) or 1.0
    # 取整刻度：把峰值向上取到 1/2/5×10^n，再分 4 档，避免 417/313/208 这种怪刻度
    import math as _m
    def _nice(v):
        """把刻度步长取成 1/2/2.5/5/10×10^n 里最小的 ≥ v 的那个（避免 104 亿被抬到 200 亿）"""
        if v <= 0:
            return 1.0
        e = 10 ** _m.floor(_m.log10(v))
        f = v / e
        for nf in (1, 2, 2.5, 5, 10):
            if f <= nf * 1.0000001:
                return nf * e
        return 10 * e
    step = _nice(raw / 5.0)
    peak = step * 5
    plot_h = HH - pad_b - 12
    bw = (W - pad_l - 8) / n
    parts = []
    # y 轴刻度（0 到峰值，5 等分）
    for k in range(6):
        v = peak * k / 5
        y = HH - pad_b - (v / peak) * plot_h
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--line)" opacity=".55"/>'
                     % (pad_l, y, W - 8, y))
        parts.append('<text x="2" y="%.1f" fill="var(--dim)" font-size="9">%s</text>'
                     % (y + 3, fmt(v)))
    for i, (d, v) in enumerate(rows):
        h = (v / peak) * plot_h
        x = pad_l + i * bw
        y = HH - pad_b - h
        if annotate_last and i == len(rows) - 1:
            parts.append('<text x="%.1f" y="%.1f" fill="var(--tx)" font-size="10" text-anchor="end">%s</text>'
                         % (x + bw, y - 4, fmt(v)))
        color = 'var(--ylw)' if v >= threshold else 'var(--chart-blue)'
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="1" fill="%s"%s/>'
                     % (x + 0.6, y, max(bw - 1.2, 1), max(h, 1), color,
                        _tip('%s\n数值：%s' % (d, fmt(v)))))
    # 零基线
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="var(--mute)"/>'
                 % (pad_l, HH - pad_b, W - 8, HH - pad_b))
    ty = HH - pad_b - (threshold / peak) * plot_h
    parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--ylw)" '
                 'stroke-dasharray="4 4" opacity=".8"/>' % (pad_l, ty, W - 8, ty))
    parts.append('<text x="%d" y="%.1f" fill="var(--ylw)" font-size="9" text-anchor="end">阈值 %s</text>'
                 % (W - 10, max(ty - 4, 12), fmt(threshold)))
    parts.append('<text x="%d" y="%d" fill="var(--dim)" font-size="10">%s</text>'
                 % (pad_l, HH - 10, rows[0][0]))
    parts.append('<text x="%d" y="%d" fill="var(--dim)" font-size="10" text-anchor="end">%s</text>'
                 % (W - 8, HH - 10, rows[-1][0]))
    return '<svg viewBox="0 0 %d %d">%s</svg>' % (W, HH, ''.join(parts))


def line_chart(pts, threshold=None, color='var(--acc)', yfmt='%.1f', max_n=None,
                extra=None, names=None):
    """通用折线图：网格 + 首尾日期 + 末点数值 + 可选阈值虚线 + 可选第二条线"""
    if max_n and len(pts) > max_n:
        pts = pts[-max_n:]
    pts = [(d, v) for d, v in pts if v is not None]
    if extra:
        extra = [(c, [(d, v) for d, v in ps if v is not None]) for c, ps in extra]
        extra = [(c, ps) for c, ps in extra if ps]
    if not pts:
        return '<div class="empty">暂无数据</div>'
    W, HH, pad_l, pad_b = 900, 180, 40, 30
    vals = [v for _, v in pts] + [v for _, ps in (extra or []) for _, v in ps]
    lo, hi = min(vals), max(vals)
    if threshold is not None:
        lo, hi = min(lo, threshold), max(hi, threshold)
    rng = (hi - lo) or 1.0
    lo -= rng * 0.1
    hi += rng * 0.1

    def X(i):
        return pad_l + i * (W - pad_l * 2) / (len(pts) - 1 if len(pts) > 1 else 1)

    def Y(v):
        return HH - pad_b - (v - lo) / (hi - lo) * (HH - pad_b - 14)

    parts = []
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        y = Y(v)
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--line)" opacity=".6"/>'
                     % (pad_l, y, W - pad_l, y))
        parts.append('<text x="2" y="%.1f" fill="var(--dim)" font-size="9">%s</text>'
                     % (y + 3, yfmt % v))
    if threshold is not None:
        ty = Y(threshold)
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--ylw)" '
                     'stroke-dasharray="4 4"/>' % (pad_l, ty, W - pad_l, ty))
        parts.append('<text x="%d" y="%.1f" fill="var(--ylw)" font-size="9" text-anchor="end">阈 %s</text>'
                     % (W - pad_l - 6, ty - 4, yfmt % threshold))
    poly = ' '.join('%.1f,%.1f' % (X(i), Y(v)) for i, (_, v) in enumerate(pts))
    parts.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="1.6"/>'
                 % (poly, color))
    lx, lv = pts[-1]
    parts.append('<circle cx="%.1f" cy="%.1f" r="2.6" fill="%s"/>' % (X(len(pts) - 1), Y(lv), color))
    parts.append('<text x="%d" y="12" fill="%s" font-size="10" text-anchor="end">末值 %s</text>'
                 % (W - pad_l - 6, color, yfmt % lv))
    # 悬停热区（每个交易日一条）
    n = len(pts)
    step = (W - pad_l * 2) / (n - 1 if n > 1 else 1)
    for i, (d, v) in enumerate(pts):
        tip_txt = '%s\n%s：%s' % (d, names[0] if names else '数值', yfmt % v)
        if extra and names and len(names) > 1:
            ev = dict(extra[0][1]).get(d)
            if ev is not None:
                tip_txt += '\n%s：%s' % (names[1], yfmt % ev)
        parts.append('<rect x="%.1f" y="14" width="%.1f" height="%d" fill="transparent" '
                     'pointer-events="all"%s/>'
                     % (X(i) - step / 2, max(step, 1), HH - pad_b - 14, _tip(tip_txt)))
    for ec, eps in (extra or []):
        # 第二条线用独立刻度：右侧再画一列标签，避免两条线量纲不同被压平
        ev = [v for _, v in eps]
        elo, ehi = min(ev), max(ev)
        erng = (ehi - elo) or 1.0
        elo -= erng * 0.1
        ehi += erng * 0.1

        def EY(v):
            return HH - pad_b - (v - elo) / (ehi - elo) * (HH - pad_b - 14)

        epoly = ' '.join('%.1f,%.1f' % (X(i), EY(v)) for i, (_, v) in enumerate(eps))
        parts.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="1.4" opacity=".9"/>'
                     % (epoly, ec))
        for k in (0, 2, 4):
            v = elo + (ehi - elo) * k / 4
            parts.append('<text x="%d" y="%.1f" fill="%s" font-size="9" text-anchor="end">%s</text>'
                         % (W - 2, EY(v) + 3, ec, yfmt % v))
    parts.append('<text x="%d" y="%d" fill="var(--dim)" font-size="10">%s</text>' % (pad_l, HH - 8, pts[0][0]))
    parts.append('<text x="%d" y="%d" fill="var(--dim)" font-size="10" text-anchor="end">%s</text>'
                 % (W - pad_l, HH - 8, lx))
    return '<svg viewBox="0 0 %d %d">%s</svg>' % (W, HH, ''.join(parts))


def multi_line(series_list, max_n=120):
    """多资产归一化折线（起点=100）"""
    out = []
    for label, color, pairs in series_list:
        if max_n and len(pairs) > max_n:
            pairs = pairs[-max_n:]
        pairs = [(d, v) for d, v in pairs if v is not None]
        if len(pairs) < 2:
            continue
        base = pairs[0][1] or 1.0
        out.append((label, color, [(d, v / base * 100) for d, v in pairs]))
    if not out:
        return '<div class="empty">暂无资产数据</div>'
    W, HH, pad_l, pad_b = 900, 180, 40, 30
    allv = [v for _, _, pts in out for _, v in pts]
    lo, hi = min(allv), max(allv)
    rng = (hi - lo) or 1.0
    lo -= rng * 0.08
    hi += rng * 0.08
    n = max(len(pts) for _, _, pts in out)

    def X(i):
        return pad_l + i * (W - pad_l * 2) / (n - 1 if n > 1 else 1)

    def Y(v):
        return HH - pad_b - (v - lo) / (hi - lo) * (HH - pad_b - 14)

    parts = []
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        y = Y(v)
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--line)" opacity=".6"/>'
                     % (pad_l, y, W - pad_l, y))
        parts.append('<text x="2" y="%.1f" fill="var(--dim)" font-size="9">%.0f</text>'
                     % (y + 3, v))
    # 基准线 100
    parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--mute)" stroke-dasharray="3 3"/>'
                 % (pad_l, Y(100), W - pad_l, Y(100)))
    for label, color, pts in out:
        poly = ' '.join('%.1f,%.1f' % (X(i), Y(v)) for i, (_, v) in enumerate(pts))
        parts.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="1.5"/>' % (poly, color))
    # 右上角统一列末值（分色），避免贴线标签互相重叠
    segs = ''.join('<tspan fill="%s">%s %.0f</tspan>%s'
                   % (color, label, pts[-1][1], '　' if i < len(out) - 1 else '')
                   for i, (label, color, pts) in enumerate(out))
    parts.append('<text x="%d" y="12" font-size="10" text-anchor="end" fill="var(--dim)">末值 %s</text>'
                 % (W - pad_l - 6, segs))
    # 悬停热区：同一天三资产归一化值
    base_dates = [d for d, _ in out[0][2]]
    n2 = len(base_dates)
    step2 = (W - pad_l * 2) / (n2 - 1 if n2 > 1 else 1)
    idx = {label: dict(pts) for label, _, pts in out}
    for i, d in enumerate(base_dates):
        lines = ['%s' % d]
        for label, _, _ in out:
            v = idx[label].get(d)
            if v is not None:
                lines.append('%s：%.0f（起点=100）' % (label, v))
        parts.append('<rect x="%.1f" y="14" width="%.1f" height="%d" fill="transparent" '
                     'pointer-events="all"%s/>'
                     % (X(i) - step2 / 2, max(step2, 1), HH - pad_b - 14, _tip('\n'.join(lines))))
    d0 = out[0][2][0][0]
    d1 = out[0][2][-1][0]
    parts.append('<text x="%d" y="%d" fill="var(--dim)" font-size="10">%s</text>' % (pad_l, HH - 8, d0))
    parts.append('<text x="%d" y="%d" fill="var(--dim)" font-size="10" text-anchor="end">%s</text>'
                 % (W - pad_l, HH - 8, d1))
    return '<svg viewBox="0 0 %d %d">%s</svg>' % (W, HH, ''.join(parts))


def status_band(daily, max_n=90, srf_abs=20e9, spread_abs=10.0):
    """近 N 日状态条带（按 SRF 峰值/利差回算；不含买债信号）"""
    days = sorted(d for d in daily
                  if daily[d].get('srf') is not None or daily[d].get('sofr') is not None)[-max_n:]
    cells = []
    for d in days:
        r = daily[d]
        srf = r.get('srf') or 0
        sp = None
        if r.get('sofr') is not None and r.get('iorb') is not None:
            sp = (r['sofr'] - r['iorb']) * 100
        if srf >= srf_abs and (sp is not None and sp >= spread_abs):
            c = 'var(--red)'
        elif srf >= srf_abs:
            c = 'var(--ylw)'
        elif sp is not None and sp >= spread_abs:
            c = 'var(--ylw)'
        else:
            c = 'var(--chart-blue)'
        sp_txt = ('%.1fbp' % sp) if sp is not None else '—'
        state = {'var(--red)': '双重告警', 'var(--ylw)': 'SRF/利差告警', 'var(--chart-blue)': '平静'}[c]
        cells.append('<rect x="%.1f" y="10" width="%.1f" height="16" rx="2" fill="%s" opacity=".85"%s/>'
                     % (4 + len(cells) * 10, 8.0, c,
                        _tip('%s\nSRF %.1f 亿 · 利差 %s\n状态：%s' % (d, srf / 1e8, sp_txt, state))))
    W = max(900, len(cells) * 10 + 12)
    d0, d1 = (days[0], days[-1]) if days else ('', '')
    leg = ('<text x="12" y="60" font-size="9" fill="var(--dim)">%s</text>'
           '<text x="%d" y="60" font-size="9" fill="var(--dim)" text-anchor="end">%s</text>'
           % (d0, W - 6, d1))
    leg += ('<text x="12" y="44" font-size="9" fill="var(--dim)">'
           '<tspan fill="var(--chart-blue)">■</tspan> 平静　'
           '<tspan fill="var(--ylw)">■</tspan> SRF/利差告警　'
           '<tspan fill="var(--red)">■</tspan> 双重告警　'
           '（每天一列，近 %d 个交易日，按数据回算）</text>' % len(days))
    return '<svg viewBox="0 0 %d 66">%s%s</svg>' % (W, ''.join(cells), leg)



def badge(light):
    cls = {'green': 'b-grn', 'yellow': 'b-ylw', 'red': 'b-red'}.get(light, 'b-gry')
    txt = {'green': '无压力', 'yellow': '挤压/逼宫中 · 等联储转向',
           'red': 'RMP 计划已公布', 'grey': '数据不足'}.get(light, light)
    return '<span class="badge %s">%s</span>' % (cls, H.escape(txt))


def render(series, state, cfg, result):
    daily = series.get('daily') or {}
    weekly = series.get('weekly') or {}
    m = result.get('metrics') or {}
    light = result.get('light') or 'grey'
    now = datetime.now(TZ).strftime('%Y-%m-%d %H:%M')
    dkeys = sorted(d for d in daily
                   if daily[d].get('srf') is not None or daily[d].get('sofr') is not None)
    wkeys = sorted(weekly)

    srf = m.get('srf')
    spread = m.get('spread_bp')
    bw = m.get('bills_wow')
    rs = m.get('reserves')
    cards = (
        '<div class="grid">'
        '<div class="card"><div class="k">SRF 近 %d 日峰值</div><div class="v">%s</div>'
        '<div class="n">峰值日 %s · 最新 %s%s · 挤压线 %s</div></div>'
        '<div class="card"><div class="k">SOFR − IORB</div><div class="v %s">%s</div>'
        '<div class="n">SOFR %s / IORB %s%s · EFFR %s</div></div>'
        '<div class="card"><div class="k">SOMA 短债周增</div><div class="v %s">%s</div>'
        '<div class="n">周增 ≥ %s 视为 RMP 启动</div></div>'
        '<div class="card"><div class="k">准备金</div><div class="v %s">%s</div>'
        '<div class="n">RRP 余额 %s</div></div>'
        '<div class="card"><div class="k">净流动性代理 NL（Fed−TGA−RRP）</div><div class="v">%s</div>'
        '<div class="n">4 周 %s · 13 周 %s · 数据日 %s</div></div>'
        '<div class="card"><div class="k">金融条件 NFCI / ANFCI</div><div class="v">%s</div>'
        '<div class="n">4 周变化 %s · 数据日 %s　<span style="color:var(--dim)">&lt;0 = 比历史平均松</span></div></div>'
        '<div class="card"><div class="k">准备金需求弹性 RDE</div><div class="v">%s</div>'
        '<div class="n">95%% 区间 %s → %s · %s</div></div></div>'
    ) % (
        int(m.get('srf_window') or cfg.get('srf_window', 5)), yi(m.get('srf_max')),
        H.escape(str(m.get('srf_max_date') or '—')),
        yi(srf), '（仅上午场）' if m.get('srf_partial') else '',
        yi(cfg['srf_stress_abs']),
        'hi' if (spread is not None and spread >= cfg['spread_stress_bp']) else '',
        ('%s bp' % bp(spread)) if spread is not None else '—',
        '%.2f%%' % m['sofr'] if m.get('sofr') is not None else '—',
        '%.2f%%' % m['iorb'] if m.get('iorb') is not None else '—',
        ('（%s）' % (m.get('spread_date') or '')[-5:]) if m.get('spread_date') else '',
        '%.2f%%' % m['effr'] if m.get('effr') is not None else '—',
        'hot' if (bw is not None and bw >= cfg['bills_purchase_wow']) else '',
        syi(bw), yi(cfg['bills_purchase_wow']),
        'hi' if (rs is not None and rs < cfg['reserves_low']) else '', wan(rs), yi(m.get('rrp')),
        ('%.2f 万亿' % m['netliq']) if m.get('netliq') is not None else '—',
        ('%+.0f 亿' % (m['netliq_4w'] * 1e4)) if m.get('netliq_4w') is not None else '—',
        ('%+.0f 亿' % (m['netliq_13w'] * 1e4)) if m.get('netliq_13w') is not None else '—',
        H.escape(str(m.get('netliq_date') or '—')),
        ('%.2f / %.2f' % (m['nfci'], m['anfci'])) if m.get('nfci') is not None and m.get('anfci') is not None else '—',
        ('%+.2f' % ((m.get('nfci_4w') or 0))) if m.get('nfci_4w') is not None else '—',
        H.escape(str(m.get('nfci_date') or '—')),
        ('%+.2f' % m['rde']) if m.get('rde') is not None else '—',
        ('[%+.2f, %+.2f]' % (m['rde_lo'], m['rde_hi'])) if m.get('rde_lo') is not None and m.get('rde_hi') is not None else '—',
        ('显著（0 不在区间内）' if m.get('rde_sig') else '不显著（仍充裕）') if m.get('rde_sig') is not None else '—',
        H.escape(str(m.get('rde_date') or '—')))

    r10, dxy = m.get('real10_chg20'), m.get('dxy_chg20')
    if r10 is not None and dxy is not None:
        env = ('实际利率 %s、美元 %s → %s（FRED 日频）'
               % ('上行' if r10 > 0 else '下行',
                  '走强' if dxy > 0 else '走弱',
                  '压制金价' if (r10 > 0 or dxy > 0) else '利好金价'))
    else:
        env = '实际利率与美元指数数据暂缺'
    asset_cards = ''
    if m.get('gold_px') or m.get('btc_px'):
        asset_cards = (
            '<div class="grid" style="margin-top:12px">'
            '<div class="card"><div class="k">黄金 %s</div><div class="v">$%s</div>'
            '<div class="n">20 日 %s · 60 日 %s · 距 1 年高点 %s</div></div>'
            '<div class="card"><div class="k">BTC/USDT</div><div class="v">$%s</div>'
            '<div class="n">20 日 %s · 60 日 %s · 距 1 年高点 %s · 他说的底 4.1 万</div></div>'
            '<div class="card"><div class="k">纳指 100</div><div class="v">%s</div>'
            '<div class="n">20 日 %s · 60 日 %s · 距 1 年高点 %s · 逼宫线 %s</div></div>'
            '<div class="card"><div class="k">ZEC（他的高 beta 标的）</div><div class="v">$%s</div>'
            '<div class="n">20 日 %s · 60 日 %s · 他说「BTC 是马、ZEC 是快马」</div></div>'
            '<div class="card"><div class="k">区域银行 KRE（压力确认）</div><div class="v">$%s</div>'
            '<div class="n">20 日 %s · 60 日 %s · 距 1 年高点 %s · 距 1 年低点 %s</div></div>'
            '</div>'
            '<div class="note">10Y 实际利率 <b>%s%%</b>（20 日 %s）· 美元指数 <b>%s</b>（20 日 %s）'
            '—— %s（实际利率截至 %s、美元贸易加权指数 DTWEXBGS 截至 %s，<b>不是 ICE DXY</b>）<br><span style="font-size:11px">价格与 20/60 日涨跌幅均按 <b>UTC 已收盘</b>的日线计算，'
            '不含当天还没收盘的 K 线（否则同一天不同时刻能算出相反的结论）。</span></div>'
        ) % (H.escape(m.get('gold_src') or 'GC=F'),
             ('%.0f' % m['gold_px']) if m.get('gold_px') else '—',
             pct(m.get('gold_ret20')), pct(m.get('gold_ret60')), pct(m.get('gold_hi_gap')),
             ('%.0f' % m['btc_px']) if m.get('btc_px') else '—',
             pct(m.get('btc_ret20')), pct(m.get('btc_ret60')), pct(m.get('btc_hi_gap')),
             ('%.0f' % m['ndx_px']) if m.get('ndx_px') else '—',
             pct(m.get('ndx_ret20')), pct(m.get('ndx_ret60')), pct(m.get('ndx_hi_gap')),
             ('%.0f' % m['ndx_mar_low']) if m.get('ndx_mar_low') else '—',
             ('%.2f' % m['zec_px']) if m.get('zec_px') else '—',
             pct(m.get('zec_ret20')), pct(m.get('zec_ret60')),
             ('%.2f' % m['kre_px']) if m.get('kre_px') else '—',
             pct(m.get('kre_ret20')), pct(m.get('kre_ret60')),
             pct(m.get('kre_hi_gap')), pct(m.get('kre_low_gap')),
             ('%.2f' % m['real10']) if m.get('real10') is not None else '—',
             pct(m.get('real10_chg20')),
             ('%.1f' % m['dxy']) if m.get('dxy') is not None else '—',
             pct(m.get('dxy_chg20')), env,
             H.escape(str(m.get('real10_date') or '—')), H.escape(str(m.get('dxy_date') or '—')))

    rules = result.get('rules') or []
    # 按严重度排序：已触发 > 警示 > 信号 > 背景（同级别保持原顺序）
    _order = {'trigger': 0, 'warn': 1, 'signal': 2, 'info': 3}
    rules = sorted(rules, key=lambda r: _order.get(r.get('level'), 9))
    if rules:
        rules_html = '<ul class="rules">' + ''.join(
            '<li><span class="pill %s">%s</span>%s</li>'
            % ({'trigger': 'p-trig', 'warn': 'p-warn', 'signal': 'p-sig'}.get(r['level'], 'p-info'),
               {'trigger': '已触发', 'warn': '警示', 'signal': '信号'}.get(r['level'], '背景'),
               H.escape(r['text']))
            for r in rules) + '</ul>'
    else:
        rules_html = '<div class="empty">当前没有规则被触发。</div>'

    tail = ''
    p99, med = m.get('sofr_p99'), m.get('sofr')
    if p99 is not None and med is not None:
        tail = (' 当天 SOFR 尾部（99 分位）%.2f%% vs 中位 %.2f%%：%s'
                % (p99, med,
                   '尾部明显高于中位，说明有机构在付高价借钱' if p99 - med >= 0.05
                   else '尾部与中位接近，资金分布正常'))

    pts = [(d, daily[d]['srf']) for d in dkeys if daily[d].get('srf') is not None][-60:]
    svg = chart(pts, cfg['srf_stress_abs'])
    ws = (series.get('tsy') or [])
    rmp_rows = [(o['date'], o['amt']) for o in ws if o.get('amt')]
    rmp_chart = chart(rmp_rows[-40:], 10e9, annotate_last=True)
    plans = ((series.get('rmp_sched') or {}).get('periods') or [])[:13]
    rmp_plan_chart = rmp_stacked(plans)

    # 图表：利差折线 / 资产归一化 / 状态带 / 周度双线与短债柱
    spread_pts = []
    for d in dkeys[-60:]:
        r = daily[d]
        if r.get('sofr') is not None and r.get('iorb') is not None:
            spread_pts.append((d, round((r['sofr'] - r['iorb']) * 100, 1)))
    spread_chart = line_chart(spread_pts, threshold=cfg['spread_stress_bp'],
                              color='var(--acc)', yfmt='%+.1f', names=('SOFR−IORB',))

    prices = series.get('prices') or {}

    fresh = []
    if m.get('srf_latest'):
        fresh.append('SRF 至 %s%s' % (m['srf_latest'],
                                      '（仅上午场）' if m.get('srf_partial') else ''))
    if m.get('spread_date'):
        fresh.append('利差 %s' % m['spread_date'])
    if m.get('bills_day'):
        fresh.append('周度 %s' % m['bills_day'])
    if m.get('price_closed_date'):
        fresh.append('行情 %s（收盘）' % m['price_closed_date'])
    fresh_html = ('<div class="note">数据截至：%s —— 每项数据都有自己的发布日期'
                  '（SOFR 晚一天、周度按周更新），别拿旧数比新数。</div>'
                  % ' · '.join(fresh)) if fresh else ''
    def pp(field, n=120):
        ds = sorted(dd for dd in prices if prices[dd].get(field) is not None)
        return [(dd, prices[dd][field]) for dd in ds[-n:]]
    asset_chart = multi_line([('黄金', 'var(--ylw)', pp('gold')),
                              ('BTC', 'var(--acc)', pp('btc')),
                              ('纳指100', 'var(--dim)', pp('ndx'))])

    band_chart = status_band(daily, 90, cfg['srf_stress_abs'], cfg['spread_stress_bp'])

    res_pts = [(d, weekly[d]['reserves'] / 1e12) for d in wkeys
               if weekly[d].get('reserves') is not None][-36:]
    tga_pts = [(d, weekly[d]['tga'] / 1e12) for d in wkeys
               if weekly[d].get('tga') is not None][-36:]
    week_line = line_chart(res_pts, None, 'var(--ylw)', '%.2f',
                           extra=[('var(--acc)', tga_pts)], names=('准备金（万亿）', 'TGA（万亿）'))

    bills_pts = []
    prev_b = None
    prev_bd = None
    for d in wkeys:
        b = weekly[d].get('bills')
        if b is None:
            continue
        if prev_b is not None:
            try:
                gap = (datetime.strptime(d, '%Y-%m-%d')
                       - datetime.strptime(prev_bd, '%Y-%m-%d')).days
            except Exception:
                gap = 7
            weeks = max(1, int(round(gap / 7.0)))
            if 4 <= gap <= 60:
                bills_pts.append((d, (b - prev_b) / weeks))
        prev_b, prev_bd = b, d
    bills_chart = chart(bills_pts[-36:], cfg['bills_purchase_wow'])

    drows = []
    for d in reversed(dkeys[-22:]):          # 约一个月的交易日
        r = daily[d]
        sp = None
        if r.get('sofr') is not None and r.get('iorb') is not None:
            sp = round((r['sofr'] - r['iorb']) * 100, 1)
        pending = (d == dkeys[-1] and (r.get('srf_ops') or 0) < 2)
        drows.append(
            '<tr><td>%s%s</td><td class="%s">%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
            % (d, '<span class="n"> 仅上午场</span>' if pending else '',
               'hi' if (r.get('srf') or 0) >= cfg['srf_stress_abs'] else '',
               yi(r.get('srf')),
               '%.2f%%' % r['sofr'] if r.get('sofr') is not None else '—',
               '%.2f%%' % r['iorb'] if r.get('iorb') is not None else '—',
               bp(sp), yi(r.get('rrp'))))

    # 先把「同一周被拆成两行」的合并（H.4.1 周三 vs SOMA 时点值可能错开一两天）
    merged = []
    for d in wkeys[-10:]:
        rec = dict(weekly[d])
        if merged:
            pd_, prec = merged[-1]
            try:
                gap = (datetime.strptime(d, '%Y-%m-%d') - datetime.strptime(pd_, '%Y-%m-%d')).days
            except ValueError:
                gap = 99
            if 0 < gap <= 4:
                # 互补字段合并：准备金/TGA 与 bills/SOMA 在相邻两天
                prec.update({k: v for k, v in rec.items() if v is not None})
                continue
        merged.append((d, rec))

    prev_bills = None
    prev_bills_day = None
    wrows = []
    for d, w in merged:
        b = w.get('bills')
        b = w.get('bills')
        delta = None
        if b is not None and prev_bills is not None:
            try:
                gap = (datetime.strptime(d, '%Y-%m-%d')
                       - datetime.strptime(prev_bills_day, '%Y-%m-%d')).days
            except Exception:
                gap = 7
            weeks = max(1, int(round(gap / 7.0)))
            if 4 <= gap <= 60:
                delta = (b - prev_bills) / weeks
        wrows.append(
            '<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="%s">%s</td></tr>'
            % (d, wan(w.get('reserves')), wan(w.get('tga')), yi(w.get('bills')),
               yi(w.get('soma_total')),
               'hot' if (delta is not None and delta >= cfg['bills_purchase_wow']) else '',
               syi(delta)))
        if b is not None:
            prev_bills, prev_bills_day = b, d

    th = '<tr><th>日期</th><th>SRF</th><th>SOFR</th><th>IORB</th><th>利差(bp)</th><th>RRP</th></tr>'
    if len(drows) > 10:
        daily_tables = ('<table>%s%s</table>'
                        '<details class="more" open><summary>▾ 折叠更早 %d 天（点一下收起）</summary>'
                        '<table>%s%s</table></details>'
                        % (th, ''.join(drows[:10]), len(drows) - 10, th, ''.join(drows[10:])))
    else:
        daily_tables = '<table>%s%s</table>' % (th, ''.join(drows))

    fired = state.get('fired') or {}
    keys = sorted(fired, reverse=True)[:15]
    frows = ''.join('<li>%s · <b>%s</b></li>'
                    % (H.escape(k.split(':')[0]),
                       H.escape(RULE_NAMES.get(k.split(':')[1], k.split(':')[1])))
                    for k in keys) or '<li>暂无</li>'

    head = '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
    head += '<meta name="viewport" content="width=device-width,initial-scale=1">'
    # 打开着标签页就自动刷新（本地文件没有推送，靠这个实现"看着它更新"）
    head += '<meta http-equiv="refresh" content="300">'
    head += '<title>美元流动性监控</title><style>%s</style>%s</head><body><div class="wrap">' % (CSS, TIP_JS)
    head += '<h1>美元流动性监控%s</h1>' % badge(light)

    stale = ''
    ref = m.get('srf_latest') or result.get('data_date')
    if ref:
        try:
            gap = (datetime.now(TZ).date() - datetime.strptime(ref, '%Y-%m-%d').date()).days
            if gap >= 5:
                stale = ('<div class="stale">⚠️ SRF 最新数据停在 %s，距今 %d 天——'
                         '可能是关机/睡眠太久，或数据源异常（见第九节与 liq.log）</div>'
                         % (H.escape(ref), gap))
        except ValueError:
            pass
    lag_txt = ''
    _age = m.get('srf_age')
    if _age is not None and _age >= 2:
        lag_txt = '（SRF 距今天 %d 天%s）' % (_age, '，周末无操作属正常' if _age <= 3 else '')
    _key_dates = [m.get('srf_latest'), m.get('spread_date'),
                  (max(wkeys) if wkeys else None)]
    _oldest = min([x for x in _key_dates if x], default=None)
    head += ('<div class="sub">数据日 %s（美东） · 生成于 %s 北京时间 · 只在状态变化时推送 %s%s</div>'
             % (H.escape(str(result.get('data_date') or '—')), now, lag_txt,
                ('　·　关键数据最旧到 <b>%s</b>' % H.escape(_oldest)) if _oldest else '')) + stale
    head += ('<div class="why"><b>记一下：美联储什么时候会重新下场买短债（RMP）。</b>'
             '海耶斯那套说法：钱先紧，股市跌到逼宫，联储认怂（停加息 + 恢复买债），然后黄金先涨、币跟上、股票最后。'
             '这页有 7 个指标、6 条规则、一盏灯，数都能查；他说的 5 个入场条件逐条对着，他本人有没有动手也记着。'
             '<br>第一次来，先看下面「结论」。术语不懂，翻「缩写小抄」。</div>')
    head += ('<div class="howto" style="margin:10px 0 0">读的顺序：'
             '结论 → 一、当前状态 → 海耶斯窗口 → 二、资金面图 → 七、看不懂？三分钟看完。'
             '术语卡住就跳去「缩写小抄」。</div>')
    if m.get('offline'):
        head += ('<div class="stale" style="margin-top:12px">📡 本轮生成时<b>没有网络</b>'
                 '（关机/唤醒后代理未就绪）——本页用的是缓存数据，网络恢复后下一轮自动刷新。</div>')

    # v3：给卡片加迷你走势（近 60 日 / 周），只看趋势，不标数字
    import re as _sre

    def _sp_add(html, label, sv):
        if not sv:
            return html
        mm = _sre.search(r'<div class="k">[^<]*' + _sre.escape(label) + r'[^<]*</div>', html)
        if not mm:
            return html
        jj = html.find('</div></div>', mm.end())
        if jj < 0:
            return html
        return html[:jj] + sv + html[jj:]

    _dd = sorted(daily)
    _wk = sorted(weekly)
    _srf_v = [daily[d].get('srf') for d in _dd][-60:]
    _sp_v = [((daily[d]['sofr'] - daily[d]['iorb']) * 100)
             for d in _dd if daily[d].get('sofr') is not None and daily[d].get('iorb') is not None][-60:]
    _bw_v = [(weekly[_wk[i]]['bills'] - weekly[_wk[i - 1]]['bills'])
             for i in range(1, len(_wk))
             if weekly[_wk[i]].get('bills') is not None and weekly[_wk[i - 1]].get('bills') is not None][-26:]
    _rs_v = [weekly[d].get('reserves') for d in _wk][-26:]
    # 净流动性（跟 liqmon 里同一算法）
    _fa = series.get('fed_assets') or {}
    _rrp_d = [(d, daily[d]['rrp']) for d in _dd if daily[d].get('rrp') is not None]
    _nl_v = []
    for d in _wk:
        fa = _fa.get(d)
        if fa is None:
            prev = [x for x in _fa if x <= d]
            fa = _fa[max(prev)] if prev else None
        tga = weekly[d].get('tga')
        if fa is None or tga is None:
            continue
        rp = [v for dd, v in _rrp_d if dd <= d]
        _nl_v.append((fa - tga - (rp[-1] if rp else 0.0)) / 1e12)
    _nf = ((series.get('nfci') or {}).get('NFCI') or {})
    _nf_v = [_nf[d] for d in sorted(_nf)][-52:]
    _px = series.get('prices') or {}
    _pk = sorted(_px)

    def _pvals(key):
        return [_px[d].get(key) for d in _pk][-60:]

    cards = _sp_add(cards, 'SRF 近', spark(_srf_v))
    cards = _sp_add(cards, 'SOFR − IORB', spark(_sp_v))
    cards = _sp_add(cards, 'SOMA 短债周增', spark(_bw_v))
    cards = _sp_add(cards, '准备金', spark(_rs_v))
    cards = _sp_add(cards, '净流动性代理', spark(_nl_v))
    cards = _sp_add(cards, '金融条件 NFCI', spark(_nf_v))
    asset_cards = _sp_add(asset_cards, '黄金', spark(_pvals('gold')))
    asset_cards = _sp_add(asset_cards, 'BTC/USDT', spark(_pvals('btc')))
    asset_cards = _sp_add(asset_cards, '纳指 100', spark(_pvals('ndx')))
    asset_cards = _sp_add(asset_cards, 'ZEC', spark(_pvals('zec')))
    asset_cards = _sp_add(asset_cards, '区域银行 KRE', spark(_pvals('kre')))

    body = [summary_block(result, cfg), SKY_HTML,
            '<h2>一、当前状态</h2>', cards,
            howto('从左往右：<b>SRF</b> 有没有人借不到钱；<b>SOFR−IORB</b> 借钱比存美联储贵多少；'
                  '<b>短债周增</b> 联储自己下手没有；<b>准备金 / RRP</b> 池里还剩多少。卡下面那行小字是读数线。'
                  '「准备金 3.00 万亿」是观察线，不是判决书。真正管这个的是纽约联储的 RDE（准备金需求弹性）：'
                  '95% 区间还包着 0，说明准备金对利率还没什么推力，银行体系还是 abundant（充裕）。'
                  'abundant → ample（开始有反应）→ scarce（需求曲线变陡）三档别混，RDE 显著最多说明「可能进了 ample」，也不是官方判定。'
                  '净流动性 = 美联储总资产 − TGA − ON RRP，是代理数，不是能花的现金；看它变快变慢，比看高低有用。'
                  'NFCI / ANFCI 负=比历史平均松，正=偏紧。'), fresh_html, asset_cards,
            '<div class="note">黄金、BTC、纳指只看价，不参与判灯。红灯之后看金有没有先跑过币（海耶斯说真到那步，金先动）。'
            '平时看金、币有没有先跑过纳指（背离信号，绿标）。</div>',
            '<h3 class="cap">金/币/纳指近 120 日走势（起点=100）　'
            '<span style="color:var(--ylw)">■</span> 黄金　'
            '<span style="color:var(--acc)">■</span> BTC　'
            '<span style="color:var(--dim)">■</span> 纳指100　<span style="font-weight:400">谁先抬头，一眼就知道</span></h3>',
            asset_chart,
            howto('<b>KRE</b> 是美国中小银行的股价篮子。钱一紧，它通常先跌（2023 硅谷银行那回就是）。'
                  '所以放在确认层：KRE 创新低 + SRF 放量，比只看 SRF 靠谱。'
                  '三条线都是「120 天前 = 100」，比的是涨跌。鼠标悬停看每天的数值。'),
            hayes_window(series, m, cfg),
            '<h2>二、资金面图</h2>',
            '<h3 class="cap">SRF 每日用量（近 60 个交易日；橙柱 = 超过 200 亿挤压线）</h3>', svg,
            howto('每根柱子 = 那天银行从联储应急窗口借了多少。突然冒尖（尤其橙色）就是有人正常渠道借不到钱；'
                  '两天又掉回去的只是过桥，别当放水。悬停看具体金额。'),
            '<h3 class="cap">SOFR − IORB 利差（近 60 个交易日，虚线=10bp 阈值）</h3>', spread_chart,
            howto('SOFR = 拿国债抵押借钱的利率，IORB = 钱存美联储的利息。差得越大，市场越缺钱。'
                  '<b>虚线 10bp 是警戒线</b>，在 0 附近晃就是资金面平静。'),
            '<h3 class="cap">RMP 官方计划 · 每个操作周期（蓝=再投资/到期续买，橙=新增 RMP；'
            '灰横线=该期 RMP 为 0；最右为 12/14 起的新周期）</h3>', rmp_plan_chart,
            howto('蓝柱 = 到期的旧债再买（不扩表）；橙柱 = <b>新增</b> RMP（这才是扩表）。'
                  '柱上的数字是新增金额，灰「0」= 那期暂停。看橙柱亮了没、多高。'),
            '<h3 class="cap">已执行短债购买（结果口径，含到期再投资；蓝柱=日常滚动，'
            '橙柱=单笔 ≥100 亿）</h3>', rmp_chart,
            howto('每根柱 = 纽约联储<b>实际成交</b>的一笔短债购买，通常比计划晚一个周期。'
                  '17–36 亿的多是到期续买；过了 100 亿才可能是新增。'),
            '<h3 class="cap">近 90 个交易日状态带（每天一列。只用 SRF 峰值与利差回算，不含买债和逼宫，历史颜色不等于当天的灯）</h3>', band_chart,
            '<h2>三、日度明细</h2>',
            '<div class="note">先说几个规矩。SRF 一天两场（美东 8:15 / 13:30），北京晚上看到的经常只是上午场'
            '（会标「仅上午场」），全天数要等次日 1:30 左右。SOFR <b>下一个交易日</b>才发，所以最新一行常常只有 SRF、'
            '没有 SOFR；周五的 SOFR 得等下周一。周末不操作，也没有行。黄色 = 过了 200 亿挤压线。%s</div>' % tail,
            daily_tables,
            howto('一行 = 一个交易日。<b>SRF</b>：当天从应急窗口借了多少。<b>SOFR / IORB</b>：隔夜利率（SOFR 晚一天，最新行常空）。'
                  '<b>利差</b> = SOFR − IORB，正的就是市场比存美联储贵。<b>RRP</b>：货币基金停在美联储的闲钱。橙色 = 过了挤压线。'),

            '<h2>四、周度（H.4.1 / SOMA）</h2>',
            '<h3 class="cap">准备金与 TGA（近 36 周）　'
            '<span style="color:var(--ylw)">■</span> 准备金（左轴）　'
            '<span style="color:var(--acc)">■</span> TGA（右轴）</h3>', week_line,
            '<h3 class="cap">SOMA 短债周增（单位亿，虚线=150 亿触发线，与判灯同口径折算）</h3>', bills_chart,
            howto('周频图。准备金、TGA 是系统里的钱和财政部的户头；钱进 TGA，就是从银行抽水。'
                  '短债周增 ≥150 亿才算在买。每周四跟着 H.4.1 出，比日度慢。'),
            '<table><tr><th>截至日</th><th>准备金</th><th>TGA</th><th>bills</th>'
            '<th>SOMA 总量</th><th>短债周增</th></tr>%s</table>' % ''.join(wrows),
            '<div class="note">注：准备金与 TGA 来自 H.4.1，是<b>截至周三那一周的周平均值</b>（不是时点值）；'
            'bills 来自 SOMA 持仓，是<b>时点值</b>（通常周三，节假日会平移，如 11-10 是周二）。'
            '「短债周增」与判灯同口径：按间隔周数折算成每周。月末/季末当天的尖峰可能被平均掉'
            '或不在快照里；周增还含到期与再投资，近似买入量但不完全等价。</div>',
            howto('一行是一周（周三）。<b>准备金</b> = 银行存在美联储的钱（周均）。<b>TGA</b> = 财政部在美联储的账。'
                  '<b>bills</b> = 联储手里的短债存量；<b>短债周增</b> = 这存量一周的变化（含到期再买，只是近似）。'
                  '准备金降、TGA 升，就是钱被抽走。'),
            fomc_top(series, m, cfg, light),
            '<h2>五、规则</h2>', rules_html,
            howto('规则前面的标签：<b>已触发</b>＝真的发生了（红灯）；<b>警示</b>＝快到线了（黄灯）；'
                  '<b>信号</b>＝参考性的买点提示，不改灯；<b>背景</b>＝长期状态，只看不判灯。'),
            '<h2>六、最近触发记录（显示最近 15 条，共 %d 条）</h2><ul class="rules">%s</ul>'
            % (len([k for k in fired]), frows),
            howto('按时间倒着排，每次触发的日期。回看「那天发生了什么」用的。'
                  '同一条规则老出现，说明它一直在阈值边上晃。'),
            '<h2>七、看不懂？三分钟看完</h2>', help_block(m, cfg),
            '<h2>八、怎么用</h2>', usage_block(m, cfg),
            '<h2>九、数据源健康</h2>', health_block(m, state, result),
            '<div class="help"><h3 class="cap">数据时效表（每个来源各自的最新日期）</h3>%s%s</div>'
            % (freshness_block(series, m),
               howto('各家发布节奏不一样：SRF、SOFR 是日频，H.4.1 是周频，FOMC 点阵图一年就 4 次。'
                     '落后天数按今天算；周频或公告制的源落后几天很正常，标黄只提醒你这数不是今天的。')),
            '<div class="help"><h3 class="cap">数据血缘（从原始接口到页面读数）</h3>%s'
            '<p class="q" style="color:var(--dim)">每个数字都能沿这张表回溯到官方接口；'
            '观测日 ≠ 发布时间（H.4.1 周四发布的是周三的数据）。</p></div>' % lineage_block(),
            '<h2>十、已知局限（这些不是 bug，是数据和方法本身的边界）</h2>', limits_block(),
            '<h2>十一、方法与出处</h2>', method_block(cfg)]

    stamp = ('<b>可复现信息</b>：代码 commit <code>%s</code> · 阈值指纹 <code>%s</code> · '
             '规则口径 v2026-12-14 · 生成于 %s（北京）'
             % (_lm().code_version(), _lm().cfg_fingerprint(cfg),
                datetime.now(TZ).strftime('%Y-%m-%d %H:%M')))
    foot = ('<div class="foot">数据来源：纽约联储 Markets API（SRF 每日操作结果 / SOFR·EFFR·OBFR / '
            'SOMA 持仓）、FRED（IORB、WRESBAL、WTREGEN、RRPONTSYD、WALCL、NASDAQ100、DFII10、'
            'DTWEXBGS、NFCI、ANFCI）、Binance/Kraken/Coinbase（BTC/PAXG）、Yahoo（黄金 GC=F、KRE）、'
            '美联储 SEP + FOMC 声明、纽约联储 RMP 操作周期表 + RDE（xlsx）、'
            '方程式新闻（api.eqn.news）、fxtwitter（Hayes 动态）。全部免 key，0 token。<br>'
            '逻辑：SRF 用量飙升 → 联储临时接盘 → 缓冲耗尽 → 被迫买短债（RMP）→ 黄金先动、'
            '风险资产后动（是否见底要看回测，本页不背书）。<br>'
            '<a href="liq-backtest.html">→ 看规则回测（历史触发点与之后金/币表现）</a><br>'
            '<b>0 token</b>：本页由本地 Python 标准库脚本生成，无 API key、无模型调用、无第三方包；'
            '每轮约 20 个请求；SEP/声明/新闻 12–3 小时、Hayes 2 小时、RMP 计划 6 小时、RDE 7 天、'
            'KRE 2 小时走缓存，平均每 2 小时一轮，全部免 key。<br>'
            '阈值可在 liq-config.json 覆盖：SRF 挤压线 {srf} / 利差 {spread} / '
            '准备金下限 {reserves} / RRP 下限 {rrp} / 短债周增 {bills}。<br>{stamp}</div>'
            ).format(srf=yi(cfg['srf_stress_abs']),
                     spread='%.0fbp' % cfg['spread_stress_bp'],
                     reserves=wan(cfg['reserves_low']),
                     rrp=yi(cfg['rrp_low']),
                     bills=yi(cfg['bills_purchase_wow']),
                     stamp=stamp)

    html = head + ''.join(body) + foot + '</div></body></html>'

    # 章节 id + 顶部目录（长页面跳转用）
    import re as _re
    heads = []
    def _add_id(m):
        i = len(heads) + 1
        heads.append((i, _re.sub(r'<[^>]+>', '', m.group(1))))
        return '<h2 id="sec-%d">%s</h2>' % (i, m.group(1))
    html = _re.sub(r'<h2>(.*?)</h2>', _add_id, html, flags=_re.S)
    if heads:
        def _short(t):
            t = _re.sub(r'^[★\s]+', '', t)
            t = _re.sub(r'^[一二三四五六七八九十]+、', '', t)
            t = t.split('（')[0].split('：')[0]
            return t.strip()[:10]
        links = ''.join('<a href="#sec-%d">%s</a>' % (i, _short(t)) for i, t in heads)
        nav = '<div class="nav"><span>跳到：</span>%s</div>' % links
        j = html.find('</h1>')
        k = html.find('</div>', j)
        html = html[:k + 6] + nav + html[k + 6:]

    # 窄屏友好：表格各自横向滚动，不把整页撑宽
    # 已经手动包过 .tblwrap 的表格不要重复包（否则会出现嵌套两层）
    html = html.replace('<div class="tblwrap"><table', '\x00TBL\x00')
    html = html.replace('<table', '<div class="tblwrap"><table').replace('</table>', '</table></div>')
    html = html.replace('\x00TBL\x00', '<div class="tblwrap"><table')
    # v3：阅读进度条 / 交互工具条 / 脚本
    html = html.replace('<body><div class="wrap">', '<body><div id="readbar"></div><div class="wrap">', 1)
    html = html.replace('</body>', '<script id="sky-data" type="application/json">' + sky_json(series, cfg) + '</script>' + UI_HTML + SKY_JS + CMDK_JS + '</body>', 1)
    return html




def dotplot_svg(dots, med, cur_mid=None, prev=None):
    """点阵图 SVG：每个点=一位委员对年末利率中点的判断（仿美联储官方图）"""
    years = [('2026', '2026'), ('2027', '2027'), ('2028', '2028'),
             ('2029', '2029'), ('longer', '长期')]
    pts = []
    for key, label in years:
        dd = (dots.get(key) or {}).get('counts') or {}
        for rate, n in dd.items():
            for _ in range(int(n)):
                pts.append((key, label, float(rate)))
    if not pts:
        return ''
    rates = [r for _, _, r in pts] + ([cur_mid] if cur_mid else [])
    lo = min(rates) - 0.25
    hi = max(rates) + 0.25
    lo = max(0.0, lo - (lo % 0.25))
    hi = hi + (0.25 - hi % 0.25 if hi % 0.25 else 0)

    W, H = 900, 400
    ml, mr, mt, mb = 52, 16, 56, 46
    cw = (W - ml - mr) / len(years)
    def y_of(rate):
        return mt + (hi - rate) / (hi - lo) * (H - mt - mb)

    out = ['<svg viewBox="0 0 %d %d">' % (W, H),
           '<rect x="0" y="0" width="%d" height="%d" fill="var(--panel)"/>' % (W, H),
           '<text x="%d" y="12" fill="var(--dim)" font-size="10">联邦基金利率中点（%%）</text>'
           % ml]
    # 列底纹，方便分列
    for ci in range(len(years)):
        if ci % 2:
            out.append('<rect x="%.1f" y="%d" width="%.1f" height="%d" fill="#000000" opacity="0.03"/>'
                       % (ml + cw * ci, mt - 6, cw, H - mt - mb + 6))
    # 网格 + 刻度（每 0.25 一条细线，每 0.5 一个标签）
    r = lo
    while r <= hi + 1e-9:
        y = y_of(r)
        major = abs(r * 2 - round(r * 2)) < 1e-9
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1" '
                   'stroke-dasharray="%s" opacity="%.2f"/>'
                   % (ml, y, W - mr, y, 'var(--dim)', '0' if major else '2 3', 0.35 if major else 0.18))
        if major:
            out.append('<text x="%d" y="%.1f" fill="var(--dim)" font-size="11" text-anchor="end">%.2f%%</text>'
                       % (ml - 8, y + 4, r))
        r += 0.25
    # 当前利率虚线
    if cur_mid:
        y = y_of(cur_mid)
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--chart-amber)" '
                   'stroke-width="1.2" stroke-dasharray="6 4" opacity="0.9"/>' % (ml, y, W - mr, y))
        out.append('<text x="%d" y="%.1f" fill="var(--chart-amber)" font-size="11" text-anchor="end">当前 %.3f%%</text>'
                   % (W - mr, y - 5, cur_mid))
    # 每列：同利率的点横排
    for ci, (key, label) in enumerate(years):
        cx = ml + cw * (ci + 0.5)
        by_rate = {}
        for k, _, rate in pts:
            if k == key:
                by_rate.setdefault(rate, []).append(rate)
        m = (med.get(key) if med else None)
        for rate, arr in by_rate.items():
            n = len(arr)
            step = 7.5 if n <= 10 else 6.0
            y = y_of(rate)
            x0 = cx - (n - 1) * step / 2
            for i in range(n):
                if cur_mid is not None and rate > cur_mid + 0.05:
                    col, op = 'var(--red)', 0.85          # 高于当前：鹰
                elif cur_mid is not None and rate < cur_mid - 0.05:
                    col, op = 'var(--grn)', 0.85          # 低于当前：鸽
                else:
                    col, op = 'var(--acc)', 0.95          # 等于当前
                out.append('<circle cx="%.1f" cy="%.1f" r="3.3" fill="%s" opacity="%.2f"%s/>'
                           % (x0 + i * step, y, col, op,
                              _tip('%s 年 · 一位委员的利率中点预测：%.3f%%' % (label, rate))))
        # 上次 SEP 的中位（灰色短横线）
        if prev and prev.get(key) is not None:
            yp = y_of(float(prev[key]))
            out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="var(--tx)" '
                       'stroke-width="2.5" opacity="0.55"/>' % (cx - 26, yp, cx + 26, yp))
        # 中位标记（SEP 上报值四舍五入到 0.1；和点阵实际值不一致时并列标出）
        if m is not None:
            dm = (dots.get(key) or {}).get('median')
            lab = '中位 %.2f%%' % m
            if dm is not None and abs(dm - m) > 0.01:
                lab += '（点阵 %.3f%%）' % dm
            out.append('<text x="%.1f" y="%d" fill="var(--tx)" font-size="11" text-anchor="middle">%s</text>'
                       % (cx, H - mb + 18, lab))
        out.append('<text x="%.1f" y="%d" fill="var(--dim)" font-size="12" text-anchor="middle">%s</text>'
                   % (cx, H - mb + 36, label))
    # 图例
    # 图例：两行，位置按文字宽度动态排，避免重叠
    def tw(txt, size=10):
        return sum((size if ord(ch) > 127 else size * 0.56) for ch in txt)

    out.append('<circle cx="%d" cy="%d" r="3.3" fill="var(--acc)"/>' % (ml + 4, 28))
    out.append('<text x="%d" y="32" fill="var(--dim)" font-size="10">每个点 = 一位委员的预测'
               '（19 位 × 5 年 = 95，重合叠在一起，可见 %d 个）</text>' % (ml + 12, len(pts)))
    x = ml + 4
    for color, label, dash in (('var(--red)', '高于当前', None),
                               ('var(--grn)', '低于当前', None),
                               ('var(--dim)', '上次 SEP 中位', True)):
        if dash:
            out.append('<line x1="%d" y1="45" x2="%d" y2="45" stroke="%s" stroke-width="2" opacity="0.75"/>'
                       % (x, x + 12, color))
        else:
            out.append('<circle cx="%d" cy="45" r="3.3" fill="%s" opacity="0.85"/>' % (x + 6, color))
        out.append('<text x="%d" y="49" fill="var(--dim)" font-size="10">%s</text>' % (x + 16, label))
        x += 16 + tw(label) + 24
    out.append('</svg>')
    return ''.join(out)


def fomc_top(series, m, cfg, light=None):
    """页面上方：最新 FOMC 决议 + 点阵图 + 分析链 + 方程式新闻（数据驱动，不写死日期）"""
    sep = series.get('sep') or {}
    st = series.get('statement') or {}
    news = series.get('news') or []
    dots = (series.get('dots') or {}).get('dots') or {}
    dots_rel = (series.get('dots') or {}).get('release')
    if not sep.get('medians') and not st and not news:
        return ''
    med = sep.get('medians') or {}
    prev = sep.get('prev_medians') or {}
    names = [('2026', '2026'), ('2027', '2027'), ('2028', '2028'),
             ('2029', '2029'), ('longer', '长期')]
    rows = []
    for k, label in names:
        v = med.get(k)
        if v is None:
            continue
        chg = ''
        if prev.get(k) is not None:
            d = v - prev[k]
            if abs(d) >= 0.05:
                chg = '<span class="hot">%+.1f</span>' % d if d > 0 else '<span class="ok">%+.1f</span>' % d
            else:
                chg = '—'
        rows.append('<tr><td>%s</td><td>%.2f%%</td><td>%s</td></tr>'
                    % (label, v, chg or '—'))

    cur_mid = None
    if st.get('range') and len(st['range']) == 2:
        cur_mid = (float(st['range'][0]) + float(st['range'][1])) / 2
    chart = dotplot_svg(dots, med, cur_mid, prev)

    head = ''
    if st:
        rng = st.get('range')
        rng_txt = ('%.2f–%.2f%%' % (rng[0], rng[1])) if rng and len(rng) == 2 else ''
        head = ('<p><b>最近决议：</b>%s <b>%s</b> %s%s'
                % (H.escape(st.get('date') or ''), H.escape(st.get('action') or ''),
                   rng_txt, ('（投票 %s）' % H.escape(st.get('vote'))) if st.get('vote') else ''))
        if st.get('url'):
            head += ' <a href="%s">声明原文</a>' % H.escape(st['url'])
        head += '</p>'

    # ---------- 分析链（数据驱动，逐步推） ----------
    ind = sep.get('indicators') or {}
    def g(key, i, which='cur'):
        arr = (ind.get(key) or {}).get(which) or []
        return arr[i] if len(arr) > i else None
    def bp(a, b):
        return (a - b) * 100

    steps = []
    # ① 政策姿态
    if st:
        rng = st.get('range') or [None, None]
        steps.append('%s：<b>%s</b>，目标区间 %s，投票 %s。'
                     % (H.escape(st.get('date') or ''),
                        H.escape(st.get('action') or ''),
                        ('%.2f–%.2f%%' % (rng[0], rng[1])) if rng[0] else '—',
                        H.escape(st.get('vote') or '—')))
    # ①.5 救市条件体检（Hayes 原文：bailout = no further rate hikes + resumption of RMP）
    if st:
        acted = st.get('action') or ''
        hike = acted == '加息'
        per = m.get('rmp_period') or {}
        if per.get('rmp'):
            buy, buy_txt = True, ('纽约联储公告 %s—%s 计划新增 RMP %.0f 亿美元'
                                  % (per.get('start'), per.get('end'), (per.get('rmp') or 0) * 10))
        elif m.get('bills_wow') is not None:
            buy = m['bills_wow'] >= cfg['bills_purchase_wow']
            buy_txt = '短债周增 %s，触发线 %s' % (syi(m['bills_wow']), yi(cfg['bills_purchase_wow']))
        else:
            buy, buy_txt = None, '数据不足'
        steps.append('按他原文的「救市」标准（<b>不再加息 + 恢复买债</b>）：不再加息 %s（最近一次是%s）；'
                     '恢复买债 %s（%s）。→ <b>%s</b>'
                     % ('✗' if hike else '✓', acted or '—',
                        '✓' if buy else ('✗' if buy is False else '?'), H.escape(buy_txt),
                        '两条都满足了' if (not hike and buy) else '还差一条'))
    # ② 点阵 vs 当前：隐含还要动多少
    if cur_mid is not None and med.get('2026') is not None and med.get('2027') is not None:
        d26 = bp(med['2026'], cur_mid)
        d27 = bp(med['2027'], cur_mid)
        steps.append('点阵中位：2026 年 %.2f%%（现在 %.3f%%，差 %+.0fbp）%s；2027 年 %.2f%%（差 %+.0fbp）。'
                     '委员会的共识是今年收手、明年再紧一点。'
                     % (med['2026'], cur_mid, d26,
                        '＝年内不再动' if abs(d26) < 5 else ('还要加 %.0fbp' % d26 if d26 > 0 else '要降 %.0fbp' % -d26),
                        med['2027'], d27))
    # ③ 与上次 SEP 对比 + 通胀预测
    if prev.get('2027') is not None and med.get('2027') is not None:
        line = ('和上一版 SEP 比：2027 利率中位 %.2f→%.2f（%+.0fbp）'
                % (prev['2027'], med['2027'], bp(med['2027'], prev['2027'])))
        cp_cur, cp_prev = g('core_pce', 1), g('core_pce', 1, 'prev')
        if cp_cur is not None and cp_prev is not None:
            line += ('；同期 2027 核心 PCE 预测 %.1f→%.1f（%+.1fpp）'
                     % (cp_prev, cp_cur, cp_cur - cp_prev))
            if med['2027'] > prev['2027'] and cp_cur > cp_prev:
                line += '。利率和通胀一起上修，不像转鸽，更像承认通胀更黏'
        steps.append(line + '。')
    # ④ 实际利率
    r27, cp27 = g('rate', 1), g('core_pce', 1)
    if r27 is not None and cp27 is not None:
        real = r27 - cp27
        real_prev = None
        if g('rate', 1, 'prev') is not None and g('core_pce', 1, 'prev') is not None:
            real_prev = g('rate', 1, 'prev') - g('core_pce', 1, 'prev')
        steps.append('2027 年名义利率预测 − 核心 PCE 预测 ≈ <b>%.1f%%</b>%s（%.1f%% − %.1f%%，粗算的实际利率）。'
                     '限制性仍偏强：对黄金和风险资产是逆风，也就是海耶斯说的「必须先苦」。'
                     % (real, ('，比上次的 %.1f%% 还高' % real_prev) if real_prev is not None and real > real_prev else '', r27, cp27))
    # ⑤ 经济强弱决定联储会不会被逼救
    gdp27, un27 = g('gdp', 1), g('unemp', 1)
    if gdp27 is not None and un27 is not None:
        strong = gdp27 >= 1.8 and un27 <= 4.5
        steps.append('2027 年 GDP %.1f%%、失业率 %.1f%%：%s。'
                     % (gdp27, un27,
                        '增长还在、就业没坏，联储没道理救市，RMP 只能等真正的信用事件'
                        if strong else '增长和就业在走弱，联储转向的门槛在降'))
    # ⑥ 当前监控读数
    if m.get('srf_max') is not None:
        rd = ('现在：SRF 近 5 日峰值 %s、SOFR−IORB %s、短债周增 %s、准备金 %s'
              % (yi(m['srf_max']), ('%+.1fbp' % m['spread_bp']) if m.get('spread_bp') is not None else '—',
                 syi(m.get('bills_wow')), wan(m.get('reserves'))))
        if m.get('ndx_px') and m.get('ndx_mar_low'):
            rd += ('；纳指 %s，离逼宫线 %s 还有 %+.0f%%'
                   % ('%.0f' % m['ndx_px'], '%.0f' % m['ndx_mar_low'],
                      (m['ndx_px'] / m['ndx_mar_low'] - 1) * 100))
        rd += '；灯 = %s。' % {'green': '绿', 'yellow': '黄（挤压/逼宫）',
                              'red': '红（RMP 计划已公布）', 'grey': '灰（数据不足）'}.get(light, '—')
        steps.append(rd)
    # ⑦ 下一步盯什么
    watch = ['周四 H.4.1 看准备金和 SOMA 短债（RMP 的硬证据）',
             '每周 SOFR / SRF 看会不会二次收紧',
             '纳指跌到 %s 会触发 EQ_BLOOD' % ('%.0f' % m['ndx_mar_low'] if m.get('ndx_mar_low') else '3 月低点'),
             'DIVERGENCE 绿标出现就是他的加仓信号']
    steps.append('接下来：' + '；'.join(watch) + '。')

    ana_txt = ('<ol class="steps">%s</ol>' % ''.join('<li>%s</li>' % a for a in steps)) if steps else ''

    news_html = ''
    _news = series.get('news') or []
    if _news:
        items = ''.join('<li>%s %s</li>' % (H.escape(n.get('time', '')),
                                            '<a href="%s">%s</a>' % (H.escape(n['url']), H.escape(n['zh']))
                                            if n.get('url') else H.escape(n.get('zh', '')))
                        for n in _news[:5])
        news_html = ('<p style="margin-top:10px"><b>方程式新闻 · 相关快讯</b>（自动筛选最近 72 小时）</p>'
                     '<ul class="rules">%s</ul>' % items)

    return """
<h2>★ 最新 FOMC：点阵图与新闻面</h2>
<div class="help">
%s
%s
<table style="margin-top:10px">
<tr><th>年份</th><th>点阵中位</th><th>较上次 SEP</th></tr>
%s
</table>
<p class="q">点阵来源：美联储官方 SEP（%s）%s。共 <b>19 位参与者</b>（7 位理事 + 12 位地区联储主席），
图上能识别 %d 个点（有重叠）。<b>为什么 19 个点、投票却是 12 票？</b>因为只有 12 人有投票权：
7 位理事 + 纽约联储主席（常任）+ 4 位轮值的地区联储主席；其余 7 位主席也参加预测、但不投票。</p>
<div class="howto">怎么读：<b>横轴是年份，纵轴是利率</b>。每一列里每个点 = 一位委员对「那年年底利率」的预测；
点越高 = 他认为利率越高。橙色虚线 = 现在的利率；<b>蓝点</b>=与当前持平、<b>红点</b>=比当前高（想加）、
<b>绿点</b>=比当前低（想降）。每列下方的「中位」是这些点的中位数，括号里是点阵图的原始值。
鼠标悬停任意一点能看到那位委员的具体预测。</div>
<div class="howto">下面这张表是图的数字版：<b>点阵中位</b>=委员预测的中位数；
<b>较上次 SEP</b>=与 9 月那版的差（+0.5 = 上修 0.5 个百分点，更鹰派）。</div>
%s
%s
</div>""" % (
        head, chart, ''.join(rows), H.escape(sep.get('release') or '—'),
        ('（逐点分布取自 %s）' % H.escape(dots_rel)) if dots_rel else '（逐点分布暂缺）',
        sum(x.get('n') or 0 for x in dots.values()) if dots else 0, ana_txt, news_html)




def hayes_checklist(series, m, cfg):
    """海耶斯入场条件清单（三篇原文合起来，可自动核对的部分）"""
    st = series.get('statement') or {}
    ck = []
    if st:
        ck.append(('联储口头承认 AI/网络风险', bool(st.get('ai_mention')),
                   '12-09 声明未提' if not st.get('ai_mention') else '已提：%s' % '、'.join(st.get('ai_terms') or [])))
        ck.append(('不再加息', st.get('action') != '加息', '最近一次是%s' % (st.get('action') or '—')))
    per = m.get('rmp_period') or {}
    if per.get('rmp'):
        ck.append(('恢复买债（RMP）', True,
                   '官方公告：%s—%s 计划额外购买约 %.0f 亿美元短债（再投资另 %.0f 亿）'
                   % (per['start'], per['end'], per['rmp'] * 10, per['reinvest'] * 10)))
    elif m.get('bills_wow') is not None:
        ck.append(('恢复买债（RMP）', m['bills_wow'] >= cfg['bills_purchase_wow'],
                   '短债周增 %s，触发线 %s' % (syi(m['bills_wow']), yi(cfg['bills_purchase_wow']))))
    g20c = m.get('div_gold20', m.get('gold_ret20'))
    b20c = m.get('div_btc20', m.get('btc_ret20'))
    ndx20 = m.get('div_ndx20', m.get('ndx_ret20'))
    best = max([x for x in (g20c, b20c) if x is not None] or [None])
    if best is not None and ndx20 is not None:
        _gok = g20c is not None and g20c >= 3.0 and ndx20 <= 0
        _bok = b20c is not None and b20c >= 3.0 and ndx20 <= 0
        who = ('金与币同时领先' if (_gok and _bok) else '仅金领先' if _gok
               else '仅币领先' if _bok else '都不满足')
        ck.append(('金或币领先纳指（背离买入信号）', best >= 3.0 and ndx20 <= 0,
                   '统一截至 %s · 金 %s、币 %s、纳指 %s → %s'
                   % (m.get('div_asof') or '—', pct(g20c), pct(b20c), pct(ndx20), who)))
    if m.get('btc_px'):
        ck.append(('BTC 守住他说的 4.1 万底', m['btc_px'] > 41000, '现价 $%.0f' % m['btc_px']))
    if not ck:
        return ''
    rows = ''.join('<li><span class="pill %s">%s</span>%s <span style="color:var(--dim)">（%s）</span></li>'
                   % ('p-sig' if ok else 'p-warn', '✓' if ok else '✗', name, H.escape(note))
                   for name, ok, note in ck)
    return ('<p><b>海耶斯入场条件清单（自动核对）</b>'
            '——三篇原文合起来，他要的「可以下场」= 下面几条陆续打勾：</p>'
            '<ul class="rules">%s</ul>' % rows)


def hayes_window(series, m, cfg):
    """海耶斯窗口：条件清单 + 他的动作 + RMP 直观测（新闻面留在 FOMC 块里）"""
    hay = series.get('hayes') or []
    hay_updated = series.get('hayes_updated') or ''

    hay_html = ''
    if hay:
        hrows = ''.join(
            '<li><span style="color:var(--dim)">%s</span> <b>[%s]</b> %s</li>'
            % (H.escape(i.get('time', '')), H.escape(i.get('src', '')),
               ('<a href="%s">%s</a>' % (H.escape(i['url']), H.escape(i['text']))
                if i.get('url') else H.escape(i.get('text', ''))))
            for i in hay[:4])
        hay_html = ('<p style="margin-top:10px"><b>海耶斯本人动作</b>（他的 X + Lookonchain 链上追踪，'
                    '自动筛「买入/加仓/翻倍」类）%s</p><ul class="rules">%s</ul>'
                    % (('（更新于 %s）' % H.escape(hay_updated)) if hay_updated else '', hrows))

    # 他的持仓：全量 7 项（链上余额 × CoinGecko 现价） + 近期买入
    pos = series.get('hayes_pos') or {}
    pos_html = ''
    if pos.get('updated'):
        _ops = ''.join('<li>%s <b>%s</b> %s %s</li>'
                       % (H.escape(o.get('day', '')), H.escape(o.get('sym', '')),
                          ('买入' if o.get('dir') == 'buy' else '卖出'),
                          ('<a href="%s">$%s</a>' % (H.escape(o['url']), '{:,.0f}'.format(o['usd']))
                           if o.get('url') else '$%s' % '{:,.0f}'.format(o['usd'])))
                       for o in (pos.get('ops') or [])[:4])
        _addr = (pos.get('addresses') or ['—'])[0]
        _full = pos.get('full') or {}
        if _full.get('items'):
            def _usd(v):
                return ('$%.2fM' % (v / 1e6)) if v >= 1e6 else ('$%.1fk' % (v / 1e3))
            _fr = ''.join(
                '<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
                % (H.escape(it['sym'] + (' (HyperEVM)' if it['sym'] == 'HYPE' else '')),
                   '{:,.2f}'.format(it['amount']), _usd(it['usd']),
                   ('%.1f%%' % it['pct']) if it.get('pct') is not None else '—')
                for it in _full['items'])
            _fr += ('<tr><td><b>合计</b></td><td></td><td><b>%s</b></td><td>100%%</td></tr>'
                    % _usd(_full['total_usd']))
            pos_html = ('<p style="margin-top:10px"><b>他的持仓</b>'
                        '　<span style="color:var(--dim)">链上全量 7 项 · %s · 地址 %s…%s</span></p>'
                        '<div class="tblwrap"><table><tr><th>资产</th><th>数量</th>'
                        '<th>≈USD</th><th>占比</th></tr>%s</table></div>'
                        '<p style="margin-top:6px"><b>近期买入</b>（Lookonchain）</p>'
                        '<ul class="rules">%s</ul>'
                        '<p class="q" style="color:var(--dim)">这个地址（以太坊主网 + HyperEVM）的可见余额：'
                        '数量用链上 eth_getBalance / balanceOf 直读，USD 按 CoinGecko 现价估。'
                        '不含他其它钱包 / 别的链，&lt; $99 的 dust 没列。'
                        'USDC 按链上 113,129 算——radar 旧快照里的 133,129 是 12-21 转出 20,000 之前的。</p>'
                        % (H.escape(_full.get('ts') or pos.get('updated') or ''),
                           H.escape(_addr[:6]), H.escape(_addr[-4:]), _fr, _ops or '<li>暂无</li>'))
        else:
            _bal = pos.get('balances') or {}
            _wk = pos.get('weekly') or {}
            _rows = []
            for sym in ('UNI', 'ENA', 'HYPE', 'ZEC'):
                b = _bal.get(sym); w = _wk.get(sym)
                if b is None and w is None: continue
                _rows.append('<tr><td>%s</td><td>%s</td><td>%s</td></tr>'
                             % (sym,
                                ('%s 枚' % ('{:,.0f}'.format(b))) if b is not None else '—',
                                ('$%s' % ('{:,.0f}'.format(w))) if w is not None else '—'))
            pos_html = ('<p style="margin-top:10px"><b>他的持仓 / 近期买入（链上，6 小时更新）</b>'
                        '　<span style="color:var(--dim)">地址 %s…%s</span></p>'
                        '<div class="tblwrap"><table><tr><th>代币</th><th>链上余额</th>'
                        '<th>Lookonchain 汇总（最新一条）</th></tr>%s</table></div>'
                        '<ul class="rules">%s</ul>'
                        % (H.escape(_addr[:6]), H.escape(_addr[-4:]), ''.join(_rows), _ops or '<li>暂无</li>'))
    if pos_html:
        if hay_html:
            hay_html += pos_html
        else:
            hay_html = pos_html

    # 他点名的四个标的（ZEC/HYPE/UNI/ENA）：现价 + 20/60 日 + 自 12-12「doubled」以来
    _st = m.get('stallions') or {}
    if _st:
        _why = {'ZEC': 'BTC 的 beta：BTC 回到 6–7 万，ZEC 看 2,000–3,000',
                'HYPE': 'RWA 永续合约的 DEX，成交量还会涨',
                'UNI': '代币化股票的成交基础设施',
                'ENA': '新银行；BTC 期货−现货价差越宽越赚'}
        _rows = ''.join(
            '<tr><td>%s</td><td>$%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
            % (sym,
               ('%.4f' % v['px']) if v.get('px') and v['px'] < 1 else ('%.2f' % v['px']) if v.get('px') else '—',
               pct(v.get('ret20')), pct(v.get('ret60')), pct(v.get('since_1212')),
               _why.get(sym, '—'))
            for sym, v in ((k, _st[k]) for k in ('ZEC', 'HYPE', 'UNI', 'ENA') if k in _st))
        _tbl = ('<p style="margin-top:10px"><b>他的四匹马（12-12 他点名 doubled 的四个标的）</b>'
                '　<span style="color:var(--dim)">现价与涨跌，用来看「他跟了之后有没有走出来」</span></p>'
                '<div class="tblwrap"><table><tr><th>代币</th><th>现价</th><th>20 日</th>'
                '<th>60 日</th><th>自 12-12 加倍以来</th><th>《Santa Baby》里为什么选它</th></tr>%s</table></div>' % _rows)
        if hay_html:
            hay_html += _tbl
        else:
            hay_html = _tbl

    tsy7 = m.get('tsy_7d_amt')
    tsy_n = m.get('tsy_7d_n') or 0
    last = m.get('tsy_last') or {}
    per = m.get('rmp_period') or {}
    rmp_html = ''
    if per.get('rmp') is not None:
        prev = m.get('rmp_prev') or {}
        rmp_html = ('<p style="margin-top:10px"><b>RMP 官方计划（纽约联储操作周期表）</b>：'
                    '<b>%s — %s</b>　计划再投资 <b>%.0f 亿美元</b> + 额外 RMP <b>%.0f 亿美元</b>；'
                    '上期（%s—%s）RMP 为 %.0f 亿%s。'
                    '<span style="color:var(--dim)">——RMP 是「新增」购买，再投资只是到期续买；'
                    '两者的比例才是判断扩表力度的关键。已执行结果见下表/资金面图。</span></p>'
                    % (H.escape(per.get('start') or ''), H.escape(per.get('end') or ''),
                       (per.get('reinvest') or 0) * 10, (per.get('rmp') or 0) * 10,
                       H.escape(str(prev.get('start') or '—')), H.escape(str(prev.get('end') or '—')),
                       (prev.get('rmp') or 0) * 10,
                       ' → 8 月以来首次重启' if (prev.get('rmp') == 0 and per.get('rmp') > 0) else ''))
        # 海耶斯窗口里直接放一张小图：再投资 vs 新增 RMP（这个周期与历史对比）
        rmp_html += rmp_stacked(((series.get('rmp_sched') or {}).get('periods') or []),
                                W=760, HH=170, small=True)
        rmp_html += howto('蓝柱 = 到期再投资（不扩表）；橙柱 = <b>新增</b> RMP（扩表）。'
                          '灰「0」= 这期没做。2026-08 到 11 连着 4 期是 0，12/14 起重新亮起 100 亿。')
    # 四个状态分开（审阅报告建议：公告 ≠ 执行 ≠ 净变化 ≠ 准备金变化）
    _exec_ops = [o for o in (series.get('tsy') or []) if o.get('date') and per.get('start')
                 and o['date'] >= per['start'] and o.get('amt')]
    _exec_amt = sum(o['amt'] for o in _exec_ops)
    wk = series.get('weekly') or {}
    _wkd = [d for d in sorted(wk) if wk[d].get('reserves') is not None]
    _res_chg = None
    if len(_wkd) >= 2:
        _res_chg = wk[_wkd[-1]]['reserves'] - wk[_wkd[-2]]['reserves']
    rmp_html += ('<p style="margin-top:6px"><b>四个状态分开看</b>：'
                 '① 计划已公布 <b>%s</b>；② 实际已执行 <b>%d 笔 / %s</b>（自 %s 起统计；'
                 '计划 %.0f 亿 → 已执行 %s）；'
                 '③ SOMA 短债净变化 <b>%s</b>（周；已含到期再投资）；'
                 '④ 准备金周变化 <b>%s</b>。'
                 '<span style="color:var(--dim)">——「已公布」只是排期，不等于钱已经进系统；'
                 '「准备金变化」才是最接近真实流动性的那一格。</span></p>'
                 % ('是' if per.get('rmp') else '否',
                    len(_exec_ops), yi(_exec_amt) if _exec_amt else '—',
                    H.escape(str(per.get('start') or '—')),
                    (per.get('rmp') or 0) * 10,
                    ('%.0f%%' % (100.0 * _exec_amt / ((per.get('rmp') or 1) * 1e9))) if per.get('rmp') else '—',
                    syi(m.get('bills_wow')),
                    ('%+.0f 亿' % (_res_chg / 1e8)) if _res_chg is not None else '—'))
    if tsy7 is not None:
        rmp_html += ('<p style="margin-top:6px"><b>已执行短债购买（结果口径，含再投资）</b>：'
                     '近 7 天 %d 笔、合计 %s；最近一笔 %s %s。'
                     '<span style="color:var(--dim)">12-15 首场（上限 42 亿）已全额成交 = 本期 RMP 的第一笔执行；'
                     '日常单笔 ≤ 100 亿的购买也含再投资滚动，是否 RMP 要看 NY Fed 的操作日程。'
                     '超 100 亿的单笔会自动提醒。</span></p>'
                     % (tsy_n, yi(tsy7) if tsy7 else '—',
                        H.escape(str(last.get('date') or '—')),
                        yi(last.get('amt')) if last.get('amt') else '—'))

    if not (hay_html or rmp_html):
        return ''
    ck_html = hayes_checklist(series, m, cfg)
    return ('<h2>★ 海耶斯窗口：条件清单 · 他的动作 · RMP 观测</h2>'
            '<div class="help">%s%s%s%s</div>' % (ck_html, santa_block(m), hay_html, rmp_html))


def santa_block(m):
    """《Santa Baby》(12-15) 的四个水源：联储 / TGA / 美国银行 / 中国出口美元"""
    import datetime as _dt
    walcl = m.get('walcl'); ww = m.get('walcl_wow')
    tga = m.get('tga'); tw = m.get('tga_wow')
    ba = m.get('bank_assets'); ba4 = m.get('bank_assets_4w')
    hk = m.get('hkma_usd'); hm = m.get('hkma_usd_mom'); hy = m.get('hkma_usd_yoy')
    hkm = m.get('hkma_usd_month') or ''

    def w(v):   # 美元级 → 万亿
        return ('%.2f 万亿' % (v / 1e12)) if v is not None else '—'

    def bs(v):  # $B → 亿
        return ('%+.0f 亿' % (v * 10)) if v is not None else '—'

    try:
        weeks = (_dt.date(2027, 3, 31) - _dt.datetime.now(TZ).date()).days // 7
        wk_txt = '还剩 %d 周' % weeks if weeks > 0 else '窗口已过'
    except Exception:
        wk_txt = ''
    hk_txt = ('%.2f 万亿港元（%s）' % (hk / 1e6, hkm)) if hk is not None else '—'
    hk_chg = ('%+.0f 亿' % (hm / 100)) if hm is not None else '—'
    hk_y = ('%+.2f 万亿' % (hy / 1e6)) if hy is not None else '—'

    return ('<div class="santa">'
            '<p style="margin-top:14px"><b>《Santa Baby》（12-15）：这波钱从哪来，能看到什么时候</b>　'
            '<span style="color:var(--dim)">他说美元流动性是「必要、不充分」的条件。'
            '<a href="https://cryptohayes.medium.com/santa-baby-a3998c696ee6">原文</a></span></p>'
            '<div class="tblwrap"><table>'
            '<tr><th>水源</th><th>他说的</th><th>最新</th><th>变化</th></tr>'
            '<tr><td>① 联储</td><td>RMP 重新买短债（到 1 月中 100 亿）＋ 加息后付 IORB 的利息：按现在的数 3.00 万亿 × 4.15%% ≈ 每年 1,245 亿，每加 25bp 再多 75 亿。'
            '数额不大，重要的是停了半年又开始扩表。</td><td>总资产 %s</td><td>周 %s</td></tr>'
            '<tr><td>② 财政部 TGA</td><td>明年 3 月债务上限到点，只能花 TGA（约 9,000 亿）。1 月起两党吵，'
            '4 月报税季 TGA 回点血，然后又接着花。</td><td>TGA %s</td><td>周 %s</td></tr>'
            '<tr><td>③ 美国银行</td><td>银行的资产负债表还在扩，每扩一点就多造一点钱。eSLR 松了、Wells Fargo 已获准重新扩表。'
            '就算少贷给 AI，钱也得去别处（币、黄金）。</td><td>总资产 %.2f 万亿</td><td>4 周 %s</td></tr>'
            '<tr><td>④ 中国出口的美元</td><td>出口顺差创纪录、人民币却没升 → 美元没换回国内，存到了香港（Sinodollar）。'
            '关税吵得凶，但谁都不想真把这条路堵死。</td><td>香港美元存款 %s</td><td>月 %s · 年 %s</td></tr>'
            '</table></div>'
            '<p class="q" style="color:var(--dim)">「市场看的是变化，不是水平」——他自己的话。他说这几个水源加起来，宽松能撑到 2027 年 3 月底（%s）。但也没押满：'
            '伊朗 / 乌克兰 → 油价；AI 股再跌 → 纳指拖币。11 月底到 12 月初美股和币都去了一波杠杆，他觉得现在可以开始加仓。</p>'
            '</div>'
            % (w(walcl), syi(ww) if ww is not None else '—',
               w(tga) if tga is not None else '—', syi(tw) if tw is not None else '—',
               (ba / 1000.0) if ba is not None else 0.0, (bs(ba4) + (' · 13 周 %+.0f 亿' % (m.get('bank_assets_13w') * 10) if m.get('bank_assets_13w') is not None else '')) if ba4 is not None else '—',
               hk_txt, hk_chg, hk_y, wk_txt))


def summary_block(result, cfg):
    m = result.get('metrics') or {}
    light = result.get('light')
    srf, spread, rs, rrp = m.get('srf'), m.get('spread_bp'), m.get('reserves'), m.get('rrp')
    bw = m.get('bills_wow')
    facts = []
    if m.get('srf_max') is not None:
        facts.append('SRF 近%d日峰值 %s（最新 %s%s）'
                     % (m.get('srf_window') or 5, yi(m['srf_max']), yi(srf),
                        '，仅上午场' if m.get('srf_partial') else ''))
    if spread is not None:
        facts.append('SOFR 比 IORB 高 %+.0fbp' % spread)
    if rs is not None:
        facts.append('准备金 %s' % wan(rs))
    if rrp is not None:
        facts.append('RRP 仅 %s' % yi(rrp))
    fact = '、'.join(facts) or '数据不足'

    rules = result.get('rules') or []
    ids = [r['id'] for r in rules]
    if light == 'red':
        per = m.get('rmp_period') or {}
        if per.get('rmp'):
            verdict = ('<b>纽约联储已公告重启 RMP</b>：%s 到 %s 额外买 <b>%.0f 亿美元</b>短债，再投资另算 %.0f 亿。'
                       '这就是海耶斯说的「恢复买债」。公告只算排期：%s'
                       '回测（2021-12 至今）里「买债后 60 日必涨」不成立，红灯不是买点信号。'
                       % (H.escape(per.get('start') or ''), H.escape(per.get('end') or ''),
                          (per.get('rmp') or 0) * 10, (per.get('reinvest') or 0) * 10,
                          ('12-15 已执行第一笔 42 亿（结果口径 %d 笔 / %s）。'
                           % (m.get('rmp_exec_n') or 0, yi(m.get('rmp_exec_amt') or 0)))
                          if (m.get('rmp_exec_n') or 0) > 0 else '要等下个操作周期才开始买。'))
        else:
            verdict = ('短债周增 %s 已达触发线 %s——联储<b>疑似</b>开始买短债（需核对购买公告，'
                       '周增还混着到期再投资）。按海耶斯的框架，这是他说的「市场底」标志；'
                       '但本页回测（2021-12 至今）并不支持「买债后 60 日必涨」，请以回测页为准。'
                       % (('+%.0f 亿' % (bw / 1e8)) if bw is not None else '—',
                          yi(cfg['bills_purchase_wow'])))
    elif light == 'yellow':
        if 'EQ_BLOOD' in ids:
            verdict = ('纳指已跌破 2026 年 3 月低点（逼宫线）——按海耶斯《黄仁勋福音》，'
                       '这是联储出手的必要条件，但联储还没动作，先苦的阶段还没结束。')
        else:
            verdict = ('资金面已经有挤压信号，联储还没开始买短债（短债周增 %s，'
                       '触发线 %s）。海耶斯说的转向，就是这一步：压力到了，动作还没来。'
                       '接下来看他到底恢不恢复买短债（RMP）；真开始了，短债周增得过线，页面就转红。'
                       % (('+%.0f 亿' % (bw / 1e8)) if bw is not None else '—',
                          yi(cfg['bills_purchase_wow'])))
    elif light == 'green':
        if 'DIVERGENCE' in ids:
            verdict = ('资金面没有事件，但出现了「金涨、纳指跌」的背离信号——'
                       '海耶斯《黄仁勋福音》里这会是他开始小仓买币的时点（背离越强下注越大）。')
        else:
            verdict = '目前没有挤压信号，储蓄与缓冲都正常，不需要动作。'
    else:
        verdict = 'SRF 数据缺失或过期，暂时无法判断——不亮绿灯是因为「没有证据」不等于「没有压力」。请看第九节。'

    ctx = ''
    div = [r for r in (result.get('rules') or []) if r.get('id') == 'DIVERGENCE']
    if div:
        ctx += ('<div class="stale" style="margin-top:12px">📈 背离信号：%s'
                '　《黄仁勋福音》里，这会儿他会开始小仓买币。差得越开，注下得越大。'
                '</div>' % H.escape(div[0]['text']))
    if m.get('buffer_thin'):
        ctx += ('<p class="src">背景：准备金 %s、RRP %s——常规缓冲已经用完。'
               '但这不是说联储没工具了：SRF、贴现窗口、RMP 都还在。只是要动它们，政策方向就得跟着变。'
               '所以这是个「信号」，不是「没辙」。</p>'
               % (wan(m.get('reserves')), yi(m.get('rrp'))))
    hayes_note = ''
    _hs = m.get('hayes_signal')
    if _hs:
        hayes_note = ('<div class="stale" style="margin:0 0 10px;border-color:var(--grn);color:var(--grn)">'
                      '🟢 <b>他动手了</b>：%s（%s）「%s」——%s。'
                      '<span style="color:var(--dim)">这是他自己的仓位，不是联储信号。'
                      '当时 5 条清单还差两条（①②），他照样下手了。'
                      '这份清单讲的是他怎么想，不是他要等的条件。</span></div>'
                      % (H.escape(_hs.get('time') or '—'), H.escape(_hs.get('src') or '—'),
                         H.escape((_hs.get('text') or '').replace('\n', ' ')[:90]),
                         H.escape('、'.join(_hs.get('syms') or []) or '未提具体标的')))

    return """
<div class="summary">
<div class="tag">结论</div>
%s<p><b>%s</b></p>
<p class="src">眼下：%s。
亮灯规则：SRF 放量、利差走阔、连续挤压、纳指破逼宫线，中一个就黄；「短债周增 ≥ %s」或「公告的 RMP 计划 > 0」才红。
SRF 和逼宫线是海耶斯原文里的；利差、准备金/RRP、背离的 +3%% 这些阈值是我自己定的。
准备金和 RRP 只看背景，不判灯。RRP 见底是结构性的，真拿它当触发条件，灯能一直黄着。
数来自纽约联储和美联储的公开接口，不要 key。价格在币安 / Kraken / Coinbase 里自动挑，黄金先试 GC=F，不行退 PAXG。</p>
<p class="src"><b>《Santa Baby》（12-15）</b>：看多美元流动性到 2027 年 3 月底。四个水源：联储 RMP、TGA 花钱（明年 3 月债务上限）、美国银行扩表、中国出口的美元存去香港。他自己也说流动性是「必要、不充分」：怕油价（伊朗 / 乌克兰）和 AI 股。<a href="#sec-2">四个水源的实时读数 →</a></p>
</div>%s""" % (hayes_note, verdict, fact, yi(cfg['bills_purchase_wow']), ctx)


GLOSSARY = """
<h3>缩写小抄（页面上的英文都在这张表里）</h3>
<table>
<tr><th>缩写</th><th>全称</th><th>大白话</th></tr>
<tr><td>SRF</td><td>Standing Repo Facility 常备回购便利</td><td>美联储的「应急借钱窗口」：拿国债抵押随时借隔夜钱，利息是天花板价。数字变大 = 有人正常渠道借不到钱了</td></tr>
<tr><td>SOFR</td><td>Secured Overnight Financing Rate 担保隔夜融资利率</td><td>市场里用国债抵押借钱的实际利率，纽约联储每天发布。钱紧它就涨</td></tr>
<tr><td>IORB</td><td>Interest on Reserve Balances 准备金利率</td><td>银行把钱存在美联储，美联储付它的利息</td></tr>
<tr><td>EFFR / OBFR</td><td>有效联邦基金利率 / 隔夜银行融资利率</td><td>银行之间无抵押互相借钱的利率（EFFR 是主口径，OBFR 口径更全）</td></tr>
<tr><td>RRP</td><td>Overnight Reverse Repo 隔夜逆回购</td><td>钱多的机构（货币基金）把钱存美联储吃利息。这个余额 = 系统里「闲钱的停车场」，抽干 = 没缓冲了</td></tr>
<tr><td>TGA</td><td>Treasury General Account 财政部一般账户</td><td>财政部在美联储的「钱包」。钱流进 TGA = 从银行体系抽水，市场变紧</td></tr>
<tr><td>bills / 短债</td><td>Treasury Bills</td><td>一年以内到期的美国国债。美联储买它 = 给银行系统发钱（海耶斯盯的放水动作）</td></tr>
<tr><td>SOMA</td><td>System Open Market Account 系统公开市场账户</td><td>美联储持有的国债和房贷债组合。它的 bills 存量每周更新</td></tr>
<tr><td>H.4.1</td><td>美联储资产负债表周报</td><td>每周四发布，报告截止周三的准备金、TGA 等数字</td></tr>
<tr><td>RMP</td><td>Reserve Management Purchases 储备管理购买</td><td>美联储官方术语里的「买短债」。海耶斯说这就是换了个名字的放水</td></tr>
<tr><td>FOMC</td><td>联邦公开市场委员会</td><td>决定利率的机构，每年开 8 次会。共 19 位参与者：7 位理事 + 12 位地区联储主席；
投票的只有 12 位（7 理事 + 纽约联储主席 + 4 位轮值主席）。理事由总统提名、参议院批准，任期 14 年；
主席/副主席任期 4 年；地区联储主席由各地联储自己选，总统无权过问</td></tr>
<tr><td>NFCI / ANFCI</td><td>National (Adjusted) Financial Conditions Index 金融条件指数</td>
<td>芝加哥联储的周度指数，综合货币市场、债市、股市、银行与影子银行。<b>&lt;0 比历史平均松、&gt;0 偏紧</b>；
看 4 周变化比看绝对值有用</td></tr>
<tr><td>RDE</td><td>Reserve Demand Elasticity 准备金需求弹性</td>
<td>纽约联储的研究指标：准备金供给变 1% 时联邦基金利率会动多少 bp。区间不含 0 = 开始有统计上可识别的
影响（可能是 abundant→ample，不等于 scarce）；比「准备金 3 万亿」固定线更硬（月更，xlsx 数据）</td></tr>
<tr><td>KRE</td><td>SPDR S&amp;P Regional Banking ETF 区域银行指数</td>
<td>美国中小银行的股价篮子。资金面一紧，它通常最先跌（2023 硅谷银行就是这样），所以用来确认「银行体系有压力」</td></tr>
<tr><td>NDX / 纳指100</td><td>Nasdaq-100 指数</td><td>美国最大的 100 家科技公司股票指数，海耶斯的「逼宫线」就画在它身上</td></tr>
<tr><td>bp</td><td>basis point 基点</td><td>0.01%，10bp = 0.1%。利率类数字都用它，因为变化很小</td></tr>
<tr><td>GC=F</td><td>COMEX 黄金期货</td><td>纽约商品交易所的黄金价格（黄金卡的数据源之一）</td></tr>
<tr><td>PAXG</td><td>Paxos Gold 链上黄金</td><td>1 枚 ≈ 1 盎司黄金的代币，在币安/Kraken/Coinbase 都有交易。雅虎行情被限流时拿它当金价备胎</td></tr>
<tr><td>DFII10</td><td>10 年期实际利率</td><td>扣掉通胀后的 10 年国债利率。它上涨 = 黄金跌（金价的天敌）</td></tr>
<tr><td>DTWEXBGS</td><td>美元贸易加权指数</td><td>美元对一篮子货币的强弱。美元强 = 全球流动性紧</td></tr>
<tr><td>Bark</td><td>Bark 推送服务</td><td>把通知推到手机 App 的免费通道（X 监控预留了，本页暂未启用）</td></tr>
</table>
"""


def help_block(m, cfg):
    """模块七：给小白的三分钟科普（数值全部动态；结构 = 一句话 → 剧本进度 → 六个数字 → 灯 → 坑 → 文章 → 仓位）"""
    def now(v, fmt):
        return ('现在：<b>%s</b>' % fmt) if v is not None else '现在：<b>—</b>'

    spread = m.get('spread_bp')
    rs = m.get('reserves')
    rrp = m.get('rrp')
    bw = m.get('bills_wow')
    per = m.get('rmp_period') or {}
    prev = m.get('rmp_prev') or {}
    ndx, mar = m.get('ndx_px'), m.get('ndx_mar_low')
    g20, b20, n20 = (m.get('div_gold20', m.get('gold_ret20')),
                     m.get('div_btc20', m.get('btc_ret20')),
                     m.get('div_ndx20', m.get('ndx_ret20')))
    st = (m.get('statement') or {}) if isinstance(m.get('statement'), dict) else {}

    rmp_on = bool(per.get('rmp'))
    rmp_txt = ('%s—%s 计划新增约 %.0f 亿美元（再投资另 %.0f 亿）'
               % (per.get('start'), per.get('end'), (per.get('rmp') or 0) * 10,
                  (per.get('reinvest') or 0) * 10)) if rmp_on else '暂无公告'

    # 六个数字
    rows = [
        ('SRF 近 %d 日峰值' % int(cfg.get('srf_window', 5)),
         '这几天最多有多少钱，是银行「实在借不到、只能找美联储」借的',
         '几十亿以内', '≥ %s' % yi(cfg['srf_stress_abs']),
         now(m.get('srf_max'), yi(m.get('srf_max')))),
        ('SOFR − IORB',
         '市场借钱利息，比「把钱存美联储」的利息贵多少',
         '0 ~ 5bp', '≥ %.0fbp' % cfg['spread_stress_bp'],
         now(spread, '%s bp' % bp(spread))),
        ('准备金',
         '银行存在美联储的现金（系统的水位）',
         '高于 %s' % wan(cfg['reserves_low']),
         '&lt; %s 算见底（要同时 RRP 也低于 %s 才计入背景）'
         % (wan(cfg['reserves_low']), yi(cfg['rrp_low'])),
         now(rs, wan(rs))),
        ('RRP',
         '闲钱的停车场，钱紧的时候它先被抽干',
         '几千亿', '&lt; %s = 停车场空了' % yi(cfg['rrp_low']),
         now(rrp, yi(rrp))),
        ('SOMA 短债周增',
         '美联储手里的短期国债，一周多了多少',
         '基本不动', '一周 +%s = 在买' % yi(cfg['bills_purchase_wow']),
         now(bw, syi(bw))),
        ('官方公告 RMP 计划',
         '纽约联储公布的「这个月打算额外买多少短债」——比成交数据早，是放水最硬的先声',
         '0（暂停）', '&gt; 0 = 官宣在买了',
         now((per.get('rmp') or 0) * 1e9 if rmp_on else None, '%.0f 亿' % ((per.get('rmp') or 0) * 10))),
        ('净流动性代理（NL = Fed−TGA−RRP）',
         '美联储总资产扣掉财政部账户和逆回购之后，系统里「相对可用」的钱；'
         '<b>是代理指标、不是现金总量</b>，看变化不看水平',
         '变化 ±几千亿/月', '持续为负 = 还在抽水；转正 = 拐点前兆',
         ('现在：<b>%.2f 万亿</b>（4 周 %+.0f 亿 / 13 周 %+.0f 亿）'
          % (m.get('netliq') or 0, (m.get('netliq_4w') or 0) * 1e4,
             (m.get('netliq_13w') or 0) * 1e4)) if m.get('netliq') is not None else '现在：<b>—</b>'),
    ]
    trs = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
                  % (a, b, c, d, e) for a, b, c, d, e in rows)

    # 剧本进度
    def mark(ok):
        return '<span class="%s">%s</span>' % ('ok' if ok else 'bad', '✓' if ok else '✗')
    step1 = (m.get('srf_max') is not None and m['srf_max'] >= cfg['srf_stress_abs']) or \
            (spread is not None and spread >= cfg['spread_stress_bp'])
    act = (st or {}).get('action')
    step2a = (act == '降息' or act == '维持') if act else None
    step3 = (ndx is not None and mar is not None and ndx <= mar)
    gap = ((ndx / mar - 1) * 100) if (ndx and mar) else None
    step4 = ((max([x for x in (g20, b20) if x is not None] or [0]) >= 3.0)
             and (n20 is not None and n20 <= 0))
    prog = ''.join(
        '<tr><td>%s</td><td>%s</td><td>%s</td></tr>' % r for r in [
            ('① 资金面紧张（SRF 放量 / 利差走阔）',
             'SRF %s、利差 %s' % (yi(m.get('srf_max')), ('%+.1fbp' % spread) if spread is not None else '—'),
             mark(step1)),
            ('② 联储不再加息',
             '最近一次：%s' % (act or '数据不足'),
             mark(step2a) if step2a is not None else '<span style="color:var(--dim)">—</span>'),
            ('③ 联储恢复买债（RMP）', rmp_txt, mark(rmp_on)),
            ('④ 股市逼宫（纳指破 3 月低点）',
             ('纳指 %.0f，距逼宫线 %+.0f%%' % (ndx, gap)) if gap is not None else '—', mark(step3)),
            ('⑤ 金或币领先纳指（背离买入信号）',
             '统一截至 %s：金 %s、币 %s、纳指 %s' % (m.get('div_asof') or '—',
                                                   pct(g20), pct(b20), pct(n20)),
             mark(step4)),
        ])

    fd = m.get('fomc_days')
    if fd is not None and fd >= 0:
        sched = '下次 FOMC 还有 %d 天（北京 12/10 凌晨 3 点出决议）。' % fd
    elif rmp_on:
        sched = ('12 月 FOMC 已开完（加息 25bp 至 4.00–4.25%%）；<b>12/11 纽约联储已公告 RMP 重启</b>'
                 '（%s—%s：新增约 %.0f 亿美元 + 再投资 %.0f 亿，上期 RMP 为 0）。'
                 '接下来盯：① 每个周四 H.4.1 的短债净增（确认真的执行）② 2027 年还会不会加息（点阵中位 4.6%%）'
                 '③ 纳指离逼宫线还有多远 ④ 3 月债务上限前后的 TGA 怎么花（《Santa Baby》的主线）。'
                 % (per.get('start'), per.get('end'), (per.get('rmp') or 0) * 10,
                    (per.get('reinvest') or 0) * 10))
    else:
        sched = ('12 月 FOMC 已开完。接下来盯每个周四的 H.4.1：联储有没有真的开始买短债。'
                 '他的剧本后半段：先加息 → 股市逼宫 → 明年放水。')

    return """
<div class="help">
<h3>一句话</h3>
<p>就等一件事：<b>银行系统里的钱紧到，美联储只能自己下场买短债</b>。%s</p>

<h3>海耶斯的剧本，现在走到第几步</h3>
<table>
<tr><th>步骤</th><th>现状</th><th>成立？</th></tr>
%s
</table>
<p class="q">他的逻辑不复杂：钱先紧（SRF 飙升、利差走阔）→ 股市被逼到墙角 → 联储认怂（停加息、恢复买债）→ 黄金先涨、币跟上、股票最后。这里每一格都换成了能核对的数字。</p>

<h3>七个数，各看什么</h3>
<table>
<tr><th>指标</th><th>它是什么</th><th>平时</th><th>出问题</th><th>当前</th></tr>
%s
</table>
<p class="q">还有 TGA 没放进表：财政部在美联储的账户，钱流进去就是从银行体系抽水。它不参与判灯，看看就行。
再投资和新增 RMP 也别混：再投资只是旧债到期再买，不扩表；新增 RMP 才是真往系统里塞钱。</p>

<h3>灯的颜色怎么看</h3>
<p><span class="badge b-grn" style="margin-left:0">绿</span>
没事。不过「缓冲见底」的灰标签可能还挂着——枪上了膛，只是没开。</p>
<p><span class="badge b-ylw" style="margin-left:0">黄 · 挤压/逼宫</span>
窗口被挤爆、借钱利息反常、纳指破了逼宫线，有一样就算。但联储还没动手。这时候最该盯，下一步就是它认怂买债。</p>
<p><span class="badge b-red" style="margin-left:0">红 · RMP 计划已公布</span>
两条路，占一条就亮红：纽约联储公告的 RMP 计划 &gt; 0（最硬，公告发了就算，钱要到下个操作周期才花出去）；或者短债周增过线（结果口径，里头还混着再投资，所以叫「疑似」）。
按海耶斯原文，「救市」至少要有两件事：不再加息 + 恢复买债。红灯只管第二件，第一件得看 FOMC。
他把这步叫底部信号。但本页回测算过：买债后 60 天金和币的中位收益是负的。</p>
<p><span class="badge b-gry" style="margin-left:0">灰 · 没数据</span>
别当没事。没证据不等于没压力，去看看第九节数据源健康。</p>

<h3>三个容易想错的地方</h3>
<p>1. <b>SRF 数字大，不等于放水。</b>那是过桥钱，第二天就还。放水的证据是「官方公告 RMP + 实际购买」；按他的原文，还得加上「不再加息」。</p>
<p>2. <b>降息不等于放水。</b>降息让钱变便宜，买债才让钱变多。这两件事经常隔好几个月。</p>
<p>3. <b>红灯不等于明天就涨。</b>它只说明「条件成立」。海耶斯自己说的是金和币先动、股票最后，是底部标志，不是立刻涨。回测也不支持「买债后 60 日必涨」。</p>

<h3>他这几篇文章说了什么</h3>
<p><b>《黄仁勋福音》（12-02）</b>把 Nvidia 说成 AI 圈的央行：卖显卡赚的钱又借回给客户买显卡，等于自己印信用。
对中国的销路断了之后，这台印钞机停了，AI 的信贷泡泡要爆。他画的<b>逼宫线</b>是纳指跌破 2026 年 3 月低点
（原话「纳指不跌破，美联储不会慌」）。<b>买入信号</b>是金或币在涨、纳指在跌或不动，也就是背离；
这时他小仓买币，差得越开，下注越重。</p>
<p><b>《Fear is the Mind Killer》（12-09）</b>说的是：AI 实验室要靠「恐惧」才拿得到政府的钱。
先放风说 AI 能破解加密、威胁银行系统，联储「有资格」把网络安全写进政策，救市就顺理成章了。
等联储口头或行动认了这个威胁，市场就会学着「量子恐慌越多、印钞越多」。他因此认为
BTC 在 4.1 万美元左右见底，拿 ZEC 当「高 beta BTC」。</p>
<p><b>《Santa Baby》（12-15）</b>：看多美元流动性到 2027 年 3 月底，理由是四个水源 —— 联储 RMP 重新扩表；
明年 3 月债务上限到期后财政部花 TGA（约 9,000 亿）；美国银行还在扩表；中国出口顺差换来的美元没回国内，存到了香港。
他也说流动性「必要、不充分」：怕伊朗 / 乌克兰的油价，怕 AI 股再跌。
点了四个 priority asset：UNI（代币化股票）、ENA（新银行）、HYPE（RWA 永续）、ZEC（BTC 的 beta）。
<a href="https://cryptohayes.medium.com/santa-baby-a3998c696ee6">原文</a></p>
<p class="q">前两篇是叙事交易，不是流动性硬指标。页面能自动核对的是：FOMC 声明里有没有出现
AI、网络、加密、量子的措辞（他要的「口头承认」）。最新一份没有提。
《Santa Baby》偏流动性框架；四个水源也还是他的判断，不是公式。</p>

<h3>他的仓位，接下来看什么</h3>
<p><b>他的仓位：</b>12-12 他说「I doubled our directional risk」，把方向性仓位翻倍：UNI、HYPE、ENA、ZEC。
12-15《Santa Baby》又把它们点成四个 priority asset。他还说 BTC 底在 4.1 万附近，可能还有一跌再买。等联储认怂，他再加码。</p>
<p><b>近期日程：</b>%s</p>
<p class="q">本页不测价格，只回答「条件成不成立」。阈值都在 liq-config.json 里，想改自己改。</p>
%s</div>""" % ('<b>已经开始发生了</b>（剧本表第③步已打勾）。但公告不等于执行，执行也不等于价格马上涨。'
                if rmp_on else '在那之前，看戏；到了那步，才是真的放水。',
                prog, trs, sched, GLOSSARY)


def usage_block(m, cfg):
    return """
<div class="help">
<p><b>打开：</b>双击桌面「美元流动性监控」。页面每 5 分钟自己刷一次，不用按刷新。</p>
<p><b>几点更新：</b>SRF 每晚北京 21:30 左右出（夏令时 20:30），SOFR 第二天早上出。准备金、TGA、短债跟着 H.4.1 每周四更新。脚本每 2 小时拉一次，页面每 5 分钟跳一次——最坏也就晚 2 小时多。</p>
<p><b>什么时候会响：</b>灯变了，或者冒出一条新规则。平时没声，响了就是有事。</p>
<p><b>想把阈值调松调紧：</b>编辑 <code>~/.xwatch/liq/liq-config.json</code>，只写要改的；能改哪些键看 <code>liqmon.py</code> 的 <code>DEFAULTS</code>（不止下面三个）。单位是美元 / bp，下一轮自动生效：</p>
<pre>{
  "srf_stress_abs": 20000000000,
  "spread_stress_bp": 10,
  "bills_purchase_wow": 15000000000
}</pre>
<p><b>手动跑一次：</b><code>python3 ~/.xwatch/liq/liqmon.py</code>（<code>--dry</code> 只打印不写文件；<code>--offline</code> 不联网走缓存）</p>
<p><b>停 / 恢复：</b>停 <code>launchctl bootout gui/$(id -u)/com.user.liqmon</code>；
恢复 <code>launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.user.liqmon.plist</code></p>
<p><b>页面不更新、卡住：</b>看 <code>~/.xwatch/liq/liq.log</code> 和 <code>liq.err</code>。
顶部出黄条是超过 5 天没新数据，多半是电脑一直没开机；出「没有网络」横幅是本轮离线走了缓存，网好了自己会恢复。</p>
</div>"""


def lineage_block():
    """数据血缘表：每个字段从哪来、什么频率、观测日是什么意思、怎么换算的（静态文档）"""
    rows = [
        ('SRF 用量', 'NY Fed `/api/rp/`', '日', '当日操作结果（工作日）', '美元 ÷ 1e8 → 亿'),
        ('SOFR / EFFR / OBFR', 'NY Fed `/api/rates/`', '日', '前一交易日', '百分比'),
        ('IORB', 'FRED `IORB`', '日', '前一交易日', '百分比'),
        ('RRP 余额', 'FRED `RRPONTSYD`', '日', '当日', '十亿美元'),
        ('准备金', 'FRED `WRESBAL`（H.4.1）', '周', '周三当周平均', '百万美元 → 万亿'),
        ('TGA', 'FRED `WTREGEN`', '周', '周三时点', '百万美元'),
        ('SOMA 短债', 'NY Fed `/api/soma/summary.json`', '周', '周三时点', '周增 = 差分 ÷ 周数'),
        ('美联储总资产', 'FRED `WALCL`', '周', '周三', '百万美元 → 万亿；NL = WALCL − TGA − RRP'),
        ('美国银行总资产', 'FRED `TLAACBW027SBOG`', '周', '周三', '十亿美元 → 万亿（《Santa Baby》水源③）'),
        ('香港美元存款', 'HKMA 月报 `customer-deposits-by-currency`', '月', '月末', '百万港元 → 万亿港元（《Santa Baby》水源④）'),
        ('纳指 100', 'FRED `NASDAQ100`', '日', '收盘', '指数'),
        ('10Y 实际利率', 'FRED `DFII10`', '日', '收盘', '百分比'),
        ('美元指数', 'FRED `DTWEXBGS`', '日/周', '收盘', '广义贸易加权指数（非 ICE DXY）'),
        ('SEP 点阵图', 'Fed `fomcprojtabl*.htm`', '季度', '会议日', '中位数 %；逐点分布来自 SEP PDF'),
        ('FOMC 声明', 'Fed 官方 statement HTML', '会议日', '会议日', '关键词扫描（AI/网络/加密/量子）'),
        ('RMP 计划', 'NY Fed 操作周期表 HTML', '按周期', '公告日', '美元 ÷ 1e8 → 亿；区分再投资/新增'),
        ('RMP 执行', 'NY Fed `/api/tsy/purchases/results`', '日', '成交日', '美元；含到期再投资'),
        ('RDE', 'NY Fed RDE `download-data`（xlsx）', '月', '估计的最后一个交易日', '中位弹性 + 95%/68% 区间'),
        ('NFCI / ANFCI', 'FRED `NFCI` / `ANFCI`', '周', '周三', '指数（<0 偏松）'),
        ('KRE', 'Yahoo `KRE` chart API', '日', '收盘', '美元'),
        ('BTC / PAXG / ZEC', 'Binance / Kraken / Coinbase', '日', 'UTC 收盘', '美元'),
        ('黄金', 'Yahoo `GC=F`（失败退 PAXG）', '日', '收盘', '美元/盎司'),
        ('Hayes 动态/持仓', 'fxtwitter + 以太坊公共 RPC', '事件', '发帖时间 / 区块', '文本解析 + balanceOf'),
        ('方程式新闻', 'EquationNews `api.eqn.news`', '事件', '发布时间', '文本'),
    ]
    body = ''.join('<tr><td>%s</td><td><code>%s</code></td><td>%s</td><td>%s</td><td>%s</td></tr>'
                   % r for r in rows)
    return ('<div class="tblwrap"><table><tr><th>字段</th><th>来源 / Series</th><th>频率</th>'
            '<th>观测日含义</th><th>转换规则</th></tr>%s</table></div>' % body)


def limits_block():
    return """
<div class="limits">
<dl>
<dt>1. SOFR 比 SRF 晚一个交易日</dt>
<dd>所以最新一行常常只有 SRF，没有 SOFR 和利差。这是发布节奏，不是抓取失败。想看当天利差，等下一个交易日。</dd>

<dt>2. 周度数据是周三的周平均或时点值，月末、季末的尖峰会漏掉</dt>
<dd>H.4.1 每周三统计（准备金和 TGA 是周平均，SOMA 持仓是时点值），周四发布。11/30（周一）那种月末资金压力峰值，只要不落在周三，就不会出现在任何一张周度表里。bills 是存量，「周增」只是近似买入量，里面还混着到期和再投资，不能百分百等于「联储买了多少」。</dd>

<dt>3. 金和币只能看「相对强弱」，证不了因果，也证不了先后</dt>
<dd>海耶斯的原话是「真到那一步，黄金先动」。页面有金、币的行情（GC=F 或 PAXG，还有 BTC），能算 20 日谁涨得更凶；但证明不了这是 RMP 带来的。金涨也可能是央行购金、实际利率下行或避险。两周内同涨同跌很常见，日频数据上「金先动」和噪音很难分清。</dd>

<dt>4. 外部免费接口没有 SLA</dt>
<dd>他的动作用于 fxtwitter（非官方免费接口，时不时 500）和方程式新闻（eqn.news）的公开 REST。抓不到时页面沿用上次的缓存，会标「更新于」。RMP 直观测来自纽约联储的购买结果，里面混着到期再投资的滚动购买，得拿周度 SOMA 净增来对一下。</dd>

<dt>5. KRE 只是股价的代理，雅虎还限流</dt>
<dd>区域银行真正的压力看存款流失、贴现窗口用量和债券浮亏，这里只能拿 KRE 股价近似。雅虎会对高频请求返回 429，所以 KRE 有 2 小时缓存，失败就沿用旧图。它只做确认，不参与判灯。</dd>

<dt>6. 净流动性是周频，也只是近似</dt>
<dd>WALCL 和 TGA 是周频（周三），ON RRP 是日频（取最近一个可用日），三个时点对不齐。它也不等于「可投资的美元现金总量」：私人信用创造、跨境融资、银行资金分配都不在里面。</dd>

<dt>7. RDE 月更、NFCI 周更，都慢半拍</dt>
<dd>RDE 是纽约联储每月发的 xlsx，这里缓存 7 天；NFCI/ANFCI 每周更新，通常还滞后一周。RDE 显著只说明可能从 abundant 走到 ample，不等于 scarce；它也是研究估计，不是官方对准备金充裕度的判定。两个都算「确认层」：判断准备金是不是真开始稀缺、金融条件是不是真转松，不参与当天的灯。</dd>

<dt>8. 没有做过真正的样本外验证</dt>
<dd>阈值和规则都是同一段历史（2021-12 至今）里挑的；回测的无条件基准每 5 个交易日取样，60 日的窗口还会重叠，样本不独立。回测只能说明「历史上触发过、之后发生了什么」，证明不了预测能力。真正意义上的样本外验证——先定死规则，拿没参与调参的区间来跑——还没做。</dd>

<dt>9. 只回答「条件成不成立」，不预测价格</dt>
<dd>红灯有两个来源：官方公告的 RMP 计划（下期才执行），或短债周增过线（含再投资）。两种都不等于价格马上涨（回测里，公告或买债后 60 天金和币的中位收益是负的）；绿灯也不代表安全。所有阈值都是人定的，你可以到 liq-config.json 里改。</dd>
</dl>
</div>"""


def method_block(cfg):
    return """
<div class="help">
<p><b>它想回答的问题：</b>美元体系的流动性，是不是已经到了「美联储必须重新买债」的程度。按海耶斯的说法，真到了会先看到黄金动、币跟上、股票最后。这只是他的看法；本页回测只支持「挤压时金强于币」，不支持「买债后必涨」。</p>
<p><b>推理链：</b>SRF 用量上升（银行在私人市场借不到钱）→ 联储临时接盘 → 准备金和 RRP 缓冲耗尽 → 联储被迫用 RMP 买短期国债（名义上叫「储备管理」，实际是扩表）→ 黄金先动，风险资产后动。</p>
<p><b>数据从哪来：</b>SRF 每日操作结果、SOFR/EFFR/OBFR、SOMA 持仓来自纽约联储 Markets Data API；IORB、准备金（WRESBAL）、TGA（WTREGEN）、RRP（RRPONTSYD）、美联储总资产（WALCL）、金融条件（NFCI/ANFCI）来自 FRED；准备金需求弹性（RDE）来自纽约联储官方 xlsx。都是公开数据，不用 key。FRED 被拦的时候会走备用源：RRP 问纽约联储，纳指问 Yahoo，实际利率问财政部，准备金 / TGA / 总资产直接读 H.4.1 官网。</p>
<p><b>规则怎么来的：</b>推理拆成 6 条触发规则（SRF、利差、持续挤压、买短债、逼宫线、官方公告 RMP）+ 1 条背离信号 + 3 条提醒（FOMC 临近、红灯后金先动复核、单笔 ≥100 亿的大额购买）+ 1 条背景规则（缓冲）。每 2 小时跑一次，只在灯变了或者冒出规则时通知。数据做过对账：按日汇总 SRF 操作金额，2026-12-01 得 34.010 十亿美元（340.1 亿），近 12 个月峰值 2025-12-31 得 74.600 十亿美元（746.0 亿），和公开图表逐位一致。</p>
<p><b>净流动性：</b>Net Liquidity = 美联储总资产（WALCL，FRED 周频）− TGA（WTREGEN）− ON RRP（RRPONTSYD）。扣掉财政部账户和逆回购之后，它是「系统里相对可用的钱」的代理，不是可投资的现金总量。页面把 4 周和 13 周的变化也摆出来了——看变化速度比看绝对水平有用。</p>
<p><b>审阅记录：</b>2026-12-14 有人拿这个页面和仓库审过两轮。第一轮修的是：回测统一到美国交易日历（此前 BTC 的「60 日」是 60 个自然日）、事件加 20 个交易日冷却期、加「同期无条件基准」、把 RMP 拆成「计划已公布 / 实际已执行 / SOMA 净变化 / 准备金变化」、美东日期改用 America/New_York、美元指数标成 DTWEXBGS（不是 ICE DXY）、背离开成「相对强弱背离」并标出金和币谁领先、准备金 3.0 万亿标成观察带、接入 NFCI/ANFCI 和纽约联储 RDE。
第二轮修的是：trail() 的历史窗口也统一到交易日历；净流动性的单位（页面曾把万亿又乘了 1e12，显示成 5.9 万亿×10¹²，现改回 5.88 万亿 / +310 亿，名字统一叫「净流动性代理 NL」）；删掉「联储没有别的工具可用」的错话；背离拆成金领先 / 币领先 / 同时三行；点阵图里的实际利率改口叫「政策利率预测 − 核心 PCE 预测 差值（粗略代理）」；表头加上「关键数据最旧到 X 日」。
还没做的：交叉货币基差（EUR/JPY）、准备金占银行资产比例、信贷利差，以及真正的样本外验证。</p>
<p><b>出处：</b>Arthur Hayes，2026-12-02：
<a href="https://x.com/CryptoHayes/status/2127976397448917478">x.com/CryptoHayes/status/2127976397448917478</a>
（原文：SRF 用量飙升 → 上次之后联储用 RMP 撒钱 → 盯 12 月中旬是否恢复买短债 → 那可能是市场底 →
黄金应先动）。</p>

<p><b>出处二：</b>Arthur Hayes，2026-12-02《The Gospel According to Huang》（黄仁勋福音）：
Nvidia 是 AI 的央行，Jensen 被“拿下”后其信用扩张停止 → 纳指暴跌是联储出手的前提 →
「金/币涨、纳指跌」的背离是提前进场信号 → 目标仍是联储恢复 RMP。
<a href="https://cryptohayes.substack.com/p/the-gospel-according-to-huang">原文</a>。</p><p><b>出处三：</b>Arthur Hayes，2026-12-09《Fear is the Mind Killer》（恐惧是心智杀手）：
AI 实验室需要恐慌来换救市 → 联储把网络/AI 风险纳入政策 → 降息+印钱或国有化 → 市场学会「量子恐慌=印钞」→
他抄底 BTC（~4.1 万）并加仓 ZEC，等联储口头承认 AI 风险就加码。
<a href="https://cryptohayes.medium.com/fear-is-the-mind-killer-8f5ffca23147">原文</a>。</p>
<p><b>出处四：</b>Arthur Hayes，2026-12-15《Santa Baby》：
看多美元流动性到 2027 年 3 月底，四个水源 —— 联储（RMP + IORB）、财政部 TGA（债务上限）、美国银行扩表、中国出口美元存香港。
他自己讲「流动性是必要、不充分」。风险：伊朗 / 乌克兰油价、AI 股。四个 priority asset：UNI、ENA、HYPE、ZEC。
<a href="https://cryptohayes.medium.com/santa-baby-a3998c696ee6">原文</a>。</p>
<p><b>阈值：</b>SRF 近 5 日峰值 ≥ %s；SOFR−IORB ≥ %.0fbp；准备金 &lt; %s 且 RRP &lt; %s；
短债周增 ≥ %s；<b>或官方公告的 RMP 计划 &gt; 0（红灯的另一条来源）</b>；SRF 连续 %d 个交易日超线；纳指 ≤ 2026-03 低点 = 逼宫；
背离信号 = 金/币 20 日 ≥ +%.0f%% 且纳指 20 日 ≤ %.0f%%。</p>
<p class="q">局限：周度数据是周三的周平均/时点值，月末当天的尖峰可能漏掉；SOFR 比 SRF 晚一个交易日发布；
本页不预测价格，只回答「条件是否成立」。</p>
</div>""" % (yi(cfg['srf_stress_abs']), cfg['spread_stress_bp'], wan(cfg['reserves_low']),
             yi(cfg['rrp_low']), yi(cfg['bills_purchase_wow']), int(cfg['stress_persist_days']),
             cfg['diverge_gold_pct'], cfg['diverge_ndx_pct'])


def freshness_block(series, m):
    """数据时效表：每个来源的最新观测日 + 落后天数（对比美东今天）"""
    daily = series.get('daily') or {}
    weekly = series.get('weekly') or {}
    prices = series.get('prices') or {}
    def last_with(d, f):
        ks = [k for k in d if d[k].get(f) is not None]
        return max(ks) if ks else None
    def last_price(f):
        ks = [k for k in prices if prices[k].get(f) is not None]
        return max(ks) if ks else None
    today = datetime.strptime(_lm().et_today(), '%Y-%m-%d').date()
    rows = []
    def add(label, d, tol):
        if not d:
            rows.append((label, '—', '', 'bad')); return
        try:
            lag = (today - datetime.strptime(d, '%Y-%m-%d').date()).days
        except ValueError:
            lag = None
        if lag is not None and lag < 0:
            rows.append((label, d, '计划中', '')); return
        cls = '' if lag is None or lag <= tol else 'bad'
        rows.append((label, d, ('%d 天' % lag) if lag is not None else '', cls))
    add('SRF', last_with(daily, 'srf'), 2)
    add('SOFR', last_with(daily, 'sofr'), 3)
    add('IORB', last_with(daily, 'iorb'), 3)
    add('RRP', last_with(daily, 'rrp'), 3)
    add('准备金（H.4.1）', last_with(weekly, 'reserves'), 10)
    add('TGA（H.4.1）', last_with(weekly, 'tga'), 10)
    add('SOMA 短债', last_with(weekly, 'bills'), 10)
    add('黄金', last_price('gold'), 3)
    add('BTC', last_price('btc'), 3)
    add('ZEC', last_price('zec'), 3)
    add('纳指100', last_price('ndx'), 3)
    add('10Y 实际利率', last_price('real10'), 5)
    add('美元指数', last_price('dxy'), 7)
    add('区域银行 KRE', last_price('kre'), 5)
    _ba = series.get('bank_assets') or {}
    add('美国银行总资产', max(_ba) if _ba else None, 10)
    _hk = series.get('hkma_usd') or {}
    add('香港美元存款（HKMA）', (max(_hk) + '-01') if _hk else None, 60)
    _nf = (series.get('nfci') or {}).get('NFCI') or {}
    add('金融条件 NFCI', max(_nf) if _nf else None, 10)
    _rde = (series.get('rde') or {}).get('latest') or {}
    add('准备金需求弹性 RDE', _rde.get('date'), 45)
    sep = (series.get('sep') or {}).get('release')
    add('FOMC 点阵图', sep, 100)
    st = (series.get('statement') or {}).get('date')
    add('最新决议', st, 45)
    tr = [o for o in (series.get('tsy') or []) if o.get('date')]
    add('短债购买（执行）', max(o['date'] for o in tr) if tr else None, 10)
    rp = ((series.get('rmp_sched') or {}).get('periods') or [])
    add('RMP 计划（公告）', rp[0]['start'] if rp else None, 40)
    body = ''.join('<tr><td>%s</td><td>%s</td><td class="%s">%s</td></tr>'
                   % (lab, dt, cls, lag or '—') for lab, dt, lag, cls in rows)
    return ('<div class="tblwrap"><table><tr><th>来源</th><th>最新观测日</th><th>落后（美东）</th></tr>'
            '%s</table></div><p class="q">落后天数超标标黄：说明该来源本身是周频/公告制（如 FOMC 点阵图一年 4 次），'
            '不代表抓取失败。</p>' % body)


def health_block(m, state, result):
    ok = m.get('sources_ok') or []
    err = m.get('errors') or []
    last = state.get('last_run') or '—'
    streak = int(state.get('fail_streak') or 0)
    ok_txt = '、'.join(ok) if ok else '无'
    if m.get('offline'):
        ok_txt = '（离线，未联网）'
        err_txt = '<span class="bad">离线：本轮走缓存</span>'
    elif err:
        err_txt = '<span class="bad">%s</span>' % H.escape('；'.join(err))[:600]
    else:
        err_txt = '<span class="ok2">无</span>'
    stale_note = ''
    if m.get('weekly_stale'):
        stale_note = ('<p class="bad">⚠️ 周度数据（准备金 / 短债）超过 21 天没更新，'
                      '本次不参与判断。</p>')
    return """
<div class="help">
<p>上次运行：<b>%s</b> <span class="q">（北京时间）</span>　连续异常轮数：<b class="%s">%d</b></p>
<p>正常的数据源：%s</p>
<p>失败的数据源：%s</p>
%s<p class="q">一个源挂了只影响它那一项（页面会显示「—」），别的照常，整轮也不会停。
连着 3 轮出错会另外弹一条通知。</p>
</div>""" % (H.escape(last), 'bad' if streak else 'ok2', streak,
             H.escape(ok_txt), err_txt, stale_note)
