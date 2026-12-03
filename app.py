
import os
import uuid
from pathlib import Path
from io import BytesIO

import requests
from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    send_from_directory,
    send_file
)
from werkzeug.utils import secure_filename
from sqlalchemy import or_

from config import Config
from models import db, User, Document, DocumentHistory


# =====================================================
# 1. FLASK ILOVASINI SOZLASH
# =====================================================

app = Flask(__name__)
app.config.from_object(Config)

Path(app.config["UPLOAD_FOLDER"]).mkdir(
    parents=True,
    exist_ok=True
)
Path(app.instance_path).mkdir(
    parents=True,
    exist_ok=True
)

db.init_app(app)

# Alohida PDF mikroxizmati manzili
PDF_SERVICE_URL = os.environ.get(
    "PDF_SERVICE_URL",
    "http://127.0.0.1:5001"
)


# =====================================================
# 2. YORDAMCHI FUNKSIYALAR
# =====================================================

def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in app.config["ALLOWED_EXTENSIONS"]
    )


def record_history(document, action, details=""):
    history = DocumentHistory(
        document=document,
        action=action,
        details=details
    )
    db.session.add(history)


# =====================================================
# 3. BOSH SAHIFA VA HUJJATLARNI QIDIRISH
# =====================================================

@app.route("/")
def index():
    search = request.args.get("q", "").strip()

    query = Document.query

    if search:
        pattern = f"%{search}%"

        query = query.filter(
            or_(
                Document.title.ilike(pattern),
                Document.document_number.ilike(pattern),
                Document.original_filename.ilike(pattern)
            )
        )

    documents = query.order_by(
        Document.uploaded_at.desc()
    ).all()

    return render_template(
        "index.html",
        documents=documents,
        search=search
    )


# =====================================================
# 4. HUJJATNI YUKLASH VA RO'YXATDAN O'TKAZISH
# =====================================================

@app.route("/upload", methods=["GET", "POST"])
def upload_document():

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        document_number = request.form.get(
            "document_number", ""
        ).strip()
        description = request.form.get(
            "description", ""
        ).strip()
        owner_name = request.form.get(
            "owner_name", ""
        ).strip()
        owner_email = request.form.get(
            "owner_email", ""
        ).strip().lower()

        file = request.files.get("file")

        if not all([
            title,
            document_number,
            owner_name,
            owner_email,
            file
        ]):
            flash(
                "Barcha majburiy maydonlarni to'ldiring.",
                "error"
            )
            return redirect(url_for("upload_document"))

        if not file.filename:
            flash("Yuklash uchun fayl tanlang.", "error")
            return redirect(url_for("upload_document"))

        if not allowed_file(file.filename):
            flash(
                "Faqat PDF, DOCX va TXT fayllari qabul qilinadi.",
                "error"
            )
            return redirect(url_for("upload_document"))

        if Document.query.filter_by(
            document_number=document_number
        ).first():
            flash(
                "Bu hujjat raqami avval ro'yxatdan o'tkazilgan.",
                "error"
            )
            return redirect(url_for("upload_document"))

        original_filename = secure_filename(file.filename)

        if not original_filename or "." not in original_filename:
            flash("Fayl nomi yaroqsiz.", "error")
            return redirect(url_for("upload_document"))

        extension = original_filename.rsplit(".", 1)[1].lower()
        stored_filename = f"{uuid.uuid4().hex}.{extension}"

        filepath = os.path.join(
            app.config["UPLOAD_FOLDER"],
            stored_filename
        )

        try:
            user = User.query.filter_by(
                email=owner_email
            ).first()

            if user is None:
                user = User(
                    full_name=owner_name,
                    email=owner_email
                )
                db.session.add(user)
                db.session.flush()
            else:
                user.full_name = owner_name

            file.save(filepath)

            document = Document(
                document_number=document_number,
                title=title,
                original_filename=original_filename,
                stored_filename=stored_filename,
                file_type=extension,
                description=description,
                owner=user
            )

            db.session.add(document)
            db.session.flush()

            record_history(
                document,
                "Ro'yxatdan o'tkazildi",
                "Hujjat tizimga yuklandi va ro'yxatdan o'tkazildi."
            )

            db.session.commit()

            flash(
                "Hujjat muvaffaqiyatli ro'yxatdan o'tkazildi.",
                "success"
            )

            return redirect(url_for("index"))

        except Exception:
            db.session.rollback()

            if os.path.exists(filepath):
                os.remove(filepath)

            app.logger.exception(
                "Hujjatni saqlashda xatolik"
            )

            flash(
                "Hujjatni saqlashda xatolik yuz berdi.",
                "error"
            )

            return redirect(url_for("upload_document"))

    return render_template("upload.html")


# =====================================================
# 5. HUJJATNING BATAFSIL MA'LUMOTLARI
# =====================================================

