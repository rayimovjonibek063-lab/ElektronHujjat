
import io
import os
from pathlib import Path
from xml.sax.saxutils import escape

from flask import Flask, request, jsonify, send_file
from docx import Document as WordDocument
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

ALLOWED_EXTENSIONS = {"docx", "txt", "pdf"}


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "service": "PDF Conversion Microservice"
    })


@app.route("/convert", methods=["POST"])
def convert_document():
    file = request.files.get("file")

    if not file or not file.filename:
        return jsonify({"error": "Fayl yuborilmadi"}), 400

    filename = secure_filename(file.filename)
    extension = Path(filename).suffix.lower().lstrip(".")

    if extension not in ALLOWED_EXTENSIONS:
        return jsonify({"error": "Faqat PDF, DOCX va TXT fayllari"}), 400

    try:
        if extension == "pdf":
            return send_file(
                io.BytesIO(file.read()),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=Path(filename).stem + ".pdf"
            )

        if extension == "docx":
            document = WordDocument(file.stream)
            lines = [p.text for p in document.paragraphs]
        else:
            lines = file.read().decode("utf-8-sig").splitlines()

        output = io.BytesIO()
        pdf = SimpleDocTemplate(output, pagesize=A4)
        styles = getSampleStyleSheet()
        story = [
            Paragraph("Elektron hujjat", styles["Title"]),
            Spacer(1, 20)
        ]

        for line in lines:
            if line.strip():
                story.append(
                    Paragraph(escape(line), styles["BodyText"])
                )
                story.append(Spacer(1, 8)) 

        if not lines:
            story.append(Paragraph("Bo'sh hujjat", styles["BodyText"]))

        pdf.build(story)
        output.seek(0)

        return send_file(
            output,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=Path(filename).stem + ".pdf"
        )

    except Exception:
        app.logger.exception("PDF konvertatsiyasi xatosi")
        return jsonify({"error": "Faylni aylantirishda xatolik"}), 500


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PDF_SERVICE_PORT", "5001")),
        debug=False
    )

