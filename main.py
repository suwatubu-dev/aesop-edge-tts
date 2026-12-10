import os
import re
import math
import uuid
import shutil
import textwrap
import edge_tts
import subprocess
from typing import Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse
from pydantic import BaseModel
from PIL import Image, ImageDraw, ImageFont

app = FastAPI()

FONT_PATH = "tahoma.ttf" if os.path.exists("tahoma.ttf") else "/usr/share/fonts/truetype/tlwg/Garuda-Bold.ttf"


class TTSRequest(BaseModel):
    text: str
    voice: str = "th-TH-PremwadeeNeural"  # เปลี่ยนเป็น th-TH-NiwatNeural ได้
    rate: str = "-5%"


class MultiSceneRequest(BaseModel):
    topic: str = "AI Automation"
    script: Optional[str] = ""
    node1: Optional[str] = "รับข้อมูลอัตโนมัติ"
    node2: Optional[str] = "AI ประมวลผล"
    node3: Optional[str] = "ส่งผลลัพธ์ทันที"
    scene1_text: Optional[str] = ""
    scene2_text: Optional[str] = ""
    scene3_text: Optional[str] = ""
    scene4_text: Optional[str] = ""
    voice: str = "th-TH-NiwatNeural"
    rate: str = "+5%"


def cleanup_path(path: str):
    try:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


def cleanup_files(work_dir: str, final_mp4: str):
    cleanup_path(work_dir)
    cleanup_path(final_mp4)


