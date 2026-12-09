import json
import os
import secrets
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from rdkit import Chem

APP_VERSION = "0.1.0"
CONFIG_PATH = Path(os.getenv("AIZYNTH_CONFIG", "./data/config.yml")).resolve()
API_KEY = os.getenv("RETROSYNTHESIS_API_KEY", "")
MAX_REQUEST_SECONDS = int(os.getenv("RETRO_REQUEST_TIMEOUT_SECONDS", "240"))
MAX_ROUTES_LIMIT = int(os.getenv("RETRO_MAX_ROUTES", "5"))

app = FastAPI(
    title="AI Medicine Design Lab - AiZynthFinder API",
    version=APP_VERSION,
    description="Experimental API wrapper around the AiZynthFinder CLI.",
)
bearer = HTTPBearer(auto_error=False)
_engine_lock = threading.Lock()


class PredictRequest(BaseModel):
    molecule_id: str = Field(min_length=1, max_length=128)
    smiles: str = Field(min_length=1, max_length=4000)
    max_routes: int = Field(default=5, ge=1, le=10)


def require_api_key(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
):
    if not API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Server authentication is not configured. Set RETROSYNTHESIS_API_KEY.",
        )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Bearer token required.")
    if not secrets.compare_digest(credentials.credentials, API_KEY):
        raise HTTPException(status_code=401, detail="Invalid API key.")
    return True


def _json_safe(value: Any):
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            pass
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if pd.isna(value) if not isinstance(value, (dict, list, tuple)) else False:
        return None
    return value


@app.get("/")
def root():
    return {
        "service": "AI Medicine Design Lab - AiZynthFinder",
        "version": APP_VERSION,
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health")
def health():
    try:
        import aizynthfinder  # noqa: F401
        package_installed = True
    except Exception:
        package_installed = False

    config_exists = CONFIG_PATH.is_file()
    cli_exists = subprocess.run(
        ["sh", "-lc", "command -v aizynthcli >/dev/null 2>&1"],
        capture_output=True,
        check=False,
    ).returncode == 0

    ready = bool(package_installed and config_exists and cli_exists)
    return {
        "status": "ready" if ready else "not_ready",
        "service": "aizynthfinder",
        "package_installed": package_installed,
        "config_file_present": config_exists,
        "cli_available": cli_exists,
        "engine_search_verified": False,
        "note": (
            "Readiness checks confirm installation and config presence only. "
            "A real prediction is required to verify model and stock loading."
        ),
    }


@app.post("/retro/predict")
def predict(request: PredictRequest, _auth: bool = Depends(require_api_key)):
    if not CONFIG_PATH.is_file():
        raise HTTPException(
            status_code=503,
            detail=f"AiZynthFinder config not found at {CONFIG_PATH}",
        )

    mol = Chem.MolFromSmiles(request.smiles)
    if mol is None:
        raise HTTPException(status_code=422, detail="Invalid SMILES structure.")

    canonical_smiles = Chem.MolToSmiles(mol, canonical=True)

    # AiZynthFinder's CLI supports file input and JSON output. A single-line
    # input file makes the CLI return its structured table output.
    with _engine_lock:
        with tempfile.TemporaryDirectory(prefix="aimdl-retro-") as temp_dir:
            workdir = Path(temp_dir)
            smiles_file = workdir / "target.smi"
            output_file = workdir / "result.json"
            smiles_file.write_text(canonical_smiles + "\n", encoding="utf-8")

            command = [
                "aizynthcli",
                "--config", str(CONFIG_PATH),
                "--smiles", str(smiles_file),
                "--output", str(output_file),
                "--nproc", "1",
            ]

            try:
                completed = subprocess.run(
                    command,
                    cwd=str(workdir),
                    capture_output=True,
                    text=True,
                    timeout=MAX_REQUEST_SECONDS,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                raise HTTPException(
                    status_code=504,
                    detail=f"Retrosynthesis exceeded {MAX_REQUEST_SECONDS} seconds.",
                )

            if completed.returncode != 0:
                # Avoid returning potentially sensitive server paths or full logs.
                detail = (completed.stderr or completed.stdout or "AiZynthFinder failed")[-2500:]
                raise HTTPException(
                    status_code=502,
                    detail={"message": "AiZynthFinder execution failed", "diagnostic": detail},
                )

            if not output_file.exists():
                raise HTTPException(
                    status_code=502,
                    detail="AiZynthFinder completed but did not create the expected JSON output.",
                )

            try:
                frame = pd.read_json(output_file, orient="table")
                if frame.empty:
                    raise ValueError("AiZynthFinder returned an empty result table.")
                row = frame.iloc[0].to_dict()
            except Exception as exc:
                raise HTTPException(
                    status_code=502,
                    detail=f"Could not parse AiZynthFinder output: {type(exc).__name__}",
                )

            trees = row.get("trees", [])
            if not isinstance(trees, list):
                trees = []

            route_scores = row.get("top_scores", [])
            if isinstance(route_scores, str):
                route_scores = [x for x in route_scores.split(",") if x.strip()]
            if not isinstance(route_scores, list):
                route_scores = []

            routes = []
            for index, tree in enumerate(trees[: request.max_routes]):
                score = route_scores[index] if index < len(route_scores) else None
                routes.append({
                    "route_number": index + 1,
                    "score": _json_safe(score),
                    "reaction_tree": _json_safe(tree),
                })

            stats_keys = [
                "search_time", "first_solution_time", "first_solution_iteration",
                "number_of_nodes", "max_transforms", "number_of_routes",
                "number_of_solved_routes", "top_score", "is_solved",
                "number_of_steps", "number_of_precursors",
                "number_of_precursors_in_stock", "precursors_in_stock",
                "precursors_not_in_stock", "precursors_availability",
                "policy_used_counts", "stock_info",
            ]
            statistics = {
                key: _json_safe(row.get(key))
                for key in stats_keys
                if key in row
            }

            return {
                "molecule_id": request.molecule_id,
                "status": "completed",
                "engine": "AiZynthFinder",
                "engine_version": APP_VERSION,
                "input_smiles": request.smiles,
                "canonical_smiles": canonical_smiles,
                "statistics": statistics,
                "routes": routes,
                "route_count_returned": len(routes),
                "limitations": [
                    "Routes are computational predictions, not experimental proof.",
                    "Stock availability reflects only the configured stock collection.",
                    "Reaction conditions and yields are not experimentally verified by this endpoint.",
                    "A score is an algorithmic ranking metric, not a probability of successful synthesis.",
                ],
            }
