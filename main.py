import os
import re
import math
import uuid
import shutil
import asyncio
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


def split_tts_chunks(text: str, max_chars: int = 220) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= max_chars:
        return [text] if text else []

    parts = re.split(r"(?<=[.!?\n])\s+|\s+(?=[,;\-–—])", text)
    chunks: list[str] = []
    current = ""

    for part in parts:
        part = part.strip()
        if not part:
            continue
        if len(part) > max_chars:
            words = part.split(" ")
            for w in words:
                candidate = f"{current} {w}".strip() if current else w
                if len(candidate) <= max_chars:
                    current = candidate
                else:
                    if current:
                        chunks.append(current)
                    current = w[:max_chars]
            continue

        candidate = f"{current} {part}".strip() if current else part
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = part

    if current:
        chunks.append(current)
    return chunks


def is_speakable_chunk(text: str) -> bool:
    return len(re.findall(r"[\u0E00-\u0E7Fa-zA-Z0-9]", text or "")) >= 2


def clean_chunks_list(chunks: list[str], max_chars: int = 220) -> list[str]:
    speakable = [c.strip() for c in chunks if is_speakable_chunk(c)]
    merged: list[str] = []

    for c in speakable:
        if not merged:
            merged.append(c)
            continue
        if len(c) < 15 and len(merged[-1]) + len(c) + 1 <= max_chars:
            merged[-1] = f"{merged[-1]} {c}"
        else:
            merged.append(c)

    return merged


async def synth_chunk_to_file(chunk_text: str, out_path: str, preferred_voice: str, rate: str):
    voices_to_try = list(dict.fromkeys(v for v in [preferred_voice, "th-TH-PremwadeeNeural", "th-TH-NiwatNeural"] if v))
    last_err = None

    for v in voices_to_try:
        for attempt in range(3):
            try:
                cleanup_path(out_path)
                communicate = edge_tts.Communicate(chunk_text, v, rate=rate)
                await communicate.save(out_path)
                if os.path.exists(out_path) and os.path.getsize(out_path) > 500:
                    return
            except Exception as e:
                last_err = e
            await asyncio.sleep(0.6 * (attempt + 1))

    raise RuntimeError(f"Chunk failed ({chunk_text[:30]}...): {last_err}")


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

    raw_chunks = split_tts_chunks(clean_text, max_chars=220)
    chunks = clean_chunks_list(raw_chunks, max_chars=220)
    if not chunks:
        raise HTTPException(status_code=400, detail="No speakable text chunks found")

    job_id = uuid.uuid4().hex[:8]
    work_dir = f"/tmp/tts_job_{job_id}"
    os.makedirs(work_dir, exist_ok=True)
    final_mp3 = f"/tmp/tts_{job_id}.mp3"

    try:
        part_files: list[str] = []
        for idx, chunk in enumerate(chunks):
            part_path = f"{work_dir}/part_{idx:03d}.mp3"
            await synth_chunk_to_file(chunk, part_path, req.voice, req.rate)
            part_files.append(part_path)
            if len(chunks) > 1:
                await asyncio.sleep(0.5)

        if len(part_files) == 1:
            shutil.move(part_files[0], final_mp3)
        else:
            ffmpeg_bin = shutil.which("ffmpeg")
            if ffmpeg_bin:
                list_file = f"{work_dir}/list.txt"
                with open(list_file, "w", encoding="utf-8") as f:
                    for p in part_files:
                        f.write(f"file '{p}'\n")
                subprocess.run(
                    [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", final_mp3],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                with open(final_mp3, "wb") as out_f:
                    for p in part_files:
                        with open(p, "rb") as in_f:
                            out_f.write(in_f.read())

        if not os.path.exists(final_mp3) or os.path.getsize(final_mp3) == 0:
            raise HTTPException(status_code=500, detail="Merged audio file is empty")

        background_tasks.add_task(cleanup_files, work_dir, final_mp3)
        return FileResponse(final_mp3, media_type="audio/mpeg", filename="narration.mp3")

    except HTTPException:
        cleanup_files(work_dir, final_mp3)
        raise
    except Exception as e:
        cleanup_files(work_dir, final_mp3)
        raise HTTPException(status_code=502, detail=str(e))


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
