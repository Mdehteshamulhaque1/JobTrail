import os, io
from pdfminer.high_level import extract_text
from PIL import Image
import pytesseract
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from flask import current_app
from dotenv import load_dotenv
import smtplib
from email.message import EmailMessage

def load_dotenv_if_exists():
    if os.path.exists('.env'):
        load_dotenv('.env')

# Try OCR first for scanned PDFs/images; else fall back to pdfminer text
def extract_text_from_file_with_ocr(path):
    ext = path.rsplit('.',1)[1].lower()
    text = ''
    if ext in ('png','jpg','jpeg','tiff'):
        try:
            img = Image.open(path)
            text = pytesseract.image_to_string(img)
            if text.strip():
                return text
        except Exception:
            pass
    if ext == 'pdf':
        # try text extraction
        try:
            t = extract_text(path)
            if t and t.strip():
                return t
        except Exception:
            pass
        # fallback: render page images not implemented here (would need pdf2image)
    if ext == 'txt':
        try:
            with open(path,'r',encoding='utf-8',errors='ignore') as f:
                return f.read()
        except Exception:
            pass
    # final attempt: OCR (if tesseract available) on pdf by converting to image requires pdf2image (not included).
    return ''

def generate_pdf_report(data):
    buffer = io.BytesIO()
    p = canvas.Canvas(buffer, pagesize=letter)
    w,h = letter
    x=40;y=h-60
    p.setFont("Helvetica-Bold",16); p.drawString(x,y,"Resume Fit Report")
    p.setFont("Helvetica",11); y-=24
    p.drawString(x,y, f"Score: {data.get('score')}%   Confidence: {round(data.get('confidence',0)*100,1)}%")
    y-=18; p.drawString(x,y, f"Headline: {data.get('headline')}")
    y-=20; p.drawString(x,y, "Top matching keywords:")
    y-=16
    for kw in data.get('matching',[])[:20]:
        p.drawString(x+8,y, f"- {kw}"); y-=14
        if y<80: p.showPage(); y=h-60
    y-=6; p.drawString(x,y, "Missing keywords:")
    y-=16
    for kw in data.get('missing',[])[:40]:
        p.drawString(x+8,y, f"- {kw}"); y-=12
        if y<80: p.showPage(); y=h-60
    p.showPage(); p.save(); buffer.seek(0)
    return buffer

def send_email_with_attachment(to_email, subject, body, fileobj, filename='report.pdf'):
    # uses env vars loaded by load_dotenv_if_exists
    import os
    MAIL_SERVER = os.getenv('MAIL_SERVER')
    MAIL_PORT = int(os.getenv('MAIL_PORT','587'))
    USER = os.getenv('MAIL_USERNAME')
    PASS = os.getenv('MAIL_PASSWORD')
    use_tls = os.getenv('MAIL_USE_TLS','true').lower()=='true'

    if not (MAIL_SERVER and USER and PASS):
        raise Exception("SMTP not configured in .env")

    msg = EmailMessage()
    msg['Subject'] = subject
    msg['From'] = os.getenv('MAIL_DEFAULT_SENDER', USER)
    msg['To'] = to_email
    msg.set_content(body)

    fileobj.seek(0)
    data = fileobj.read()
    msg.add_attachment(data, maintype='application', subtype='pdf', filename=filename)

    with smtplib.SMTP(MAIL_SERVER, MAIL_PORT) as smtp:
        if use_tls:
            smtp.starttls()
        smtp.login(USER, PASS)
        smtp.send_message(msg)
