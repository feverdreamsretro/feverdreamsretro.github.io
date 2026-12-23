'use strict';
const {archive,curation}=window.FDR_DATA;
const works=new Map(archive.map(w=>[String(w.id),w])), byCode=new Map(archive.map(w=>[w.code,w]));
const list=document.querySelector('#collection-list'), tiles=document.querySelector('#index .works');
const dialog=document.querySelector('.viewer');
const exhibitionFrame=dialog.querySelector('.exhibition-frame'), exhibitionImage=dialog.querySelector('#viewimg');
function alignExhibitionCaption(){
 if(!dialog.open)return;
 const width=exhibitionFrame.getBoundingClientRect().width;
 if(width>0)dialog.style.setProperty('--exhibition-caption-width',width+'px');
}
exhibitionImage.addEventListener('load',alignExhibitionCaption);
if('ResizeObserver' in window)new ResizeObserver(alignExhibitionCaption).observe(exhibitionFrame);
window.addEventListener('resize',alignExhibitionCaption,{passive:true});

const code=w=>String(w.code).padStart(3,'0');
function node(tag,cls,txt){const e=document.createElement(tag);if(cls)e.className=cls;if(txt!==undefined)e.textContent=txt;return e;}
function image(w,small=false){const im=node('img');im.src=small?w.thumb:w.full;im.alt=w.alt||'Photograph by Fever Dreams Retro';im.width=w.width;im.height=w.height;im.loading='lazy';im.decoding='async';return im;}
function photo(w,scope,small=false){const a=node('a','photo');a.href='#work-'+code(w);a.dataset.work=w.id;a.dataset.scope=scope;a.setAttribute('aria-label','View photograph FDR '+code(w));a.append(image(w,small));return a;}
// Singular is a literary gallery: only studies with a verified quotation enter.
function literaryOptions(w){
 const seen=new Set(), texts=new Set();
 const options=[w.literaryQuote,...(Array.isArray(w.literaryQuotes)?w.literaryQuotes:[])];
 return options.filter(q=>{
  try{
   const url=new URL(q?.url), author=q.author.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]/g,''), text=q.text.trim();
   if(q.approved!==true||!author||!text||!q.work||!q.year||url.protocol!=='https:'||url.host!=='en.wikisource.org'||seen.has(author)||texts.has(text))return false;
   seen.add(author);texts.add(text);return true;
  }catch{return false;}
 }).slice(0,5);
}
function hasLiteraryQuote(w){return !!(w.studyTitle?.trim()&&literaryOptions(w).length);}
const candidates=archive.filter(hasLiteraryQuote);
for(let i=candidates.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[candidates[i],candidates[j]]=[candidates[j],candidates[i]];}
const studies=candidates.slice(0,4);
for(const w of studies){
 const article=node('article','collection-entry'),a=photo(w,'singular');
 a.classList.add('collection-cover');
 const copy=node('div','collection-copy'),h=node('h3','',w.studyTitle);
 copy.append(node('span','catalog-label','STUDY'),h);
 const options=literaryOptions(w);
 const q=options[Math.floor(Math.random()*options.length)];
 let source;
 try{source=new URL(q?.url);}catch{}
 if(q?.approved===true&&q.text&&q.author&&q.work&&q.year&&source?.protocol==='https:'&&source.hostname==='en.wikisource.org'){
  const f=node('figure','study-quote'), quote=node('blockquote','',q.text), cap=node('figcaption'), link=node('a','quiet-link',q.work);
  link.href=source.href;link.target='_blank';link.rel='noopener noreferrer';
  cap.append(node('span','quote-author',q.author+' · '+q.year),link);
  f.append(quote,cap);copy.append(f);
 }
 article.dataset.studyCode='FDR '+code(w);article.dataset.studyTitle=w.studyTitle;article.append(a,copy);list.append(article);
}
for(const w of archive){const f=node('figure');f.append(photo(w,'archive',true));tiles.append(f);}
let current=0,order=[],trigger=null,scopeLabel='',analyticsOrigin='index';
function photoParams(w){return {photo_code:'FDR '+code(w),photo_title:String(w.studyTitle||w.title||'').slice(0,100),gallery_section:analyticsOrigin};}
const manageMode=new URLSearchParams(location.search).get('admin')==='1';
const manageLink=document.createElement('a');
if(manageMode){manageLink.textContent='Manage photograph';manageLink.className='quiet-link';dialog.querySelector('.controls').append(manageLink);}
function show(i){if(!order.length)return;current=(i+order.length)%order.length;const w=works.get(String(order[current]));if(!w)return;if(manageMode)manageLink.href='admin.html#'+encodeURIComponent(w.id);const v=document.querySelector('#viewimg');v.src=w.full;v.alt=w.alt;document.querySelector('#workcode').textContent='FDR / '+code(w);document.querySelector('#position').textContent=scopeLabel+' / '+String(current+1).padStart(2,'0')+' / '+String(order.length).padStart(2,'0');}
document.addEventListener('click',e=>{const a=e.target.closest('a.photo[data-work]');if(!a)return;e.preventDefault();const w=works.get(String(a.dataset.work));if(!w)return;trigger=a;const singular=a.dataset.scope==='singular';order=(singular?studies:archive).map(w=>w.id);scopeLabel=singular?'STUDY':'INDEX';show(order.indexOf(w.id));dialog.showModal();alignExhibitionCaption();document.querySelector('#close').focus();analyticsOrigin=singular?'singular':(a.closest('#opening')?'home':'index');window.FDRAnalytics?.track('photo_view',photoParams(w));});
function navigatePhoto(delta){const previous=current;show(current+delta);if(current===previous)return;const w=works.get(String(order[current]));if(!w)return;const params=photoParams(w);window.FDRAnalytics?.track('photo_view',params);window.FDRAnalytics?.track('photo_navigation',{...params,navigation_direction:delta<0?'previous':'next'});}
document.querySelector('#prev').onclick=()=>navigatePhoto(-1);document.querySelector('#next').onclick=()=>navigatePhoto(1);document.querySelector('#close').onclick=()=>dialog.close();dialog.addEventListener('close',()=>trigger?.focus());dialog.addEventListener('keydown',e=>{if(e.key==='ArrowLeft'){e.preventDefault();navigatePhoto(-1)}if(e.key==='ArrowRight'){e.preventDefault();navigatePhoto(1)}});
let lastWidth=-1;
function packTiles(){const width=tiles.clientWidth;if(!width||width===lastWidth)return;lastWidth=width;const small=matchMedia('(max-width:700px)').matches,n=small?2:3,gap=small?6:8,col=(width-(n-1)*gap)/n,ends=Array(n).fill(0);tiles.style.setProperty('--tile-width',col+'px');for(const [i,f] of Array.from(tiles.children).entries()){const c=ends.indexOf(Math.min(...ends)),w=archive[i],box=getComputedStyle(f.firstElementChild),pad=parseFloat(box.paddingLeft)+parseFloat(box.paddingRight)+parseFloat(box.borderLeftWidth)+parseFloat(box.borderRightWidth),vertical=parseFloat(box.paddingTop)+parseFloat(box.paddingBottom)+parseFloat(box.borderTopWidth)+parseFloat(box.borderBottomWidth);f.style.left=(c*(col+gap))+'px';f.style.top=ends[c]+'px';ends[c]+=((col-pad)*w.height/w.width)+vertical+gap;}tiles.style.height=(Math.max(...ends)-gap)+'px';}
packTiles();if('ResizeObserver'in window)new ResizeObserver(packTiles).observe(tiles);else window.addEventListener('resize',packTiles);
const openingLink=document.querySelector('#opening .still .photo'),openingStill=openingLink.closest('figure'),openingCaption=openingStill.querySelector('figcaption span'),motion=matchMedia('(prefers-reduced-motion: reduce)');
let pos=Math.max(0,archive.findIndex(w=>w.id===curation.opening)),active=0,busy=false;
const layers=[0,1].map(i=>{const l=node('span','opening-slide'+(i===0?' is-current':''));l.setAttribute('aria-hidden',String(i!==0));return l;});
const original=openingLink.querySelector('img');layers[0].append(original);layers[1].append(node('img'));openingLink.append(...layers);openingLink.classList.add('opening-slideshow');
function align(){
 const layer=layers[active],style=getComputedStyle(layer),left=parseFloat(style.paddingLeft),right=parseFloat(style.paddingRight),vertical=parseFloat(style.paddingTop)+parseFloat(style.paddingBottom);
 const available=Math.max(1,openingLink.clientWidth-left-right),mobile=matchMedia('(max-width:700px)').matches;
 const maxWidth=mobile?available:Math.min(800,window.innerWidth*.70),maxHeight=window.innerHeight*.66;
 for(const l of layers){const im=l.querySelector('img'),iw=Number(im.getAttribute('width')),ih=Number(im.getAttribute('height'));if(!iw||!ih)continue;const width=Math.min(iw,available,maxWidth,maxHeight*iw/ih);im.style.width=width+'px';im.style.height=(width*ih/iw)+'px';}
 const im=layer.querySelector('img'),width=parseFloat(im.style.width),height=parseFloat(im.style.height)+vertical;
 if(!Number.isFinite(height))return;
 openingLink.style.height=height+'px';
 openingStill.style.setProperty('--opening-caption-inset',Math.max(0,(openingLink.clientWidth-width)/2-left)+'px');
}
function update(w){openingLink.dataset.work=w.id;openingLink.href='#work-'+code(w);openingLink.setAttribute('aria-label','View photograph FDR '+code(w));openingCaption.textContent='FDR / '+code(w);align();}
function load(im,w){im.src=w.full;im.alt=w.alt;im.width=w.width;im.height=w.height;}
load(original,archive[pos]);update(archive[pos]);original.addEventListener('load',align);if('ResizeObserver'in window)new ResizeObserver(align).observe(openingLink);window.addEventListener('resize',align);
async function advance(){if(busy||document.hidden||dialog.open||motion.matches||openingLink.matches(':hover, :focus-visible'))return;busy=true;const next=(pos+1)%archive.length,w=archive[next],im=layers[1-active].querySelector('img');load(im,w);try{await im.decode();}catch{busy=false;return;}if(document.hidden||dialog.open||motion.matches||openingLink.matches(':hover, :focus-visible')){busy=false;return;}layers[active].classList.remove('is-current');layers[active].setAttribute('aria-hidden','true');active=1-active;pos=next;layers[active].classList.add('is-current');layers[active].setAttribute('aria-hidden','false');update(w);setTimeout(()=>busy=false,650);}
setInterval(advance,5000);

