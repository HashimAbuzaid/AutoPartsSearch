from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Supabase project settings — get these from Supabase Dashboard > Settings > API
    SUPABASE_URL: str
    SUPABASE_SERVICE_ROLE_KEY: str  # server-side only, bypasses RLS, never expose to frontend

    PDF_BUCKET: str = "part-pdfs"
    IMAGE_BUCKET: str = "part-images"

    # OCR is triggered when pdfplumber extracts less than this many
    # characters of text per page (i.e. the page is likely a scanned image)
    OCR_TEXT_THRESHOLD_CHARS: int = 40

    # Below this confidence score, a part is flagged needs_review = true
    MIN_CONFIDENCE_AUTO_APPROVE: float = 0.85

    class Config:
        env_file = ".env"


settings = Settings()