@app.route("/document/<int:document_id>")
def document_detail(document_id):
    document = db.get_or_404(Document, document_id)

    return render_template(
        "document_detail.html",
        document=document
    )


# =====================================================
# 6. ASL HUJJATNI YUKLAB OLISH
# =====================================================

@app.route("/document/<int:document_id>/download")
def download_document(document_id):
    document = db.get_or_404(Document, document_id)

    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        document.stored_filename,
        as_attachment=True,
        download_name=document.original_filename
    )


# =====================================================
# 7. PDF MIKROXIZMATI ORQALI KONVERTATSIYA
# =====================================================

@app.route(
    "/document/<int:document_id>/convert-pdf",
    methods=["POST"]
)
def convert_document_to_pdf(document_id):
    document = db.get_or_404(Document, document_id)

    filepath = os.path.join(
        app.config["UPLOAD_FOLDER"],
        document.stored_filename
    )

    if not os.path.isfile(filepath):
        flash("Hujjat fayli topilmadi.", "error")
        return redirect(
            url_for(
                "document_detail",
                document_id=document.id
            )
        )

    try:
        # Asosiy ilova PDF mikroxizmatiga REST API so'rovi yuboradi
        with open(filepath, "rb") as source_file:
            response = requests.post(
                f"{PDF_SERVICE_URL}/convert",
                files={
                    "file": (
                        document.original_filename,
                        source_file
                    )
                },
                timeout=60
            )

        if response.status_code != 200:
            app.logger.error(
                "PDF mikroxizmati xatosi: %s",
                response.text[:500]
            )

            flash(
                "PDF konvertatsiyasi amalga oshmadi.",
                "error"
            )

            return redirect(
                url_for(
                    "document_detail",
                    document_id=document.id
                )
            )

        # Xizmatdan qaytgan faylni tekshirish
        content_type = response.headers.get(
            "Content-Type", ""
        )

        if "application/pdf" not in content_type.lower():
            flash(
                "Mikroxizmat PDF faylini qaytarmadi.",
                "error"
            )

            return redirect(
                url_for(
                    "document_detail",
                    document_id=document.id
                )
            )

        pdf_filename = (
            Path(document.original_filename).stem + ".pdf"
        )

        record_history(
            document,
            "PDF formatiga aylantirildi",
            "PDF mikroxizmati REST API orqali chaqirildi."
        )

        db.session.commit()

        return send_file(
            BytesIO(response.content),
            mimetype="application/pdf",
            as_attachment=True,
            download_name=pdf_filename
        )

    except requests.RequestException:
        db.session.rollback()

        app.logger.exception(
            "PDF mikroxizmatiga ulanishda xatolik"
        )

        flash(
            "PDF xizmati ishlamayapti. "
            "5001-portdagi xizmatni tekshiring.",
            "error"
        )

        return redirect(
            url_for(
                "document_detail",
                document_id=document.id
            )
        )

    except Exception:
        db.session.rollback()

        app.logger.exception(
            "PDF konvertatsiyasida kutilmagan xatolik"
        )

        flash(
            "PDF konvertatsiyasida xatolik yuz berdi.",
            "error"
        )

        return redirect(
            url_for(
                "document_detail",
                document_id=document.id
            )
        )


# =====================================================
# 8. HUJJATNI O'CHIRISH
# =====================================================

@app.route(
    "/document/<int:document_id>/delete",
    methods=["POST"]
)
def delete_document(document_id):
    document = db.get_or_404(Document, document_id)

    filepath = os.path.join(
        app.config["UPLOAD_FOLDER"],
        document.stored_filename
    )

    try:
        db.session.delete(document)
        db.session.commit()

        if os.path.isfile(filepath):
            os.remove(filepath)

        flash("Hujjat o'chirildi.", "success")

    except Exception:
        db.session.rollback()

        app.logger.exception(
            "Hujjatni o'chirishda xatolik"
        )

        flash(
            "Hujjatni o'chirishda xatolik yuz berdi.",
            "error"
        )

    return redirect(url_for("index"))


# =====================================================
# 9. FAYL HAJMI CHEGARASI
# =====================================================

@app.errorhandler(413)
def file_too_large(error):
    flash(
        "Fayl hajmi 16 MB dan oshmasligi kerak.",
        "error"
    )

    return redirect(url_for("upload_document"))


# =====================================================
# 10. MA'LUMOTLAR BAZASINI YARATISH
# =====================================================

@app.cli.command("init-db")
def init_db():
    """Ma'lumotlar bazasi jadvallarini yaratadi."""

    with app.app_context():
        db.create_all()
        print(
            "Ma'lumotlar bazasi va jadvallar yaratildi."
        )


# =====================================================
# 11. ILOVANI ISHGA TUSHIRISH
# =====================================================

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", "5000")),
        debug=False
    )
