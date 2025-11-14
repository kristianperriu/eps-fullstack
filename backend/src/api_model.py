import sys, os
from sklearn.decomposition import PCA
import numpy as np
from sklearn.preprocessing import MinMaxScaler
from omegaconf import OmegaConf
from model.src.models.eps_kmeans import EpsKMeans
from model.src.data_utils.loader_dispatch import load_data

class ClusteringAPIModel:
    def __init__(self, dataset_name="gaussian", n_iter=1000, diff_rand_state=42, eps=0.00022, limit: int | None = None, config_path="model/configs/dataset.yaml", n_clusters: int | None = None):
        self.dataset_name = dataset_name
        self.n_iter = n_iter #can be modified when initializing
        self.diff_rand_state = diff_rand_state
        self.eps = eps #can be modified when initializing
        if not (0.0 <= float(self.eps) <= 1.0):
            raise ValueError("eps must be between 0 and 1 inclusive")
        self.cfg = OmegaConf.load(config_path)
        self.ds_cfg = self.cfg.dataset[self.dataset_name]
        self.X, self.y = load_data(
            dataset_name=self.dataset_name,
            config=self.ds_cfg,
            random_state=42
        )
        # Optionally subsample the dataset to a user-specified limit (deterministic via diff_rand_state)
        if limit is not None and isinstance(limit, int) and limit > 0 and limit < getattr(self, 'X', np.array([])).shape[0]:
            rng = np.random.default_rng(self.diff_rand_state)
            idx = np.sort(rng.choice(a=self.X.shape[0], size=limit, replace=False))
            self.X = self.X[idx]
            self.y = self.y[idx]

        self.X = MinMaxScaler().fit_transform(self.X)
        pca = PCA(n_components=3)
        self.X = pca.fit_transform(self.X)
        # Allow optional override of number of clusters if provided; default to dataset config K
        self.n_clusters = int(n_clusters) if (n_clusters is not None and int(n_clusters) > 0) else self.ds_cfg.parameters.K
        self.del_eff = EpsKMeans(n_clusters=self.n_clusters, max_iter=self.n_iter, eps=self.eps, termination="center")
        # Do not train on init
        self.is_trained = False
        # Initialize attributes to None
        self.del_eff_centroids = None
        self.del_eff_assignments = None
        self.del_eff_loss = None
        self.deletion_indexes = None
        # Cache containers
        self._plot_cache = None
        self._mapped_cache = None
        self._changed_points_cache = None
        self._alignment_score_cache = None

    def fit_model(self):
        # Train the model without performing any automatic deletions.
        self.del_eff_centroids, self.del_eff_assignments, self.del_eff_loss = self.del_eff.fit(self.X)

        # Clear any cached diagnostics that depended on a previous X
        self._plot_cache = None
        self._mapped_cache = None
        self._changed_points_cache = None
        self._alignment_score_cache = None

        # mark model as trained
        self.is_trained = True


    # def get_del_eff_data(self):
    def get_del_eff_data(self):
        """Return only the deletion-efficient model output needed by the frontend.

        Ensures all returned values are JSON-serializable primitives (lists/floats/ints).

        Returns a dict with keys:
        - del_eff_centroids: nested lists of centroid coordinates
        - del_eff_assignments: list of integer assignments
        - del_eff_loss: float loss value
        On error or if model not trained returns a dict with a "detail" key.
        """
        if not self.is_trained:
            return {"detail": "Model not trained"}

        try:
            # Centroids may be a numpy array or list of arrays; convert robustly
            centroids = self.del_eff_centroids
            if centroids is None:
                centroids_out = None
            elif hasattr(centroids, "tolist"):
                centroids_out = centroids.tolist()
            else:
                # Try to coerce iterable of iterables
                centroids_out = [list(c) for c in centroids]

            # Assignments: ensure list of ints
            assigns = self.del_eff_assignments
            if assigns is None:
                assigns_out = None
            elif hasattr(assigns, "tolist"):
                assigns_out = [int(x) for x in assigns.tolist()]
            else:
                assigns_out = [int(x) for x in assigns]

            loss = float(self.del_eff_loss) if self.del_eff_loss is not None else None

            return {
                "del_eff_centroids": centroids_out,
                "del_eff_assignments": assigns_out,
                "del_eff_loss": loss,
            }
        except Exception as e:
            # Return a detail so the caller can surface a 400-like response
            return {"detail": f"Failed to serialize del_eff data: {e!s}"}

    def _clear_caches(self):
        """Internal helper to clear any cached diagnostics when data changes."""
        self._plot_cache = None
        self._mapped_cache = None
        self._changed_points_cache = None
        self._alignment_score_cache = None

    def delete_by_index(self, index: int):
        """Delete a single point by its current index in self.X.

        Updates the deletion-efficient model state (centroids, assignments, loss),
        removes the corresponding row from self.X/self.y, and clears any caches.

        Raises:
            ValueError: if the model isn't trained yet or the index is out of range.
        """
        if not self.is_trained:
            raise ValueError("Model not trained")
        if not isinstance(index, (int, np.integer)):
            raise ValueError("index must be an integer")
        n = getattr(self.X, "shape", (0,))[0]
        if index < 0 or index >= n:
            raise ValueError(f"index {index} out of range for X with {n} rows")

        # Update the clustering model via its deletion operation
        self.del_eff_centroids, self.del_eff_assignments, self.del_eff_loss = self.del_eff.delete(int(index))

        # Remove the point from our local dataset as well to keep state consistent
        try:
            self.X = np.delete(self.X, index, axis=0)
        except Exception:
            # Best-effort; do not crash if X can't be updated
            pass
        try:
            if self.y is not None:
                self.y = np.delete(self.y, index, axis=0)
        except Exception:
            pass

        # Clear caches after mutation
        self._clear_caches()
        return self.get_del_eff_data()

    def delete_nearest(self, coords):
        """Delete the point nearest to the provided coordinates in the model's current feature space.

        Args:
            coords: Iterable of length 3 (post-scaling/PCA coordinates used for plotting).

        Returns:
            A tuple (deleted_index, del_eff_data_dict)

        Raises:
            ValueError on invalid input or if the model isn't trained.
        """
        if not self.is_trained:
            raise ValueError("Model not trained")

        try:
            arr = np.asarray(coords, dtype=float)
        except Exception:
            raise ValueError("coords must be an iterable of numeric values")
        if arr.ndim != 1 or arr.shape[0] != 3:
            raise ValueError("coords must be a 3-element vector matching PCA space (x,y,z)")

        X = getattr(self, "X", None)
        if X is None or getattr(X, "shape", (0,))[0] == 0:
            raise ValueError("No data points available to delete")

        # Compute nearest neighbor in current feature space
        diffs = X - arr[None, :]
        dists = np.einsum('ij,ij->i', diffs, diffs)
        idx = int(np.argmin(dists))

        data = self.delete_by_index(idx)
        return idx, data



