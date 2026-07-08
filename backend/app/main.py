from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import search, admin

app = FastAPI(title="Auto Parts Spec Search API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",  # Vite dev server, if you ever use the npm-based frontend
        "http://localhost:5500",  # Python http.server default for the no-build frontend
        "http://127.0.0.1:5500",
    ],  # add your deployed frontend URL(s) here
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(search.router)
app.include_router(admin.router)


@app.get("/health")
def health():
    return {"status": "ok"}
