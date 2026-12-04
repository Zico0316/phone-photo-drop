const root=document.querySelector('#desktop'), statusText=document.querySelector('#receiver-status');
const gallery=document.querySelector('#photos'), viewer=document.querySelector('#viewer');
let signature='',lastUrl='';
function showPhoto(item){
  document.querySelector('#viewer-name').textContent=item.filename;
  const image=document.querySelector('#large-photo'); image.alt=item.filename; image.src=`/photo/${item.id}`;
  const link=document.querySelector('#download-photo');link.href=`/photo/${item.id}?download=1`;link.download=item.filename;viewer.showModal();
}
document.querySelector('#close-viewer').addEventListener('click',()=>viewer.close());
async function refresh(){
  try{
    const response=await fetch('/api/status');if(!response.ok)throw new Error();const data=await response.json();
    statusText.textContent=data.active?'接收中 · 手機可掃碼上傳':'已停止或到期 · 可按「產生新 QR Code」繼續';
    document.querySelector('#connection').hidden=!data.active;document.querySelector('#expires').textContent=data.expires;
    if(lastUrl!==data.url){lastUrl=data.url;const link=document.querySelector('#upload-url');link.href=data.url;link.textContent=data.url;document.querySelector('#qr').src=`/qr.svg?v=${Date.now()}`;}
    const next=JSON.stringify(data.items);if(next!==signature){signature=next;gallery.replaceChildren();
      for(const item of data.items.slice().reverse()){
        const card=document.createElement('article'),button=document.createElement('button');button.className='thumbnail';
        const image=document.createElement('img');image.src=`/photo/${item.id}`;image.alt=item.filename;image.loading='lazy';
        image.onerror=()=>{image.hidden=true;button.textContent=item.heic?'HEIC · 點此查看／下載':'無法預覽 · 點此下載';};
        button.append(image);button.addEventListener('click',()=>showPhoto(item));
        const name=document.createElement('p');name.textContent=item.filename;card.append(button,name);gallery.append(card);
      }if(!data.items.length)gallery.textContent='尚未接收照片。';
    }
  }catch{statusText.textContent='無法連線到接收器，請確認啟動視窗仍在執行。';document.querySelector('#connection').hidden=true;}
}
document.querySelectorAll('[data-action]').forEach(button=>button.addEventListener('click',async()=>{
  const buttons=document.querySelectorAll('[data-action]');buttons.forEach(b=>b.disabled=true);
  const message=document.querySelector('#control-result');
  try{const response=await fetch(`/api/control/${button.dataset.action}`,{method:'POST',headers:{'X-Control-Key':root.dataset.controlKey}});const data=await response.json();if(!response.ok)throw new Error(data.error||'操作失敗，請重新整理頁面。');
    message.textContent=button.dataset.action==='renew'?'新連結已產生，請重新掃碼。':button.dataset.action==='stop'?'已停止接收。':'已請 Windows 開啟資料夾。';await refresh();
  }catch(error){message.textContent=error.message;}finally{buttons.forEach(b=>b.disabled=false);}
}));
async function poll(){await refresh();setTimeout(poll,2000);}poll();
