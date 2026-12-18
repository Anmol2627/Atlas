def latest(events):
    return max(events, key=lambda event: event['timestamp'])
