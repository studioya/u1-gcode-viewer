// Orphan check: node check_orphans.js <url|folder> [...]
// A folder name is served from http://localhost:8765/<folder>/. Loads each page at ten widths
// (320–1440px) and prints "ok" or every orphan: a text block whose last line is one word, or a
// tag list (.sk-tag) whose last row is one tag. Needs Playwright (require('playwright')).
const {chromium}=require('playwright');
(async()=>{const b=await chromium.launch();let bad=0;
for (const a of process.argv.slice(2)){const url=/^https?:/.test(a)?a:'http://localhost:8765/'+a+'/';
 for (const w of [320,360,375,390,414,430,600,768,1024,1440]){const p=await b.newPage({viewport:{width:w,height:900}});
  await p.goto(url,{waitUntil:'networkidle'});await p.evaluate(()=>document.fonts.ready);await p.waitForTimeout(300);
  const r=await p.evaluate(()=>{const out=[];const root=document.querySelector('main')||document.getElementById('app')||document.body;
   const blocks=[...root.querySelectorAll('h1,h2,h3,p,li,div,span,a,figcaption,button')].filter(e=>[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>1)&&!e.closest('.sk-tag,.sk-tape,svg')&&getComputedStyle(e).display!=='inline'&&e.getClientRects().length);
   for(const el of blocks){const rg=document.createRange();const words=[];const tw=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);let n;
    while(n=tw.nextNode()){const re=/\S+/g;let m;while(m=re.exec(n.textContent)){rg.setStart(n,m.index);rg.setEnd(n,m.index+m[0].length);const rs=rg.getClientRects();if(rs.length)words.push([rs[rs.length-1].bottom,m[0]]);}}
    if(!words.length)continue;const mb=Math.max(...words.map(x=>x[0]));const last=words.filter(x=>mb-x[0]<8);if(last.length===words.length)continue;
    const real=last.filter(x=>/[\p{L}\p{N}]{2,}/u.test(x[1]));if(real.length===1&&last.length<=2)out.push('word: '+last.map(x=>x[1]).join(' ')+' | '+el.textContent.trim().slice(0,40));}
   new Set([...document.querySelectorAll('.sk-tag')].map(t=>t.parentElement)).forEach(g=>{const tops=[...g.children].map(c=>Math.round(c.getBoundingClientRect().top));const lt=Math.max(...tops);
    if(new Set(tops).size>1&&tops.filter(t=>t===lt).length===1)out.push('tag: '+[...g.children][tops.indexOf(lt)].textContent.trim());});
   return out;});
  bad+=r.length;console.log(a,w,r.length?r:'ok');await p.close();}}
await b.close();process.exit(bad?1:0)})();
