const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const taskDir=path.resolve(process.argv[2] || '.');
(async()=>{
 const out=path.join(taskDir,'output');fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({headless:true,...(process.env.BROWSER_EXECUTABLE ? {executablePath:process.env.BROWSER_EXECUTABLE} : {})});
 try {
  const page=await browser.newPage({viewport:{width:2350,height:1400},deviceScaleFactor:1});
  await page.route('https://**',route=>route.abort());
  await page.goto(pathToFileURL(path.join(taskDir,'index.html')).href);
  await page.evaluate(async()=>{await document.fonts.ready;await Promise.all([...document.images].map(i=>i.decode()));});
  const checks=await page.evaluate(()=>['wechat-21x9','wechat-1x1'].map(id=>{
   const e=document.getElementById(id),p=e.getBoundingClientRect();
   return {id,width:e.clientWidth,height:e.clientHeight,overflow:e.scrollWidth>e.clientWidth||e.scrollHeight>e.clientHeight,
    titles:[...e.querySelectorAll('h1,.standfirst,.square-phrase')].map(t=>{const r=t.getBoundingClientRect();return {text:t.textContent,font:getComputedStyle(t).fontFamily,weight:getComputedStyle(t).fontWeight,overflow:r.left<p.left||r.right>p.right||t.scrollWidth>t.clientWidth};}),
    images:[...e.querySelectorAll('img')].map(i=>({naturalWidth:i.naturalWidth,naturalHeight:i.naturalHeight,width:i.clientWidth,height:i.clientHeight,fit:getComputedStyle(i).objectFit,no_upscale:i.clientWidth<=i.naturalWidth&&i.clientHeight<=i.naturalHeight})),
    local_serif_available:document.fonts.check('500 160px "Noto Serif SC"')};
  }));
  if(checks.some(x=>x.overflow||x.titles.some(t=>t.overflow)||x.images.some(i=>!i.no_upscale)))throw Error('Cover layout failed');
  for(const [id,name] of [['wechat-21x9','wechat-21x9-cover'],['wechat-1x1','wechat-1x1-cover'],['wechat-pair-preview','wechat-cover-pair-preview']]){
   await page.locator('#'+id).screenshot({path:path.join(out,name+'.png')});
   if(id!=='wechat-pair-preview')await page.locator('#'+id).screenshot({path:path.join(out,name+'.jpg'),type:'jpeg',quality:94});
  }
  for(const [name,width] of [['wechat-21x9',360],['wechat-1x1',180]]){
   const data=fs.readFileSync(path.join(out,name+'-cover.png')).toString('base64');
   await page.setContent(`<body style="margin:0"><img id="thumb" style="display:block;width:${width}px;height:auto" src="data:image/png;base64,${data}"></body>`);
   await page.locator('#thumb').screenshot({path:path.join(out,name+'-thumbnail-'+width+'.png')});
  }
  fs.writeFileSync(path.join(out,'layout-check.json'),JSON.stringify(checks,null,2));
  console.log(JSON.stringify({ok:true,checks}));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
