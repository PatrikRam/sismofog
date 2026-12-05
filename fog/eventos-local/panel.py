from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse


router = APIRouter()

DIRECTORIO = Path(__file__).resolve().parent


@router.get("/", include_in_schema=False)
def mostrar_panel():
    return FileResponse(
        DIRECTORIO / "static" / "index.html",
        media_type="text/html"
    )