def sanitize_tts_text(raw: str) -> str:
    text = re.sub(r"\s+", " ", raw or "").strip()
    # เก็บเฉพาะภาษาไทย อังกฤษ ตัวเลข เว้นวรรค และเครื่องหมายวรรคตอนพื้นฐาน
    text = re.sub(r"[^\u0E00-\u0E7Fa-zA-Z0-9\s.,!?;:'\"()\-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def get_audio_duration(audio_path: str) -> float:
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", audio_path
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return max(float(res.stdout.strip()), 1.0)
    except Exception:
        return 3.0


def load_thai_font(size: int):
    try:
        return ImageFont.truetype(FONT_PATH, size)
    except Exception:
        return ImageFont.load_default()


def draw_frame_with_subtitle(
    img_path: str, topic: str, node1: str, node2: str, node3: str,
    subtitle: str, active_step: int, wave_phase: int
):
    img = Image.new("RGB", (720, 1280), color=(11, 17, 32))
    draw = ImageDraw.Draw(img)

    # พื้นหลังตาราง Grid
    for y in range(0, 1280, 45):
        draw.line([(0, y), (720, y)], fill=(22, 33, 56), width=1)
    for x in range(0, 720, 45):
        draw.line([(x, 0), (x, 1280)], fill=(22, 33, 56), width=1)

    font_badge = load_thai_font(22)
    font_brand = load_thai_font(24)
    font_title = load_thai_font(42)
    font_step = load_thai_font(18)
    font_node = load_thai_font(30)
    font_sub = load_thai_font(34)

    # 1. แถบแบรนด์ด้านบน
    draw.rounded_rectangle([(40, 35), (310, 80)], radius=18, fill=(14, 165, 233))
    draw.text((58, 44), "N8N AUTO WORKFLOW", fill=(11, 17, 32), font=font_badge)
    draw.text((330, 44), "AI Work Flow Automation", fill=(148, 163, 184), font=font_brand)

    # 2. หัวข้อหลัก (Hook)
    title_lines = textwrap.wrap(topic, width=23)[:2]
    draw.multiline_text((45, 110), "\n".join(title_lines), fill=(250, 204, 21), font=font_title, spacing=10)

    # 3. กล่อง Workflow 3 ขั้นตอน
    draw.line([(360, 320), (360, 740)], fill=(71, 85, 105), width=4)
    boxes = [
        (1, 250, "STEP 1 • TRIGGER", node1, (45, 212, 191)),
        (2, 440, "STEP 2 • AI AGENT", node2, (168, 85, 247)),
        (3, 630, "STEP 3 • ACTION", node3, (56, 189, 248)),
    ]
    for step_num, y_top, label, text_val, border_col in boxes:
        is_active = (step_num == active_step)
        bg_col = (24, 38, 68) if is_active else (15, 23, 42)
        w_line = 5 if is_active else 2
        draw.rounded_rectangle([(55, y_top), (665, y_top + 135)], radius=20, fill=bg_col, outline=border_col, width=w_line)
        draw.text((80, y_top + 18), label, fill=border_col, font=font_step)
        node_lines = textwrap.wrap(text_val, width=26)[:2]
        draw.multiline_text((80, y_top + 52), "\n".join(node_lines), fill=(255, 255, 255), font=font_node, spacing=4)

    # 4. กล่องซับไตเติลคำใหญ่เปลี่ยนตามเสียงพากย์
    draw.rounded_rectangle([(40, 815), (680, 1065)], radius=24, fill=(15, 23, 42), outline=(250, 204, 21), width=3)
    clean_sub = re.sub(r"\s+", " ", subtitle).strip()
    sub_lines = textwrap.wrap(clean_sub, width=26)[:4]
    y_text = 845 if len(sub_lines) >= 3 else 880
    draw.multiline_text((65, y_text), "\n".join(sub_lines), fill=(255, 255, 255), font=font_sub, spacing=10)

    # 5. คลื่นเสียง Audio Waveform ด้านล่างขยับตามจังหวะ
    bar_count = 28
    start_x = 55
    for i in range(bar_count):
        h = int(18 + 42 * abs(math.sin((i * 0.6) + (wave_phase * 1.1))))
        bx = start_x + (i * 22)
        draw.rounded_rectangle([(bx, 1175 - h), (bx + 11, 1175)], radius=5, fill=(56, 189, 248))

    img.save(img_path, quality=90)


@app.get("/")
@app.get("/health")
def health():
    return {"status": "ok", "font_found": os.path.exists("tahoma.ttf")}


@app.post("/tts")
async def generate_tts(req: TTSRequest, background_tasks: BackgroundTasks):
    clean_text = sanitize_tts_text(req.text)
    if not clean_text:
        raise HTTPException(status_code=400, detail="Text is empty after sanitization")

    audio_file = f"/tmp/tts_{uuid.uuid4().hex}.mp3"
    voices_to_try = list(dict.fromkeys(v for v in [req.voice, "th-TH-PremwadeeNeural", "th-TH-NiwatNeural"] if v))

    last_err = None
    try:
        for v in voices_to_try:
            for _ in range(2):
                try:
                    cleanup_path(audio_file)
                    communicate = edge_tts.Communicate(clean_text, v, rate=req.rate)
                    await communicate.save(audio_file)
                    if os.path.exists(audio_file) and os.path.getsize(audio_file) > 500:
                        background_tasks.add_task(cleanup_path, audio_file)
                        return FileResponse(audio_file, media_type="audio/mpeg", filename="narration.mp3")
                except Exception as e:
                    last_err = e

        raise HTTPException(
            status_code=502,
            detail=f"edge-tts returned no audio after retries: {last_err}"
        )
    except HTTPException:
        cleanup_path(audio_file)
        raise
    except Exception as e:
        cleanup_path(audio_file)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/v1/video/reels")
@app.post("/v1/video/multiscene")
async def generate_reels_video(req: MultiSceneRequest, background_tasks: BackgroundTasks):
    job_id = str(uuid.uuid4())[:8]
    work_dir = f"/tmp/job_{job_id}"
    os.makedirs(work_dir, exist_ok=True)
    final_mp4 = f"/tmp/reels_{job_id}.mp4"

    try:
        raw_script = req.script or f"{req.scene1_text}\n{req.scene2_text}\n{req.scene3_text}\n{req.scene4_text}".strip() or req.topic
        sentences = [line.strip() for line in raw_script.split("\n") if line.strip()]
        if not sentences:
            sentences = [req.topic]

        segment_files = []
        total_sent = len(sentences)

        for idx, sentence in enumerate(sentences):
            clean_sentence = sanitize_tts_text(sentence) or sentence
            audio_file = f"{work_dir}/aud_{idx}.mp3"
            seg_mp4 = f"{work_dir}/seg_{idx}.mp4"

            communicate = edge_tts.Communicate(clean_sentence, req.voice, rate=req.rate)
            await communicate.save(audio_file)
            dur = get_audio_duration(audio_file)

            progress = idx / max(1, total_sent)
            active_step = 1 if progress < 0.33 else (2 if progress < 0.70 else 3)

            for f_i in range(4):
                img_p = f"{work_dir}/img_{idx}_{f_i}.jpg"
                draw_frame_with_subtitle(
                    img_p,
                    req.topic,
                    req.node1 or "รับข้อมูลอัตโนมัติ",
                    req.node2 or "AI ประมวลผล",
                    req.node3 or "ส่งผลลัพธ์ทันที",
                    sentence,
                    active_step,
                    (idx * 4) + f_i
                )

            loop_seg = f"{work_dir}/loop_{idx}.mp4"
            subprocess.run([
                "ffmpeg", "-y", "-framerate", "4", "-i", f"{work_dir}/img_{idx}_%d.jpg",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast", loop_seg
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            subprocess.run([
                "ffmpeg", "-y", "-stream_loop", "-1", "-i", loop_seg, "-i", audio_file,
                "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
                "-t", f"{dur:.2f}", "-shortest", seg_mp4
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            segment_files.append(seg_mp4)

        concat_list = f"{work_dir}/concat.txt"
        with open(concat_list, "w") as f:
            for seg in segment_files:
                f.write(f"file '{seg}'\n")

        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list,
            "-c", "copy", final_mp4
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        background_tasks.add_task(cleanup_files, work_dir, final_mp4)
        return FileResponse(final_mp4, media_type="video/mp4", filename=f"reels_{job_id}.mp4")

    except Exception as e:
        cleanup_files(work_dir, final_mp4)
        raise HTTPException(status_code=500, detail=str(e))
