def page(records, number, size):
    return records[(number - 1) * size:number * size]
