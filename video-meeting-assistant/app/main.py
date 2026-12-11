from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pydantic import BaseModel, Field

load_dotenv()

APP_DIR = Path(__file__).parent
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "25")) * 1024 * 1024
ALLOWED_EXTENSIONS = {".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".wav", ".webm", ".ogg", ".flac"}

app = FastAPI(title="Video & Meeting Notes", version="0.1.0")
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")


class MeetingNotes(BaseModel):
    title: str = Field(description="A short, specific title for this recording")
    summary: str = Field(description="A concise summary in the requested language/style")
    key_points: list[str] = Field(description="The most important points discussed")
    decisions: list[str] = Field(description="Decisions explicitly made; empty if none")
    action_items: list[str] = Field(description="Tasks with an owner or deadline when stated")


class AnalyzeRequest(BaseModel):
    transcript: str = Field(min_length=20, max_length=250_000)
    language_style: str = "Preserve the language mix; write Hindi in Devanagari and keep English terms in English."


class AskRequest(BaseModel):
    media_id: str
    question: str = Field(min_length=2, max_length=2000)


class MediaSession:
    def __init__(self, transcript: str, notes: MeetingNotes, store: InMemoryVectorStore):
        self.transcript = transcript
        self.notes = notes
        self.store = store


SESSIONS: dict[str, MediaSession] = {}


def openai_key_configured() -> bool:
    return bool(os.getenv("OPENAI_API_KEY"))


def get_llm() -> ChatOpenAI:
    if not openai_key_configured():
        raise HTTPException(status_code=503, detail="Set OPENAI_API_KEY in your .env file first.")
    return ChatOpenAI(model=os.getenv("CHAT_MODEL", "gpt-4.1-mini"), temperature=0)


def analyze_transcript(transcript: str, language_style: str) -> MeetingNotes:
    prompt = ChatPromptTemplate.from_messages([
        ("system", """You turn transcripts into useful, accurate notes. Use only what the transcript supports.
Do not invent names, decisions, owners, dates, or facts. If a field is not present, return an empty list.
The transcript may switch between Hindi and English (Hinglish). Follow this output preference: {language_style}
Suggest a concise meeting or video title based on the actual content."""),
        ("human", "Transcript:\n{transcript}"),
    ])
    chain = prompt | get_llm().with_structured_output(MeetingNotes)
    return chain.invoke({"transcript": transcript, "language_style": language_style})


def make_vector_store(transcript: str) -> InMemoryVectorStore:
    splitter = RecursiveCharacterTextSplitter(chunk_size=1200, chunk_overlap=180)
    pieces = splitter.split_text(transcript)
    docs = [Document(page_content=text, metadata={"excerpt": i + 1}) for i, text in enumerate(pieces)]
    embeddings = OpenAIEmbeddings(model=os.getenv("EMBEDDING_MODEL", "text-embedding-3-small"))
    return InMemoryVectorStore.from_documents(docs, embeddings)


def create_session(transcript: str, notes: MeetingNotes) -> str:
    if not transcript.strip():
        raise HTTPException(status_code=422, detail="The transcript is empty.")
    store = make_vector_store(transcript)
    media_id = str(uuid.uuid4())
    SESSIONS[media_id] = MediaSession(transcript, notes, store)
    return media_id


@app.get("/")
async def home() -> FileResponse:
    return FileResponse(APP_DIR / "static" / "index.html")


@app.get("/api/health")
async def health() -> dict[str, str | bool]:
    return {"status": "ok", "api_key_configured": openai_key_configured()}


@app.post("/api/transcribe")
async def transcribe(
    file: UploadFile = File(...),
    language_style: str = Form("Preserve the language mix; write Hindi in Devanagari and keep English terms in English."),
) -> dict:
    if not openai_key_configured():
        raise HTTPException(status_code=503, detail="Set OPENAI_API_KEY in your .env file first.")
    suffix = Path(file.filename or "recording").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Upload an audio or video file such as MP4, MP3, WAV, M4A, or WebM.")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"File is too large. The current limit is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    try:
        from openai import OpenAI

        client = OpenAI()
        transcription = client.audio.transcriptions.create(
            model=os.getenv("TRANSCRIPTION_MODEL", "gpt-transcribe"),
            file=(file.filename or f"recording{suffix}", content, file.content_type or "application/octet-stream"),
            response_format="text",
            prompt="Transcribe faithfully. The speakers may switch between Hindi and English (Hinglish). Preserve spoken words and names; do not translate.",
        )
        transcript = str(transcription).strip()
        notes = analyze_transcript(transcript, language_style)
        media_id = create_session(transcript, notes)
        return {"media_id": media_id, "transcript": transcript, "notes": notes.model_dump()}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Processing failed: {exc}") from exc
    finally:
        await file.close()


@app.post("/api/analyze-transcript")
async def analyze_existing_transcript(request: AnalyzeRequest) -> dict:
    try:
        notes = analyze_transcript(request.transcript, request.language_style)
        media_id = create_session(request.transcript, notes)
        return {"media_id": media_id, "transcript": request.transcript, "notes": notes.model_dump()}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Analysis failed: {exc}") from exc


@app.post("/api/ask")
async def ask(request: AskRequest) -> dict:
    session = SESSIONS.get(request.media_id)
    if session is None:
        raise HTTPException(status_code=404, detail="This recording session expired. Upload or analyze it again.")
    try:
        matches = await session.store.asimilarity_search(request.question, k=5)
        context = "\n\n".join(
            f"[Excerpt {doc.metadata.get('excerpt', '?')}] {doc.page_content}" for doc in matches
        )
        prompt = ChatPromptTemplate.from_messages([
            ("system", """Answer using only the transcript excerpts below. If they do not contain the answer, say so clearly.
Keep the language of the user's question unless they request another language. Cite supporting material as [Excerpt N].
Do not make up timestamps; this prototype has excerpt references rather than word-level timestamps.

Transcript excerpts:\n{context}"""),
            ("human", "{question}"),
        ])
        response = await (prompt | get_llm()).ainvoke({"context": context, "question": request.question})
        return {"answer": response.content, "sources": [doc.metadata.get("excerpt") for doc in matches]}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Question answering failed: {exc}") from exc


@app.delete("/api/sessions/{media_id}")
async def delete_session(media_id: str) -> dict[str, bool]:
    SESSIONS.pop(media_id, None)
    return {"deleted": True}
