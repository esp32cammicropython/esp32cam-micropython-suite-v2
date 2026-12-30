"""
The web pages. They are self-contained (no internet needed) because the
camera may be its own access point.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""

_CSS = """
:root{color-scheme:light dark;--bg:#e9edec;--card:#fff;--ink:#15201f;--dim:#586866;--line:#c5cecc;--go:#0b6b60;--on:#fff;--bad:#b3261e}
@media(prefers-color-scheme:dark){:root{--bg:#101615;--card:#1a2322;--ink:#e7eeec;--dim:#9badaa;--line:#32403e;--go:#5cc9b8;--on:#06201c;--bad:#ff8a80}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.45 system-ui,sans-serif}
main{max-width:720px;margin:0 auto;padding:14px}nav{display:flex;gap:18px;max-width:720px;margin:0 auto;padding:14px}
nav a{color:var(--ink);text-decoration:none;font-weight:600}nav a[aria-current]{color:var(--go);border-bottom:3px solid}
h1{font-size:1.4rem;margin:8px 0 12px}fieldset{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:0 0 14px;padding:6px 14px 14px}
legend{font-weight:700;padding:0 6px}label{display:block;margin-top:10px}
pre{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px;font-size:.75rem;white-space:pre-wrap;word-break:break-word}
input,select{width:100%;padding:10px;border:1px solid var(--line);border-radius:7px;background:var(--bg);color:var(--ink);font-size:16px}
input[type=checkbox]{width:auto;margin-right:8px;transform:scale(1.3)}
button{padding:11px 18px;border:0;border-radius:7px;background:var(--go);color:var(--on);font:600 16px system-ui;cursor:pointer}
button.plain{background:transparent;color:var(--ink);border:1px solid var(--line)}button.danger{background:transparent;color:var(--bad);border:1px solid var(--bad)}
button:disabled{opacity:.5}:focus-visible{outline:3px solid var(--go);outline-offset:2px}
.row{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0;align-items:center}
.view{display:block;width:100%;min-height:200px;background:#000;border-radius:10px}
.bar{display:flex;justify-content:center;gap:22px;margin:14px 0;align-items:center}
#snap{width:68px;height:68px;border-radius:50%;background:#fff;border:5px solid var(--go);padding:0}
#snap:active{background:#bbb}.dim{color:var(--dim);font-size:.9rem}#msg{min-height:1.5em;font-weight:600}.err{color:var(--bad)}
.shot{display:grid;justify-items:center;gap:4px;font-size:.8rem}
.stage{position:relative}.zones{position:absolute;inset:0;display:grid;grid-template:repeat(6,1fr)/repeat(8,1fr)}
.zones button{background:transparent;border:1px solid #fff5;border-radius:0;padding:0}.zones button[aria-pressed=true]{background:#000b}
meter{width:100%;height:22px}ul{padding-left:18px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
figure{margin:0;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px;font-size:.8rem;word-break:break-all}
figure img,.clip{width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:5px}.clip{display:grid;place-items:center;background:#000;color:#fff;text-decoration:none;font-size:1rem}
figure a{color:var(--go)}figure button{padding:3px 8px;font-size:.8rem}
"""

_JS = """
const $=id=>document.getElementById(id);
function say(t,bad){const m=$('msg');m.textContent=t;m.className=bad?'err':''}
async function api(url,data){
 const o={};
 if(data!==undefined){const c=document.cookie.split('; ').find(x=>x.startsWith('esp32cam_csrf='));
  o.method='POST';o.body=JSON.stringify(data);o.headers={'Content-Type':'application/json','X-CSRF-Token':c?c.slice(14):''}}
 const r=await fetch(url,o);const d=await r.json().catch(()=>({}));
 if(!r.ok||d.status==='error')throw new Error(d.message||'Request failed');
 return d}
async function run(fn){try{await fn()}catch(e){say(e.message,true)}}
"""

MODES = (("web", "Web camera (live view, photos, video)"),
         ("motion", "Web camera with motion alerts"), ("doorbell", "Doorbell"),
         ("timelapse", "Timelapse"), ("tank_monitor", "Tank monitor"))


def escape(text):
    for old, new in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"),
                     ('"', "&quot;"), ("'", "&#39;")):
        text = text.replace(old, new)
    return text


def _page(title, body, script="", tab=None):
    nav = ""
    if tab:
        nav = "<nav>" + "".join(
            '<a href="%s"%s>%s</a>' % (url, ' aria-current="page"' if name == tab else "", name)
            for name, url in (("Camera", "/"), ("Motion", "/motion"),
                              ("Gallery", "/gallery"), ("Settings", "/settings"))) + "</nav>"
    return "".join((
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>", title, "</title><style>", _CSS, "</style></head><body>", nav,
        "<main>", body, "</main><script>", _JS, script, "</script></body></html>"))


def setup():
    options = "".join('<option value="%s">%s</option>' % m for m in MODES)
    body = ("""<h1>Set up your camera</h1><form id="f">
<fieldset><legend>Protect it</legend>
<label>New password (12 characters or more)<input id="p" type="password" minlength="12" maxlength="128" required autocomplete="new-password"></label>
<label>Type it again<input id="p2" type="password" required autocomplete="new-password"></label></fieldset>
<fieldset><legend>Wi-Fi</legend>
<label>Network name (leave empty to use the camera on its own)<input id="ssid" list="nets" maxlength="32" autocapitalize="none"></label><datalist id="nets"></datalist>
<label>Network password<input id="wp" type="password" autocomplete="off"></label></fieldset>
<fieldset><legend>What should it do?</legend><select id="mode" aria-label="Mode">""" + options + """</select></fieldset>
<button id="go">Save and start</button><p id="msg" role="status"></p></form>""")
    script = """
run(async()=>{const d=await api('/api/scan');for(const n of d.networks){const o=document.createElement('option');o.value=n;$('nets').append(o)}});
$('f').onsubmit=e=>{e.preventDefault();run(async()=>{
 if($('p').value!==$('p2').value)throw new Error('The passwords do not match');
 $('go').disabled=true;say('Saving...');
 try{const d=await api('/api/setup',{password:$('p').value,ssid:$('ssid').value,wifi_password:$('wp').value,mode:$('mode').value});
  if(!d.restart){location.replace('/');return}
  say($('mode').value==='web'?'Restarting. Join your own Wi-Fi, then open http://'+d.hostname+'.local':'Restarting into the mode you chose. See the guide for how to get back to settings.')
 }catch(x){$('go').disabled=false;throw x}})};
"""
    return _page("Set up camera", body, script)


def login(damaged=False):
    if damaged:
        return _page("Camera", "<h1>Settings file is damaged</h1><p>For safety the "
                     "camera will not accept a new password over the network. "
                     "Connect it by USB, then fix or delete config.json.</p>")
    body = """<h1>Sign in</h1><form id="f"><label>Password<input id="p" type="password" required autocomplete="current-password"></label>
<div class="row"><button>Sign in</button></div><p id="msg" role="status"></p></form>"""
    script = """$('f').onsubmit=e=>{e.preventDefault();say('Checking...');run(async()=>{await api('/api/auth/login',{password:$('p').value});location.replace('/')})};"""
    return _page("Sign in", body, script)


def home(notice=""):
    body = ('<p class="err">%s</p>' % escape(notice) if notice else "") + """
<img class="view" id="v" src="/mjpeg" alt="Live view">
<div class="bar"><button class="plain" id="rec">Record</button><span class="shot"><button id="snap" aria-label="Take photo" title="Take photo"></button>Photo</span><button class="plain" id="led">Light</button></div>
<p id="msg" role="status"></p><p class="dim" id="info"></p><ul class="dim" id="events"></ul>"""
    script = """
let rec=false;
async function status(){const d=await api('/api/status');rec=d.recording.is_recording;
 $('rec').textContent=rec?'Stop recording':'Record';$('rec').className=rec?'danger':'plain';
 const t=[];if(d.wifi)t.push('Wi-Fi '+(d.wifi.rssi_str&&d.wifi.rssi_str!=='N/A'?d.wifi.rssi_str:d.wifi.mode));
 if(d.sd)t.push(d.sd.mounted?'SD '+d.sd.free_str+' free':'No SD card');
 if(d.uptime_str)t.push('Up '+d.uptime_str);
 if(d.battery&&d.battery.enabled)t.push('Battery '+d.battery.percentage+'%');
 if(d.armed)t.push('Motion alerts on');if(d.queued)t.push(d.queued+' alerts waiting to send');
 $('events').replaceChildren(...(d.events||[]).map(e=>{const l=document.createElement('li');l.textContent=e.time+', '+e.event;return l}));
 $('info').textContent=t.join(', ')}
$('snap').onclick=()=>run(async()=>{say('Saving...');const d=await api('/api/snap',{});say('Saved '+d.file)});
$('led').onclick=()=>run(async()=>{await api('/api/led',{action:'toggle'})});
$('rec').onclick=()=>run(async()=>{const d=await api(rec?'/api/video/stop':'/api/video/start',{});say((rec?'Saved ':'Recording ')+d.file);await status()});
$('v').onerror=()=>say('No live view. The camera is unavailable or too many tabs are watching.',true);
document.onvisibilitychange=()=>{$('v').src=document.hidden?'data:,':'/mjpeg?'+Date.now()};
run(status);setInterval(()=>{if(!document.hidden)status().catch(()=>{})},5000);
"""
    return _page("Camera", body, script, "Camera")


def gallery(names, page, more):
    items = []
    for name in names:
        safe = escape(name)
        if name.endswith(".mjpeg"):
            view = '<a class="clip" href="/view/%s">&#9654; Play video</a>' % safe
        else:
            view = ('<a href="/gallery/%s" target="_blank"><img src="/gallery/%s" loading="lazy" alt="%s"></a>'
                    % (safe, safe, safe))
        items.append('<figure>%s<div>%s</div><a href="/gallery/%s" download>Download</a> '
                     '<button class="danger" data-name="%s">Delete</button></figure>'
                     % (view, safe, safe, safe))
    pager = ""
    if page:
        pager += '<a href="/gallery?page=%d">Newer</a> ' % (page - 1)
    if more:
        pager += '<a href="/gallery?page=%d">Older</a>' % (page + 1)
    body = ("<h1>Gallery</h1><p id='msg' role='status'></p>"
            + ('<div class="grid">%s</div>' % "".join(items) if items
               else "<p>Nothing saved yet. Take a photo on the Camera tab.</p>")
            + '<div class="row">%s</div>' % pager
            + ('<button class="danger" id="all">Delete everything</button>' if items else ""))
    script = """
document.querySelectorAll('[data-name]').forEach(b=>b.onclick=()=>{if(confirm('Delete '+b.dataset.name+'?'))run(async()=>{await api('/api/delete',{name:b.dataset.name});location.reload()})});
if($('all'))$('all').onclick=()=>{if(confirm('Delete every photo and video on the card?'))run(async()=>{await api('/api/delete',{all:true});location.reload()})};
"""
    return _page("Gallery", body, script, "Gallery")


def view(name):
    safe = escape(name)
    if name.endswith(".mjpeg"):
        source = "/play/" + safe
        buttons = ('<button id="save">Save this frame</button>'
                   '<button class="plain" id="again">Play again</button>')
    else:
        source, buttons = "/gallery/" + safe, ""
    body = ('<h1>%s</h1><img class="view" id="v" src="%s" alt="Recording">'
            '<div class="row">%s<a href="/gallery">Back to gallery</a></div>'
            '<p id="msg" role="status"></p>' % (safe, source, buttons))
    script = """
if($('save')){const src=$('v').getAttribute('src');
$('again').onclick=()=>{$('v').src=src+'?'+Date.now()};
$('save').onclick=()=>run(async()=>{const i=$('v');if(!i.naturalWidth)throw new Error('No picture yet');
 const c=document.createElement('canvas');c.width=i.naturalWidth;c.height=i.naturalHeight;c.getContext('2d').drawImage(i,0,0);
 const a=document.createElement('a');a.href=c.toDataURL('image/jpeg',0.92);a.download='frame-'+Date.now()+'.jpg';a.click();say('Frame saved to this device')})}
"""
    return _page("Recording", body, script, "Gallery")


def motion():
    body = """<h1>Motion</h1><div class="stage"><img class="view" id="v" src="/mjpeg" alt="Live view"><div class="zones" id="zones"></div></div>
<p class="dim">Tap squares to ignore them, such as a road or a tree.</p>
<label>Movement now: <b id="now">0</b>%<meter id="bar" min="0" max="40" value="0"></meter></label>
<label>Alert above <b id="tv"></b>% of the picture<input id="th" type="range" min="0.5" max="40" step="0.5"></label>
<label><input id="on" type="checkbox">Send motion alerts</label>
<label>Only between these hours (for example 22-7, empty for always)<input id="hours" pattern="[0-9]{1,2}-[0-9]{1,2}"></label>
<label>Also record video for this many seconds (0 for none)<input id="clip" type="number" min="0" max="60"></label>
<div class="row"><button id="save">Save</button></div><p id="msg" role="status"></p><p class="dim" id="note"></p>"""
    script = """
const cells=[];for(let i=0;i<48;i++){const b=document.createElement('button');b.setAttribute('aria-label','Zone '+(i+1));b.setAttribute('aria-pressed','false');
 b.onclick=()=>b.setAttribute('aria-pressed',b.getAttribute('aria-pressed')==='true'?'false':'true');$('zones').append(b);cells.push(b)}
run(async()=>{const c=(await api('/api/config')).motion;$('th').value=c.threshold;$('tv').textContent=c.threshold;$('on').checked=c.enabled;$('hours').value=c.hours;$('clip').value=c.clip_seconds;
 cells.forEach((b,i)=>b.setAttribute('aria-pressed',c.ignore[i]==='1'?'true':'false'))});
$('th').oninput=()=>$('tv').textContent=$('th').value;
$('save').onclick=()=>run(async()=>{await api('/api/settings',{changes:{'motion.threshold':Number($('th').value),'motion.enabled':$('on').checked,'motion.hours':$('hours').value.trim(),'motion.clip_seconds':Number($('clip').value),
 'motion.ignore':cells.map(b=>b.getAttribute('aria-pressed')==='true'?'1':'0').join('')}});say('Saved')});
async function poll(){if(!document.hidden){try{const d=await api('/api/motion/score');$('now').textContent=d.score;$('bar').value=d.score;
 $('note').textContent=d.precise?'':'This firmware has no JPEG decoder, so movement is estimated from file size and zones are not used.'}catch(e){}}setTimeout(poll,700)}
poll();
"""
    return _page("Motion", body, script, "Motion")


def diagnostics():
    body = """<h1>Diagnostics</h1><p>Paste this into a bug report. Network names, addresses and keys from your settings are hidden, but read it first.</p>
<div class="row"><button id="copy">Copy report</button><button class="plain" id="down">Download</button><button class="plain" id="fresh">Refresh</button><button class="plain" id="clear">Clear crash log</button></div>
<p id="msg" role="status"></p><pre id="r">Loading...</pre>"""
    script = """
async function load(){const r=await fetch('/api/report');if(!r.ok)throw new Error('Sign in again');$('r').textContent=await r.text()}
$('fresh').onclick=()=>run(load);
$('copy').onclick=()=>run(async()=>{const s=getSelection(),g=document.createRange();g.selectNodeContents($('r'));s.removeAllRanges();s.addRange(g);
 if(!document.execCommand('copy'))throw new Error('Select the text and copy it');say('Copied')});
$('down').onclick=()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([$('r').textContent],{type:'text/plain'}));a.download='esp32cam-report.txt';a.click()};
$('clear').onclick=()=>run(async()=>{await api('/api/crash/clear',{});await load();say('Cleared')});
run(load);
"""
    return _page("Diagnostics", body, script, "Settings")


def settings():
    body = """<h1>Settings</h1><form id="f"><div id="fields"></div>
<div class="row"><button>Save and restart</button></div></form><p id="msg" role="status"></p>
<fieldset><legend>Change password</legend><label>Current<input id="cur" type="password" autocomplete="current-password"></label>
<label>New (12 characters or more)<input id="new" type="password" autocomplete="new-password"></label><div class="row"><button class="plain" id="pw">Change password</button></div></fieldset>
<fieldset><legend>Back up and restore</legend><label><input id="sec" type="checkbox">Include Wi-Fi and service passwords (the file is not encrypted)</label>
<label>Your password, if including them<input id="bpw" type="password" autocomplete="current-password"></label>
<div class="row"><button class="plain" id="backup">Download settings</button></div>
<label>Restore from a file<input id="rfile" type="file" accept=".json"></label><div class="row"><button class="plain" id="restore">Restore and restart</button></div></fieldset>
<p><a href="/diagnostics">Diagnostics and problem report</a></p>
<fieldset><legend>Update the software</legend><label>Release zip file<input id="zip" type="file" accept=".zip"></label>
<label>Your password<input id="upw" type="password" autocomplete="current-password"></label><div class="row"><button class="plain" id="up">Install update</button></div>
<p class="dim">The camera restarts. If the new version does not start, the old one comes back.</p></fieldset>
<div class="row"><button class="plain" id="ring">Test the doorbell</button><button class="plain" id="test">Send a test alert</button><button class="plain" id="reboot">Restart</button><button class="plain" id="out">Sign out</button></div>"""
    modes = ",".join("['%s','%s']" % m for m in MODES)
    script = """
async function send(url,data){const c=document.cookie.split('; ').find(x=>x.startsWith('esp32cam_csrf='));
 const r=await fetch(url,{method:'POST',body:data,headers:{'Content-Type':'application/octet-stream','X-CSRF-Token':c?c.slice(14):''}});
 if(!r.ok)throw new Error((await r.json().catch(()=>({}))).message||'Upload failed')}
async function unzip(file){const buf=await file.arrayBuffer(),v=new DataView(buf),out=[];let e=buf.byteLength-22;
 while(e>=0&&v.getUint32(e,true)!==0x06054b50)e--;if(e<0)throw new Error('Not a zip file');
 let p=v.getUint32(e+16,true);
 for(let n=v.getUint16(e+10,true);n>0;n--){const method=v.getUint16(p+10,true),size=v.getUint32(p+20,true),nl=v.getUint16(p+28,true),off=v.getUint32(p+42,true);
  const name=new TextDecoder().decode(new Uint8Array(buf,p+46,nl));p+=46+nl+v.getUint16(p+30,true)+v.getUint16(p+32,true);
  const m=name.match(/^(?:[^/]+\\/)?((?:apps|lib\\/esp32cam)\\/.*\\.py)$/);if(!m)continue;
  const start=off+30+v.getUint16(off+26,true)+v.getUint16(off+28,true);let data=new Blob([new Uint8Array(buf,start,size)]);
  if(method===8)data=await new Response(data.stream().pipeThrough(new DecompressionStream('deflate-raw'))).blob();
  else if(method!==0)throw new Error('Unsupported zip compression');
  out.push([m[1],data])}
 return out}
const groups=[
['What it does',[['app.mode','Mode',[""" + modes + """]]]],
['Wi-Fi',[['wifi.mode','Connection',[['sta','Join my network'],['ap','Be its own access point'],['mixed','Both']]],['wifi.sta.ssid','Network name','list'],['wifi.sta.password','Network password (empty keeps it)','password'],['wifi.sta.hostname','Name on the network'],['wifi.ap.password','Access point password (8+ characters)','password']]],
['Picture',[['camera.frame_size','Size',['QVGA','VGA','SVGA','XGA','HD','SXGA','UXGA']],['camera.quality','Quality, 0 to 100','number'],['camera.hmirror','Mirror','checkbox'],['camera.vflip','Upside down','checkbox'],['led.flash_on_capture','Use the light when taking a photo','checkbox']]],
['Doorbell',[['doorbell.power','Power',[['usb','USB: always on, live view works'],['battery','Battery: sleeps between rings']]],['doorbell.wake_gpio','Button pin (empty: 13 on USB)','pin'],['doorbell.burst','Photos per ring','number'],['doorbell.light','Light',[['auto','When dark'],['off','Never'],['on','Always']]],['doorbell.cooldown_seconds','Ignore repeat presses for (seconds)','number'],['doorbell.quiet_hours','Quiet hours, such as 22-7']]],
['Phone alerts with ntfy',[['ntfy.enabled','Use ntfy','checkbox'],['ntfy.topic','Topic (long and hard to guess)'],['ntfy.url','Server'],['ntfy.token','Access token, if any (empty keeps it)','password']]],
['Phone alerts with Telegram',[['telegram.enabled','Use Telegram','checkbox'],['telegram.token','Bot token (empty keeps it)','password'],['telegram.chat_id','Chat ID']]],
['Alerts by webhook',[['webhook.enabled','Send to a webhook','checkbox'],['webhook.url','Address (http or https)']]],
['Alerts by MQTT and Home Assistant',[['mqtt.enabled','Use MQTT','checkbox'],['mqtt.broker','Broker'],['mqtt.port','Port','number'],['mqtt.user','User'],['mqtt.password','Password (empty keeps it)','password'],['mqtt.tls','Use TLS','checkbox'],['mqtt.topic_prefix','Topic prefix']]],
['Motion (more on the Motion page)',[['motion.cooldown_seconds','Seconds between alerts','number']]],
['Timelapse and tank',[['timelapse.interval_seconds','Timelapse: seconds between photos','number'],['tank_monitor.sleep_seconds','Tank: seconds between checks','number']]],
['Reliability and storage',[['app.watchdog','Restart if the camera hangs','checkbox'],['httpd.allow_update','Allow updates from the browser','checkbox'],['sd.auto_delete','Delete the oldest files when the card is nearly full','checkbox'],['ntp.timezone_offset','Hours from UTC','number']]]];
const inputs={},old={};
function val(i){return i.type==='checkbox'?i.checked:i.dataset.pin?(i.value===''?null:Number(i.value)):i.type==='number'?Number(i.value):i.value}
run(async()=>{const c=await api('/api/config');
 for(const[title,list]of groups){const set=document.createElement('fieldset');set.innerHTML='<legend></legend>';set.firstChild.textContent=title;
  for(const[key,text,kind]of list){const cur=key.split('.').reduce((o,k)=>o[k],c);let i;
   if(Array.isArray(kind)){i=document.createElement('select');const all=kind.map(o=>Array.isArray(o)?o:[o,o]);
    if(!all.some(o=>o[0]===cur))all.push([cur,cur]);for(const[v,t]of all)i.add(new Option(t,v));i.value=cur}
   else{i=document.createElement('input');if(kind==='pin')i.dataset.pin=1;i.type=kind==='list'?'text':kind==='pin'?'number':kind||'text';
    if(kind==='checkbox')i.checked=cur;else{i.value=cur===null?'':cur;if(kind==='number')i.step='any'}
    if(kind==='list')i.setAttribute('list','nets')}
   const l=document.createElement('label');if(kind==='checkbox')l.append(i,text);else l.append(text,i);set.append(l);inputs[key]=i;old[key]=val(i)}
  $('fields').append(set)}
 const dl=document.createElement('datalist');dl.id='nets';$('fields').append(dl);
 const s=await api('/api/scan');for(const n of s.networks)dl.append(new Option(n,n))});
$('f').onsubmit=e=>{e.preventDefault();run(async()=>{const changes={};
 for(const k in inputs){const v=val(inputs[k]);if(v!==old[k])changes[k]=v}
 await api('/api/settings',{changes,restart:true});say('Saved. Restarting; reload this page in about 20 seconds.')})};
$('pw').onclick=()=>run(async()=>{await api('/api/password',{current:$('cur').value,new:$('new').value});say('Password changed')});
$('backup').onclick=()=>run(async()=>{const d=await api('/api/backup',{secrets:$('sec').checked,password:$('bpw').value});
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(d.settings,null,1)],{type:'application/json'}));a.download='esp32cam-settings.json';a.click();say('Saved to this device')});
$('restore').onclick=()=>run(async()=>{const f=$('rfile').files[0];if(!f)throw new Error('Choose a backup file first');
 const d=await api('/api/restore',{settings:JSON.parse(await f.text())});say('Restored. Restarting.'+(d.skipped.length?' Skipped: '+d.skipped.join(', '):''))});
$('ring').onclick=()=>run(async()=>{say('Ringing...');await api('/api/ring',{});say('Ring recorded and queued')});
$('up').onclick=()=>run(async()=>{const f=$('zip').files[0];if(!f)throw new Error('Choose the zip file first');
 const files=await unzip(f);if(!files.length)throw new Error('No camera software in that zip');
 await api('/api/update/begin',{password:$('upw').value});let n=0;
 for(const[path,data]of files){say('Sending '+(++n)+' of '+files.length);await send('/api/update/file?path='+encodeURIComponent(path),data)}
 await api('/api/update/apply',{});say('Installed. Restarting; reload in about a minute.')});
$('test').onclick=()=>run(async()=>{say('Sending...');const d=await api('/api/test-notify',{});say(d.message)});
$('reboot').onclick=()=>{if(confirm('Restart the camera?'))run(async()=>{await api('/api/reboot',{});say('Restarting...')})};
$('out').onclick=()=>run(async()=>{await api('/api/auth/logout',{});location.replace('/')});
"""
    return _page("Settings", body, script, "Settings")
