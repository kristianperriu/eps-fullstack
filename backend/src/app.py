# Prevent running this module directly; must be imported as backend.src.app
if __name__ == "__main__":
    import sys
    print(
        "This module is not intended to be run directly.\n"
        "Start the server with one of these commands from the project root:\n"
        "  - python backend/main.py\n"
        "  - python -m uvicorn backend.src.app:app --reload --host 0.0.0.0 --port 8000\n",
        file=sys.stderr,
    )
    sys.exit(1)

from fastapi import FastAPI, HTTPException, File, Query, UploadFile, Depends, Form, status, APIRouter
from .schemas import UserRead, UserCreate, UserUpdate
from .db import create_db_and_tables, get_async_session, User
from sqlalchemy.ext.asyncio import AsyncSession
from contextlib import asynccontextmanager
from sqlalchemy import select, update
import shutil
from fastapi.responses import ORJSONResponse
import os
import uuid
import tempfile
import io
import base64
from .users import auth_backend, fastapi_users, current_active_user
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from .api_model import ClusteringAPIModel
from omegaconf import OmegaConf
from pathlib import Path
from pydantic import BaseModel, Field
from typing import Optional, List

app = FastAPI(title="Unlearning Backend", version="1.0.0")

@app.on_event("startup")
async def _startup_create_db():
    """Ensure database schema exists on startup.

    Note: This calls create_db_and_tables() from db.py which currently drops and recreates
    tables on each start (intended for development). Adjust in production.
    """
    try:
        await create_db_and_tables()
        try:
            from .db import DB_PATH
            print(f"[DB] Using SQLite at: {DB_PATH}")
        except Exception:
            pass
        print("[DB] Schema ensured (tables created).")
    except Exception as e:
        # Don't crash startup, but log the error clearly
        print(f"[DB] Failed to ensure schema: {e!s}")


@app.on_event("startup")
async def _startup_check_datasets():
    """Log helpful warnings if expected dataset files are missing.

    This avoids hard-to-read 500s during first interaction with certain datasets
    (e.g., CelebA requires an attributes CSV in addition to embeddings).
    """
    try:
        PROJECT_ROOT = Path(__file__).resolve().parents[2]
        cfg_path = PROJECT_ROOT / "model" / "configs" / "dataset.yaml"
        cfg = OmegaConf.load(str(cfg_path))
    except Exception as e:
        print(f"[DATA] Skipping dataset checks (could not load config): {e!s}")
        return

    try:
        celeba = cfg.get("dataset", {}).get("celeba")
        if not celeba:
            return
        processed = (celeba.get("path", {}) or {}).get("processed", {})

        checks = {
            "CelebA embeddings NPY": PROJECT_ROOT / str(processed.get("embeddings", "")),
            "CelebA metadata CSV": PROJECT_ROOT / str(processed.get("metadata", "")),
        }

        missing = [name for name, path in checks.items() if not (path and path.exists())]
        if missing:
            for name, path in checks.items():
                print(f"[DATA] Check: {name}: {'OK' if path and path.exists() else 'MISSING'} -> {path}")
            print("[DATA] Warning: Some CelebA processed files are missing. Using dataset 'celeba' requires these 'processed' paths.")
            print("[DATA] Tip: Place files under model/src/data/celeba or update model/configs/dataset.yaml to correct locations.")
        else:
            print("[DATA] CelebA processed dataset files found.")
    except Exception as e:
        print(f"[DATA] CelebA file check failed: {e!s}")


# Simple request/response logger to help diagnose HTTP 405/other issues during development
@app.middleware("http")
async def log_requests(request, call_next):
    try:
        method = request.method
        url = str(request.url)
        if method == "OPTIONS":
            origin = request.headers.get("origin")
            acrm = request.headers.get("access-control-request-method")
            acrh = request.headers.get("access-control-request-headers")
            print(f"[HTTP] Incoming: {method} {url} | Origin={origin} ACRM={acrm} ACRH={acrh}")
        else:
            print(f"[HTTP] Incoming: {method} {url}")
    except Exception:
        pass
    response = await call_next(request)
    try:
        print(f"[HTTP] Response: {request.method} {request.url.path} -> {response.status_code}")
    except Exception:
        pass
    return response

