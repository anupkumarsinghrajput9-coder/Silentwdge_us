import os
import json
import time
import asyncio
import datetime
import requests
import edge_tts
from gtts import gTTS
from google import genai
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

GEMINI_KEY = os.environ["GEMINI_API_KEY"].strip()
PIXABAY_KEY = os.environ["PIXABAY_API_KEY"].strip()
client = genai.Client(api_key=GEMINI_KEY)

history_file = "history.txt"
past_topics = open(history_file).read() if os.path.exists(history_file) else ""

prompt = f"""
You are a viral American YouTube Shorts creator specializing in Stoicism, Dark Psychology, and Power Dynamics for a US/UK audience.
Pick a deep, compelling psychological or stoic insight that is NOT in this list: [{past_topics}].

Rules:
1. Length: The script must be 95 to 115 words (around 40-45 seconds when spoken).
2. Hook: Start with a sharp, arresting first sentence that stops US viewers from scrolling.
3. Tone: Direct, authoritative, dark, and thought-provoking American English. No brackets, asterisks, hashtags, or emojis in the script—only pure spoken words.
4. Search Keyword: Provide a 2-word English keyword for Pixabay moody/cinematic vertical stock videos (e.g., "dark chess", "stoic statue", "night city").

Respond strictly in this JSON format:
{{
  "topic": "short topic name",
  "title": "Catchy English YouTube Short Title (under 65 chars) #shorts #stoicism #psychology",
  "description": "Engaging 2-line summary for US viewers plus 5 relevant hashtags like #darkpsychology #stoicmindset #selfimprovement #shorts",
  "script": "Full 100-word spoken English script with zero special symbols",
  "search_keyword": "dark chess"
}}
"""

response = None
models_to_try = ["gemini-2.5-flash-lite", "gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-2.0-flash"]
for m in models_to_try:
    try:
        print("Trying model:", m)
        response = client.models.generate_content(model=m, contents=prompt)
        if response and response.text:
            break
    except Exception as e:
        print(f"Model {m} failed:", e)
        time.sleep(3)

if not response or not response.text:
    raise RuntimeError("All Gemini models busy.")

clean_json = response.text.replace("```json", "").replace("```", "").strip()
data = json.loads(clean_json)

with open(history_file, "a") as f:
    f.write(data["topic"] + ", ")

async def make_audio():
    communicate = edge_tts.Communicate(data["script"], "en-US-AndrewNeural", rate="+5%", pitch="-3Hz")
    await communicate.save("voice.mp3")

try:
    asyncio.run(make_audio())
except Exception:
    tts = gTTS(text=data["script"], lang="en", slow=False)
    tts.save("voice.mp3")

audio = AudioFileClip("voice.mp3")
duration = audio.duration

pix_url = "".join(["https://", "pixabay", ".com/api/videos/"])
res = requests.get(f"{pix_url}?key={PIXABAY_KEY}&q={data['search_keyword']}&per_page=10").json()
hits = res.get("hits", [])
if len(hits) < 3:
    hits += requests.get(f"{pix_url}?key={PIXABAY_KEY}&q=dark+moody+abstract&per_page=10").json().get("hits", [])

clips = []
total_vid_len = 0
idx = 0
while total_vid_len < duration and hits:
    hit = hits[idx % len(hits)]
    idx += 1
    vid_url = hit["videos"]["medium"]["url"]
    fname = f"clip_{idx}.mp4"
    with open(fname, "wb") as f:
        f.write(requests.get(vid_url).content)
    clip = VideoFileClip(fname).resize(height=1920)
    if clip.w > 1080:
        clip = clip.crop(x_center=clip.w / 2, width=1080)
    else:
        clip = clip.resize(width=1080)
    clips.append(clip)
    total_vid_len += clip.duration

base_video = concatenate_videoclips(clips, method="compose")
if base_video.duration > duration:
    base_video = base_video.subclip(0, duration)

final_video = base_video.set_audio(audio)
final_video.write_videofile("final_short.mp4", fps=24, codec="libx264", audio_codec="aac")

creds = Credentials(
    token=None,
    refresh_token=os.environ["YT_REFRESH_TOKEN"].strip(),
    token_uri="".join(["https://", "oauth2.", "google", "apis.com", "/token"]),
    client_id=os.environ["YT_CLIENT_ID"].strip(),
    client_secret=os.environ["YT_CLIENT_SECRET"].strip()
)
youtube = build("youtube", "v3", credentials=creds)

# USA Prime Time (6:00 PM EST = 23:00 UTC)
tomorrow_utc = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)).replace(hour=23, minute=0, second=0)
publish_time = tomorrow_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

body = {
    "snippet": {
        "title": data["title"][:95],
        "description": data["description"],
        "categoryId": "27",
        "defaultLanguage": "en",
        "defaultAudioLanguage": "en-US"
    },
    "status": {
        "privacyStatus": "private",
        "publishAt": publish_time,
        "selfDeclaredMadeForKids": False
    }
}

media = MediaFileUpload("final_short.mp4", chunksize=-1, resumable=True)
youtube.videos().insert(part="snippet,status", body=body, media_body=media).execute()
print("Success! US English Short Scheduled for:", publish_time)
