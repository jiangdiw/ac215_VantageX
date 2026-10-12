"""knn(x): similarity-weighted mean performance (y) of the most similar recent labeled posts."""


def knn_feature(neighbors, k=20):
    """neighbors: iterable of (similarity, y). Returns (feature, n_used); feature is None if unusable."""
    usable = [(max(s, 0.0), y) for s, y in neighbors if y is not None]
    usable.sort(key=lambda t: t[0], reverse=True)
    usable = usable[:k]
    weight_sum = sum(w for w, _ in usable)
    if not usable or weight_sum == 0:
        return None, len(usable)
    return sum(w * y for w, y in usable) / weight_sum, len(usable)
