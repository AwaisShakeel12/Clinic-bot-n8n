import os
from supabase import create_client, Client
from dotenv import load_dotenv

load_dotenv()

_supabase: Client | None = None


def get_supabase() -> Client:
    """Get or create Supabase client singleton."""
    global _supabase
    if _supabase is None:
        url = os.getenv("SUPABASE_URL")
        key = os.getenv("SUPABASE_SECRET_KEY")
        if not url or not key:
            raise ValueError("SUPABASE_URL and SUPABASE_SECRET_KEY must be set in .env")
        _supabase = create_client(url, key)
    return _supabase


def get_public_supabase() -> Client:
    """Get Supabase client with publishable key (for auth operations)."""
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY")
    if not url or not key:
        raise ValueError("SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY must be set in .env")
    return create_client(url, key)