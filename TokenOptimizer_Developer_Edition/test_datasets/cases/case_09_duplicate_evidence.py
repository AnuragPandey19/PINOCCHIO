def helper_v1(data):
    # Original helper implementation
    result = []
    for item in data:
        if item > 0:
            result.append(item * 2)
    return result

def helper_v2(items):
    # Alpha-equivalent implementation with renamed variables
    out = []
    for x in items:
        if x > 0:
            out.append(x * 2)
    return out
