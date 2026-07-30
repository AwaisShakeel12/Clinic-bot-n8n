import os
import logging
import httpx
from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from dotenv import load_dotenv

from database import get_supabase, get_public_supabase
from auth import get_current_user

load_dotenv()

app = FastAPI(title="Clinic AI Chat")
templates = Jinja2Templates(directory="templates")

N8N_WEBHOOK = os.getenv("N8N_WEBHOOK")
if not N8N_WEBHOOK:
    raise ValueError("N8N_WEBHOOK environment variable is not set.")


# ─── AUTH PAGES ────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """Serve auth page."""
    return templates.TemplateResponse(name="auth.html", context={}, request=request)


@app.post("/api/auth/register")
async def register(payload: dict):
    email = payload.get("email", "").strip()
    password = payload.get("password", "")
    if not email or not password:
        raise HTTPException(status_code=400, detail="Email and password are required")
    sb = get_public_supabase()
    try:
        result = sb.auth.sign_up({"email": email, "password": password})
        if result.user and not result.session:
            return {"message": "Please verify your email before logging in."}
        return {"message": "Registration successful. Please check your email."}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/auth/login")
async def login(payload: dict):
    email = payload.get("email", "").strip()
    password = payload.get("password", "")
    if not email or not password:
        raise HTTPException(status_code=400, detail="Email and password are required")
    sb = get_public_supabase()
    try:
        result = sb.auth.sign_in_with_password({"email": email, "password": password})
        if result.session is None:
            raise HTTPException(status_code=401, detail="Invalid credentials")
        return {
            "access_token": result.session.access_token,
            "refresh_token": result.session.refresh_token,
            "user": {"id": str(result.user.id), "email": result.user.email}
        }
    except Exception as e:
        raise HTTPException(status_code=401, detail=str(e))


@app.post("/api/auth/reset-password")
async def reset_password(payload: dict):
    email = payload.get("email", "").strip()
    if not email:
        raise HTTPException(status_code=400, detail="Email is required")
    sb = get_public_supabase()
    try:
        sb.auth.reset_password_email(email)
        return {"message": "Password reset email sent. Check your inbox."}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/auth/logout")
async def logout(request: Request):
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header.split(" ", 1)[1]
        sb = get_public_supabase()
        try:
            sb.auth.sign_out(token)
        except Exception:
            pass
    return {"message": "Logged out successfully"}


# ─── CHAT PAGE (PROTECTED) ────────────────────────────────────

@app.get("/chat", response_class=HTMLResponse)
async def chat_page(request: Request):
    return templates.TemplateResponse(name="chat.html", context={}, request=request)


# ─── CHAT CRUD (ALL PROTECTED) ────────────────────────────────

@app.get("/api/chats")
async def list_chats(user: dict = Depends(get_current_user)):
    sb = get_supabase()
    result = sb.table("chats").select("*").eq("user_id", user["id"]).order("created_at", desc=True).execute()
    return {"chats": result.data}


@app.post("/api/chats")
async def create_chat(payload: dict, user: dict = Depends(get_current_user)):
    title = payload.get("title", "New Chat").strip() or "New Chat"
    sb = get_supabase()
    result = sb.table("chats").insert({"user_id": user["id"], "title": title}).execute()
    if not result.data:
        raise HTTPException(status_code=500, detail="Failed to create chat")
    return {"chat": result.data[0]}


@app.delete("/api/chats/{chat_id}")
async def delete_chat(chat_id: str, user: dict = Depends(get_current_user)):
    sb = get_supabase()
    sb.table("chats").delete().eq("id", chat_id).eq("user_id", user["id"]).execute()
    return {"message": "Chat deleted"}



@app.get("/api/chats/{chat_id}/messages")
async def get_messages(chat_id: str, user: dict = Depends(get_current_user)):
    sb = get_supabase()
    
    # Verify chat ownership
    chat = sb.table("chats").select("id").eq("id", chat_id).eq("user_id", user["id"]).execute()
    if not chat.data:
        raise HTTPException(status_code=404, detail="Chat not found")
        
    # FIX: Changed asc=True to desc=False. Python's Supabase client doesn't support "asc=True"
    result = sb.table("messages").select("*").eq("chat_id", chat_id).order("created_at", desc=False).execute()
    
    return {"messages": result.data}


@app.patch("/api/chats/{chat_id}/title")
async def update_chat_title(chat_id: str, payload: dict, user: dict = Depends(get_current_user)):
    title = payload.get("title", "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="Title is required")
    sb = get_supabase()
    sb.table("chats").update({"title": title}).eq("id", chat_id).eq("user_id", user["id"]).execute()
    return {"message": "Title updated"}


# ─── SEND MESSAGE + N8N PROXY ─────────────────────────────────

@app.post("/api/chats/{chat_id}/send")
async def send_message(chat_id: str, payload: dict, user: dict = Depends(get_current_user)):
    message = payload.get("message", "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    sb = get_supabase()

    # Verify chat ownership
    chat = sb.table("chats").select("id").eq("id", chat_id).eq("user_id", user["id"]).execute()
    if not chat.data:
        raise HTTPException(status_code=404, detail="Chat not found")

    # Save user message
    sb.table("messages").insert({
        "chat_id": chat_id, "role": "user", "content": message
    }).execute()

    # Call n8n webhook
    # ai_text = None
    # try:
    #     async with httpx.AsyncClient(timeout=120.0) as client:
    #         response = await client.post(
    #             N8N_WEBHOOK,
    #             json={"message": message},
    #             headers={"Content-Type": "application/json"}
    #         )

    # Call n8n webhook
    ai_text = None
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                N8N_WEBHOOK,
                # FIX: Send both "message" AND "chat_id" to n8n
                json={"message": message, "chat_id": chat_id},
                headers={"Content-Type": "application/json"}
            )
            response.raise_for_status()
            data = response.json()

            if isinstance(data, dict) and "response" in data:
                ai_text = data["response"]
            elif isinstance(data, dict) and "output" in data:
                ai_text = data["output"]
            elif isinstance(data, list) and len(data) > 0 and isinstance(data[0], dict):
                ai_text = data[0].get("output") or data[0].get("response") or data[0].get("text")
            elif isinstance(data, str):
                ai_text = data
            elif isinstance(data, dict) and "json" in data:
                inner = data["json"]
                if isinstance(inner, dict):
                    ai_text = inner.get("output") or inner.get("response") or inner.get("text")
                elif isinstance(inner, str):
                    ai_text = inner

            if ai_text is None:
                logging.warning(f"Unexpected n8n response: {data}")
                raise HTTPException(status_code=502, detail=f"Could not extract AI response. Raw: {str(data)[:200]}")

    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=e.response.status_code, detail=f"n8n error: {e.response.text[:300]}")
    except httpx.RequestError as e:
        raise HTTPException(status_code=503, detail=f"Failed to connect to n8n: {str(e)}")

    ai_text = str(ai_text)

    # Save AI response
    sb.table("messages").insert({
        "chat_id": chat_id, "role": "assistant", "content": ai_text
    }).execute()

    return {"response": ai_text}