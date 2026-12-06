import os, time, threading, subprocess, secrets, tempfile, shutil
from pathlib import Path
import requests
from flask import Flask, request, session, jsonify, redirect, Response

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
GROQ_KEY = os.environ.get("GROQ_API_KEY")
if not ADMIN_PASSWORD or not GROQ_KEY:
    raise SystemExit("Set ADMIN_PASSWORD and GROQ_API_KEY.")
STT_MODEL = os.environ.get("STT_MODEL", "whisper-large-v3-turbo")
CHAT_MODEL = os.environ.get("CHAT_MODEL", "llama-3.3-70b-versatile")
G = "https://api.groq.com/openai/v1"
H = {"Authorization": "Bearer " + GROQ_KEY}
OPENAI_KEY = os.environ.get("OPENAI_API_KEY")
VOICE = os.environ.get("TTS_VOICE", "nova")
TTS_STYLE = os.environ.get("TTS_STYLE",
    "Speak clear Latin American Spanish with a warm, soft, calm tone and quiet confident strength. "
    "Natural, unhurried pace, like a gentle pastor reading to a congregation.")
AUD = {}


def tts(text):
    if not OPENAI_KEY:
        return None
    try:
        r = requests.post("https://api.openai.com/v1/audio/speech",
                          headers={"Authorization": "Bearer " + OPENAI_KEY}, timeout=60,
                          json={"model": os.environ.get("TTS_MODEL", "gpt-4o-mini-tts"), "voice": VOICE,
                                "input": text, "instructions": TTS_STYLE, "response_format": "mp3"})
        r.raise_for_status()
        return r.content
    except Exception:
        return None

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(16)
LOCK = threading.Lock()
S = {"running": False, "lines": [], "status": "Not started", "stop": threading.Event()}

SYS = ("You translate a live church sermon from English to Spanish (neutral Latin American Spanish). "
       "Bible quotes use familiar Reina-Valera wording. The text is one fragment of a continuing speech. "
       "Output only the Spanish translation, nothing else.")


def transcribe(path):
    with open(path, "rb") as f:
        r = requests.post(G + "/audio/transcriptions", headers=H,
                          files={"file": (path.name, f, "audio/wav")},
                          data={"model": STT_MODEL, "language": "en", "response_format": "json", "temperature": "0"},
                          timeout=60)
    r.raise_for_status()
    return r.json().get("text", "").strip()


def translate(en, prev):
    ctx = f"Earlier words (context only, do not translate): {prev}\n\n" if prev else ""
    r = requests.post(G + "/chat/completions", headers=H, timeout=60, json={
        "model": CHAT_MODEL, "temperature": 0.2,
        "messages": [{"role": "system", "content": SYS}, {"role": "user", "content": ctx + "Translate:\n" + en}]})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


def resolve(url):
    if any(k in url for k in ("facebook.com", "fb.watch", "youtube.com", "youtu.be")):
        out = subprocess.run(["yt-dlp", "-g", "-f", "bestaudio/best", url], capture_output=True, text=True, timeout=90)
        if out.returncode or not out.stdout.strip():
            raise RuntimeError("Couldn’t open that link. " + out.stderr.strip()[-200:])
        return out.stdout.strip().splitlines()[0]
    return url


def status(t):
    S["status"] = t


def add(en, es):
    audio = tts(es)
    with LOCK:
        i = (S["lines"][-1]["id"] + 1) if S["lines"] else 1
        S["lines"].append({"id": i, "en": en, "es": es, "audio": audio is not None})
        if audio:
            AUD[i] = audio
        for k in list(AUD)[:-60]:
            del AUD[k]
        del S["lines"][:-2000]