#  CORS for local frontend development
_default_allowed_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]
_extra_allowed_origins = []
for env_key in ("FRONTEND_ORIGIN", "FRONTEND_ORIGIN_2"):
    value = os.getenv(env_key)
    if value:
        _extra_allowed_origins.append(value.rstrip("/"))

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_origins=_default_allowed_origins + _extra_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Router for profile management
profile_router = APIRouter()

@profile_router.get("/me", response_model=UserRead)
async def get_profile(
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session)
):
    """Current user's profile data."""
    return user

@profile_router.patch("/me", response_model=UserRead)
async def update_profile(
    profile_update: UserUpdate,
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session)
):
    """Update current user's profile data."""
    # Filter out None values from the update data
    update_data = {k: v for k, v in profile_update.model_dump().items() if v is not None}

    if not update_data:
        return user

    # Update user in database
    query = (
        update(User)
        .where(User.id == user.id)
        .values(**update_data)
        .returning(User)
    )

    result = await session.execute(query)
    updated_user = result.scalar_one()
    await session.commit()

    return updated_user

# auth routers
app.include_router(
    fastapi_users.get_auth_router(auth_backend),
    prefix="/auth/jwt",
    tags=["auth"],
)

app.include_router(
    fastapi_users.get_register_router(UserRead, UserCreate),
    prefix="/auth",
    tags=["auth"],
)

app.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["users"],
)

# Include the profile router
app.include_router(
    profile_router,
    prefix="/profile",
    tags=["profile"],
)

# Router for model interaction
model_interaction_router = APIRouter()

# In-memory store for user model instances and params
user_model_instances = {}
user_model_params = {}

@model_interaction_router.post("/interact/set_params")
async def set_model_params(
    n_iter: int = Query(..., description="Number of iterations for clustering (required)"),
    eps: float = Query(..., ge=0.0, le=1.0, description="Epsilon parameter (required; must be 0≤eps≤1)"),
    dataset_name: str = Query(..., description="Dataset name (required)"),
    n_clusters: int | None = Query(None, description="Override number of clusters/centroids K (optional)"),
    limit: int | None = Query(None, description="Optional limit on number of data points to load (subsample)."),
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session)
):
    # Validate dataset exists in YAML config
    try:
        # Resolve dataset config from project root (../../model/configs/dataset.yaml)
        PROJECT_ROOT = Path(__file__).resolve().parents[2]
        cfg_path = PROJECT_ROOT / "model" / "configs" / "dataset.yaml"
        cfg = OmegaConf.load(str(cfg_path))
        available = list(cfg.dataset.keys())
        if dataset_name not in available:
            return JSONResponse(status_code=400, content={"detail": f"Unknown dataset '{dataset_name}'. Available: {', '.join(available)}"})
    except Exception as e:
        return JSONResponse(status_code=500, content={"detail": f"Failed to load dataset config: {str(e)}"})

    params = {
        "n_iter": n_iter,
        "eps": eps,
        "dataset_name": dataset_name,
    }
    # include optional limit if provided
    if limit is not None:
        if int(limit) <= 0:
            return JSONResponse(status_code=400, content={"detail": "limit must be > 0 when provided."})
        params["limit"] = int(limit)
    # include optional n_clusters if provided
    if n_clusters is not None:
        if int(n_clusters) <= 0:
            return JSONResponse(status_code=400, content={"detail": "n_clusters must be > 0 when provided."})
        params["n_clusters"] = int(n_clusters)

    user_model_params[user.id] = params
    try:
        user_model_instances[user.id] = ClusteringAPIModel(**params)
    except FileNotFoundError as e:
        return JSONResponse(status_code=400, content={"detail": f"Dataset file missing: {str(e)}"})
    except ValueError as e:
        return JSONResponse(status_code=400, content={"detail": str(e)})
    except Exception as e:
        # Fallback with explicit message to aid debugging without a generic 500
        return JSONResponse(status_code=500, content={"detail": f"Failed to initialize model: {e!s}"})
    return {"message": "Model parameters set.", "params": params}

