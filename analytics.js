'use strict';
(()=>{
 const ID='G-2DYJ32NGP3',KEY='fdr-analytics-consent-v1',disable='ga-disable-'+ID;
 const panel=document.getElementById('fdr-privacy-panel'),open=document.getElementById('fdr-privacy-open');
 const accept=document.getElementById('fdr-privacy-accept'),decline=document.getElementById('fdr-privacy-decline');
 let granted=false,loaded=false,sentPage=false,lastSection='',frame=0,observer=null;
 const seenStudies=new Set();
 function readChoice(){try{return localStorage.getItem(KEY);}catch{return null;}}
 function remember(value){try{localStorage.setItem(KEY,value);}catch{}}
 function privacy(grant){return {analytics_storage:grant?'granted':'denied',ad_storage:'denied',ad_user_data:'denied',ad_personalization:'denied'};}
 function track(name,params={}){if(granted&&loaded&&!window[disable])window.gtag('event',name,{...params,send_to:ID});}
 window.FDRAnalytics={track};
 function cleanLocation(value){try{const u=new URL(value);return u.origin+u.pathname;}catch{return '';}}
 function start(){
  granted=true;window[disable]=false;
  if(!loaded){
   window.dataLayer=window.dataLayer||[];
   window.gtag=function(){window.dataLayer.push(arguments);};
   window.gtag('consent','default',privacy(false));
   window.gtag('consent','update',privacy(true));
   window.gtag('js',new Date());
   window.gtag('config',ID,{send_page_view:false,allow_google_signals:false,allow_ad_personalization_signals:false,allow_ad_storage:false,page_location:cleanLocation(location.href),page_referrer:cleanLocation(document.referrer)});
   const tag=document.createElement('script');tag.async=true;tag.src='https://www.googletagmanager.com/gtag/js?id='+ID;
   loaded=true;document.head.append(tag);
  }else window.gtag('consent','update',privacy(true));
  if(!sentPage){sentPage=true;track('page_view',{page_title:document.title,page_location:cleanLocation(location.href),page_referrer:cleanLocation(document.referrer)});}
  lastSection='';scan();watchStudies();
 }
 function stop(){
  granted=false;window[disable]=true;
  if(observer){observer.disconnect();observer=null;}
  if(loaded)window.gtag('consent','update',privacy(false));
  for(const part of document.cookie.split(';')){
   const name=part.split('=')[0].trim();
   if(name==='_ga'||name==='_ga_'+ID.slice(2)){
    document.cookie=name+'=; Max-Age=0; path=/; SameSite=Lax; Secure';
    document.cookie=name+'=; Max-Age=0; path=/; domain='+location.hostname+'; SameSite=Lax; Secure';
   }
  }
 }
 function scan(){
  frame=0;if(!granted||document.hidden||document.querySelector('.viewer')?.open)return;
  const sections=[['opening','home'],['collections','singular'],['index','index']];
  let active='';
  for(const [id,name] of sections){
   const r=document.getElementById(id)?.getBoundingClientRect();
   if(r&&r.top<=innerHeight*.5&&r.bottom>innerHeight*.5){active=name;break;}
  }
  if(!active&&window.scrollY<20)active='home';
  if(active&&active!==lastSection){lastSection=active;track('section_view',{gallery_section:active});}
 }
 function requestScan(){if(granted&&!frame)frame=requestAnimationFrame(scan);}
 function watchStudies(){
  if(!granted||!('IntersectionObserver' in window))return;
  if(!observer)observer=new IntersectionObserver(entries=>{
   if(!granted||document.hidden||document.querySelector('.viewer')?.open)return;
   for(const e of entries){
    if(!e.isIntersecting||e.intersectionRatio<.5)continue;
    const a=e.target.closest('[data-study-code]');if(!a||seenStudies.has(a.dataset.studyCode))continue;
    seenStudies.add(a.dataset.studyCode);track('study_view',{photo_code:a.dataset.studyCode,photo_title:String(a.dataset.studyTitle||'').slice(0,100),gallery_section:'singular'});
   }
  },{threshold:.5});
  for(const el of document.querySelectorAll('[data-study-code] h3'))observer.observe(el);
 }
 function showPanel(){panel.hidden=false;open.hidden=true;open.setAttribute('aria-expanded','true');}
 function hidePanel(){panel.hidden=true;open.hidden=false;open.setAttribute('aria-expanded','false');}
 accept.addEventListener('click',()=>{remember('granted');hidePanel();start();open.focus();});
 decline.addEventListener('click',()=>{remember('denied');stop();hidePanel();open.focus();});
 open.addEventListener('click',()=>{showPanel();decline.focus();});
 window.addEventListener('scroll',requestScan,{passive:true});
 window.addEventListener('resize',requestScan,{passive:true});
 document.addEventListener('visibilitychange',requestScan);
 document.addEventListener('DOMContentLoaded',()=>{if(granted)watchStudies();requestScan();});
 const choice=readChoice();
 if(choice==='granted'){hidePanel();start();}else if(choice==='denied'){stop();hidePanel();}else{window[disable]=true;showPanel();}
})();
