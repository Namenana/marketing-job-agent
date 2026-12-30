import os
import re
import json
import imaplib
import time
import requests
from email.message import EmailMessage
from google import genai

# ดึงค่าตัวแปรจาก Environment Variables (ปลอดภัยกว่าใส่ในโค้ดตรงๆ)
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
SERPAPI_KEY = os.environ.get("SERPAPI_KEY")
GMAIL_USER = os.environ.get("GMAIL_USER")
GMAIL_APP_PASSWORD = os.environ.get("GMAIL_APP_PASSWORD")

SEARCH_QUERY = os.environ.get("SEARCH_QUERY", "Marketing")
SEARCH_LOCATION = os.environ.get("SEARCH_LOCATION", "Bangkok, Thailand")
MAX_JOBS_PER_DAY = int(os.environ.get("MAX_JOBS_PER_DAY", "5"))

HISTORY_FILE = "seen_jobs.json"
PROFILE_FILE = "profile.txt"

def load_profile():
    if os.path.exists(PROFILE_FILE):
        with open(PROFILE_FILE, "r", encoding="utf-8") as f:
            return f.read()
    return "ผู้สมัครสายงาน Marketing"

def load_seen_jobs():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    return set()

def save_seen_jobs(seen_jobs):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(list(seen_jobs), f, ensure_ascii=False, indent=2)

def extract_emails_from_text(text):
    if not text:
        return ""
    emails = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
    return ", ".join(set(emails)) if emails else ""

def fetch_marketing_jobs():
    url = "https://serpapi.com/search.json"
    params = {
        "engine": "google_jobs",
        "q": SEARCH_QUERY,
        "location": SEARCH_LOCATION,
        "hl": "th",
        "chips": "date_posted:3days",
        "api_key": SERPAPI_KEY
    }
    
    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()
    data = response.json()
    jobs = data.get("jobs_results", [])
    
    seen_jobs = load_seen_jobs()
    new_jobs = []
    
    for job in jobs:
        job_id = job.get("job_id")
        if job_id and job_id not in seen_jobs:
            apply_options = job.get("apply_options", [])
            apply_link = apply_options[0].get("link") if apply_options else "ไม่มีลิงก์ระบุ"
            description = job.get("description", "")
            
            new_jobs.append({
                "job_id": job_id,
                "title": job.get("title", "Marketing Position"),
                "company": job.get("company_name", "ไม่ระบุบริษัท"),
                "location": job.get("location", ""),
                "description": description,
                "apply_link": apply_link,
                "hr_email": extract_emails_from_text(description)
            })
            seen_jobs.add(job_id)
            
            if len(new_jobs) >= MAX_JOBS_PER_DAY:
                break
                
    save_seen_jobs(seen_jobs)
    return new_jobs

def generate_tailored_email(job, profile_text):
    client = genai.Client(api_key=GEMINI_API_KEY)
    
    prompt = f"""
คุณคือผู้เชี่ยวชาญด้านการสมัครงานสาย Marketing 
จงวิเคราะห์ Job Description (JD) และเขียนอีเมลสมัครงานที่ปรับให้เข้ากับตำแหน่งและบริษัทนี้อย่างเจาะจง

[ข้อมูลโปรไฟล์ผู้สมัคร]
{profile_text}

[ข้อมูลงานที่เปิดรับ]
- ตำแหน่ง: {job['title']}
- บริษัท: {job['company']}
- รายละเอียดงาน (JD): {job['description']}

[คำสั่ง]
ตอบกลับเป็น JSON เท่านั้น โดยมีโครงสร้างดังนี้:
{{
  "subject": "หัวข้ออีเมลสมัครงาน (ระบุชื่อตำแหน่งและชื่อผู้สมัครให้ชัดเจน เป็นมืออาชีพ)",
  "match_summary": "สรุปสั้นๆ 2-3 ข้อว่าทำไมโปรไฟล์นี้ถึงตรงกับ JD และจุดที่ควรเน้น",
  "body": "เนื้อหาอีเมลสมัครงานความยาว 150-250 คำ (เลือกใช้ภาษาไทยหรืออังกฤษตามภาษาหลักของ JD) โดยเชื่อมโยงผลงานในโปรไฟล์ให้เข้ากับสิ่งที่ JD ต้องการ"
}}
"""
    
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config={"response_mime_type": "application/json"}
    )
    
    return json.loads(response.text)

def create_gmail_draft(job, email_data):
    msg = EmailMessage()
    msg["Subject"] = email_data["subject"]
    msg["From"] = GMAIL_USER
    if job["hr_email"]:
        msg["To"] = job["hr_email"]
        
    full_body = f"""📌 [ข้อมูลอ้างอิงสำหรับตรวจสอบก่อนส่ง - ลบส่วนนี้ออกก่อนกดส่งจริง]
• บริษัท: {job['company']} ({job['location']})
• ตำแหน่ง: {job['title']}
• อีเมลที่พบใน JD: {job['hr_email'] or 'ไม่พบอีเมลในประกาศ (แนะนำให้กดสมัครผ่านลิงก์ด้านล่าง)'}
• ลิงก์ประกาศงาน: {job['apply_link']}
• วิเคราะห์ความสอดคล้องกับ JD: {email_data['match_summary']}
==================================================

{email_data['body']}
"""
    msg.set_content(full_body)
    
    with imaplib.IMAP4_SSL("imap.gmail.com") as imap:
        imap.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        imap.append('"[Gmail]/Drafts"', "", imaplib.Time2Internaldate(time.time()), msg.as_bytes())

def main():
    required_vars = ["GEMINI_API_KEY", "SERPAPI_KEY", "GMAIL_USER", "GMAIL_APP_PASSWORD"]
    missing = [v for v in required_vars if not os.environ.get(v)]
    if missing:
        raise ValueError(f"กรุณาตั้งค่า Environment Variables ให้ครบ: {', '.join(missing)}")

    profile_text = load_profile()
    print(f"🔍 กำลังค้นหางาน '{SEARCH_QUERY}' ใน '{SEARCH_LOCATION}'...")
    jobs = fetch_marketing_jobs()
    
    if not jobs:
        print("วันนี้ไม่มีงานใหม่ที่ไม่ซ้ำกับประวัติเดิมครับ")
        return
        
    for idx, job in enumerate(jobs, 1):
        print(f"✍️ ({idx}/{len(jobs)}) กำลังร่างเมลสมัครงาน: {job['title']} @ {job['company']}")
        email_data = generate_tailored_email(job, profile_text)
        create_gmail_draft(job, email_data)
        print(f"✅ สร้าง Draft ลงใน Gmail สำเร็จ!")

if __name__ == "__main__":
    main()
