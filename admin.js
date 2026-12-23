'use strict';
(()=>{
const $=id=>document.getElementById(id);
const archive=window.FDR_DATA?.archive||[];
const search=$('search'), grid=$('photos'), dialog=$('confirm'), token=$('token');
let page=0,selected=null,busy=false;
const pageSize=24;
const code=w=>'FDR '+String(w.code).padStart(3,'0');
const idValid=id=>/^[0-9]{5,30}$/.test(String(id));
const title=w=>String(w.studyTitle||w.title||'');
function render(){
 const q=search.value.trim().toLowerCase();
 const hits=archive.filter(w=>idValid(w.id)&&[code(w),String(w.code),title(w),String(w.id)].some(s=>s.toLowerCase().includes(q)));
 page=Math.min(page,Math.max(0,Math.ceil(hits.length/pageSize)-1));
 grid.replaceChildren();
 for(const w of hits.slice(page*pageSize,(page+1)*pageSize)){
  const b=document.createElement('button'),im=document.createElement('img'),label=document.createElement('span');
  b.type='button';im.src=w.thumb;im.alt=w.alt||code(w);im.loading='lazy';label.textContent=code(w)+' / '+title(w);
  b.append(im,label);b.onclick=()=>choose(w);grid.append(b);
 }
 $('count').textContent=hits.length+' fotografia(s) · página '+(page+1)+' de '+Math.max(1,Math.ceil(hits.length/pageSize));
 $('prev').disabled=page===0;$('next').disabled=(page+1)*pageSize>=hits.length;
}
function choose(w){
 if(busy||!idValid(w.id))return;
 selected=w;$('selected-image').src=w.thumb;$('selected-image').alt=w.alt||code(w);
 $('selected-label').textContent=code(w)+' / '+title(w);
 token.value='';$('status').textContent='';$('remove').disabled=false;dialog.showModal();
}
search.oninput=()=>{page=0;render()};$('prev').onclick=()=>{page--;render()};$('next').onclick=()=>{page++;render()};
$('cancel').onclick=()=>{if(!busy)dialog.close()};
dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault()});
dialog.addEventListener('close',()=>{token.value='';selected=null});
dialog.querySelector('form').addEventListener('submit',e=>e.preventDefault());
$('remove').onclick=async()=>{
 if(busy||!selected)return;
 const key=token.value.trim(),id=String(selected.id),label=code(selected);
 if(!/^github_pat_[A-Za-z0-9_]+$/.test(key)){$('status').textContent='Insira um token fine-grained válido.';return}
 token.value='';busy=true;$('remove').disabled=true;$('cancel').disabled=true;
 $('status').textContent='Enviando solicitação ao GitHub…';
 try{
  const response=await fetch('https://api.github.com/repos/feverdreamsretro/feverdreamsretro.github.io/actions/workflows/fdr-sync.yml/dispatches',{
   method:'POST',redirect:'error',credentials:'omit',cache:'no-store',
   headers:{Authorization:'Bearer '+key,Accept:'application/vnd.github+json','Content-Type':'application/json','X-GitHub-Api-Version':'2022-11-28'},
   body:JSON.stringify({ref:'main',inputs:{import_photos:'false',source:'drive',withdraw_id:id}})
  });
  if(!response.ok)throw Error('GitHub respondeu '+response.status+'. Verifique acesso, validade do token e permissão Actions.');
  $('status').textContent='Solicitação aceita. A retirada depende da conclusão do workflow.';
  $('result').textContent=label+': retirada solicitada. Confira o GitHub e recarregue a página após a publicação. Se a execução for cancelada ou falhar, tente novamente.';
 }catch(e){$('status').textContent='Não foi possível confirmar a solicitação. '+e.message;$('remove').disabled=false}
 finally{busy=false;$('cancel').disabled=false}
};
render();
const chosen=decodeURIComponent(location.hash.slice(1));
if(idValid(chosen)){const w=archive.find(x=>String(x.id)===chosen);if(w)choose(w)}
})();
