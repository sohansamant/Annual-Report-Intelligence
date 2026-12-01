"""Model access layer.

Import from here rather than from a provider module directly:

    from app.models import getLLM, loadEmbeddingModel
"""

from app.models.manager import (
    FACTORY_REGISTRY,
    PLANNED_PROVIDERS,
    ModelManager,
    get_manager,
    getLLM,
    loadEmbeddingModel
)
from app.models.modelProviderFactory import (
    ModelProviderFactory,
    ProviderNotAvailableError,
)

__all__ = [
    "FACTORY_REGISTRY",
    "PLANNED_PROVIDERS",
    "ModelManager",
    "ModelProviderFactory",
    "ProviderNotAvailableError",
    "getLLM",
    "get_manager",
    "loadEmbeddingModel",
]
