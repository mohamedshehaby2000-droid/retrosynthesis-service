# AI Medicine Design Lab — AiZynthFinder API (Render)

This repository provides a minimal FastAPI wrapper around the official AiZynthFinder command-line interface.

## Important free-tier warning

This is an experimental deployment template, not a guaranteed working free-tier production service. AiZynthFinder requires (1) a trained expansion policy and (2) a stock collection. The official `download_public_data ./data` command downloads public model/configuration and stock files. The stock dataset can be large, and Render Free has constrained memory, CPU, disk and sleeping behavior. Build or runtime failures are possible. Do not use this deployment for production or time-critical research without adequate resources and validation.

The `/health` endpoint checks that the package, CLI and config file exist. It deliberately reports `engine_search_verified: false`; only a successful real `/retro/predict` call proves the model and stock load and a search completes.

## Files

- `app.py`: FastAPI API wrapper; uses RDKit to validate and canonicalize SMILES, then calls `aizynthcli`.
- `requirements.txt`: Python dependencies.
- `render.yaml`: Render Blueprint.
- `.gitignore`: excludes model data and secrets.

## Deploy to Render

1. Create a **private** GitHub repository.
2. Upload these files to the repository root.
3. In Render, choose **New → Blueprint** and connect this repository.
4. Render reads `render.yaml`. The build command installs dependencies and runs `download_public_data ./data`.
5. When prompted for `RETROSYNTHESIS_API_KEY`, set a long random secret generated locally, for example with:
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`
6. Deploy. Do not commit the key to GitHub.
7. Once deployed, copy the Render HTTPS URL, e.g. `https://YOUR-SERVICE.onrender.com`.

## API

### Health (no authentication)

`GET /health`

The health endpoint does not prove a model search will work. It reports package, CLI and config presence.

### Predict (Bearer authentication required)

`POST /retro/predict`

Header:

`Authorization: Bearer YOUR_RETROSYNTHESIS_API_KEY`

JSON body:

```json
{
  "molecule_id": "TEST-001",
  "smiles": "CCO",
  "max_routes": 3
}
```

The `max_routes` field limits the number of returned routes; it does not change the underlying search configuration. Search depth and other search settings are controlled by the downloaded AiZynthFinder config.

Interactive API docs: `/docs`

## Base44 Secrets

After a real prediction succeeds, add these Base44 backend secrets:

- `RETROSYNTHESIS_API_URL` = your Render HTTPS base URL (no trailing slash)
- `RETROSYNTHESIS_API_KEY` = the same secret configured in Render

Base44 must call the API from backend functions, never directly from browser code.

## Known limitations

- This initial template implements `/`, `/health`, and `/retro/predict` only. It does not implement asynchronous job IDs, persistent result storage, `/retro/jobs`, `/retro/results`, or `/retro/validate`.
- The API runs a synchronous CLI process with a single-request lock. It is intended for a low-volume proof of concept.
- Render Free services may sleep when idle; first request after sleep can be delayed.
- The filesystem is ephemeral. Results are returned in the API response and are not retained by this service.
- A successful computational route is not experimental synthesis validation.
- Check the AiZynthFinder and model/stock data licenses and terms before commercial use or redistribution.

## Troubleshooting

- If the build fails during `download_public_data`, inspect Render build logs. The download can be large and the free plan may not be sufficient.
- If `/health` says `not_ready`, check that `data/config.yml` exists and `aizynthcli` is installed.
- If prediction fails, inspect Render logs for missing model/stock files or memory/time limits.
- Do not set `engine_search_verified` to true manually.
