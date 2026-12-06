# Live Spanish translator (paste a link, get Spanish text + voice)

Works from a phone. It needs a rented server and a Groq API key.

## 1. Get a Groq key (speech-to-text + translation)
1. Go to console.groq.com, make an account, create an API key. Copy it.
2. Check their free limits and prices. A long service can use a lot of audio time.

## 1b. Strong, soft Spanish voice (optional, recommended)
1. Make an account at platform.openai.com and create an API key. Add a few dollars of credit.
2. You'll paste it into Render as OPENAI_API_KEY (step 3).
3. Without it, viewers hear their phone's built-in voice, which sounds robotic.
4. To change the voice, add TTS_VOICE (try nova, shimmer, or coral). To change the style, add TTS_STYLE.

## 2. Put the code on GitHub
1. Unzip this folder on your phone (Files app).
2. Make a free GitHub account, tap New repository, name it, set it Private.
3. Tap Add file, then Upload files. Upload every file here (app.py, Dockerfile, requirements.txt, README.md).

## 3. Put it online (Render.com)
1. Make a Render account. Tap New, then Web Service, then connect your GitHub repo.
2. Language: Docker. Pick the cheapest paid plan (the free plan sleeps and is too slow for live use).
3. Add Environment Variables:
   - ADMIN_PASSWORD = a long password only you know
   - GROQ_API_KEY = your Groq key
   - OPENAI_API_KEY = your OpenAI key (for the better voice)
4. Tap Deploy. Wait until it says Live.

## 4. Sunday
1. Open https://YOUR-SITE.onrender.com/admin and sign in.
2. Paste the live link. Tap Start about 5 minutes before service.
3. Post this link for viewers: https://YOUR-SITE.onrender.com/watch
4. Tap Stop after service.

## Limits (read this)
- Facebook often blocks automatic access. A Facebook link may fail even when it is public. YouTube links and direct audio/stream links work more often. If Facebook fails, the church can send its audio as a stream link instead.
- Only use it on streams the church allows you to use.
- Expect about 10 to 15 seconds of delay. The better voice adds about a second and costs a little per line.
- If viewers fall behind, the voice skips ahead to stay close to live.
- Auto-translation makes mistakes. Watch the admin page and have a Spanish speaker check.
- If it stops working after a while, redeploy: yt-dlp needs frequent updates.
