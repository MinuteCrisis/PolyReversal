"""Portable numeric-only export of binary histogram gradient boosting models."""
from .sequential_research import sigmoid


def export_hist(model):
    if hasattr(model, "classes_") and len(model.classes_) != 2:
        raise ValueError("Binary classifier required")
    trees = []
    for iteration in model._predictors:
        if len(iteration) != 1:
            raise ValueError("Unexpected multiclass tree layout")
        nodes = iteration[0].nodes
        if any(bool(n["is_categorical"]) for n in nodes):
            raise ValueError("Categorical splits are unsupported")
        trees.append([float(n["value"]) if n["is_leaf"] else
                      [int(n["feature_idx"]), float(n["num_threshold"]),
                       int(n["left"]), int(n["right"])] for n in nodes])
    return {"base": float(model._baseline_prediction[0, 0]), "trees": trees}


def predict_hist_raw(model, values):
    raw = model["base"]
    for tree in model["trees"]:
        i = 0
        while isinstance(tree[i], list):
            feature, threshold, left, right = tree[i]
            i = left if values[feature] <= threshold else right
        raw += tree[i]
    return raw


def predict_hist(model, values):
    return sigmoid(predict_hist_raw(model, values))
