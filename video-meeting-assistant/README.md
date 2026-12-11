# Frame Notes — Video & Meeting Assistant

A small Python/FastAPI + LangChain starter app that accepts an audio/video recording or a pasted transcript, creates a transcript and structured notes, then answers questions using retrieved transcript excerpts. The notes can preserve Hindi/English code-switching, use Devanagari Hindi, English, or Roman Hinglish.

## Requirements

- Python 3.10+
- An OpenAI API key with access to speech-to-text, chat, and embeddings models
- FFmpeg is **not required by this starter** because the speech API accepts the supported media files directly. Add FFmpeg if you later need audio extraction, normalization, or chunking for larger uploads.

## Run locally

From this folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Put your API key in `.env`, then start the server:

```powershell
uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). API docs are at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

## How it works

- `POST /api/transcribe` sends an uploaded audio/video file to the transcription API, asks LangChain for title, summary, key points, decisions, and action items, then creates a searchable vector store.
- `POST /api/analyze-transcript` runs the notes and search flow on text supplied by the user. This is also the path for pasted YouTube captions/transcripts.
- `POST /api/ask` retrieves relevant transcript chunks with LangChain embeddings and asks the chat model to answer only from those excerpts. The answer cites excerpt numbers; this version does not claim precise timestamps.
- `DELETE /api/sessions/{media_id}` removes the in-memory session.

## YouTube links

This starter does not download arbitrary YouTube videos. The official YouTube captions download API requires authorization from someone allowed to edit the video captions. For now, users can upload media they have permission to use or paste captions/transcript text. Add an official/authorized transcript integration only when you have the correct access and rights.

## Prototype limits and next steps

- Upload limit defaults to 25 MB to match the transcription request limit. Increase the product's maximum duration with direct-to-object-storage uploads, FFmpeg audio extraction, chunking, and background workers.
- Sessions and vector stores are in process memory and disappear when the server restarts. Before deployment, add authentication, a persistent database/vector store, private object storage, per-user authorization, rate limits, retention/deletion controls, and background jobs.
- Excerpt numbers are not timestamps. For precise click-to-seek answers, use a transcription workflow that provides timestamped segments and store each segment's start/end time as vector metadata.
- Transcription quality varies with noise, accents, and Hindi/English switching. Evaluate the providers against representative Hindi/Hinglish recordings and let people correct the transcript.
- Treat meeting recordings as sensitive: get appropriate consent and avoid retaining the raw recording longer than needed.

## Main stack

FastAPI, LangChain, LangChain OpenAI integration, OpenAI speech-to-text/chat/embeddings, in-memory vector search, and a static HTML/CSS/JavaScript front end.
