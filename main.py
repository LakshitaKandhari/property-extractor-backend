from fastapi import FastAPI, File, UploadFile
import pytesseract
import pdfplumber
from PIL import Image
import sqlite3
import io
import os
import re
import dateparser
import magic  # For MIME type checking (install via pip install python-magic)
import logging
logging.basicConfig(level=logging.INFO)

# ----------------- INIT -----------------
app = FastAPI(title="Newspaper Property Extractor")

DB_NAME = "newspaper_data.db"

# Check Tesseract at startup
try:
    pytesseract.get_tesseract_version()
    print("Tesseract is available.")
except Exception as e:
    print(f"Tesseract not found: {e}. Please install it.")

# Create DB table if not exists
def init_db():
    with sqlite3.connect(DB_NAME) as conn:
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS publications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT,
                holder_name TEXT,
                details TEXT,
                date_published TEXT,
                advocate TEXT
            )
        """)
        conn.commit()

init_db()

# ----------------- UTILS -----------------
def extract_text_from_pdf(file_bytes):
    try:
        text = ""
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
        return text
    except Exception as e:
        raise ValueError(f"PDF extraction failed: {str(e)}")

def extract_text_from_image(file_bytes):
    try:
        image = Image.open(io.BytesIO(file_bytes))
        text = pytesseract.image_to_string(image)
        return text
    except Exception as e:
        raise ValueError(f"Image OCR failed: {str(e)}")

def parse_data(raw_text):
    # Enhanced parsing with regex for better accuracy
    holder = None
    advocate = None
    date_published = None

    lines = raw_text.split("\n")
    for line in lines:
        # Extract holder name after "holder" keyword
        match = re.search(r'\bholder\b[:\s]*(.+)', line, re.IGNORECASE)
        if match:
            holder = match.group(1).strip()
        # Extract advocate name after "advocate" keyword
        match = re.search(r'\badvocate\b[:\s]*(.+)', line, re.IGNORECASE)
        if match:
            advocate = match.group(1).strip()
        # Parse date (take the first valid one)
        parsed_date = dateparser.parse(line)
        if parsed_date and not date_published:
            date_published = parsed_date.strftime("%Y-%m-%d")
    return holder, advocate, date_published

# ----------------- ROUTES -----------------
@app.get("/")
def home():
    return {"message": "Welcome to Newspaper Extractor API!"}

@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    try:
        contents = await file.read()
        
        # File size check (10MB limit)
        if len(contents) > 10 * 1024 * 1024:
            return {"error": "File too large (max 10MB)"}
        
        # MIME type check for security
        mime_type = magic.from_buffer(contents, mime=True)
        if mime_type not in ["application/pdf", "image/png", "image/jpeg"]:
            return {"error": "Unsupported file type"}
        
        ext = os.path.splitext(file.filename)[1].lower()
        if ext == ".pdf":
            text = extract_text_from_pdf(contents)
        elif ext in [".png", ".jpg", ".jpeg"]:
            text = extract_text_from_image(contents)
        else:
            return {"error": "Unsupported file format"}
        
        holder, advocate, date_published = parse_data(text)
        
        with sqlite3.connect(DB_NAME) as conn:
            c = conn.cursor()
            c.execute("INSERT INTO publications (source, holder_name, details, date_published, advocate) VALUES (?, ?, ?, ?, ?)",
                      (file.filename, holder or "", text[:500], date_published or "", advocate or ""))
            conn.commit()
        
        return {
            "file": file.filename,
            "holder": holder,
            "advocate": advocate,
            "date_published": date_published,
            "message": "File processed and saved successfully!"
        }
    except Exception as e:
        return {"error": f"Processing failed: {str(e)}"}

@app.get("/records")
def get_records():
    try:
        with sqlite3.connect(DB_NAME) as conn:
            c = conn.cursor()
            c.execute("SELECT * FROM publications")
            rows = c.fetchall()
        return {"records": rows}
    except Exception as e:
        return {"error": f"Database query failed: {str(e)}"}