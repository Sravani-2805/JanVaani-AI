#!/usr/bin/env python3
"""JanVaani AI server.   python app.py   ->  http://127.0.0.1:5000"""
import os
import tempfile

from flask import Flask, jsonify, request, send_from_directory

from janvaani.classifier import load_classifier
from janvaani.config import Config
from janvaani.departments import DEPARTMENTS, LABELS, STATUSES
from janvaani.enrich import enrich, ollama_available
from janvaani.stt import WhisperSTT
from janvaani.store import Store


def create_app(cfg=None, classifier=None, stt=None):
    cfg = (cfg or Config()).ensure_dirs()
    store = Store(cfg.db_path)
    clf = classifier or load_classifier(cfg)
    stt = stt or WhisperSTT(cfg)
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024

    def scores_for(text):
        return [{"label": l, "score": round(s, 4)} for l, s in clf.predict(text)[:4]]

    @app.get("/")
    def home():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/api/meta")
    def meta():
        return jsonify(departments=DEPARTMENTS, labels=LABELS, statuses=STATUSES)

    @app.get("/api/health")
    def health():
        return jsonify(whisper={"ok": stt.available, "model": cfg.whisper_size, "error": stt.error},
                       classifier={"ok": True, "engine": clf.name},
                       ollama={"ok": ollama_available(cfg), "model": cfg.ollama_model})

    @app.post("/api/transcribe")
    def transcribe():
        if not stt.available:
            return jsonify(error="Whisper is not installed on the server. Type the complaint or use browser speech."), 501
        f = request.files.get("audio")
        if not f:
            return jsonify(error="No audio file received."), 400
        lang = request.form.get("language") or None
        suffix = os.path.splitext(f.filename or "")[1] or ".webm"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            f.save(tmp.name)
        try:
            return jsonify(stt.transcribe(tmp.name, lang))
        except Exception as e:
            return jsonify(error=f"Could not transcribe the audio: {e}"), 500
        finally:
            os.unlink(tmp.name)

    @app.post("/api/classify")
    def classify():
        text = (request.get_json(silent=True) or {}).get("text", "").strip()
        if len(text) < 3:
            return jsonify(scores=[])
        sc = scores_for(text)
        return jsonify(scores=sc, department=DEPARTMENTS[sc[0]["label"]]["dept"], engine=clf.name)

    @app.post("/api/complaint")
    def complaint():
        d = request.get_json(silent=True) or {}
        text = (d.get("text") or "").strip()
        if len(text) < 8:
            return jsonify(error="Please describe the problem in a few words (at least 8 characters)."), 400
        english = (d.get("english_text") or text).strip()
        sc = scores_for(english)
        cat = sc[0]["label"]
        fields, src = enrich(cfg, english, cat, use_llm=d.get("use_llm", True))
        rec = store.add({
            "source": d.get("source", "text"), "language": d.get("language") or "en",
            "transcript": text, "english_text": english, "category": cat, "confidence": sc[0]["score"],
            "scores": sc, "department": DEPARTMENTS[cat]["dept"], "priority": fields["priority"],
            "summary": fields["summary"], "location": fields["location"], "letter": fields["letter"],
            "enrich_source": src, "engine": clf.name})
        rec["sla_hours"] = DEPARTMENTS[cat]["sla_hours"]
        return jsonify(rec), 201

    @app.get("/api/complaints")
    def complaints():
        return jsonify(items=store.list(request.args.get("status"), request.args.get("category")))

    @app.patch("/api/complaints/<int:cid>")
    def update(cid):
        status = (request.get_json(silent=True) or {}).get("status")
        if status not in STATUSES:
            return jsonify(error="Unknown status."), 400
        rec = store.set_status(cid, status)
        return (jsonify(rec), 200) if rec else (jsonify(error="Not found."), 404)

    @app.get("/api/stats")
    def stats():
        return jsonify(store.stats())

    return app


if __name__ == "__main__":
    create_app().run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5000)), debug=False)
