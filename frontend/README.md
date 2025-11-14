# Deletion-Efficient Clustering Frontend

React + Vite interface for interacting with the FastAPI backend model. Supports:

* Setting clustering parameters (n_iter, deletion_requests, eps, limit)
* Training the deletion-efficient model
* Fetching current centroids, assignments, loss, and (optionally) point coordinates (X)
* Deleting a point by clicking it on a 3D Plotly scatter (nearest point is removed and model updates incrementally)
* Resetting token and refreshing data

## Prerequisites

* Node.js (LTS 18+ recommended)
* Backend running on `http://localhost:8000` (uvicorn `python -m uvicorn src.app:app --reload --port 8000`)
* A valid JWT token from backend auth (`/auth/jwt/login`)

## Install

```powershell
npm install
```

## Development

```powershell
npm run dev
```

Open http://localhost:5173

## Build & Preview

```powershell
npm run build
npm run preview
```

## Usage Steps

1. Use the Login or Register form to authenticate (token is stored automatically). Registration requires: email, password, name, surname.
2. Set parameters (ensure `eps` 0<eps<1, and `limit > deletion_requests`).
3. Click Train.
4. Click Refresh Data (or it will fetch after train if you add that logic) to load points & centroids.
5. Click any point in the 3D plot to delete it; the plot and loss update automatically.

## Notes

* Deletions use nearest neighbor in the PCA-transformed space.
* `deletion_requests=0` means training will not remove any points; deletions occur only via clicks.
* The number of clusters is controlled by the backend configuration (no UI control).
* If you need to fully reset model state, use the backend `/models/interact/reset` endpoint.

## Troubleshooting

| Issue | Possible Cause | Fix |
|-------|----------------|-----|
| 400 `limit must be greater than deletion_requests` | limit <= deletion_requests | Increase `limit` or lower `deletion_requests` |
| 400 `Train the model first` | Tried fetch/delete before training | Call Train after setting params |
| Plot empty | No data fetched or wrong token | Refresh Data, verify token saved |
| Delete fails | Invalid coords or model not trained | Ensure trained and click on a point |

## License

Internal project usage.