@model_interaction_router.post("/interact/train")
async def train_model(
    include_X: bool = Query(False, description="If true include processed X in the response"),
    x_limit: int | None = Query(None, description="Optional max rows of X to include when include_X is true"),
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session)
):
    if user.id not in user_model_instances:
        return JSONResponse(status_code=400, content={"detail": "Set model parameters first."})
    model = user_model_instances[user.id]
    # Fit the model (no automatic deletions)
    model.fit_model()

    # Retrieve deletion-efficient data (centroids/assignments/loss)
    if hasattr(model, "get_del_eff_data"):
        data = model.get_del_eff_data()
    else:
        data = {
            "del_eff_centroids": model.del_eff_centroids,
            "del_eff_assignments": model.del_eff_assignments,
            "del_eff_loss": model.del_eff_loss,
        }

    if isinstance(data, dict) and "detail" in data:
        return JSONResponse(status_code=500, content={"detail": data.get("detail")})

    # Optionally include X in the response
    if include_X:
        try:
            X = getattr(model, "X", None)
            if X is None:
                data["X"] = None
            else:
                if isinstance(x_limit, int) and x_limit > 0:
                    rows = int(min(x_limit, getattr(X, "shape", (0,))[0]))
                    X_subset = X[:rows]
                else:
                    X_subset = X
                data["X"] = X_subset.tolist() if hasattr(X_subset, "tolist") else [list(r) for r in X_subset]
        except Exception as e:
            return JSONResponse(status_code=500, content={"detail": f"Failed to include X after train: {e!s}"})

    return {"message": "Model trained.", "is_trained": model.is_trained, **data}


@model_interaction_router.get("/interact/del-eff-data")
async def get_del_eff_data(
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session),
    include_X: bool = Query(False, description="If true include the processed feature matrix X in the response (may be large)."),
    x_limit: int | None = Query(None, description="Optional max number of rows of X to include when include_X is true."),
):
    if user.id not in user_model_instances:
        return JSONResponse(status_code=400, content={"detail": "Set model parameters first."})
    model = user_model_instances[user.id]
    if not model.is_trained:
        return JSONResponse(status_code=400, content={"detail": "Train the model first."})
    # Use model-provided serializer to ensure JSON-serializable primitives
    if hasattr(model, "get_del_eff_data"):
        data = model.get_del_eff_data()
    else:
        data = {
            "del_eff_centroids": model.del_eff_centroids,
            "del_eff_assignments": model.del_eff_assignments,
            "del_eff_loss": model.del_eff_loss,
            "X": model.X
        }

    if isinstance(data, dict) and "detail" in data:
        return JSONResponse(status_code=400, content=data)

    # Optionally include model.X (converted to nested lists). Keep this explicit
    # because X can be large and is a numpy array (not JSON serializable by default).
    if include_X:
        try:
            X = getattr(model, "X", None)
            if X is None:
                data["X"] = None
            else:
                # apply optional limit to number of rows
                if isinstance(x_limit, int) and x_limit > 0:
                    rows = int(min(x_limit, getattr(X, "shape", (0,))[0]))
                    X_subset = X[:rows]
                else:
                    X_subset = X
                # convert numpy arrays to nested lists
                if hasattr(X_subset, "tolist"):
                    data["X"] = X_subset.tolist()
                else:
                    data["X"] = [list(r) for r in X_subset]
        except Exception as e:
            # If conversion fails, return a detail instead of raising an encoder error
            return JSONResponse(status_code=500, content={"detail": f"Failed to include X: {e!s}"})

    return data


class DeleteClickPayload(BaseModel):
    index: Optional[int] = Field(default=None, description="Index of the point to delete in current X")
    coords: Optional[List[float]] = Field(default=None, description="3D coordinates (x,y,z) in PCA space of the clicked point")


