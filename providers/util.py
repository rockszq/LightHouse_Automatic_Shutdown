def split_csv(raw, name="value", required=True):
    items = [item.strip().strip('"').strip("'") for item in raw.split(",")]
    items = [item for item in items if item]
    if required and not items:
        raise ValueError(f"{name} is empty")
    return items
