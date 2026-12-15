from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI

from app.storage.db import init_db
from app.web.routes import router
from app.web.routes.admin_cjenik import router as admin_cjenik_router

DATA_DIR = Path("data")


def create_app(data_dir: str | Path = DATA_DIR) -> FastAPI:
    init_db(data_dir)
    app = FastAPI(title="Nadmetanja Ogulin")
    app.state.data_dir = str(data_dir)
    app.include_router(router)
    app.include_router(admin_cjenik_router)
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
