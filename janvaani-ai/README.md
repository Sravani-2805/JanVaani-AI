# JanVaani AI

Voice-first civic complaint assistant. A citizen speaks (or types) a complaint in their own language;
**Whisper** turns it into text, **BERT** works out which department it belongs to, and **Ollama**
(a local LLM, no API key) writes a summary, a priority and a formal letter. Every complaint is
registered with a reference number and can be tracked.

**Stack:** Whisper (faster-whisper) · BERT (Hugging Face) · Ollama · Flask · SQLite · vanilla JS

## Features
- Record in English, Hindi, Telugu, Tamil, Kannada, Marathi or Bengali (or let Whisper auto-detect)
- Non-English speech is also translated to English for routing; the original text is kept
- Live "likely department" bars while you speak or type
- 8 departments: electricity, water, roads, sanitation, drainage, transport, public health, public safety
- Ollama drafts the summary, priority (low to critical), location and a letter to the department
- Tracking page for officers (change status) and an insights page with charts
- Works in stages: with only Flask installed, typing complaints already works (offline classifier and built-in drafting). Whisper, BERT and Ollama each switch on as you add them, and the status dots in the header show which are active.

## Quick start (works immediately)
```bash
python -m venv venv
venv\Scripts\activate             # Windows   (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt
python app.py                     # open http://127.0.0.1:5000
```

## Turn on voice (Whisper)
```bash
pip install -r requirements-ml.txt
```
The first recording downloads the model (`small` by default). Set `WHISPER_MODEL=tiny` for speed or
`medium` for better Telugu/Hindi accuracy. A GPU is optional (`WHISPER_DEVICE=cuda`).
Without Whisper, Chrome/Edge browser speech recognition is used as a fallback.

## Turn on Ollama
```bash
ollama pull llama3.2              # install Ollama from https://ollama.com first
```
Any model works: `set OLLAMA_MODEL=mistral`. If Ollama is not running, the app writes the letter with built-in templates.

## Train BERT
```bash
python train_bert.py                                          # bert-base-uncased
python train_bert.py --base bert-base-multilingual-cased      # better for mixed languages
python train_bert.py --csv my_complaints.csv                  # your own data (text,label)
```
The model is saved to `models/bert-complaints` and picked up automatically on the next start.
The included `data/complaints_seed.csv` is a small starter set (100 sentences). For good accuracy
add real, labelled complaints from your area; the more variety, the better.

## API
| Endpoint | Purpose |
|---|---|
| `POST /api/transcribe` | audio file -> text, language, English translation |
| `POST /api/classify` | text -> intent scores |
| `POST /api/complaint` | register: classify, route, enrich with Ollama, store |
| `GET /api/complaints`, `PATCH /api/complaints/<id>` | list, update status |
| `GET /api/stats`, `GET /api/health` | insights, component status |

## Tests
`python -m unittest discover -s tests -v` (no Whisper, BERT or Ollama needed)

## Notes
- Microphone access needs `localhost` or HTTPS.
- Department names are generic. Edit `janvaani/departments.py` to match your city's offices and response targets.
- This is a prototype: it does not submit anything to a real government system. Hook `POST /api/complaint` into your own workflow to do that.
