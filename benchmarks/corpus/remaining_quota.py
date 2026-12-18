def remaining_quota(limit, used):
    return max(0, limit - used)
