from supabase import create_client, Client
from app.config import settings

# Server-side client using the SERVICE ROLE key. This bypasses Row Level
# Security, so it must only ever run in this backend — never send this
# key to the frontend/browser.
supabase: Client = create_client(
    settings.SUPABASE_URL,
    settings.SUPABASE_SERVICE_ROLE_KEY,
)