@model_interaction_router.post("/interact/delete-click")
async def delete_click(
    payload: DeleteClickPayload,
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session),
    include_X: bool = Query(False, description="If true include the processed feature matrix X in the response (may be large)."),
    x_limit: int | None = Query(None, description="Optional max number of rows of X to include when include_X is true."),
):
    if user.id not in user_model_instances:
        return JSONResponse(status_code=400, content={"detail": "Set model parameters first."})
    model = user_model_instances[user.id]
    if not model.is_trained:
        return JSONResponse(status_code=400, content={"detail": "Train the model first."})

    deleted_index: Optional[int] = None
    try:
        if payload.index is not None:
            deleted_index = int(payload.index)
            del_eff_data = model.delete_by_index(deleted_index)
        elif payload.coords is not None:
            deleted_index, del_eff_data = model.delete_nearest(payload.coords)
        else:
            return JSONResponse(status_code=400, content={"detail": "Provide either 'index' or 'coords' to delete a point."})
    except Exception as e:
        return JSONResponse(status_code=400, content={"detail": f"Deletion failed: {str(e)}"})

    # Optionally include X in the response, mirroring the getter behavior
    if include_X:
        try:
            X = getattr(model, "X", None)
            if X is None:
                del_eff_data["X"] = None
            else:
                if isinstance(x_limit, int) and x_limit > 0:
                    rows = int(min(x_limit, getattr(X, "shape", (0,))[0]))
                    X_subset = X[:rows]
                else:
                    X_subset = X
                del_eff_data["X"] = X_subset.tolist() if hasattr(X_subset, "tolist") else [list(r) for r in X_subset]
        except Exception as e:
            return JSONResponse(status_code=500, content={"detail": f"Failed to include X: {e!s}"})

    return {"deleted_index": deleted_index, **del_eff_data}


@model_interaction_router.post("/interact/reset")
async def reset_model(
    reuse_params: bool = Query(True, description="If true, reinitialize a fresh model using the last saved parameters; if false, clear model and params so you must call set_params again."),
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session),
):
    """Reset the user's model state.

    - When reuse_params=true (default): replaces the current model instance with a new, untrained instance built from the last saved set_params. Useful for a quick reset to the dataset's initial state without re-sending params.
    - When reuse_params=false: clears both the model instance and saved params; you must call set_params before training.
    """
    if reuse_params:
        params = user_model_params.get(user.id)
        if not params:
            return JSONResponse(status_code=400, content={"detail": "No saved parameters found. Call set_params first or set reuse_params=false to clear state."})
        try:
            user_model_instances[user.id] = ClusteringAPIModel(**params)
        except ValueError as e:
            return JSONResponse(status_code=400, content={"detail": str(e)})
        return {"message": "Model reset with existing parameters.", "params": params}
    else:
        # Clear model and params entirely
        if user.id in user_model_instances:
            try:
                del user_model_instances[user.id]
            except Exception:
                pass
        if user.id in user_model_params:
            try:
                del user_model_params[user.id]
            except Exception:
                pass
        return {"message": "Model and parameters cleared. Call set_params to configure a new model."}




# Include the model interaction router
app.include_router(
    model_interaction_router,
    prefix="/models",
    tags=["models"]
    
)

# For development: remove this in production
@app.get("/train-mnist")
async def train_mnist():
    """Train the model on the MNIST dataset (for development/testing)."""
    try:
        from .api_model import ClusteringAPIModel
        m = ClusteringAPIModel(dataset_name="mnist", n_iter=10, eps=0.5, limit=100)
        m.fit_model()
        return {"message": "Trained on MNIST", "del_eff_loss": m.del_eff_loss}
    except Exception as e:
        return JSONResponse(status_code=500, content={"detail": f"Training failed: {str(e)}"})


# Helpful hint when someone tries to run this file directly
if __name__ == "__main__":
    import sys
    print(
        "This module is not intended to be run directly.\n"
        "Start the server with one of these commands from the project root:\n"
        "  - python backend/main.py\n"
        "  - python -m uvicorn backend.src.app:app --reload --host 0.0.0.0 --port 8000\n",
        file=sys.stderr,
    )
    sys.exit(1)