def run(url):
    d = Path(tempfile.mkdtemp())
    proc = None
    try:
        status("Opening the stream…")
        src = resolve(url)
        proc = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", "-i", src, "-vn", "-ac", "1", "-ar", "16000",
             "-f", "segment", "-segment_time", "8", "-reset_timestamps", "1", str(d / "c%05d.wav")],
            stderr=subprocess.DEVNULL)
        status("Listening")
        i, prev = 0, ""
        while not S["stop"].is_set():
            cur, nxt = d / f"c{i:05d}.wav", d / f"c{i+1:05d}.wav"
            ended = proc.poll() is not None
            if cur.exists() and (nxt.exists() or ended):
                try:
                    en = transcribe(cur)
                    if len(en) > 2:
                        add(en, translate(en, prev))
                        prev = en[-300:]
                    status("Listening")
                except Exception as e:
                    status("Hiccup, still trying: " + str(e)[:100])
                cur.unlink(missing_ok=True)
                i += 1
            elif ended:
                break
            else:
                time.sleep(0.5)
        status("Stopped" if S["stop"].is_set() else "The stream ended")
    except Exception as e:
        status("Error: " + str(e)[:200])
    finally:
        if proc and proc.poll() is None:
            proc.kill()
        shutil.rmtree(d, ignore_errors=True)
        S["running"] = False


def admin_only(fn):
    def w(*a, **k):
        if not session.get("admin"):
            return jsonify(ok=False, error="Sign in first"), 401
        return fn(*a, **k)
    w.__name__ = fn.__name__
    return w


@app.get("/")
def home():
    return redirect("/watch")


@app.get("/api/lines")
def api_lines():
    after = int(request.args.get("after", 0))
    with LOCK:
        out = [{"id": l["id"], "es": l["es"], "audio": l.get("audio", False)} for l in S["lines"] if l["id"] > after]
    return jsonify(lines=out, running=S["running"], status=S["status"])


@app.get("/api/audio/<int:i>")
def api_audio(i):
    b = AUD.get(i)
    if not b:
        return ("", 404)
    return Response(b, mimetype="audio/mpeg")


@app.get("/api/review")
@admin_only
def api_review():
    with LOCK:
        return jsonify(lines=list(S["lines"]), running=S["running"], status=S["status"])


@app.post("/api/start")
@admin_only
def api_start():
    url = ((request.get_json(silent=True) or {}).get("url") or "").strip()
    if S["running"]:
        return jsonify(ok=False, error="Already running. Stop it first.")
    if not url.startswith("http"):
        return jsonify(ok=False, error="Paste a full link starting with https://")
    with LOCK:
        S["lines"] = []
        AUD.clear()
    S["stop"] = threading.Event()
    S["running"] = True
    status("Starting…")
    threading.Thread(target=run, args=(url,), daemon=True).start()
    return jsonify(ok=True)


@app.post("/api/stop")
@admin_only
def api_stop():
    S["stop"].set()
    return jsonify(ok=True)


STYLE = """<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<style>
:root{--bg:#f6f3ec;--ink:#16233b;--card:#fff;--line:#d9d3c4;--gold:#9a6a12;--mute:#5b6577;box-sizing:border-box;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}
@media(prefers-color-scheme:dark){:root{--bg:#0f1a2e;--ink:#f1ece0;--card:#182742;--line:#2b3d5e;--gold:#e0b04f;--mute:#9fb0cc;color-scheme:dark}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 Georgia,serif}
header{padding:.7rem 1rem;border-bottom:3px solid var(--gold);display:flex;justify-content:space-between;align-items:center}
h1{font-size:1.15rem;margin:0}main{padding:1rem;max-width:760px;margin:0 auto}
button,input{font:inherit;padding:.7rem;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink)}
button{cursor:pointer}button.main{background:var(--ink);color:var(--bg);border:0;font-weight:bold}
button:focus-visible,input:focus-visible{outline:3px solid var(--gold)}
.line{padding:.7rem 0;border-bottom:1px solid var(--line)}.es{margin:0;font-weight:bold;line-height:1.3}.en{margin:.2rem 0 0;color:var(--mute);font-size:.85rem}
.st{color:var(--gold);font-size:.9rem;min-height:1.4em}.row{display:flex;gap:.5rem;flex-wrap:wrap;margin:.6rem 0}
</style>"""

