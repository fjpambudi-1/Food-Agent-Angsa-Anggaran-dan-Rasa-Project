"""FastAPI dependency providers."""

from app.database import get_pool
from app.repository import FoodRepository


def get_repo() -> FoodRepository:
    """Sediakan instance FoodRepository berbasis connection pool."""
    return FoodRepository(get_pool())
