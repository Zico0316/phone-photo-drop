const form = document.querySelector('#upload-form'), input = document.querySelector('#photos');
const summary = document.querySelector('#summary'), results = document.querySelector('#results');
let entries = [], busy = false, expired = false;
function upload(entry) {
  return new Promise(resolve => {
    const xhr = new XMLHttpRequest(); xhr.open('POST', form.dataset.url); xhr.timeout = 180000;
    entry.retry.hidden = true; entry.progress.hidden = false; entry.progress.value = 0;
    entry.text.textContent = `${entry.file.name}：傳送中 0%`;
    xhr.upload.onprogress = event => {
      if (event.lengthComputable) {
        const percent = Math.round(event.loaded / event.total * 100); entry.progress.value = percent;
        entry.text.textContent = `${entry.file.name}：${percent === 100 ? '電腦儲存中…' : `傳送中 ${percent}%`}`;
      }
    };
    function fail(message, retryable = true) {
      entry.ok = false; entry.row.className = 'error'; entry.text.textContent = `${entry.file.name}：失敗，${message}`;
      entry.retry.hidden = !retryable || expired; entry.progress.hidden = true; resolve();
    }
    xhr.onload = () => {
      let data; try { data = JSON.parse(xhr.responseText); } catch { fail(`伺服器回應異常 (${xhr.status})`); return; }
      if ([403,410].includes(xhr.status)) expired = true;
      if (xhr.status < 200 || xhr.status >= 300 || !data.ok) { fail(data.error || '上傳失敗', xhr.status >= 500); return; }
      entry.ok = true; entry.row.className = 'success'; entry.progress.value = 100;
      entry.text.textContent = `${entry.file.name}：成功 → ${data.filename}${data.warning ? `（${data.warning}）` : ''}`; resolve();
    };
    xhr.onerror = () => fail('連線中斷，請確認 Wi-Fi 後重試。');
    xhr.ontimeout = () => fail('等待逾時，請確認電腦後重試。');
    const data = new FormData(); data.append('photo', entry.file); xhr.send(data);
  });
}
async function run(list) {
  if (busy || (expired && !form.dataset.sessionUrl)) return; busy = true;
  let runError = '';
  input.disabled = true; form.querySelector('button').disabled = true;
  document.querySelectorAll('.retry').forEach(b => b.disabled = true);
  try {
    if (form.dataset.sessionUrl) {
      const response = await fetch(form.dataset.sessionUrl, {method:'POST'});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || '電腦尚未準備好接收。');
      form.dataset.url = data.url;
      expired = false;
    }
    for (const entry of list) {
      if (expired) { entry.text.textContent = `${entry.file.name}：未傳送，連結已失效`; continue; }
      if (entry.file.size > Number(form.dataset.maxBytes)) { entry.text.textContent = `${entry.file.name}：超過單張大小上限`; entry.row.className = 'error'; continue; }
      summary.textContent = '上傳中，請保持頁面開啟。'; await upload(entry);
    }
  } catch (error) {
    runError = error.message || '無法連線，請確認電腦接收程式及 Wi-Fi。';
  } finally {
    busy = false; input.disabled = false; form.querySelector('button').disabled = expired && !form.dataset.sessionUrl;
    document.querySelectorAll('.retry').forEach(b => b.disabled = expired);
    summary.textContent = runError || `成功 ${entries.filter(e=>e.ok).length} / ${entries.length} 張。${expired ? (form.dataset.sessionUrl ? '請再按開始上傳重新連線。' : '連結已失效，請重新掃描電腦的新 QR Code。') : ''}`;
  }
}
input.addEventListener('change', () => {
  results.replaceChildren(); entries = Array.from(input.files).map(file => {
    const row = document.createElement('li'), text = document.createElement('p');
    const progress = document.createElement('progress'), retry = document.createElement('button');
    text.textContent = `${file.name}：等待上傳`; progress.max = 100; progress.hidden = true;
    progress.setAttribute('aria-label', `${file.name} 上傳進度`);
    retry.type = 'button'; retry.textContent = '重試這張'; retry.className = 'retry'; retry.hidden = true;
    row.append(text, progress, retry); results.append(row);
    const entry = {file,row,text,progress,retry,ok:false}; retry.addEventListener('click',()=>run([entry])); return entry;
  }); summary.textContent = `已選擇 ${entries.length} 張照片。`;
});
form.addEventListener('submit', event => {event.preventDefault(); run(entries.filter(e=>!e.ok));});
