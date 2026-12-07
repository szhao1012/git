const colors = ['#124e43', '#e16b47', '#588c84', '#96714d', '#6276a4', '#9a5d7d'];
const letters = ['a', 'b', 'c', 'd', 'e', 'f'];
const defaults = [300, 200, 0, 0, 0, 0];
const form = document.querySelector('#optimizerForm');
const specCount = document.querySelector('#specCount');
const specList = document.querySelector('#specList');
const resultBody = document.querySelector('#resultBody');
const preview = document.querySelector('#coilPreview');
const errorEl = document.querySelector('#formError');

function renderInputs() {
  const count = Number(specCount.value);
  const oldValues = [...specList.querySelectorAll('input')].map((el) => el.value);
  specList.innerHTML = letters.map((letter, i) => {
    const active = i < count;
    const value = active ? (oldValues[i] || defaults[i] || '') : 0;
    return `<label class="spec-row" style="--spec-color:${colors[i]}">
      <span class="spec-id">${letter}</span>
      <input aria-label="规格 ${letter} 的宽度" data-index="${i}" type="number" min="0.01" step="0.01" value="${value}" ${active ? 'required' : 'disabled'} />
      <small>mm</small>
    </label>`;
  }).join('');
}

const fmt = (n) => Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/0+$/,'').replace(/\.$/,'');

function renderResults(results, coil, widths, coilWeight) {
  const totalW = Number.isFinite(coilWeight) && coilWeight > 0 ? coilWeight : null;
  const kg = (v) => `${v.toFixed(2)} kg`;
  const partW = (width, count) => totalW * (width * count) / coil;
  document.querySelector('#resultCount').textContent = results.length;
  resultBody.innerHTML = results.map((r, index) => {
    const waste = Math.max(0, coil - r.total);
    const rate = r.total / coil * 100;
    const combo = r.counts.map((n,i) => n ? `<span class="chip" style="--chip:${colors[i]}">${letters[i]} × ${n}</span>` : '').join('');
    const plan = r.counts.map((n,i) => n ? `${fmt(widths[i])}*${n}` : '').filter(Boolean).join('+');
    const detail = totalW === null ? '' : `<ul class="weight-list">${r.counts.map((n,i) => n
      ? `<li style="--c:${colors[i]}"><i></i><span>${fmt(widths[i])} × ${n}</span><b>${kg(partW(widths[i], n))}</b></li>`
      : '').join('')}</ul>`;
    const wasteKg = totalW === null ? '' : `<small class="scrap-weight">${kg(totalW * waste / coil)}</small>`;
    return `<tr><td class="rank ${index < 3 ? 'top' : ''}">${String(index+1).padStart(2,'0')}</td><td><div class="combo">${combo}</div></td><td class="cut-plan"><span class="plan-text">${plan}</span>${detail}</td><td class="number">${fmt(r.total)} mm</td><td class="number waste">${fmt(waste)} mm${wasteKg}</td><td><div class="rate"><div class="rate-bar"><i style="width:${rate}%"></i></div><span>${rate.toFixed(2)}%</span></div></td></tr>`;
  }).join('');
  const best = results[0];
  preview.innerHTML = best ? best.counts.map((count,i) => Array.from({length:count}, () => `<div class="strip" style="width:${widths[i]/coil*100}%;background:${colors[i]}">${letters[i]}</div>`).join('')).join('') + (coil-best.total > 1e-7 ? `<div class="scrap" style="width:${(coil-best.total)/coil*100}%">边料</div>` : '') : '';
}

async function calculate(event) {
  event?.preventDefault();
  errorEl.textContent = '';
  const coil = Number(document.querySelector('#coilWidth').value);
  const weightInput = document.querySelector('#coilWeight');
  const coilWeight = Number(weightInput?.value);
  const count = Number(specCount.value);
  const widths = [...specList.querySelectorAll('input')].slice(0,count).map(el => Number(el.value));
  if (!Number.isFinite(coil) || coil <= 0) return errorEl.textContent = '请输入大于 0 的原卷宽度。';
  if (widths.some(w => !Number.isFinite(w) || w <= 0)) return errorEl.textContent = '请完整填写所有启用规格的宽度。';
  if (widths.some(w => w > coil)) return errorEl.textContent = '成品规格宽度不能大于原卷宽度。';
  if (weightInput && weightInput.value !== '' && (!Number.isFinite(coilWeight) || coilWeight < 0)) return errorEl.textContent = '卷重请填写不小于 0 的数值，留空则不计算重量。';
  const button = form.querySelector('.calculate-btn');
  button.disabled = true;
  button.querySelector('span').textContent = '正在优化计算…';
  try {
    const response = await fetch('/api/optimize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ coil_width: coil, widths })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || '服务器计算失败。');
    if (!data.results.length) throw new Error('当前参数没有可行的排刀方案。');
    renderResults(data.results, coil, widths, coilWeight);
  } catch (error) {
    errorEl.textContent = error.message === 'Failed to fetch'
      ? '无法连接 Python 后台，请先运行 server.py。'
      : error.message;
  } finally {
    button.disabled = false;
    button.querySelector('span').textContent = '开始优化计算';
  }
}

specCount.addEventListener('change', () => { renderInputs(); calculate(); });
form.addEventListener('submit', calculate);
document.querySelector('#coilWeight')?.addEventListener('change', calculate);
renderInputs();
calculate();
