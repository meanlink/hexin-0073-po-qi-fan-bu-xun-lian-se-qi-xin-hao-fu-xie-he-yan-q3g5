from fastapi import APIRouter
from domain import deck_routes, read_routes, rearrangement_routes

router = APIRouter()
router.include_router(deck_routes.router)
router.include_router(read_routes.router)
router.include_router(rearrangement_routes.router)