WATCH = """<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Traducción en vivo</title>""" + STYLE + """</head><body>
<header><h1>Traducción en vivo</h1><span><button id="m">A−</button> <button id="p">A+</button></span></header>
<main><div class="row"><button class="main" id="v">🔊 Activar voz</button></div>
<div class="st" id="st">Esperando el servicio…</div><div id="feed"></div></main>
<script>
let last=0,size=26,voice=false,playing=false;const q=[],A=new Audio(),$=i=>document.getElementById(i);
function say(t){if(!window.speechSynthesis)return;const u=new SpeechSynthesisUtterance(t);u.lang="es-US";speechSynthesis.speak(u)}
function next(){if(playing||!q.length)return;playing=true;A.src=q.shift();A.onended=A.onerror=()=>{playing=false;next()};A.play().catch(()=>{playing=false})}
function speak(l){if(l.audio){q.push("/api/audio/"+l.id);while(q.length>3)q.shift();next()}else say(l.es)}
$("v").onclick=()=>{voice=!voice;$("v").textContent=voice?"🔇 Apagar voz":"🔊 Activar voz";
if(voice){A.src="data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=";A.play().catch(()=>{})}else{q.length=0;A.pause();playing=false;window.speechSynthesis&&speechSynthesis.cancel()}};
$("p").onclick=()=>{size=Math.min(60,size+4);document.querySelectorAll(".es").forEach(e=>e.style.fontSize=size+"px")};
$("m").onclick=()=>{size=Math.max(16,size-4);document.querySelectorAll(".es").forEach(e=>e.style.fontSize=size+"px")};
async function poll(){try{const r=await fetch("/api/lines?after="+last);const d=await r.json();
$("st").textContent=d.running?"En vivo":"Esperando el servicio…";
for(const l of d.lines){last=l.id;const div=document.createElement("div");div.className="line";const p=document.createElement("p");p.className="es";p.style.fontSize=size+"px";p.textContent=l.es;div.append(p);$("feed").append(div);if(voice)speak(l);window.scrollTo(0,document.body.scrollHeight)}}catch(e){}setTimeout(poll,2000)}
poll();
</script></body></html>"""

ADMIN = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Admin</title>""" + STYLE + """</head><body>
<header><h1>FaithBridge Admin</h1><a href="/watch">Viewer page</a></header><main>
<div id="login"><p>Password</p><div class="row"><input id="pw" type="password"><button class="main" id="in">Sign in</button></div></div>
<div id="app" hidden><div class="row"><input id="url" style="flex:1;min-width:220px" placeholder="Paste the live link here"></div>
<div class="row"><button class="main" id="go">Start</button><button id="stop">Stop</button></div>
<div class="st" id="st"></div><p>Share this link with viewers: <b id="wl"></b></p><div id="feed"></div></div></main>
<script>
const $=i=>document.getElementById(i);$("wl").textContent=location.origin+"/watch";
async function post(u,b){const r=await fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})});return r.json().catch(()=>({}))}
$("in").onclick=async()=>{const r=await post("/admin/login",{password:$("pw").value});if(r.ok){$("login").hidden=true;$("app").hidden=false;poll()}else alert("Wrong password")};
$("go").onclick=async()=>{const r=await post("/api/start",{url:$("url").value});if(!r.ok)$("st").textContent=r.error||"Could not start"};
$("stop").onclick=()=>post("/api/stop");
async function poll(){try{const r=await fetch("/api/review");if(r.ok){const d=await r.json();$("st").textContent=d.status;
const f=$("feed");f.textContent="";for(const l of d.lines.slice(-30)){const div=document.createElement("div");div.className="line";
const a=document.createElement("p");a.className="es";a.textContent=l.es;const b=document.createElement("p");b.className="en";b.textContent=l.en;div.append(a,b);f.append(div)}}}catch(e){}setTimeout(poll,2500)}
</script></body></html>"""


@app.get("/admin")
def admin_page():
    return ADMIN


@app.post("/admin/login")
def admin_login():
    pw = (request.get_json(silent=True) or {}).get("password", "")
    if secrets.compare_digest(pw, ADMIN_PASSWORD):
        session["admin"] = True
        return jsonify(ok=True)
    return jsonify(ok=False), 401


@app.get("/watch")
def watch():
    return WATCH


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
