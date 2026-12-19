const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const CLIENTS = ['Forbes Marshall','Dana Anand India','RSB Transmission','Jagdamba Auto Components','Western India Forgings','Menon Engineering Services','AAAPL','Experts Enterprises','Millennium Industry','FSE Solutions','E.G. Kantawalla','Cresco Cooltech','Sai Tech Engineering','Venus Industries'];
$('clients').innerHTML = CLIENTS.map(c => `<span>${esc(c)}</span>`).join('');

let pos = null;
$('locBtn').onclick = () => {
  $('locTxt').textContent = 'Finding your location...';
  navigator.geolocation.getCurrentPosition(p => {
    pos = { lat: p.coords.latitude, lng: p.coords.longitude };
    $('locTxt').textContent = 'Location captured ✓';
  }, () => { $('locTxt').textContent = 'Location blocked. Allow location access in your browser settings, then try again.'; },
  { enableHighAccuracy: true, timeout: 15000 });
};

const show = (el, cls, html) => { el.className = 'msg ' + cls; el.innerHTML = html; };

$('f').onsubmit = async e => {
  e.preventDefault();
  const body = Object.fromEntries(['company','contact_name','phone','machine_type','machine_details','problem','urgency','address'].map(k => [k, $(k).value]));
  if (pos) Object.assign(body, pos);
  $('sendBtn').disabled = true;
  try {
    const r = await fetch('/api/tickets', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body) });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error);
    show($('fmsg'), 'ok', `<b>Request sent. Your code is ${esc(d.code)}.</b><br>` +
      (d.assigned ? 'A nearby technician has been alerted.' : pos ? 'No technician is free right now. Our team has been notified and will call you.' : 'We could not get your location, so our team will assign a technician manually and call you.') +
      '<br>Save this code to track your request.');
    $('tcode').value = d.code; $('tphone').value = body.phone;
    $('f').reset(); pos = null; $('locTxt').textContent = 'Needed so we can send the nearest technician.';
  } catch (err) { show($('fmsg'), 'err', esc(err.message || 'Could not send. Check your connection and try again.')); }
  $('sendBtn').disabled = false;
};

const STAGES = [['open','Received'],['assigned','Technician alerted'],['accepted','Accepted'],['on_the_way','On the way'],['in_progress','Repair started'],['completed','Completed']];
$('tf').onsubmit = async e => {
  e.preventDefault();
  try {
    const r = await fetch(`/api/tickets/${encodeURIComponent($('tcode').value.trim())}?phone=${encodeURIComponent($('tphone').value.trim())}`);
    const d = await r.json();
    if (!r.ok) throw new Error(d.error);
    const idx = STAGES.findIndex(s => s[0] === d.status);
    show($('tmsg'), 'ok', `<b>${esc(STAGES[idx][1])}</b>
      <div class="steps">${STAGES.map((s,i)=>`<div class="${i<=idx?'on':''}"></div>`).join('')}</div>
      ${esc(d.machine_type)}: ${esc(d.problem)}<br>
      ${d.tech_name ? `Technician: <b>${esc(d.tech_name)}</b> · <a href="tel:${esc(d.tech_phone)}">${esc(d.tech_phone)}</a>` : 'Technician details appear once one accepts.'}`);
  } catch (err) { show($('tmsg'), 'err', esc(err.message)); }
};